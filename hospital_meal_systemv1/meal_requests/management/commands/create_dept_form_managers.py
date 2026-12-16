from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import User
from meal_requests.models import UserProfile, Department


class Command(BaseCommand):
    help = 'Create Department Form Manager accounts for each active department.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--password',
            type=str,
            default='FormManager@2026',
            help='Default password for all created accounts (default: FormManager@2026)',
        )
        parser.add_argument(
            '--prefix',
            type=str,
            default='forms',
            help='Username prefix (default: forms). Username = prefix_deptcode_lower',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be created without making changes',
        )

    def handle(self, *args, **options):
        password = options['password']
        prefix = options['prefix']
        dry_run = options['dry_run']

        departments = Department.objects.filter(is_active=True).order_by('name')

        if not departments.exists():
            raise CommandError("No active departments found. Create departments first.")

        created = []
        skipped = []

        for dept in departments:
            username = f"{prefix}_{dept.code.lower()}"

            if dry_run:
                self.stdout.write(f"[DRY RUN] Would create: {username} -> {dept.name}")
                continue

            if User.objects.filter(username=username).exists():
                skipped.append(username)
                self.stdout.write(self.style.WARNING(
                    f"Skipped (already exists): {username}"
                ))
                continue

            user = User.objects.create_user(
                username=username,
                password=password,
                first_name=f"{dept.name} Form",
                last_name="Manager",
            )

            UserProfile.objects.update_or_create(
                user=user,
                defaults={
                    'role': 'DEPT_FORM_MANAGER',
                    'app': 'PRINT',
                    'assigned_main_department': dept.main_department,
                    'assigned_department': dept,
                }
            )

            created.append(username)
            self.stdout.write(self.style.SUCCESS(
                f"Created: {username} (Dept: {dept.name}, Password: {password})"
            ))

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS(
            f"Summary: {len(created)} created, {len(skipped)} skipped, {departments.count()} total departments"
        ))

        if created:
            self.stdout.write("\nCreated accounts:")
            for u in created:
                self.stdout.write(f"  - {u}")
