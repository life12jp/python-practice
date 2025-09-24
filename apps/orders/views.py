from functools import wraps
from urllib.parse import quote
import secrets

from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.http import HttpResponseForbidden
from datetime import timedelta

from datetime import datetime, date
from django.db.models.functions import TruncDate, TruncMonth
from django.db.models import Sum


from .models import (
    Seat,
    MenuItem,
    MenuCategory,
    Order,
    OrderItem,
    Bill,
    Visit,         # ← 追加: Visit を利用
    SeatLink,      # ← 追加: /orders/j/<token> 入口用
)
from .forms import (
    SeatForm,
    MenuItemForm,
    MenuCategoryForm,
)

# =========================
# Constants
# =========================
CART_KEY = "orders_cart"
SEAT_CODE_KEY = "orders_seat_code"
SEAT_NAME_KEY = "orders_seat_name"
VISIT_SESSION_KEY = "orders_visit_id"

VALID_STATUSES = {"new", "making", "ready", "done", "cancel"}

# 進行中のみ（お客様ヘッダー用）
COUNTABLE_FOR_CUSTOMER = {"new", "making", "ready"}
# 会計ダッシュボード：提供済みも未会計に計上
COUNTABLE_FOR_BILLING = {"new", "making", "ready", "done"}

# =========================
# Helpers
# =========================

def _get_cart(request) -> dict:
    return request.session.get(CART_KEY, {})


def _save_cart(request, cart: dict) -> None:
    request.session[CART_KEY] = cart
    request.session.modified = True


def _resolve_seat_from_param(seat_param: str) -> Seat | None:
    if not seat_param:
        return None
    seat = Seat.objects.filter(code=seat_param, is_active=True).first()
    if seat:
        return seat
    return Seat.objects.filter(name=seat_param, is_active=True).first()


def _calc_open_total_for_table(table_no: str, statuses: set[str]) -> int:
    if not table_no:
        return 0
    total = 0
    qs = (
        Order.objects.filter(table_no=table_no, bills=None, status__in=statuses)
        .prefetch_related("items")
    )
    for o in qs:
        total += sum(it.quantity * it.unit_price for it in o.items.all())
    return total


# ---- Visit 周り ----

def _get_active_visit(request):
    vid = request.session.get(VISIT_SESSION_KEY)
    if not vid:
        return None
    return Visit.objects.filter(id=vid, is_active=True).select_related("seat").first()


def require_active_visit(view_func):
    """注文系エンドポイントを、アクティブ Visit があるときだけ通す"""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        v = _get_active_visit(request)
        if not v:
            return HttpResponseForbidden("このリンクは無効です。QRを読み直してください。")
        request.visit = v   # 下流で使いたい場合
        return view_func(request, *args, **kwargs)
    return _wrapped


# =========================
# 顧客フロー
# =========================

def menu(request):
    """メニュー画面。?seat=XXXX が来たら後方互換で席を解決。通常は Visit セッションを使用"""
    seat_param = request.GET.get("seat")
    if seat_param and not _get_active_visit(request):
        seat = _resolve_seat_from_param(seat_param)
        if seat:
            request.session[SEAT_CODE_KEY] = seat.code
            request.session[SEAT_NAME_KEY] = seat.name
        else:
            request.session.pop(SEAT_CODE_KEY, None)
            request.session.pop(SEAT_NAME_KEY, None)

    categories = MenuCategory.objects.prefetch_related("items").all()
    seat_name = request.session.get(SEAT_NAME_KEY) or (
        _get_active_visit(request).seat.name if _get_active_visit(request) else None
    )
    open_total = _calc_open_total_for_table(seat_name or "", COUNTABLE_FOR_CUSTOMER)

    return render(request, "orders/menu.html", {
        "categories": categories,
        "seat_name": seat_name,
        "open_total": open_total,
    })


