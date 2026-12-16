from enum import Enum
from functools import wraps
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.contrib import messages


class UserRole(Enum):
    """User roles in the hospital meal system"""
    NURSE = 'NURSE'
    KITCHEN = 'KITCHEN'
    LOGISTICS = 'LOGISTICS'
    PRINT = 'PRINT'
    PRINTER = 'PRINTER'
    ADMIN = 'ADMIN'
    HOD = 'HOD'
    DEPT_FORM_MANAGER = 'DEPT_FORM_MANAGER'
    LAUNDRY = 'LAUNDRY'


class Permission(Enum):
    """Permissions for different operations"""
    # Meal Request Permissions
    CREATE_MEAL_REQUEST = 'create_meal_request'
    VIEW_MEAL_REQUEST = 'view_meal_request'
    EDIT_MEAL_REQUEST = 'edit_meal_request'
    DELETE_MEAL_REQUEST = 'delete_meal_request'
    SUBMIT_MEAL_REQUEST = 'submit_meal_request'
    MANUAL_MEAL_REQUEST_ENTRY = 'manual_meal_request_entry'
    
    # Kitchen Permissions
    CONFIRM_MEAL_REQUEST = 'confirm_meal_request'
    FINALIZE_MEAL_REQUEST = 'finalize_meal_request'
    MANAGE_INVENTORY = 'manage_inventory'
    VIEW_KITCHEN_DASHBOARD = 'view_kitchen_dashboard'
    
    # Logistics Permissions
    VIEW_ALL_REQUESTS = 'view_all_requests'
    GENERATE_REPORTS = 'generate_reports'
    VIEW_LOGISTICS_DASHBOARD = 'view_logistics_dashboard'
    MANAGE_INVENTORY_PLANNING = 'manage_inventory_planning'
    
    # Food Stock Requisition Permissions
    CREATE_FOOD_REQUISITION = 'create_food_requisition'
    APPROVE_FOOD_REQUISITION = 'approve_food_requisition'
    VIEW_FOOD_REQUISITION = 'view_food_requisition'
    
    # Admin Permissions
    MANAGE_USERS = 'manage_users'
    MANAGE_ROLES = 'manage_roles'
    MANAGE_DEPARTMENTS = 'manage_departments'
    MANAGE_WARDS = 'manage_wards'


ROLE_PERMISSIONS = {
    UserRole.NURSE: [
        Permission.CREATE_MEAL_REQUEST,
        Permission.VIEW_MEAL_REQUEST,
        Permission.EDIT_MEAL_REQUEST,
        Permission.DELETE_MEAL_REQUEST,
        Permission.SUBMIT_MEAL_REQUEST,
        Permission.CREATE_FOOD_REQUISITION,
        Permission.VIEW_FOOD_REQUISITION,
    ],
    UserRole.KITCHEN: [
        Permission.VIEW_MEAL_REQUEST,
        Permission.CONFIRM_MEAL_REQUEST,
        Permission.FINALIZE_MEAL_REQUEST,
        Permission.MANAGE_INVENTORY,
        Permission.VIEW_KITCHEN_DASHBOARD,
        Permission.VIEW_FOOD_REQUISITION,
        Permission.APPROVE_FOOD_REQUISITION,
        Permission.GENERATE_REPORTS,
        Permission.MANUAL_MEAL_REQUEST_ENTRY,
    ],
    UserRole.LOGISTICS: [
        Permission.VIEW_ALL_REQUESTS,
        Permission.VIEW_MEAL_REQUEST,
        Permission.GENERATE_REPORTS,
        Permission.VIEW_LOGISTICS_DASHBOARD,
        Permission.MANAGE_INVENTORY_PLANNING,
        Permission.MANAGE_INVENTORY,
    ],
    UserRole.PRINT: [
        Permission.VIEW_ALL_REQUESTS,
        Permission.VIEW_MEAL_REQUEST,
    ],
    UserRole.PRINTER: [
        Permission.VIEW_ALL_REQUESTS,
    ],
    UserRole.HOD: [
        Permission.VIEW_MEAL_REQUEST,
        Permission.VIEW_FOOD_REQUISITION,
        Permission.APPROVE_FOOD_REQUISITION,
        Permission.VIEW_ALL_REQUESTS,
    ],
    UserRole.ADMIN: [
        Permission.MANAGE_USERS,
        Permission.MANAGE_ROLES,
        Permission.MANAGE_DEPARTMENTS,
        Permission.MANAGE_WARDS,
        Permission.VIEW_ALL_REQUESTS,
        Permission.GENERATE_REPORTS,
    ],
    UserRole.DEPT_FORM_MANAGER: [
        Permission.VIEW_ALL_REQUESTS,
        Permission.VIEW_MEAL_REQUEST,
    ],
    UserRole.LAUNDRY: [
        Permission.VIEW_MEAL_REQUEST,
        Permission.MANAGE_INVENTORY,
    ],
}


