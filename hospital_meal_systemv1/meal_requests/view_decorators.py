"""
Example decorators and utilities for applying role-based access control to views.
This module demonstrates how to use the role-based access control system.
"""

from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages
from django.http import HttpResponseForbidden
from .roles import (
    role_required, permission_required, has_permission, has_role,
    Permission, UserRole
)


def nurse_only(view_func):
    """Decorator: Only Ward Nurses can access"""
    return role_required(UserRole.NURSE.value)(view_func)


def kitchen_only(view_func):
    """Decorator: Only Kitchen Staff can access"""
    return role_required(UserRole.KITCHEN.value)(view_func)


def logistics_only(view_func):
    """Decorator: Only Logistics Department can access"""
    return role_required(UserRole.LOGISTICS.value)(view_func)


def dept_form_manager_or_logistics(view_func):
    """Decorator: Department Form Managers or Logistics can access.
    Dept Form Managers are restricted to their own department's forms."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, 'You must be logged in to access this page.')
            return redirect('login')
        if request.user.is_superuser:
            return view_func(request, *args, **kwargs)
        try:
            profile = request.user.profile
        except Exception:
            return HttpResponseForbidden('Access Denied')
        if profile.role in (UserRole.LOGISTICS.value, UserRole.DEPT_FORM_MANAGER.value):
            return view_func(request, *args, **kwargs)
        messages.error(request, 'Access restricted to Logistics or Department Form Managers.')
        return redirect('dashboard')
    return wrapper


def hod_only(view_func):
    """Decorator: Only Head of Department can access"""
    return role_required(UserRole.HOD.value)(view_func)


def admin_only(view_func):
    """Decorator: Only Administrators can access"""
    return role_required(UserRole.ADMIN.value)(view_func)


def kitchen_or_logistics(view_func):
    """Decorator: Kitchen Staff or Logistics can access"""
    return role_required(UserRole.KITCHEN.value, UserRole.LOGISTICS.value)(view_func)


def logistics_or_printer(view_func):
    """Decorator: Logistics or Printer Operators (print clerks) can access"""
    return role_required(UserRole.LOGISTICS.value, UserRole.PRINTER.value)(view_func)


def print_request_staff(view_func):
    """Decorator: staff who moderate print requests — logistics, printer
    operators, print-office users, and department form managers."""
    return role_required(
        UserRole.LOGISTICS.value,
        UserRole.PRINTER.value,
        UserRole.PRINT.value,
        UserRole.DEPT_FORM_MANAGER.value,
    )(view_func)


def print_app_required(view_func):
    """Decorator: User must be attached to the Print Request System app
    (or have the PRINT/LOGISTICS/PRINTER role for backward compatibility)"""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, 'You must be logged in to access this page.')
            return redirect('login')
        
        if request.user.is_superuser:
            return view_func(request, *args, **kwargs)
        
        try:
            profile = request.user.profile
        except Exception:
            return HttpResponseForbidden('Access Denied')
        
        if profile.can_access_print or profile.role in (UserRole.PRINT.value, UserRole.LOGISTICS.value, UserRole.PRINTER.value):
            return view_func(request, *args, **kwargs)
        
        messages.error(request, 'You do not have access to the Print Request System.')
        return redirect('dashboard')
    return wrapper


def printer_only(view_func):
    """Decorator: Only Printer Operators can access"""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, 'You must be logged in to access this page.')
            return redirect('login')
        if request.user.is_superuser:
            return view_func(request, *args, **kwargs)
        try:
            profile = request.user.profile
        except Exception:
            return HttpResponseForbidden('Access Denied')
        if profile.role == UserRole.PRINTER.value:
            return view_func(request, *args, **kwargs)
        messages.error(request, 'Access restricted to Printer Operators.')
        return redirect('dashboard')
    return wrapper


def can_create_meal_request(view_func):
    """Decorator: User must have permission to create meal requests"""
    return permission_required(Permission.CREATE_MEAL_REQUEST)(view_func)


def can_confirm_orders(view_func):
    """Decorator: User must have permission to confirm meal requests"""
    return permission_required(Permission.CONFIRM_MEAL_REQUEST)(view_func)


def can_manage_inventory(view_func):
    """Decorator: User must have permission to manage inventory"""
    return permission_required(Permission.MANAGE_INVENTORY)(view_func)


def can_generate_reports(view_func):
    """Decorator: User must have permission to generate reports"""
    return permission_required(Permission.GENERATE_REPORTS)(view_func)


def can_approve_requisitions(view_func):
    """Decorator: User must have permission to approve food requisitions"""
    return permission_required(Permission.APPROVE_FOOD_REQUISITION)(view_func)


# Example usage in views:
"""
from meal_requests.view_decorators import nurse_only, kitchen_only, can_create_meal_request

@nurse_only
def create_meal_request(request):
    # Only nurses can access this view
    pass

@kitchen_only
def kitchen_dashboard(request):
    # Only kitchen staff can access this view
    pass

@can_create_meal_request
def submit_meal_request(request):
    # Only users with create_meal_request permission can access
    pass
"""
