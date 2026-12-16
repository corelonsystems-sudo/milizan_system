from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, Department, Permission, Role


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ['name', 'code', 'is_active', 'created_at']
    list_filter = ['is_active']
    search_fields = ['name', 'code']
    ordering = ['name']


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ['module', 'action', 'description']
    list_filter = ['module', 'action']
    search_fields = ['module', 'action', 'description']
    ordering = ['module', 'action']


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ['name', 'code', 'department', 'is_active', 'created_at']
    list_filter = ['is_active', 'department']
    search_fields = ['name', 'code']
    ordering = ['name']
    
    fieldsets = (
        (None, {'fields': ('name', 'code', 'description', 'department')}),
        ('Module Access', {'fields': (
            'can_access_dashboard',
            'can_access_sales',
            'can_access_production',
            'can_access_inventory',
            'can_access_billing',
            'can_access_budget',
            'can_access_reports',
        )}),
        ('Admin Access', {'fields': ('can_access_settings', 'can_manage_users')}),
        ('Status', {'fields': ('is_active',)}),
    )


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ['username', 'email', 'first_name', 'last_name', 'role', 'department', 'user_role', 'is_active', 'is_staff']
    list_filter = ['role', 'department', 'user_role', 'is_active', 'is_staff', 'is_superuser']
    search_fields = ['username', 'email', 'first_name', 'last_name', 'phone']
    
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Department & Role', {'fields': ('role', 'department', 'user_role')}),
        ('Contact Info', {'fields': ('phone', 'address')}),
    )
