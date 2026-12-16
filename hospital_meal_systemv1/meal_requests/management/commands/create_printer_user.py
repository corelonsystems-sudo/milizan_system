from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import User
from meal_requests.models import UserProfile


class Command(BaseCommand):
    help = 'Create a Printer Operator user account'

    def add_arguments(self, parser):
        parser.add_argument('username', type=str, help='Username for the printer account')
        parser.add_argument('password', type=str, help='Password for the printer account')
        parser.add_argument('--first-name', type=str, default='', dest='first_name')
        parser.add_argument('--last-name', type=str, default='', dest='last_name')
        parser.add_argument('--email', type=str, default='', dest='email')

    def handle(self, *args, **options):
        username = options['username']
        password = options['password']

        if User.objects.filter(username=username).exists():
            raise CommandError(f"User '{username}' already exists.")

        user = User.objects.create_user(
            username=username,
            password=password,
            first_name=options['first_name'],
            last_name=options['last_name'],
            email=options['email'],
        )

        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                'role': 'PRINTER',
                'app': 'PRINT',
            }
        )

        self.stdout.write(self.style.SUCCESS(
            f"Printer Operator account created: username='{username}'"
        ))
