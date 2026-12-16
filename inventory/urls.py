from django.urls import path
from . import views

app_name = 'inventory'

urlpatterns = [
    path('', views.inventory_dashboard, name='dashboard'),
    path('stock/', views.stock_list, name='stock_list'),
    path('stock/<int:pk>/', views.stock_detail, name='stock_detail'),
    path('stock/history/', views.stock_history, name='stock_history'),
    path('stock/history/export/', views.export_stock_history_excel, name='export_stock_history'),
    path('movements/', views.movement_list, name='movement_list'),
    path('adjustments/', views.adjustment_list, name='adjustment_list'),
    path('adjustments/create/', views.adjustment_create, name='adjustment_create'),
    
    # AJAX endpoints
    path('ajax/movements/<int:product_id>/', views.get_product_movements_ajax, name='get_product_movements_ajax'),
]
