from django.db import models
from django.contrib.auth import get_user_model
from django.utils import timezone
import secrets

User = get_user_model()

class MenuCategory(models.Model):
    name = models.CharField(max_length=100)
    class Meta:
        verbose_name = 'カテゴリ'
        verbose_name_plural = 'カテゴリ'
    def __str__(self): return self.name

class MenuItem(models.Model):
    category = models.ForeignKey(MenuCategory, on_delete=models.PROTECT, related_name='items')
    name = models.CharField(max_length=120)
    price = models.PositiveIntegerField(help_text='税込価格（円）')
    photo = models.ImageField(
        upload_to='items/',
        blank=True,
        null=True,
        verbose_name='写真',
        help_text='JPEG、PNG、WebP形式。5MB以下。推奨サイズ: 1200x1200px以下'
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'メニュー'
        verbose_name_plural = 'メニュー'

    def __str__(self):
        return f'{self.name} ({self.price}円)'

    def clean(self):
        """バリデーション"""
        super().clean()
        if self.photo:
            from .utils import validate_image
            validate_image(self.photo)

    def save(self, *args, **kwargs):
        """保存時の処理（画像の最適化）"""
        super().save(*args, **kwargs)
        if self.photo:
            from .utils import process_menu_image
            process_menu_image(self.photo)

# ★ 新規：席(テーブル)管理
class Seat(models.Model):
    TYPE_CHOICES = [
        ('table', 'テーブル席'),
        ('counter', 'カウンター席'),
        ('booth', 'ボックス席'),
        ('terrace', 'テラス席'),
    ]
    name = models.CharField('席名', max_length=60)                 # 例: テーブル1
    type = models.CharField('席タイプ', max_length=20, choices=TYPE_CHOICES, default='table')
    max_people = models.PositiveIntegerField('最大人数', default=4)
    code = models.SlugField('席コード', max_length=20, unique=True, blank=True)  # QRに使う
    is_active = models.BooleanField('有効', default=True)

    class Meta:
        ordering = ['name']
        verbose_name = '席'
        verbose_name_plural = '席'

    def __str__(self):
        return f'{self.name} ({self.get_type_display()})'

    def save(self, *args, **kwargs):
        if not self.code:
            # 簡易に短い一意コードを自動採番
            self.code = secrets.token_urlsafe(6).replace('-', '').replace('_', '')[:8]
        return super().save(*args, **kwargs)

class Order(models.Model):
    STATUS_CHOICES = [
        ('new', '新規'), ('making', '調理中'), ('ready', '提供準備OK'),
        ('done', '提供済み'), ('cancel', 'キャンセル'),
    ]
    table_no = models.CharField(max_length=10, help_text='テーブル番号/受取番号')
    name = models.CharField(max_length=60, blank=True, help_text='お名前（任意）')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='new')
    note = models.CharField(max_length=200, blank=True)
    total_amount = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['-id']
        verbose_name = '注文'
        verbose_name_plural = '注文'
    def __str__(self): return f'#{self.id} / {self.table_no} / {self.get_status_display()}'

class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    menu = models.ForeignKey(MenuItem, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.PositiveIntegerField()
    class Meta:
        verbose_name = '注文明細'
        verbose_name_plural = '注文明細'
    def line_total(self): return self.quantity * self.unit_price

class Bill(models.Model):
    """
    会計（確定した注文束）
    - どの席(table_no)でいつ確定したか
    - どの注文(Order)を含めたか
    - 合計金額
    """
    table_no = models.CharField(max_length=60)  # Seat.name など
    orders = models.ManyToManyField(Order, related_name="bills")
    total_amount = models.PositiveIntegerField(default=0)
    closed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "会計"
        verbose_name_plural = "会計"

    def __str__(self):
        return f"Bill#{self.id} {self.table_no} ¥{self.total_amount}"

class SeatLink(models.Model):
    token = models.CharField(max_length=64, unique=True)          # secrets.token_urlsafe(16) など
    seat = models.ForeignKey(Seat, on_delete=models.PROTECT)
    expires_at = models.DateTimeField()                           # 例: 発行後15〜30分
    max_uses = models.PositiveIntegerField(default=4)             # 同卓の端末数分
    used = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

class Visit(models.Model):
    seat = models.ForeignKey(Seat, on_delete=models.PROTECT, related_name="visits")
    is_active = models.BooleanField(default=True)
    started_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    last_touch = models.DateTimeField(auto_now=True)

    def close(self):
        if self.is_active:
            self.is_active = False
            self.closed_at = timezone.now()
            self.save(update_fields=["is_active", "closed_at"])
