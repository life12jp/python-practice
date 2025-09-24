from django import forms
from .models import Seat, MenuItem, MenuCategory


class SeatForm(forms.ModelForm):
    class Meta:
        model = Seat
        fields = ["name", "type", "max_people", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "テーブル1"}),
            "max_people": forms.NumberInput(attrs={"min": 1, "max": 20, "value": 4}),
        }


class MenuCategoryForm(forms.ModelForm):
    class Meta:
        model = MenuCategory
        fields = ["name"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "カテゴリ名"}),
        }


class MenuItemForm(forms.ModelForm):
    class Meta:
        model = MenuItem
        fields = ["category", "name", "price", "photo", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "商品名"}),
            "price": forms.NumberInput(attrs={"min": 0}),
        }
