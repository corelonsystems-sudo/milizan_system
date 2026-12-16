from django.urls import path
from . import views

app_name = 'production'

urlpatterns = [
    path('', views.production_dashboard, name='dashboard'),
    path('products/', views.product_list, name='product_list'),
    path('products/<int:pk>/', views.product_detail, name='product_detail'),
    path('products/<int:pk>/sales-history/', views.product_sales_history, name='product_sales_history'),
    path('products/<int:pk>/production-history/', views.product_production_history, name='product_production_history'),
    path('products/create/', views.product_create, name='product_create'),
    path('batches/', views.batch_list, name='batch_list'),
    path('batches/create/', views.batch_create, name='batch_create'),
    path('batches/<int:pk>/', views.batch_detail, name='batch_detail'),
    path('materials/', views.material_list, name='material_list'),
    path('materials/<int:pk>/', views.material_detail, name='material_detail'),
    
    # AJAX endpoints
    path('ajax/product/<int:pk>/clear-reserved/', views.clear_reserved_stock, name='clear_reserved_stock'),
    path('ajax/product/create/', views.product_create_ajax, name='product_create_ajax'),
    path('ajax/product/<int:pk>/', views.product_get_ajax, name='product_get_ajax'),
    path('ajax/product/<int:pk>/update/', views.product_update_ajax, name='product_update_ajax'),
    path('ajax/batch/create/', views.batch_create_ajax, name='batch_create_ajax'),
    path('ajax/batch/<int:pk>/update/', views.batch_update_ajax, name='batch_update_ajax'),
    path('ajax/material/create/', views.material_create_ajax, name='material_create_ajax'),
    path('ajax/material/<int:pk>/', views.material_get_ajax, name='material_get_ajax'),
    path('ajax/material/<int:pk>/adjust/', views.material_adjust_ajax, name='material_adjust_ajax'),
    path('ajax/material-usage/create/', views.material_usage_create_ajax, name='material_usage_create_ajax'),
    path('ajax/products/', views.get_products_ajax, name='get_products_ajax'),
    path('ajax/materials/', views.get_materials_ajax, name='get_materials_ajax'),
    
    # Excel exports
    path('products/export/excel/', views.export_products_excel, name='export_products_excel'),
    
    # Product history exports
    path('products/<int:pk>/sales/excel/', views.product_sales_excel, name='product_sales_excel'),
    path('products/<int:pk>/sales/pdf/', views.product_sales_pdf, name='product_sales_pdf'),
    path('products/<int:pk>/production/excel/', views.product_production_excel, name='product_production_excel'),
    path('products/<int:pk>/production/pdf/', views.product_production_pdf, name='product_production_pdf'),
    
    # Batch exports
    path('batches/<int:pk>/sales/excel/', views.export_batch_sales_excel, name='export_batch_sales_excel'),
]
