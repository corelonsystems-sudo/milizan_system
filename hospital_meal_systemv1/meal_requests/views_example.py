"""
Example views showing how to apply role-based access control decorators.
This file demonstrates best practices for implementing role-based access control.

To use these examples in your actual views.py:
1. Import the decorators from view_decorators.py
2. Apply them to your existing view functions
3. Test with different user roles
"""

from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse

from .view_decorators import (
    nurse_only, kitchen_only, logistics_only, hod_only, admin_only,
    kitchen_or_logistics, can_create_meal_request, can_confirm_orders,
    can_manage_inventory, can_generate_reports, can_approve_requisitions
)
from .roles import has_permission, has_role, Permission, get_user_role


# ==================== NURSE VIEWS ====================

@nurse_only
def nurse_dashboard_example(request):
    """
    Ward nurse dashboard - only accessible to nurses
    
    Example decorator usage:
    @nurse_only
    """
    context = {
        'user_role': get_user_role(request.user),
        'can_submit_requests': has_permission(request.user, Permission.SUBMIT_MEAL_REQUEST),
    }
    return render(request, 'meal_requests/nurse_dashboard.html', context)


@can_create_meal_request
def create_meal_request_example(request):
    """
    Create meal request - requires CREATE_MEAL_REQUEST permission
    
    Example decorator usage:
    @can_create_meal_request
    """
    if request.method == 'POST':
        # Handle form submission
        messages.success(request, 'Meal request created successfully!')
        return redirect('nurse_dashboard')
    
    return render(request, 'meal_requests/create_request.html')


@nurse_only
def view_my_requests_example(request):
    """
    View user's own meal requests - only for nurses
    
    Example decorator usage:
    @nurse_only
    """
    user_requests = request.user.meal_requests.all()
    context = {'requests': user_requests}
    return render(request, 'meal_requests/my_requests.html', context)


# ==================== KITCHEN VIEWS ====================

@kitchen_only
def kitchen_dashboard_example(request):
    """
    Kitchen staff dashboard - only accessible to kitchen staff
    
    Example decorator usage:
    @kitchen_only
    """
    context = {
        'user_role': get_user_role(request.user),
        'can_confirm_orders': has_permission(request.user, Permission.CONFIRM_MEAL_REQUEST),
    }
    return render(request, 'meal_requests/kitchen_dashboard.html', context)


@can_confirm_orders
def confirm_meal_request_example(request, request_id):
    """
    Confirm meal request - requires CONFIRM_MEAL_REQUEST permission
    
    Example decorator usage:
    @can_confirm_orders
    """
    if request.method == 'POST':
        # Handle confirmation
        messages.success(request, 'Meal request confirmed!')
        return redirect('kitchen_dashboard')
    
    return render(request, 'meal_requests/confirm_request.html')


@can_manage_inventory
def manage_inventory_example(request):
    """
    Manage inventory - requires MANAGE_INVENTORY permission
    
    Example decorator usage:
    @can_manage_inventory
    """
    if request.method == 'POST':
        # Handle inventory update
        messages.success(request, 'Inventory updated!')
        return redirect('kitchen_inventory_list')
    
    return render(request, 'meal_requests/manage_inventory.html')


# ==================== LOGISTICS VIEWS ====================

@logistics_only
def logistics_dashboard_example(request):
    """
    Logistics dashboard - only accessible to logistics staff
    
    Example decorator usage:
    @logistics_only
    """
    context = {
        'user_role': get_user_role(request.user),
        'can_generate_reports': has_permission(request.user, Permission.GENERATE_REPORTS),
    }
    return render(request, 'meal_requests/logistics_dashboard.html', context)


@can_generate_reports
def generate_report_example(request):
    """
    Generate report - requires GENERATE_REPORTS permission
    
    Example decorator usage:
    @can_generate_reports
    """
    if request.method == 'POST':
        # Generate report
        messages.success(request, 'Report generated successfully!')
        return redirect('logistics_dashboard')
    
    return render(request, 'meal_requests/generate_report.html')


# ==================== HOD VIEWS ====================

@hod_only
def approve_requisition_example(request, requisition_id):
    """
    Approve food stock requisition - only for HOD
    
    Example decorator usage:
    @hod_only
    """
    if request.method == 'POST':
        # Handle approval
        messages.success(request, 'Requisition approved!')
        return redirect('food_stock_requisition_list')
    
    return render(request, 'meal_requests/approve_requisition.html')


