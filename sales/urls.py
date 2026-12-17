from django.urls import path
from . import views

app_name = 'sales'

urlpatterns = [
    path('', views.sales_dashboard, name='dashboard'),
    path('customers/', views.customer_list, name='customer_list'),
    path('customers/create/', views.customer_create, name='customer_create'),
    path('sales/', views.sale_list, name='sale_list'),
    path('sales/create/', views.sale_create, name='sale_create'),
    path('sales/<int:pk>/', views.sale_detail, name='sale_detail'),
    path('quotations/', views.quotation_list, name='quotation_list'),
    path('quotations/create/', views.quotation_create, name='quotation_create'),
    path('quotations/<int:pk>/print/', views.quotation_print, name='quotation_print'),
    
    # AJAX endpoints
    path('ajax/customer/create/', views.customer_create_ajax, name='customer_create_ajax'),
    path('ajax/sale/create/', views.sale_create_ajax, name='sale_create_ajax'),
    path('ajax/product/<int:product_id>/batches/', views.get_product_batches, name='get_product_batches'),
    path('ajax/sale/<int:pk>/', views.get_sale_ajax, name='get_sale_ajax'),
    path('ajax/sale/<int:pk>/status/', views.update_sale_status, name='update_sale_status'),
    path('ajax/sale/<int:pk>/update/', views.sale_update_ajax, name='sale_update_ajax'),
    path('ajax/quotation/create/', views.quotation_create_ajax, name='quotation_create_ajax'),
    path('ajax/quotation/<int:pk>/', views.get_quotation_ajax, name='get_quotation_ajax'),
    path('ajax/quotation/<int:pk>/convert/', views.convert_quotation_to_sale, name='convert_quotation_to_sale'),
    path('ajax/quotation/<int:pk>/send-email/', views.quotation_send_email, name='quotation_send_email'),
    path('ajax/customers/', views.get_customers_ajax, name='get_customers_ajax'),
    path('ajax/sales/', views.ajax_sales_list, name='ajax_sales_list'),
    path('ajax/dashboard-stats/', views.ajax_dashboard_stats, name='ajax_dashboard_stats'),
    path('export-sales/', views.export_sales, name='export_sales'),
    path('debug-sales/', views.debug_sales, name='debug_sales'),
    
    # Excel exports
    path('sales/export/excel/', views.export_sales_excel, name='export_sales_excel'),
    path('customers/export/excel/', views.export_customers_excel, name='export_customers_excel'),
]
