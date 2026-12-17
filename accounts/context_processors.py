def user_permissions(request):
    """
    Context processor to add user permissions to template context.
    """
    context = {
        'accessible_modules': [],
        'user_permissions': {},
        'is_admin': False,
        'is_manager': False,
    }
    
    if request.user.is_authenticated:
        context['accessible_modules'] = request.user.get_accessible_modules()
        context['is_admin'] = request.user.is_superuser or request.user.role == 'admin'
        context['is_manager'] = request.user.role in ['admin', 'manager', 'production_manager', 'sales_manager', 'accountant']
        
        # Build permissions dict for template use
        modules = ['dashboard', 'production', 'sales', 'inventory', 'billing', 'budget', 'reports', 'users']
        actions = ['view', 'create', 'edit', 'delete', 'export', 'approve']
        
        for module in modules:
            context['user_permissions'][module] = {}
            for action in actions:
                context['user_permissions'][module][action] = request.user.has_module_permission(module, action)
    
    return context


def company_info(request):
    """Make company profile available in all templates"""
    try:
        from billing.models import CompanyProfile
        return {'company': CompanyProfile.get()}
    except Exception:
        # Table may not exist yet (e.g. during migrations)
        return {'company': None}
