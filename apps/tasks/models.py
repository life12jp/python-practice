# apps/tasks/models.py
from django.db import models
from django.contrib.auth.models import User

class Task(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField("タイトル", max_length=100)
    note = models.TextField("メモ", blank=True)
    due_date = models.DateField("期限", null=True, blank=True)
    done = models.BooleanField("完了", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