@require_active_visit
@require_POST
def cart_add(request, item_id: int):
    item = get_object_or_404(MenuItem, pk=item_id, is_active=True)
    qty = max(int(request.POST.get("qty", 1) or 1), 1)
    cart = _get_cart(request)
    cart[str(item.id)] = cart.get(str(item.id), 0) + qty
    _save_cart(request, cart)
    return redirect("orders:cart")


@require_active_visit
def cart_view(request):
    cart = _get_cart(request)
    item_ids = [int(k) for k in cart.keys()]
    rows, total = [], 0
    if item_ids:
        for it in (
            MenuItem.objects.filter(id__in=item_ids, is_active=True).select_related("category")
        ):
            q = cart.get(str(it.id), 0)
            if q <= 0:
                continue
            sub = it.price * q
            rows.append({"item": it, "qty": q, "subtotal": sub})
            total += sub
    seat_name = request.session.get(SEAT_NAME_KEY) or (
        _get_active_visit(request).seat.name if _get_active_visit(request) else None
    )
    return render(request, "orders/cart.html", {"rows": rows, "total": total, "seat_name": seat_name})


@require_active_visit
@require_POST
def cart_update(request, item_id: int):
    qty = int(request.POST.get("qty", 1) or 1)
    cart = _get_cart(request)
    if qty <= 0:
        cart.pop(str(item_id), None)
    else:
        cart[str(item_id)] = qty
    _save_cart(request, cart)
    return redirect("orders:cart")


@require_active_visit
@require_POST
def cart_remove(request, item_id: int):
    cart = _get_cart(request)
    cart.pop(str(item_id), None)
    _save_cart(request, cart)
    return redirect("orders:cart")


@require_active_visit
def cart_clear(request):
    _save_cart(request, {})
    return redirect("orders:cart")


@require_active_visit
@transaction.atomic
def checkout(request):
    if request.method != "POST":
        return redirect("orders:cart")

    cart = _get_cart(request)
    if not cart:
        return redirect("orders:menu")

    v = _get_active_visit(request)
    seat_name = v.seat.name if v else (request.session.get(SEAT_NAME_KEY) or "未指定")
    customer_name = (request.POST.get("name") or "").strip()
    order_note = (request.POST.get("note") or "").strip()

    # ← ここを dict で作って、存在時のみ 'visit' を入れる
    order_kwargs = dict(
        table_no=seat_name,
        name=customer_name,
        note=order_note,
        status="new",
        created_by=request.user if request.user.is_authenticated else None,
    )
    # Order に visit フィールドが定義されている環境のみ追加
    if any(f.name == "visit" for f in Order._meta.get_fields()):
        order_kwargs["visit"] = v

    order = Order.objects.create(**order_kwargs)

    total = 0
    items = {
        i.id: i
        for i in MenuItem.objects.filter(
            id__in=[int(k) for k in cart.keys()], is_active=True
        )
    }
    for sid, q in cart.items():
        it = items.get(int(sid))
        if not it:
            continue
        q = max(int(q), 1)
        OrderItem.objects.create(order=order, menu=it, quantity=q, unit_price=it.price)
        total += it.price * q

    order.total_amount = total
    order.save(update_fields=["total_amount"])
    _save_cart(request, {})  # カート空に

    return render(request, "orders/thanks.html", {"order": order})


# =========================
# キッチン進行（未会計のみ／卓フィルタ対応）
# =========================
@login_required
def manage_all_redirect(request):
    return redirect(f"{reverse('orders:manage_list')}?status=all")


@login_required
def manage_table_redirect(request, table_no: str):
    q = quote(table_no, safe="")
    return redirect(f"{reverse('orders:manage_list')}?status=all&table={q}")


