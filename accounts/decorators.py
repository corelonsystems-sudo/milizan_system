from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages
from django.http import HttpResponseForbidden
from django.core.exceptions import PermissionDenied


def module_permission_required(module, action='view'):
    """
    Decorator to check if user has permission for a specific module action.
    
    Usage:
        @module_permission_required('sales', 'create')
        def create_sale(request):
            ...
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('accounts:login')
            
            modules = (module,) if isinstance(module, str) else module
            if not any(request.user.has_module_permission(name, action) for name in modules):
                raise PermissionDenied(f'Permission required: {module} / {action}')
            
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def department_required(*departments):
    """
    Decorator to restrict access to specific departments.
    
    Usage:
        @department_required('SALES', 'ADMIN')
        def sales_view(request):
            ...
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('accounts:login')
            
            # Superusers and admins bypass department check
            if request.user.is_superuser or request.user.role == 'admin':
                return view_func(request, *args, **kwargs)
            
            user_dept = request.user.department
            if user_dept and user_dept.code in departments:
                return view_func(request, *args, **kwargs)
            
            messages.error(request, 'You do not have access to this section.')
            return redirect('dashboard')
        return wrapper
    return decorator


def role_required(*roles):
    """
    Decorator to restrict access to specific roles.
    
    Usage:
        @role_required('admin', 'manager', 'sales_manager')
        def manager_view(request):
            ...
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('accounts:login')
            
            # Superusers bypass role check
            if request.user.is_superuser:
                return view_func(request, *args, **kwargs)
            
            if request.user.role in roles:
                return view_func(request, *args, **kwargs)
            
            messages.error(request, 'You do not have the required role to access this page.')
            return redirect('dashboard')
        return wrapper
    return decorator


def admin_required(view_func):
    """
    Decorator to restrict access to admins only.
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('accounts:login')
        
        if request.user.is_superuser or request.user.role == 'admin':
            return view_func(request, *args, **kwargs)
        
        messages.error(request, 'Administrator access required.')
        return redirect('dashboard')
    return wrapper


def manager_or_above_required(view_func):
    """
    Decorator to restrict access to managers and above.
    """
    manager_roles = ['admin', 'manager', 'production_manager', 'sales_manager', 'accountant']
    
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('accounts:login')
        
        if request.user.is_superuser or request.user.role in manager_roles:
            return view_func(request, *args, **kwargs)
        
        messages.error(request, 'Manager access required.')
        return redirect('dashboard')
    return wrapper