ROLE_INTERFACES = {
    UserRole.NURSE: [
        'nurse_dashboard',
        'create_meal_request',
        'view_meal_request',
        'edit_meal_request',
        'food_stock_requisition_list',
        'create_food_stock_requisition',
        'view_food_stock_requisition',
        'print_requests:dashboard',
        'print_requests:request_forms',
        'print_requests:request_thanks',
        'print_requests:resend_request',
        'print_requests:form_templates_browse',
        'print_requests:print_preview',
    ],
    UserRole.KITCHEN: [
        'kitchen_dashboard',
        'kitchen_view_request',
        'kitchen_record_delivery',
        'kitchen_record_additional_meals',
        'kitchen_manual_entry',
        'finalized_order_list',
        'kitchen_inventory_list',
        'add_inventory_item',
        'view_inventory_item',
        'edit_inventory_item',
        'delete_inventory_item',
        'kitchen_inventory_movements',
        'record_inventory_movement',
        'kitchen_food_requisitions',
        'kitchen_view_food_requisition',
        'inventory_item_report_data',
        'inventory_item_report_export',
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
        'laundry_machine_types',
        'laundry_reports',
        'laundry:dashboard',
        'laundry:machine_list',
        'laundry:view_machine',
        'laundry:machine_types',
        'laundry:add_usage',
        'laundry:usage_history',
        'laundry:api_usage_detail',
        'laundry:fabric_types',
        'laundry:detergent_list',
        'laundry:detergent_stock',
        'laundry:monthly_closing',
        'laundry:shoes',
        'laundry:annual_report',
        'laundry:export_annual_workbook',
        'laundry:import_workbook',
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
        'print_requests:dashboard',
        'print_requests:request_forms',
        'print_requests:request_thanks',
        'print_requests:resend_request',
        'print_requests:form_templates_browse',
        'print_requests:print_preview',
    ],
    UserRole.LOGISTICS: [
        'logistics_dashboard',
        'logistics_food_monitoring',
        'logistics_all_requests',
        'logistics_view_request',
        'logistics_download_reports',
        'generate_report',
        'generate_report_excel',
        'download_meal_count_report',
        'download_monthly_meal_report',
        'inventory_planning',
        'logistics_stocktakes',
        'logistics_stocktake_detail',
        'logistics_inventory_batches',
        'logistics_purchase_orders',
        'logistics_purchase_order_detail',
        'logistics_item_ledger',
        'meal_report_sheet',
        'meal_count_adjustment',
        'logistics_price_control',
        'logistics_update_item_price',
        'logistics_inventory_list',
        'add_logistics_inventory_item',
        'view_logistics_inventory_item',
        'edit_logistics_inventory_item',
        'delete_logistics_inventory_item',
        'logistics_inventory_movements',
        'record_logistics_inventory_movement',
        'logistics_price_history',
        'logistics_price_history_entry',
        'logistics_supplier_quotes',
        'inventory_item_report_data',
        'inventory_item_report_export',
        'logistics_supplier_list',
        'logistics_add_supplier',
        'logistics_supplier_detail',
        'logistics_edit_supplier',
        'logistics_delete_supplier',
        'print_requests:dashboard',
        'print_requests:logistics_requests',
        'print_requests:logistics_request_detail',
        'print_requests:approve_print_request',
        'print_requests:reject_print_request',
        'print_requests:form_templates_list',
        'print_requests:form_templates_add',
        'print_requests:form_templates_edit',
        'print_requests:form_templates_delete',
        'print_requests:form_templates_browse',
        'print_requests:print_stats',
        'print_requests:print_preview',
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
        'laundry_machine_types',
        'laundry_reports',
        'laundry:dashboard',
        'laundry:machine_list',
        'laundry:view_machine',
        'laundry:machine_types',
        'laundry:add_usage',
        'laundry:usage_history',
        'laundry:api_usage_detail',
        'laundry:fabric_types',
        'laundry:detergent_list',
        'laundry:detergent_stock',
        'laundry:monthly_closing',
        'laundry:shoes',
        'laundry:annual_report',
        'laundry:export_annual_workbook',
        'laundry:import_workbook',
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
    ],
    UserRole.PRINT: [
        'print_requests:dashboard',
        'print_requests:request_forms',
        'print_requests:request_thanks',
        'print_requests:resend_request',
        'print_requests:form_templates_browse',
        'print_requests:approve_print_request',
        'print_requests:reject_print_request',
        'print_requests:print_preview',
    ],
    UserRole.PRINTER: [
        'print_requests:printer_dashboard',
        'print_requests:printer_fulfill_request',
        'print_requests:logistics_requests',
        'print_requests:logistics_request_detail',
        'print_requests:approve_print_request',
        'print_requests:reject_print_request',
        'print_requests:print_preview',
    ],
    UserRole.HOD: [
        'logistics_stocktake_detail',
        'logistics_purchase_order_detail',
        'approve_food_stock_requisition',
        'view_food_stock_requisition',
        'logistics_all_requests',
        'logistics_view_request',
        'print_requests:logistics_requests',
        'print_requests:logistics_request_detail',
        'print_requests:approve_print_request',
        'print_requests:reject_print_request',
    ],
    UserRole.ADMIN: [
        'admin:index',
        'logistics_stocktake_detail',
        'logistics_purchase_order_detail',
        'admin:meal_requests_userprofile_changelist',
        'admin:meal_requests_department_changelist',
        'admin:meal_requests_ward_changelist',
        'print_requests:dashboard',
        'print_requests:request_forms',
        'print_requests:request_thanks',
        'print_requests:resend_request',
        'print_requests:form_templates_browse',
        'print_requests:printer_dashboard',
        'print_requests:printer_fulfill_request',
        'print_requests:logistics_requests',
        'print_requests:logistics_request_detail',
        'print_requests:approve_print_request',
        'print_requests:reject_print_request',
        'print_requests:form_templates_list',
        'print_requests:form_templates_add',
        'print_requests:form_templates_edit',
        'print_requests:form_templates_delete',
        'print_requests:form_templates_browse',
        'print_requests:print_stats',
        'print_requests:print_preview',
    ],
    UserRole.DEPT_FORM_MANAGER: [
        'print_requests:dashboard',
        'print_requests:printer_dashboard',
        'print_requests:printer_fulfill_request',
        'print_requests:approve_print_request',
        'print_requests:reject_print_request',
        'print_requests:logistics_requests',
        'print_requests:logistics_request_detail',
        'print_requests:form_templates_list',
        'print_requests:form_templates_add',
        'print_requests:form_templates_edit',
        'print_requests:form_templates_delete',
        'print_requests:form_templates_browse',
        'print_requests:print_stats',
        'print_requests:print_preview',
    ],
    UserRole.LAUNDRY: [
        'laundry:dashboard',
        'laundry:machine_list',
        'laundry:view_machine',
        'laundry:machine_types',
        'laundry:add_usage',
        'laundry:usage_history',
        'laundry:api_usage_detail',
        'laundry:fabric_types',
        'laundry:detergent_list',
        'laundry:detergent_stock',
        'laundry:monthly_closing',
        'laundry:shoes',
        'laundry:annual_report',
        'laundry:export_annual_workbook',
        'laundry:import_workbook',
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
    ],
}