@login_required
def manage_list(request):
    status = request.GET.get("status", "new")
    table  = (request.GET.get("table") or "").strip()

    base_qs = Order.objects.filter(bills=None).prefetch_related("items__menu")
    if table:
        base_qs = base_qs.filter(table_no=table)

    if status in VALID_STATUSES:
        qs = base_qs.filter(status=status)
    elif status == "all":
        qs = base_qs
    else:
        status = "new"
        qs = base_qs.filter(status=status)

    qs = qs.order_by("-created_at", "id")

    counts = {s: base_qs.filter(status=s).count() for s in VALID_STATUSES}
    counts["all"] = base_qs.count()

    tables = (
        Order.objects.filter(bills=None)
        .values_list("table_no", flat=True)
        .distinct()
        .order_by("table_no")
    )

    orders = []
    for o in qs:
        subtotal = sum(it.quantity * it.unit_price for it in o.items.all())
        orders.append({
            "id": o.id,
            "table_no": o.table_no,
            "status": o.status,
            "name": o.name,
            "note": o.note,
            "created_at": o.created_at,
            "subtotal": subtotal,
            "items": [
                {
                    "id": it.id,
                    "menu_name": it.menu.name,
                    "qty": it.quantity,
                    "unit_price": it.unit_price,
                    "line_total": it.quantity * it.unit_price,
                }
                for it in o.items.all() if it.quantity > 0
            ],
        })

    return render(request, "orders/manage_list.html", {
        "status": status,
        "table": table,
        "counts": counts,
        "orders": orders,
        "tables": tables,
    })


@login_required
@require_POST
def manage_set_status(request, pk: int, status: str):
    if status not in VALID_STATUSES:
        return redirect("orders:manage_list")

    o = get_object_or_404(Order.objects.select_related(None), pk=pk)
    if o.bills.exists():
        return redirect(f"{reverse('orders:manage_list')}?status={o.status}")

    allowed = {
        "new": {"making", "cancel"},
        "making": {"ready", "cancel"},
        "ready": {"done", "cancel"},
        "done": set(),
        "cancel": set(),
    }
    if status in allowed.get(o.status, set()):
        o.status = status
        o.save(update_fields=["status"])

    return redirect(f"{reverse('orders:manage_list')}?status={o.status}")


# =========================
# 席管理（店側）
# =========================
@login_required
def seat_qr(request, seat_id: int):
    """管理者専用：この席の参加用URL(短寿命)を発行してQR表示ページを出す"""
    if not request.user.is_staff:
        return HttpResponseForbidden("forbidden")

    seat = get_object_or_404(Seat, pk=seat_id, is_active=True)

    # 短寿命のSeatLinkを発行（必要に応じてTTLや回数を調整）
    token = secrets.token_urlsafe(16)
    expires_at = timezone.now() + timedelta(minutes=30)
    SeatLink.objects.create(
        token=token, seat=seat,
        expires_at=expires_at, max_uses=4,  # 例：同卓4端末まで
    )

    join_url = request.build_absolute_uri(
        reverse("orders:orders_link_entry", args=[token])
    )

    return render(request, "orders/seat_qr.html", {
        "seat": seat,
        "join_url": join_url,
        "expires_at": expires_at,
        "max_uses": 4,
    })


@login_required
def seat_open(request, seat_id: int):
    """管理者専用：短寿命リンクを作って即 link_entry へリダイレクト（=メニューを開く）"""
    if not request.user.is_staff:
        return HttpResponseForbidden("forbidden")

    seat = get_object_or_404(Seat, pk=seat_id, is_active=True)

    token = secrets.token_urlsafe(16)
    SeatLink.objects.create(
        token=token, seat=seat,
        expires_at=timezone.now() + timedelta(minutes=30),
        max_uses=1,  # 管理者が自分の端末で開く想定なら 1 でもOK
    )

    return redirect(reverse("orders:orders_link_entry", args=[token]))


