from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from meal_requests.models import UserProfile


class Command(BaseCommand):
    help = 'Check and display all user roles'

    def handle(self, *args, **kwargs):
        self.stdout.write("\n" + "="*60)
        self.stdout.write("USER PROFILE ROLES CHECK")
        self.stdout.write("="*60 + "\n")
        
        users = User.objects.all()
        if not users.exists():
            self.stdout.write(self.style.WARNING("No users found in the database!"))
            return
        
        for user in users:
            try:
                profile = user.profile
                self.stdout.write(self.style.SUCCESS(f"✓ User: {user.username}"))
                self.stdout.write(f"  Email: {user.email}")
                self.stdout.write(f"  Role: {profile.role} ({profile.get_role_display()})")
                self.stdout.write(f"  Department: {profile.department}")
                self.stdout.write("")
            except UserProfile.DoesNotExist:
                self.stdout.write(self.style.ERROR(f"✗ User: {user.username} - NO PROFILE!"))
                self.stdout.write(f"  Email: {user.email}")
                self.stdout.write("")
        
        self.stdout.write("="*60)
        self.stdout.write("\nTo update a user's role, use:")
        self.stdout.write("python manage.py update_user_role <username> <role>")
        self.stdout.write("Example: python manage.py update_user_role kitchen1 KITCHEN")
        self.stdout.write("")
