from django.shortcuts import redirect
from django.contrib import messages
from django.urls import resolve


class RoleBasedAccessMiddleware:
    """
    Middleware to enforce role-based access control on URL patterns.
    """
    
    # URL patterns and their required modules
    URL_MODULE_MAP = {
        'production:': 'production',
        'sales:': 'sales',
        'inventory:': 'inventory',
        'billing:': 'billing',
        'budget:': 'budget',
    }
    
    # URLs that should be accessible to all authenticated users
    EXEMPT_URLS = [
        'accounts:login',
        'accounts:logout',
        'accounts:dashboard',
        'accounts:profile',
        'admin:',
    ]
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        # Skip for unauthenticated users (let login_required handle it)
        if not request.user.is_authenticated:
            return self.get_response(request)
        
        # Skip for superusers and admins
        if request.user.is_superuser or request.user.role == 'admin':
            return self.get_response(request)
        
        # Get the current URL name
        try:
            url_name = resolve(request.path_info).url_name
            app_name = resolve(request.path_info).app_name
            full_url_name = f"{app_name}:{url_name}" if app_name else url_name
        except:
            return self.get_response(request)
        
        # Check if URL is exempt
        for exempt in self.EXEMPT_URLS:
            if full_url_name and (full_url_name.startswith(exempt) or full_url_name == exempt):
                return self.get_response(request)
        
        # Check module access
        for url_prefix, module in self.URL_MODULE_MAP.items():
            if full_url_name and full_url_name.startswith(url_prefix):
                if not request.user.has_module_permission(module, 'view'):
                    messages.error(request, f'You do not have access to the {module.title()} module.')
                    return redirect('accounts:dashboard')
                break
        
        return self.get_response(request)


class UserAccessibleModulesMiddleware:
    """
    Middleware to add accessible modules to request for template use.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        if request.user.is_authenticated:
            request.accessible_modules = request.user.get_accessible_modules()
        else:
            request.accessible_modules = []
        
        return self.get_response(request)