@login_required
def seats_manage(request):
    seats = Seat.objects.order_by("name")
    form = SeatForm()
    base_url = request.build_absolute_uri(reverse("orders:menu")).rstrip("/")

    ctx = {
        "seats": seats,
        "form": form,
        "base_url": base_url,
        "total": seats.count(),
        "table_count": seats.filter(type="table").count(),
        "counter_count": seats.filter(type="counter").count(),
        "active_count": seats.filter(is_active=True).count(),
    }
    return render(request, "orders/seats_manage.html", ctx)


@login_required
@require_POST
def seat_add(request):
    form = SeatForm(request.POST)
    if form.is_valid():
        form.save()
    return redirect("orders:seats_manage")


@login_required
def seat_edit(request, pk: int):
    seat = get_object_or_404(Seat, pk=pk)
    if request.method == "POST":
        form = SeatForm(request.POST, instance=seat)
        if form.is_valid():
            form.save()
            return redirect("orders:seats_manage")
    else:
        form = SeatForm(instance=seat)

    base_url = request.build_absolute_uri(reverse("orders:menu")).rstrip("/")
    return render(request, "orders/seat_edit.html", {"form": form, "seat": seat, "base_url": base_url})


@login_required
@require_POST
def seat_delete(request, pk: int):
    seat = get_object_or_404(Seat, pk=pk)
    seat.delete()
    return redirect("orders:seats_manage")

@login_required
def seat_toggle(request, pk: int):
    """席の有効/無効を切り替え"""
    seat = get_object_or_404(Seat, pk=pk)
    seat.is_active = not seat.is_active
    seat.save()
    return redirect("orders:seats_manage")

@login_required
@require_POST
def seat_gen_qr(request, pk: int):
    """席のQRコードを生成（codeフィールドにランダム値を設定）"""
    import uuid
    seat = get_object_or_404(Seat, pk=pk)
    if not seat.code:
        seat.code = str(uuid.uuid4())[:8]  # 8桁のランダムコードを生成
        seat.save()
    return redirect("orders:seats_manage")


# =========================
# 商品・カテゴリ（店側）
# =========================
@login_required
def item_list(request):
    q = (request.GET.get("q") or "").strip()
    cat = request.GET.get("category") or ""
    only_active = request.GET.get("active") == "1"

    qs = MenuItem.objects.select_related("category")
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(category__name__icontains=q))
    if cat:
        qs = qs.filter(category_id=cat)
    if only_active:
        qs = qs.filter(is_active=True)

    qs = qs.order_by("category__id", "id")
    page_obj = Paginator(qs, 12).get_page(request.GET.get("page"))

    categories = MenuCategory.objects.all().order_by("id")
    return render(request, "orders/item_list.html", {
        "page_obj": page_obj,
        "categories": categories,
        "q": q, "cat": cat, "only_active": only_active,
    })


@login_required
def item_edit(request, pk=None):
    obj = get_object_or_404(MenuItem, pk=pk) if pk else None
    if request.method == "POST":
        form = MenuItemForm(request.POST, request.FILES, instance=obj)
        if form.is_valid():
            form.save()
            return redirect("orders:item_list")
    else:
        form = MenuItemForm(instance=obj)
    return render(request, "orders/item_edit.html", {"form": form, "item": obj})


@login_required
@require_POST
def item_delete(request, pk: int):
    get_object_or_404(MenuItem, pk=pk).delete()
    return redirect("orders:item_list")


# ---- カテゴリ簡易管理 ----
@login_required
def category_list(request):
    return render(request, "orders/category_list.html", {
        "categories": MenuCategory.objects.all().order_by("id"),
        "form": MenuCategoryForm(),
    })


@login_required
def category_edit(request, pk=None):
    obj = get_object_or_404(MenuCategory, pk=pk) if pk else None
    if request.method == "POST":
        form = MenuCategoryForm(request.POST, instance=obj)
        if form.is_valid():
            form.save()
            return redirect("orders:category_list")
    else:
        form = MenuCategoryForm(instance=obj)
    return render(request, "orders/category_edit.html", {"form": form, "category": obj})


