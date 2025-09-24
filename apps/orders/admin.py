from django.contrib import admin
from .models import MenuCategory, MenuItem, Order, OrderItem, Seat

@admin.register(MenuCategory)
class MenuCategoryAdmin(admin.ModelAdmin):
    list_display = ('id','name')
    search_fields = ('name',)

@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ('id','name','category','price','is_active')
    list_filter = ('category','is_active')
    search_fields = ('name',)

class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('unit_price',)

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id','table_no','status','total_amount','created_at')
    list_filter = ('status',)
    inlines = [OrderItemInline]

# ★ 追加：席
@admin.register(Seat)
class SeatAdmin(admin.ModelAdmin):
    list_display = ('id','name','type','max_people','code','is_active')
    list_filter = ('type','is_active')
    search_fields = ('name','code')
    readonly_fields = ('code',)
