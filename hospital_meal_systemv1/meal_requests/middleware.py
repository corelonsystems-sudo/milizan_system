from django.utils.deprecation import MiddlewareMixin
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.contrib import messages
from django.urls import resolve
from .roles import can_access_interface, get_user_role


class RoleBasedAccessMiddleware(MiddlewareMixin):
    """Middleware to enforce role-based access control"""
    
    EXCLUDED_PATHS = [
        'login',
        'logout',
        'dashboard',
        'stats_dashboard',
        'admin:login',
        'get_inventory_items',
        'get_wards_by_department',
        'create_food_stock_requisition_ajax',
        'print_food_stock_requisition',
        'create_meal_request',
        'create_meal_request_ajax',
        'view_meal_request',
        'edit_meal_request',
        'edit_meal_request_ajax',
        'food_stock_requisition_list',
        'create_food_stock_requisition',
        'view_food_stock_requisition',
        'edit_food_stock_requisition',
        'approve_food_stock_requisition',
        'kitchen_view_request',
        'kitchen_record_delivery',
        'finalized_order_list',
        'kitchen_inventory_list',
        'add_inventory_item',
        'view_inventory_item',
        'edit_inventory_item',
        'delete_inventory_item',
        'inventory_item_report_data',
        'inventory_item_report_export',
        'kitchen_inventory_movements',
        'record_inventory_movement',
        'kitchen_food_requisitions',
        'kitchen_view_food_requisition',
        'kitchen_meal_report_sheet',
        'consumption_cost_report',
        'item_usage_details',
        'logistics_dashboard',
        'logistics_all_requests',
        'logistics_view_request',
        'logistics_download_reports',
        'generate_report',
        'generate_report_ajax',
        'generate_report_excel',
        'supplier_financial_report_ajax',
        'download_meal_count_report',
        'download_monthly_meal_report',
        'meal_count_adjustment',
        'inventory_planning',
        'jet_jsi18n',
        'logistics_price_history',
        'logistics_price_history_entry',
        'logistics_update_item_price',
        'logistics_supplier_list',
        'logistics_add_supplier',
        'logistics_supplier_detail',
        'logistics_edit_supplier',
        'logistics_delete_supplier',
        'activity_logs',
        'laundry_dashboard',
        'laundry_machine_list',
        'laundry_add_usage',
        'laundry_usage_history',
        'laundry_api_usage_detail',
        'laundry_fabric_types',
        'laundry_detergent_list',
        'laundry_detergent_stock',
        'laundry_monthly_closing',
        'laundry_shoes',
        'laundry_annual_report',
        'laundry_export_annual_workbook',
        'laundry_import_workbook',
        'laundry_reports',
        'laundry:dashboard',
        'laundry:machine_list',
        'laundry:view_machine',
        'laundry:add_usage',
        'laundry:usage_history',
        'laundry:api_usage_detail',
        'laundry:fabric_types',
        'laundry:detergent_list',
        'laundry:detergent_stock',
        'laundry:detergent_detail',
        'laundry:monthly_closing',
        'laundry:shoes',
        'laundry:annual_report',
        'laundry:export_annual_workbook',
        'laundry:import_workbook',
        'laundry:machine_types',
        'laundry:reports',
        'laundry:api_machines',
        'laundry:api_machine_types',
        'laundry:api_fabric_types',
        'laundry:api_detergents',
        'laundry:api_add_machine',
        'laundry:api_edit_machine',
        'laundry:api_daily_usage',
        'laundry:api_add_machine_type',
        'laundry:api_add_fabric',
        'laundry:api_add_detergent',
        'laundry:api_add_usage',
        'notifications_list',
        'notifications_mark_all_read',
        'notification_mark_read',
        'database_management',
        'import_database',
        'logistics_item_reports',
        'print_requests:logistics_requests',
        'print_requests:logistics_request_detail',
    ]
    
    def process_request(self, request):
        """Check if user has access to the requested interface"""
        if not request.user.is_authenticated:
            return None

        # Skip admin paths entirely
        if request.path.startswith('/admin/'):
            return None

        # Skip Jet i18n path
        if request.path.startswith('/jet/jsi18n/'):
            return None
        
        try:
            resolved = resolve(request.path)
            view_name = resolved.url_name
            # Handle namespaced view names (e.g., laundry:dashboard)
            if resolved.namespace:
                view_name = f"{resolved.namespace}:{view_name}"
        except:
            return None
        
        # Enforce app-level access (which application the user is attached to)
        app_response = self._check_app_access(request, resolved, view_name)
        if app_response is not None:
            return app_response
        
        # Skip excluded paths
        if view_name in self.EXCLUDED_PATHS:
            return None
        
        # Skip admin views (additional check)
        if view_name and view_name.startswith('admin:'):
            return None
        
        # Skip API endpoints
        if view_name and view_name.startswith('api_'):
            return None
        
        # Check if user has access to this interface
        if view_name and not can_access_interface(request.user, view_name):
            return HttpResponseForbidden('Access Denied')
        
        return None
    
    # Views that are always allowed regardless of the assigned app
    APP_NEUTRAL_VIEWS = [
        'login',
        'logout',
        'dashboard',
        'notifications_list',
        'notifications_mark_all_read',
        'notification_mark_read',
    ]
    
    def _check_app_access(self, request, resolved, view_name):
        """Block access to views belonging to an application the user is not attached to"""
        if request.user.is_superuser:
            return None
        
        # Skip unnamed URLs (static/media file serving)
        if not view_name:
            return None
        
        if view_name in self.APP_NEUTRAL_VIEWS:
            return None
        
        try:
            profile = request.user.profile
        except Exception:
            return None
        
        is_print_view = resolved.app_name == 'print_requests' or (resolved.namespace and 'print_requests' in resolved.namespace)
        is_laundry_view = resolved.app_name == 'laundry' or (resolved.namespace and 'laundry' in resolved.namespace)

        if is_print_view:
            if not profile.can_access_print and profile.role not in ('PRINTER', 'DEPT_FORM_MANAGER'):
                messages.warning(request, 'You are not attached to the Print Request System.')
                return redirect('dashboard')
        elif is_laundry_view:
            if not profile.can_access_laundry:
                messages.warning(request, 'You are not attached to the Laundry System.')
                if profile.can_access_print or profile.role in ('PRINTER', 'DEPT_FORM_MANAGER'):
                    return redirect('print_requests:printer_dashboard')
                return redirect('dashboard')
        else:
            if not profile.can_access_meals:
                messages.warning(request, 'You are not attached to the Meal Request System.')
                if profile.can_access_print or profile.role in ('PRINTER', 'DEPT_FORM_MANAGER'):
                    return redirect('print_requests:printer_dashboard')
                return redirect('dashboard')
        
        return None


class UserProfileMiddleware(MiddlewareMixin):
    """Middleware to attach user profile to request"""
    
    def process_request(self, request):
        """Attach user profile and role to request"""
        if request.user.is_authenticated:
            try:
                request.user_profile = request.user.profile
                request.user_role = get_user_role(request.user)
            except:
                request.user_profile = None
                request.user_role = None
        else:
            request.user_profile = None
            request.user_role = None
        
        return None
