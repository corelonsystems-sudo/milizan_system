from django.urls import path
from . import views

app_name = 'laundry'

urlpatterns = [
    path('', views.laundry_dashboard, name='dashboard'),
    path('machines/', views.machine_list, name='machine_list'),
    path('machines/<int:machine_id>/', views.view_machine, name='view_machine'),
    path('machine-types/', views.machine_types, name='machine_types'),
    path('add-usage/', views.add_usage, name='add_usage'),
    path('history/', views.usage_history, name='usage_history'),
    path('api/usage/<int:usage_id>/', views.api_usage_detail, name='api_usage_detail'),
    path('fabric-types/', views.fabric_types, name='fabric_types'),
    path('detergents/', views.detergent_list, name='detergent_list'),
    path('detergents/<int:detergent_id>/', views.detergent_detail, name='detergent_detail'),
    path('detergent-stock/', views.detergent_stock, name='detergent_stock'),
    path('detergent-stock/monthly-closing/', views.monthly_closing, name='monthly_closing'),
    path('shoes/', views.shoes, name='shoes'),
    path('annual-report/', views.annual_report, name='annual_report'),
    path('annual-report/export/', views.export_annual_workbook, name='export_annual_workbook'),
    path('import/', views.import_workbook, name='import_workbook'),
    path('reports/', views.reports, name='reports'),
    # API endpoints
    path('api/machine-types/', views.api_machine_types, name='api_machine_types'),
    path('api/machines/', views.api_machines, name='api_machines'),
    path('api/fabric-types/', views.api_fabric_types, name='api_fabric_types'),
    path('api/detergents/', views.api_detergents, name='api_detergents'),
    path('api/add-machine/', views.api_add_machine, name='api_add_machine'),
    path('api/edit-machine/', views.api_edit_machine, name='api_edit_machine'),
    path('api/daily-usage/<int:machine_id>/', views.api_daily_usage, name='api_daily_usage'),
    path('api/add-machine-type/', views.api_add_machine_type, name='api_add_machine_type'),
    path('api/add-fabric/', views.api_add_fabric, name='api_add_fabric'),
    path('api/add-detergent/', views.api_add_detergent, name='api_add_detergent'),
    path('api/add-usage/', views.api_add_usage, name='api_add_usage'),
]