@login_required
@require_POST
def category_delete(request, pk: int):
    get_object_or_404(MenuCategory, pk=pk).delete()
    return redirect("orders:category_list")


# =========================
# 会計（店側）
# =========================
@login_required
def billing_dashboard(request):
    totals_by_table = {}
    qs = (
        Order.objects.filter(bills=None, status__in=COUNTABLE_FOR_BILLING)
        .prefetch_related("items")
    )
    for o in qs:
        subtotal = sum(it.quantity * it.unit_price for it in o.items.all())
        totals_by_table[o.table_no] = totals_by_table.get(o.table_no, 0) + subtotal

    rows = [{"table_no": t, "total": amt} for t, amt in totals_by_table.items()]
    rows.sort(key=lambda x: x["table_no"])
    return render(request, "orders/billing_dashboard.html", {"rows": rows})


@login_required
@require_POST
def billing_close(request, table_no: str):
    orders = list(
        Order.objects.filter(table_no=table_no, bills=None).prefetch_related("items")
    )
    if not orders:
        return redirect("orders:billing_dashboard")

    total = 0
    for o in orders:
        total += sum(it.quantity * it.unit_price for it in o.items.all())

    bill = Bill.objects.create(table_no=table_no, total_amount=total)
    bill.orders.add(*orders)

    Order.objects.filter(id__in=[o.id for o in orders]).update(status="done")

    v = Visit.objects.filter(seat__name=table_no, is_active=True).order_by("-id").first()
    if v:
        v.close()
    request.session.pop(VISIT_SESSION_KEY, None)

    return redirect("orders:billing_history")


@login_required
def billing_history(request):
    bills = Bill.objects.prefetch_related("orders__items__menu").order_by("-id")
    return render(request, "orders/billing_history.html", {"bills": bills})


# =========================
# キッチン：品目の数量変更/取消
# =========================
@login_required
@require_POST
def manage_item_update(request, item_id: int):
    it = get_object_or_404(OrderItem.objects.select_related("order"), pk=item_id)
    o = it.order
    if o.bills.exists() or o.status in {"done", "cancel"}:
        return redirect(f"{reverse('orders:manage_list')}?status={o.status}")

    try:
        qty = int(request.POST.get("qty", it.quantity))
    except ValueError:
        qty = it.quantity
    if qty < 0:
        qty = 0

    it.quantity = qty
    it.save(update_fields=["quantity"])

    new_total = sum(x.quantity * x.unit_price for x in o.items.all())
    o.total_amount = new_total
    if new_total == 0:
        o.status = "cancel"
        o.save(update_fields=["total_amount", "status"])
    else:
        o.save(update_fields=["total_amount"])

    return redirect(f"{reverse('orders:manage_list')}?status={o.status}")


@login_required
@require_POST
def manage_item_remove(request, item_id: int):
    it = get_object_or_404(OrderItem.objects.select_related("order"), pk=item_id)
    o = it.order
    if o.bills.exists() or o.status in {"done", "cancel"}:
        return redirect(f"{reverse('orders:manage_list')}?status={o.status}")

    if it.quantity != 0:
        it.quantity = 0
        it.save(update_fields=["quantity"])

    new_total = sum(x.quantity * x.unit_price for x in o.items.all())
    o.total_amount = new_total
    if new_total == 0:
        o.status = "cancel"
        o.save(update_fields=["total_amount", "status"])
    else:
        o.save(update_fields=["total_amount"])

    return redirect(f"{reverse('orders:manage_list')}?status={o.status}")


