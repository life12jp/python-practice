from django.urls import path
from . import views

app_name = 'orders'

urlpatterns = [
    # 顧客側
    path('menu/', views.menu, name='menu'),
    path('cart/add/<int:item_id>/', views.cart_add, name='cart_add'),
    path('cart/', views.cart_view, name='cart'),
    path('cart/clear/', views.cart_clear, name='cart_clear'),
    path('checkout/', views.checkout, name='checkout'),
    path('cart/update/<int:item_id>/', views.cart_update, name='cart_update'),  # ← 追加
    path('cart/remove/<int:item_id>/', views.cart_remove, name='cart_remove'), 

    # 厨房/バックヤード
    path('manage/', views.manage_list, name='manage_list'),
    path("manage/all/", views.manage_all_redirect, name="manage_all"),
    path('manage/<int:pk>/status/<str:status>/', views.manage_set_status, name='manage_set_status'),
    # apps/orders/urls.py
    path("manage/table/<path:table_no>/", views.manage_table_redirect, name="manage_table"),


    # 席管理（店側）
    path('seats/', views.seats_manage, name='seats_manage'),
    path('seats/add/', views.seat_add, name='seat_add'),
    path('seats/<int:pk>/edit/', views.seat_edit, name='seat_edit'),
    path('seats/<int:pk>/delete/', views.seat_delete, name='seat_delete'),
    path('seats/<int:pk>/toggle/', views.seat_toggle, name='seat_toggle'),
    path('seats/<int:pk>/gen-qr/', views.seat_gen_qr, name='seat_gen_qr'),
    path("seats/<int:seat_id>/qr/", views.seat_qr, name="seat_qr"),
    path("seats/<int:seat_id>/open/", views.seat_open, name="seat_open"),

    # 商品管理（店側）
    path('menu-admin/', views.item_list, name='item_list'),
    path('menu-admin/add/', views.item_edit, name='item_add'),
    path('menu-admin/<int:pk>/edit/', views.item_edit, name='item_edit'),
    path('menu-admin/<int:pk>/delete/', views.item_delete, name='item_delete'),

    # カテゴリ管理（店側・簡易）
    path('menu-admin/categories/', views.category_list, name='category_list'),
    path('menu-admin/categories/add/', views.category_edit, name='category_add'),
    path('menu-admin/categories/<int:pk>/edit/', views.category_edit, name='category_edit'),
    path('menu-admin/categories/<int:pk>/delete/', views.category_delete, name='category_delete'),

    path("billing/", views.billing_dashboard, name="billing_dashboard"),
    path("billing/close/<str:table_no>/", views.billing_close, name="billing_close"),
    path("billing/history/", views.billing_history, name="billing_history"),

    # apps/orders/urls.py
    path("manage/item/<int:item_id>/update/", views.manage_item_update, name="manage_item_update"),
    path("manage/item/<int:item_id>/remove/", views.manage_item_remove, name="manage_item_remove"),
    
    # 集計ビュー（historyの置き換えではなく、historyも残す構成）
    path("billing/analytics/", views.billing_analytics, name="billing_analytics"),

    # 管理ダッシュボード
    path("dashboard/", views.dashboard, name="dashboard"),

    path("j/<str:token>/", views.link_entry, name="orders_link_entry"),
]
