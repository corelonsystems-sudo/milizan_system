from django.contrib.auth.models import AbstractUser
from django.db import models


class Department(models.Model):
    """Department model for organizing users"""
    
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=20, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['name']
    
    def __str__(self):
        return self.name


class Permission(models.Model):
    """Custom permission model for fine-grained access control"""
    
    MODULE_CHOICES = [
        ('dashboard', 'Dashboard'),
        ('production', 'Production'),
        ('sales', 'Sales'),
        ('inventory', 'Inventory'),
        ('billing', 'Billing'),
        ('budget', 'Budget & Expenses'),
        ('reports', 'Reports'),
        ('users', 'User Management'),
    ]
    
    ACTION_CHOICES = [
        ('view', 'View'),
        ('create', 'Create'),
        ('edit', 'Edit'),
        ('delete', 'Delete'),
        ('export', 'Export'),
        ('approve', 'Approve'),
    ]
    
    module = models.CharField(max_length=50, choices=MODULE_CHOICES)
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    description = models.CharField(max_length=200, blank=True)
    
    class Meta:
        unique_together = ['module', 'action']
        ordering = ['module', 'action']
    
    def __str__(self):
        return f"{self.get_module_display()} - {self.get_action_display()}"
    
    @property
    def codename(self):
        return f"{self.module}_{self.action}"


class Role(models.Model):
    """Role model with module-based access control"""
    
    ACCESS_LEVEL_CHOICES = [
        ('none', 'No Access'),
        ('view', 'View Only'),
        ('edit', 'View & Edit'),
        ('full', 'Full Access'),
    ]
    
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name='roles')
    
    # Module access permissions
    can_access_dashboard = models.BooleanField(default=True)
    can_access_sales = models.CharField(max_length=20, choices=ACCESS_LEVEL_CHOICES, default='none')
    can_access_production = models.CharField(max_length=20, choices=ACCESS_LEVEL_CHOICES, default='none')
    can_access_inventory = models.CharField(max_length=20, choices=ACCESS_LEVEL_CHOICES, default='none')
    can_access_billing = models.CharField(max_length=20, choices=ACCESS_LEVEL_CHOICES, default='none')
    can_access_budget = models.CharField(max_length=20, choices=ACCESS_LEVEL_CHOICES, default='none')
    can_access_reports = models.CharField(max_length=20, choices=ACCESS_LEVEL_CHOICES, default='none')
    can_access_settings = models.BooleanField(default=False)
    can_manage_users = models.BooleanField(default=False)
    
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['name']
    
    def __str__(self):
        return self.name
    
    def has_permission(self, module, action):
        """Check if role has a specific permission for a module"""
        module_field_map = {
            'dashboard': 'can_access_dashboard',
            'sales': 'can_access_sales',
            'production': 'can_access_production',
            'inventory': 'can_access_inventory',
            'billing': 'can_access_billing',
            'budget': 'can_access_budget',
            'reports': 'can_access_reports',
            'users': 'can_manage_users',
        }
        
        field_name = module_field_map.get(module)
        if not field_name:
            return False
        
        access_level = getattr(self, field_name, 'none')
        
        # Boolean fields (dashboard, settings, users)
        if isinstance(access_level, bool):
            return access_level
        
        # Access level fields
        if access_level == 'none':
            return False
        elif access_level == 'view':
            return action in ['view']
        elif access_level == 'edit':
            return action in ['view', 'create', 'edit']
        elif access_level == 'full':
            return action in ['view', 'create', 'edit', 'delete', 'export', 'approve']
        
        return False
    
    def get_accessible_modules(self):
        """Get list of modules this role can access"""
        modules = []
        if self.can_access_dashboard:
            modules.append('dashboard')
        if self.can_access_sales != 'none':
            modules.append('sales')
        if self.can_access_production != 'none':
            modules.append('production')
        if self.can_access_inventory != 'none':
            modules.append('inventory')
        if self.can_access_billing != 'none':
            modules.append('billing')
        if self.can_access_budget != 'none':
            modules.append('budget')
        if self.can_access_reports != 'none':
            modules.append('reports')
        if self.can_manage_users:
            modules.append('users')
        return modules


