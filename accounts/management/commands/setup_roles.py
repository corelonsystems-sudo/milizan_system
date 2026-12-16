from django.core.management.base import BaseCommand
from accounts.models import Department, Role


class Command(BaseCommand):
    help = 'Set up default departments and roles for Milizan'

    def handle(self, *args, **options):
        self.stdout.write('Setting up departments and roles...')
        
        # Create Departments
        departments_data = [
            {'name': 'Administration', 'code': 'ADMIN', 'description': 'Administrative and management department'},
            {'name': 'Production', 'code': 'PROD', 'description': 'Brick and paver production department'},
            {'name': 'Sales', 'code': 'SALES', 'description': 'Sales and customer relations department'},
            {'name': 'Finance', 'code': 'FIN', 'description': 'Finance, billing, and accounting department'},
            {'name': 'Inventory', 'code': 'INV', 'description': 'Inventory and stock management department'},
        ]
        
        departments = {}
        for dept_data in departments_data:
            dept, created = Department.objects.get_or_create(
                code=dept_data['code'],
                defaults=dept_data
            )
            departments[dept_data['code']] = dept
            if created:
                self.stdout.write(f'  Created department: {dept.name}')
            else:
                self.stdout.write(f'  Department exists: {dept.name}')
        
        # Update existing roles with proper access levels
        # Map existing role codes to access levels
        role_updates = {
            'admin_sysadmin': {
                'can_access_dashboard': True,
                'can_access_sales': 'full',
                'can_access_production': 'full',
                'can_access_inventory': 'full',
                'can_access_billing': 'full',
                'can_access_budget': 'full',
                'can_access_reports': 'full',
                'can_access_settings': True,
                'can_manage_users': True,
            },
            'admin': {
                'can_access_dashboard': True,
                'can_access_sales': 'full',
                'can_access_production': 'full',
                'can_access_inventory': 'full',
                'can_access_billing': 'full',
                'can_access_budget': 'full',
                'can_access_reports': 'full',
                'can_access_settings': True,
                'can_manage_users': True,
            },
            'admin_gm': {
                'can_access_dashboard': True,
                'can_access_sales': 'full',
                'can_access_production': 'full',
                'can_access_inventory': 'full',
                'can_access_billing': 'full',
                'can_access_budget': 'full',
                'can_access_reports': 'full',
                'can_access_settings': False,
                'can_manage_users': True,
            },
            'prod_manager': {
                'can_access_dashboard': True,
                'can_access_sales': 'none',
                'can_access_production': 'full',
                'can_access_inventory': 'edit',
                'can_access_billing': 'none',
                'can_access_budget': 'none',
                'can_access_reports': 'view',
                'can_access_settings': False,
                'can_manage_users': False,
            },
            'prod_supervisor': {
                'can_access_dashboard': True,
                'can_access_sales': 'none',
                'can_access_production': 'edit',
                'can_access_inventory': 'view',
                'can_access_billing': 'none',
                'can_access_budget': 'none',
                'can_access_reports': 'view',
                'can_access_settings': False,
                'can_manage_users': False,
            },
            'prod_worker': {
                'can_access_dashboard': True,
                'can_access_sales': 'none',
                'can_access_production': 'edit',
                'can_access_inventory': 'view',
                'can_access_billing': 'none',
                'can_access_budget': 'none',
                'can_access_reports': 'none',
                'can_access_settings': False,
                'can_manage_users': False,
            },
            'sales_manager': {
                'can_access_dashboard': True,
                'can_access_sales': 'full',
                'can_access_production': 'none',
                'can_access_inventory': 'view',
                'can_access_billing': 'edit',
                'can_access_budget': 'none',
                'can_access_reports': 'view',
                'can_access_settings': False,
                'can_manage_users': False,
            },
            'sales_rep': {
                'can_access_dashboard': True,
                'can_access_sales': 'edit',
                'can_access_production': 'none',
                'can_access_inventory': 'view',
                'can_access_billing': 'view',
                'can_access_budget': 'none',
                'can_access_reports': 'none',
                'can_access_settings': False,
                'can_manage_users': False,
            },
            'sales_cs': {
                'can_access_dashboard': True,
                'can_access_sales': 'edit',
                'can_access_production': 'none',
                'can_access_inventory': 'view',
                'can_access_billing': 'view',
                'can_access_budget': 'none',
                'can_access_reports': 'none',
                'can_access_settings': False,
                'can_manage_users': False,
            },
            'fin_manager': {
                'can_access_dashboard': True,
                'can_access_sales': 'view',
                'can_access_production': 'none',
                'can_access_inventory': 'none',
                'can_access_billing': 'full',
                'can_access_budget': 'full',
                'can_access_reports': 'full',
                'can_access_settings': False,
                'can_manage_users': False,
            },
            'fin_accountant': {
                'can_access_dashboard': True,
                'can_access_sales': 'view',
                'can_access_production': 'none',
                'can_access_inventory': 'none',
                'can_access_billing': 'full',
                'can_access_budget': 'full',
                'can_access_reports': 'view',
                'can_access_settings': False,
                'can_manage_users': False,
            },
            'fin_billing': {
                'can_access_dashboard': True,
                'can_access_sales': 'view',
                'can_access_production': 'none',
                'can_access_inventory': 'none',
                'can_access_billing': 'edit',
                'can_access_budget': 'view',
                'can_access_reports': 'view',
                'can_access_settings': False,
                'can_manage_users': False,
            },
            'inv_manager': {
                'can_access_dashboard': True,
                'can_access_sales': 'none',
                'can_access_production': 'view',
                'can_access_inventory': 'full',
                'can_access_billing': 'none',
                'can_access_budget': 'none',
                'can_access_reports': 'view',
                'can_access_settings': False,
                'can_manage_users': False,
            },
            'inv_clerk': {
                'can_access_dashboard': True,
                'can_access_sales': 'none',
                'can_access_production': 'view',
                'can_access_inventory': 'edit',
                'can_access_billing': 'none',
                'can_access_budget': 'none',
                'can_access_reports': 'none',
                'can_access_settings': False,
                'can_manage_users': False,
            },
        }
        
        for code, access_levels in role_updates.items():
            try:
                role = Role.objects.get(code=code)
                for field, value in access_levels.items():
                    setattr(role, field, value)
                role.save()
                self.stdout.write(f'  Updated role: {role.name}')
            except Role.DoesNotExist:
                self.stdout.write(self.style.WARNING(f'  Role not found: {code}'))
        
        self.stdout.write(self.style.SUCCESS('\nSetup complete!'))
        self.stdout.write(f'  Departments: {Department.objects.count()}')
        self.stdout.write(f'  Roles: {Role.objects.count()}')
