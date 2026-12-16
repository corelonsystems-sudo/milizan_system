from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from meal_requests.models import UserProfile


class Command(BaseCommand):
    help = 'Update a user profile role'

    def add_arguments(self, parser):
        parser.add_argument('username', type=str, help='Username to update')
        parser.add_argument('role', type=str, choices=['NURSE', 'KITCHEN', 'LOGISTICS'], 
                          help='Role to assign (NURSE, KITCHEN, or LOGISTICS)')
        parser.add_argument('--department', type=str, default='', 
                          help='Optional department name')

    def handle(self, *args, **kwargs):
        username = kwargs['username']
        role = kwargs['role']
        department = kwargs.get('department', '')
        
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            self.stdout.write(self.style.ERROR(f"User '{username}' not found!"))
            return
        
        # Get or create profile
        profile, created = UserProfile.objects.get_or_create(user=user)
        
        old_role = profile.role if not created else "None"
        profile.role = role
        
        if department:
            profile.department = department
        elif created:
            # Set default department if not specified
            if role == 'KITCHEN':
                profile.department = 'Kitchen'
            elif role == 'LOGISTICS':
                profile.department = 'Logistics'
            else:
                profile.department = ''
        
        profile.save()
        
        if created:
            self.stdout.write(self.style.SUCCESS(f"✓ Created profile for user '{username}'"))
        else:
            self.stdout.write(self.style.SUCCESS(f"✓ Updated user '{username}'"))
        
        self.stdout.write(f"  Old role: {old_role}")
        self.stdout.write(f"  New role: {profile.role} ({profile.get_role_display()})")
        self.stdout.write(f"  Department: {profile.department}")
        self.stdout.write("")
        self.stdout.write(self.style.WARNING("Note: User needs to log out and log back in for changes to take effect!"))