def get_user_role(user):
    """Get user role from profile"""
    try:
        return UserRole(user.profile.role)
    except (AttributeError, ValueError):
        return None


def has_permission(user, permission):
    """Check if user has specific permission"""
    role = get_user_role(user)
    if not role:
        return False
    
    permissions = ROLE_PERMISSIONS.get(role, [])
    return permission in permissions


def has_role(user, role):
    """Check if user has specific role"""
    user_role = get_user_role(user)
    if isinstance(role, str):
        role = UserRole(role)
    return user_role == role


def has_any_role(user, roles):
    """Check if user has any of the specified roles"""
    user_role = get_user_role(user)
    if not user_role:
        return False
    
    role_list = [UserRole(r) if isinstance(r, str) else r for r in roles]
    return user_role in role_list


def permission_required(permission):
    """Decorator to check if user has specific permission"""
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                messages.error(request, 'You must be logged in to access this page.')
                return redirect('login')
            
            if not has_permission(request.user, permission):
                messages.error(request, 'You do not have permission to access this page.')
                return HttpResponseForbidden('Permission Denied')
            
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def role_required(*roles):
    """Decorator to check if user has one of the specified roles"""
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                messages.error(request, 'You must be logged in to access this page.')
                return redirect('login')
            
            if not has_any_role(request.user, roles):
                messages.error(request, 'Your role does not have access to this page.')
                return HttpResponseForbidden('Access Denied')
            
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def get_accessible_interfaces(user):
    """Get list of interface names accessible to user"""
    role = get_user_role(user)
    if not role:
        return []
    
    return ROLE_INTERFACES.get(role, [])


def can_access_interface(user, interface_name):
    """Check if user can access specific interface"""
    accessible = get_accessible_interfaces(user)
    return interface_name in accessible