# =========================
# QRリンク → Visit へ即交換
# =========================
@login_required(False)
def link_entry(request, token: str):
    link = SeatLink.objects.filter(token=token).select_related("seat").first()
    now = timezone.now()
    if not link or link.expires_at < now or link.used >= link.max_uses or not link.seat.is_active:
        return HttpResponseForbidden("Link expired or invalid")

    visit = Visit.objects.filter(seat=link.seat, is_active=True).order_by("-id").first()
    if not visit:
        visit = Visit.objects.create(seat=link.seat)

    request.session[VISIT_SESSION_KEY] = visit.id

    link.used += 1
    link.save(update_fields=["used"])

    return redirect("orders:menu")


@login_required
def billing_analytics(request):
    """
    会計（確定済み Bill）を席別/日別/月別に集計して表示。
    クエリ:
      ?group=seat|day|month (デフォルト day)
      ?from=YYYY-MM-DD
      ?to=YYYY-MM-DD
      ?seat=席名（任意）
    """
    group = request.GET.get("group", "day")
    seat_filter = (request.GET.get("seat") or "").strip()

    # 期間
    try:
        from_str = request.GET.get("from")
        to_str = request.GET.get("to")
        if from_str:
            dt_from = datetime.strptime(from_str, "%Y-%m-%d").date()
        else:
            # 直近30日をデフォルトに
            dt_from = date.today().replace(day=1)  # 月初で良ければこれでもOK
        if to_str:
            dt_to = datetime.strptime(to_str, "%Y-%m-%d").date()
        else:
            dt_to = date.today()
    except ValueError:
        dt_from = date.today().replace(day=1)
        dt_to = date.today()

    qs = Bill.objects.filter(closed_at__date__gte=dt_from, closed_at__date__lte=dt_to)
    if seat_filter:
        qs = qs.filter(table_no=seat_filter)

    rows = []
    total_sum = 0

    if group == "seat":
        data = (
            qs.values("table_no")
              .annotate(sum_amount=Sum("total_amount"))
              .order_by("table_no")
        )
        for r in data:
            s = r["sum_amount"] or 0
            rows.append({"key": r["table_no"], "sum": s})
            total_sum += s
        header = "席別合計"

    elif group == "month":
        data = (
            qs.annotate(m=TruncMonth("closed_at"))
              .values("m")
              .annotate(sum_amount=Sum("total_amount"))
              .order_by("m")
        )
        for r in data:
            key = r["m"].strftime("%Y-%m") if r["m"] else "(不明)"
            s = r["sum_amount"] or 0
            rows.append({"key": key, "sum": s})
            total_sum += s
        header = "月別合計"

    else:  # day
        data = (
            qs.annotate(d=TruncDate("closed_at"))
              .values("d")
              .annotate(sum_amount=Sum("total_amount"))
              .order_by("d")
        )
        for r in data:
            key = r["d"].strftime("%Y-%m-%d") if r["d"] else "(不明)"
            s = r["sum_amount"] or 0
            rows.append({"key": key, "sum": s})
            total_sum += s
        header = "日別合計"

    # プルダウン用の席一覧（確定済みに存在する席）
    seats = Bill.objects.values_list("table_no", flat=True).distinct().order_by("table_no")

    # 席別集計（グループが seat でなくても、比較用に渡す）
    seat_sums = (
        Bill.objects.filter(closed_at__date__gte=dt_from, closed_at__date__lte=dt_to)
            .values('table_no')
            .annotate(sum_amount=Sum('total_amount'))
            .order_by('table_no')
    )

    # 平均売上を計算
    average_sum = total_sum / len(rows) if rows else 0

    return render(request, "orders/billing_analytics.html", {
        "rows": rows,
        "header": header,
        "group": group,
        "from": dt_from,
        "to": dt_to,
        "seat": seat_filter,
        "total_sum": total_sum,
        "average_sum": average_sum,
        "seats": seats,
        "seat_sums": list(seat_sums),
    })


@login_required
def dashboard(request):
    """管理用ダッシュボード（大きなリンクボタン）"""
    # 必要に応じてユーザ権限チェックを追加できます
    return render(request, "orders/dashboard.html", {})