@can_approve_requisitions
def approve_food_requisition_example(request, requisition_id):
    """
    Approve food requisition - requires APPROVE_FOOD_REQUISITION permission
    
    Example decorator usage:
    @can_approve_requisitions
    """
    if request.method == 'POST':
        # Handle approval
        messages.success(request, 'Food requisition approved!')
        return redirect('food_stock_requisition_list')
    
    return render(request, 'meal_requests/approve_food_requisition.html')


# ==================== MULTI-ROLE VIEWS ====================

@kitchen_or_logistics
def view_all_orders_example(request):
    """
    View all orders - accessible to kitchen staff or logistics
    
    Example decorator usage:
    @kitchen_or_logistics
    """
    context = {
        'user_role': get_user_role(request.user),
    }
    return render(request, 'meal_requests/all_orders.html', context)


# ==================== DYNAMIC PERMISSION CHECKS ====================

@login_required
def dashboard_with_dynamic_checks(request):
    """
    Dashboard with dynamic permission checks
    
    This example shows how to check permissions dynamically within a view
    to show/hide different sections based on user permissions.
    """
    context = {
        'user_role': get_user_role(request.user),
        'can_create_requests': has_permission(request.user, Permission.CREATE_MEAL_REQUEST),
        'can_confirm_orders': has_permission(request.user, Permission.CONFIRM_MEAL_REQUEST),
        'can_generate_reports': has_permission(request.user, Permission.GENERATE_REPORTS),
        'can_manage_inventory': has_permission(request.user, Permission.MANAGE_INVENTORY),
        'can_approve_requisitions': has_permission(request.user, Permission.APPROVE_FOOD_REQUISITION),
    }
    
    # Route to role-specific dashboard
    if has_role(request.user, 'NURSE'):
        return redirect('nurse_dashboard')
    elif has_role(request.user, 'KITCHEN'):
        return redirect('kitchen_dashboard')
    elif has_role(request.user, 'LOGISTICS'):
        return redirect('logistics_dashboard')
    elif has_role(request.user, 'HOD'):
        return redirect('approve_food_stock_requisition')
    
    return render(request, 'meal_requests/dashboard.html', context)


# ==================== API VIEWS WITH ROLE CHECKS ====================

@login_required
def api_get_user_permissions(request):
    """
    API endpoint to get user's permissions
    
    Example of checking permissions in API views
    """
    user_role = get_user_role(request.user)
    
    permissions = {
        'create_meal_request': has_permission(request.user, Permission.CREATE_MEAL_REQUEST),
        'confirm_meal_request': has_permission(request.user, Permission.CONFIRM_MEAL_REQUEST),
        'manage_inventory': has_permission(request.user, Permission.MANAGE_INVENTORY),
        'generate_reports': has_permission(request.user, Permission.GENERATE_REPORTS),
        'approve_requisitions': has_permission(request.user, Permission.APPROVE_FOOD_REQUISITION),
    }
    
    return JsonResponse({
        'role': user_role.value if user_role else None,
        'permissions': permissions,
    })


@login_required
def api_get_accessible_interfaces(request):
    """
    API endpoint to get user's accessible interfaces
    
    Useful for frontend to dynamically show/hide navigation items
    """
    from .roles import get_accessible_interfaces
    
    interfaces = get_accessible_interfaces(request.user)
    
    return JsonResponse({
        'interfaces': interfaces,
    })


# ==================== CONDITIONAL VIEW LOGIC ====================

@login_required
def view_with_conditional_logic(request):
    """
    View that shows different content based on user role
    
    Example of using role checks for conditional logic
    """
    user_role = get_user_role(request.user)
    
    context = {
        'user_role': user_role,
    }
    
    # Add role-specific data
    if user_role and user_role.value == 'NURSE':
        # Get nurse-specific data
        context['user_requests'] = request.user.meal_requests.all()
    
    elif user_role and user_role.value == 'KITCHEN':
        # Get kitchen-specific data
        from .models import MealRequest
        context['pending_requests'] = MealRequest.objects.filter(status='SUBMITTED')
    
    elif user_role and user_role.value == 'LOGISTICS':
        # Get logistics-specific data
        from .models import MonthlyReport
        context['recent_reports'] = MonthlyReport.objects.all()[:10]
    
    return render(request, 'meal_requests/conditional_view.html', context)


# ==================== ERROR HANDLING ====================

@login_required
def view_with_error_handling(request):
    """
    View with proper error handling for missing profile
    """
    try:
        user_role = get_user_role(request.user)
        if not user_role:
            messages.error(request, 'Your user profile is not properly configured.')
            return redirect('login')
    except Exception as e:
        messages.error(request, 'An error occurred while loading your profile.')
        return redirect('login')
    
    context = {'user_role': user_role}
    return render(request, 'meal_requests/some_template.html', context)
