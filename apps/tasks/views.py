# apps/tasks/views.py
from django import forms
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.forms import ModelForm
from .models import Task


class TaskForm(ModelForm):
    # HTML5 の date ピッカーを使い、YYYY-MM-DD 形式を受け付ける
    due_date = forms.DateField(
        required=False,
        widget=forms.DateInput(
            attrs={"type": "date"},   # ← カレンダー表示のポイント
            format="%Y-%m-%d",
        ),
        input_formats=["%Y-%m-%d"],
    )

    class Meta:
        model = Task
        fields = ["title", "note", "due_date"]  # done はフォームに出さない
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "タイトル"}),
            "note":  forms.TextInput(attrs={"placeholder": "メモ"}),
        }


@login_required
def task_list(request):
    qs = Task.objects.filter(owner=request.user).order_by("done", "-id")
    form = TaskForm()
    return render(request, "tasks/list.html", {"tasks": qs, "form": form})


@login_required
def task_add(request):
    if request.method != "POST":
        return redirect("tasks:list")
    form = TaskForm(request.POST)
    if form.is_valid():
        obj = form.save(commit=False)
        obj.owner = request.user
        obj.save()
    return redirect("tasks:list")


@login_required
def task_toggle(request, pk: int):
    if request.method != "POST":
        return redirect("tasks:list")
    obj = get_object_or_404(Task, pk=pk, owner=request.user)
    obj.done = not obj.done
    obj.save(update_fields=["done"])
    return redirect("tasks:list")


@login_required
def task_edit(request, pk: int):
    obj = get_object_or_404(Task, pk=pk, owner=request.user)
    if request.method == "POST":
        form = TaskForm(request.POST, instance=obj)
        if form.is_valid():
            # トグル（hidden/checkbox）で送られてくる done を反映
            updated = form.save(commit=False)
            updated.done = bool(request.POST.get("done"))  # チェックあり=True / なし=False
            updated.save()
            return redirect("tasks:list")
    else:
        form = TaskForm(instance=obj)
    return render(request, "tasks/edit.html", {"form": form, "task": obj})


@login_required
def task_delete(request, pk: int):
    obj = get_object_or_404(Task, pk=pk, owner=request.user)
    if request.method == "POST":
        obj.delete()
        return redirect("tasks:list")
    return render(request, "tasks/confirm_delete.html", {"task": obj})
