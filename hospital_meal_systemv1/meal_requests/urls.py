from django.urls import path
from . import views
from .excel_reports import download_meal_count_report, download_monthly_meal_report

urlpatterns = [
    # Authentication
    path('', views.user_login, name='login'),
    path('logout/', views.user_logout, name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),

    # Admin Statistics
    path('stats/', views.stats_dashboard, name='stats_dashboard'),
    
    # Activity Logs
    path('activity-logs/', views.activity_logs, name='activity_logs'),
    path('notifications/', views.notifications_list, name='notifications_list'),
    path('notifications/mark-all-read/', views.notifications_mark_all_read, name='notifications_mark_all_read'),
    path('notifications/<int:notification_id>/read/', views.notification_mark_read, name='notification_mark_read'),
    
    # Ward Nurse URLs
    path('nurse/', views.nurse_dashboard, name='nurse_dashboard'),
    path('nurse/request/new/', views.create_meal_request, name='create_meal_request'),
    path('nurse/request/quick-create/', views.create_meal_request_ajax, name='create_meal_request_ajax'),
    path('nurse/request/<int:request_id>/', views.view_meal_request, name='view_meal_request'),
    path('nurse/request/<int:request_id>/edit/', views.edit_meal_request, name='edit_meal_request'),
    path('nurse/request/<int:request_id>/quick-edit/', views.edit_meal_request_ajax, name='edit_meal_request_ajax'),
    
    # Food Stock Requisition URLs
    path('nurse/food-stock-requisitions/', views.food_stock_requisition_list, name='food_stock_requisition_list'),
    path('nurse/food-stock-requisition/new/', views.create_food_stock_requisition, name='create_food_stock_requisition'),
    path('nurse/food-stock-requisition/ajax-create/', views.create_food_stock_requisition_ajax, name='create_food_stock_requisition_ajax'),
    path('nurse/food-stock-requisition/<int:requisition_id>/', views.view_food_stock_requisition, name='view_food_stock_requisition'),
    path('nurse/food-stock-requisition/<int:requisition_id>/edit/', views.edit_food_stock_requisition, name='edit_food_stock_requisition'),
    path('nurse/food-stock-requisition/<int:requisition_id>/print/', views.print_food_stock_requisition, name='print_food_stock_requisition'),
    path('nurse/food-stock-requisition/<int:requisition_id>/approve/', views.approve_food_stock_requisition, name='approve_food_stock_requisition'),
    
    # Kitchen Staff URLs
    path('kitchen/', views.kitchen_dashboard, name='kitchen_dashboard'),
    path('kitchen/manual-entry/', views.kitchen_manual_entry, name='kitchen_manual_entry'),
    path('kitchen/request/<int:request_id>/', views.kitchen_view_request, name='kitchen_view_request'),
    path('kitchen/request/<int:request_id>/record-delivery/', views.kitchen_record_delivery, name='kitchen_record_delivery'),
    path('kitchen/request/<int:request_id>/record-additional-meals/', views.kitchen_record_additional_meals, name='kitchen_record_additional_meals'),
    path('kitchen/finalized-orders/', views.finalized_order_list, name='finalized_order_list'),
    path('kitchen/inventory/', views.kitchen_inventory_list, name='kitchen_inventory_list'),
    path('kitchen/inventory/add/', views.add_inventory_item, name='add_inventory_item'),
    path('kitchen/inventory/<int:item_id>/', views.view_inventory_item, name='view_inventory_item'),
    path('kitchen/inventory/<int:item_id>/report-data/', views.inventory_item_report_data, name='inventory_item_report_data'),
    path('kitchen/inventory/<int:item_id>/report-export/', views.inventory_item_report_export, name='inventory_item_report_export'),
    path('kitchen/inventory/<int:item_id>/edit/', views.edit_inventory_item, name='edit_inventory_item'),
    path('kitchen/inventory/<int:item_id>/delete/', views.delete_inventory_item, name='delete_inventory_item'),
    path('kitchen/inventory/update-visibility/', views.update_inventory_visibility, name='update_inventory_visibility'),
    path('kitchen/inventory-movements/', views.kitchen_inventory_movements, name='kitchen_inventory_movements'),
    path('kitchen/inventory-movements/record/', views.record_inventory_movement, name='record_inventory_movement'),
    path('kitchen/food-requisitions/', views.kitchen_food_requisitions, name='kitchen_food_requisitions'),
    path('kitchen/food-requisitions/<int:requisition_id>/', views.kitchen_view_food_requisition, name='kitchen_view_food_requisition'),
    path('kitchen/reports/sheet/', views.meal_report_sheet, name='kitchen_meal_report_sheet'),
    path('kitchen/reports/consumption-cost/', views.consumption_cost_report, name='consumption_cost_report'),
    path('kitchen/reports/item-usage-details/', views.item_usage_details, name='item_usage_details'),
    
    # Logistics Department URLs
    path('logistics/', views.logistics_dashboard, name='logistics_dashboard'),
    path('logistics/food-monitoring/', views.logistics_food_monitoring, name='logistics_food_monitoring'),
    path('logistics/requests/', views.logistics_all_requests, name='logistics_all_requests'),
    path('logistics/request/<int:request_id>/', views.logistics_view_request, name='logistics_view_request'),
    path('logistics/download-reports/', views.logistics_download_reports, name='logistics_download_reports'),
    path('logistics/reports/generate/', views.generate_report, name='generate_report'),
    path('logistics/reports/ajax/', views.generate_report_ajax, name='generate_report_ajax'),
    path('logistics/reports/excel/', views.generate_report_excel, name='generate_report_excel'),
    path('logistics/reports/meal-count/', download_meal_count_report, name='download_meal_count_report'),
    path('logistics/reports/monthly/<int:year>/<int:month>/', download_monthly_meal_report, name='download_monthly_meal_report'),
    path('logistics/reports/sheet/', views.meal_report_sheet, name='meal_report_sheet'),
    path('logistics/reports/meal-count-adjustment/', views.meal_count_adjustment, name='meal_count_adjustment'),
    path('logistics/inventory/', views.inventory_planning, name='inventory_planning'),
    path('logistics/inventory/stocktakes/', views.logistics_stocktakes, name='logistics_stocktakes'),
    path('logistics/inventory/stocktakes/<int:stocktake_id>/', views.logistics_stocktake_detail, name='logistics_stocktake_detail'),
    path('logistics/inventory/batches/', views.logistics_inventory_batches, name='logistics_inventory_batches'),
    path('logistics/purchase-orders/', views.logistics_purchase_orders, name='logistics_purchase_orders'),
    path('logistics/purchase-orders/<int:order_id>/', views.logistics_purchase_order_detail, name='logistics_purchase_order_detail'),
    path('logistics/inventory-management/<int:item_id>/ledger/', views.logistics_item_ledger, name='logistics_item_ledger'),
    path('logistics/inventory/price-control/', views.logistics_price_control, name='logistics_price_control'),
    path('logistics/inventory/price-control/<int:item_id>/update-price/', views.logistics_update_item_price, name='logistics_update_item_price'),
    path('logistics/inventory-management/', views.logistics_inventory_list, name='logistics_inventory_list'),
    path('logistics/inventory-management/add/', views.add_logistics_inventory_item, name='add_logistics_inventory_item'),
    path('logistics/inventory-management/<int:item_id>/', views.view_logistics_inventory_item, name='view_logistics_inventory_item'),
    path('logistics/inventory-management/<int:item_id>/edit/', views.edit_logistics_inventory_item, name='edit_logistics_inventory_item'),
    path('logistics/inventory-management/<int:item_id>/delete/', views.delete_logistics_inventory_item, name='delete_logistics_inventory_item'),
    path('logistics/inventory-movements/', views.logistics_inventory_movements, name='logistics_inventory_movements'),
    path('logistics/inventory-movements/record/', views.record_logistics_inventory_movement, name='record_logistics_inventory_movement'),
    path('logistics/price-history/', views.logistics_price_history, name='logistics_price_history'),
    path('logistics/price-history/entry/', views.logistics_price_history_entry, name='logistics_price_history_entry'),
    path('logistics/supplier-quotes/', views.logistics_supplier_quotes, name='logistics_supplier_quotes'),
    path('logistics/suppliers/', views.logistics_supplier_list, name='logistics_supplier_list'),
    path('logistics/suppliers/add/', views.logistics_add_supplier, name='logistics_add_supplier'),
    path('logistics/suppliers/<int:supplier_id>/', views.logistics_supplier_detail, name='logistics_supplier_detail'),
    path('logistics/suppliers/<int:supplier_id>/financial-ajax/', views.supplier_financial_report_ajax, name='supplier_financial_report_ajax'),
    path('logistics/suppliers/<int:supplier_id>/edit/', views.logistics_edit_supplier, name='logistics_edit_supplier'),
    path('logistics/suppliers/<int:supplier_id>/delete/', views.logistics_delete_supplier, name='logistics_delete_supplier'),
    
    # API URLs
    path('api/wards/<int:department_id>/', views.get_wards_by_department, name='get_wards_by_department'),
    path('api/inventory-items/', views.get_inventory_items, name='get_inventory_items'),
]