class User(AbstractUser):
    """Custom User model for Milizan Investments"""
    
    ROLE_CHOICES = [
        ('admin', 'Administrator'),
        ('manager', 'Manager'),
        ('production_manager', 'Production Manager'),
        ('sales_manager', 'Sales Manager'),
        ('accountant', 'Accountant'),
        ('production_staff', 'Production Staff'),
        ('sales_staff', 'Sales Staff'),
        ('inventory_clerk', 'Inventory Clerk'),
    ]
    
    role = models.CharField(max_length=50, choices=ROLE_CHOICES, default='sales_staff')
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name='users')
    user_role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True, related_name='users')
    phone = models.CharField(max_length=15, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-date_joined']
    
    def __str__(self):
        return f"{self.get_full_name()} ({self.role})"
    
    def has_module_permission(self, module, action='view'):
        """Check if user has permission for a module action"""
        # Superusers and admins have all permissions
        if self.is_superuser or self.role == 'admin':
            return True
        
        # Check role-based permissions
        if self.user_role:
            return self.user_role.has_permission(module, action)
        
        # Fallback to legacy role-based access
        return self._legacy_permission_check(module, action)
    
    def _legacy_permission_check(self, module, action):
        """Fallback permission check based on legacy role field"""
        role_permissions = {
            'manager': {
                'dashboard': ['view'],
                'production': ['view', 'create', 'edit', 'delete', 'export', 'approve'],
                'sales': ['view', 'create', 'edit', 'delete', 'export', 'approve'],
                'inventory': ['view', 'create', 'edit', 'delete', 'export'],
                'billing': ['view', 'create', 'edit', 'delete', 'export', 'approve'],
                'budget': ['view', 'create', 'edit', 'delete', 'export', 'approve'],
                'reports': ['view', 'export'],
                'users': ['view', 'create', 'edit'],
            },
            'production_manager': {
                'dashboard': ['view'],
                'production': ['view', 'create', 'edit', 'delete', 'export', 'approve'],
                'inventory': ['view', 'create', 'edit', 'export'],
                'reports': ['view', 'export'],
            },
            'sales_manager': {
                'dashboard': ['view'],
                'sales': ['view', 'create', 'edit', 'delete', 'export', 'approve'],
                'inventory': ['view'],
                'billing': ['view', 'create', 'edit', 'export'],
                'reports': ['view', 'export'],
            },
            'accountant': {
                'dashboard': ['view'],
                'sales': ['view', 'export'],
                'billing': ['view', 'create', 'edit', 'delete', 'export', 'approve'],
                'budget': ['view', 'create', 'edit', 'delete', 'export', 'approve'],
                'reports': ['view', 'export'],
            },
            'production_staff': {
                'dashboard': ['view'],
                'production': ['view', 'create', 'edit'],
                'inventory': ['view'],
            },
            'sales_staff': {
                'dashboard': ['view'],
                'sales': ['view', 'create', 'edit'],
                'inventory': ['view'],
                'billing': ['view'],
            },
            'inventory_clerk': {
                'dashboard': ['view'],
                'inventory': ['view', 'create', 'edit', 'export'],
                'production': ['view'],
            },
        }
        
        user_perms = role_permissions.get(self.role, {})
        module_perms = user_perms.get(module, [])
        return action in module_perms
    
    def get_accessible_modules(self):
        """Get list of modules the user can access"""
        if self.is_superuser or self.role == 'admin':
            return ['dashboard', 'production', 'sales', 'inventory', 'billing', 'budget', 'reports', 'users']
        
        if self.user_role:
            return self.user_role.get_accessible_modules()
        
        # Fallback to legacy
        role_modules = {
            'manager': ['dashboard', 'production', 'sales', 'inventory', 'billing', 'budget', 'reports', 'users'],
            'production_manager': ['dashboard', 'production', 'inventory', 'reports'],
            'sales_manager': ['dashboard', 'sales', 'inventory', 'billing', 'reports'],
            'accountant': ['dashboard', 'sales', 'billing', 'budget', 'reports'],
            'production_staff': ['dashboard', 'production', 'inventory'],
            'sales_staff': ['dashboard', 'sales', 'inventory', 'billing'],
            'inventory_clerk': ['dashboard', 'inventory', 'production'],
        }
        return role_modules.get(self.role, ['dashboard'])
