from .roles import get_user_role, get_accessible_interfaces, ROLE_INTERFACES
from .models import MealRequest, Department, Ward
from django.contrib.auth.models import User


def user_roles_context(request):
    """Add user role and permission information to template context"""
    context = {
        'user_role': None,
        'accessible_interfaces': [],
        'user_profile': None,
    }

    if request.user.is_authenticated:
        try:
            context['user_profile'] = request.user.profile
            context['user_role'] = get_user_role(request.user)
            context['accessible_interfaces'] = get_accessible_interfaces(request.user)
        except:
            pass

    return context


def admin_dashboard_stats(request):
    """Add dashboard statistics to admin index context"""
    if request.path == '/admin/' or request.path == '/admin':
        return {
            'total_meal_requests': MealRequest.objects.count(),
            'pending_meal_requests': MealRequest.objects.filter(
                status__in=['DRAFT', 'SUBMITTED']
            ).count(),
            'total_departments': Department.objects.filter(is_active=True).count(),
            'total_wards': Ward.objects.filter(is_active=True).count(),
            'total_users': User.objects.filter(is_active=True).count(),
        }
    return {}
