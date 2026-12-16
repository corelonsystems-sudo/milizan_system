from django.core.management.base import BaseCommand
from django.apps import apps
from django.contrib.auth.models import User, Group, Permission
from django.contrib.contenttypes.models import ContentType


class Command(BaseCommand):
    help = 'Delete all database records except user accounts and authentication data'

    def add_arguments(self, parser):
        parser.add_argument(
            '--confirm',
            action='store_true',
            help='Confirm deletion without prompting',
        )

    def handle(self, *args, **options):
        confirm = options.get('confirm', False)

        if not confirm:
            self.stdout.write(
                self.style.WARNING(
                    '\n⚠️  WARNING: This will delete ALL data except user accounts!\n'
                    'This action cannot be undone.\n'
                )
            )
            response = input('Type "yes" to confirm: ')
            if response.lower() != 'yes':
                self.stdout.write(self.style.ERROR('Deletion cancelled.'))
                return

        # Models to exclude from deletion (user/auth related)
        exclude_models = {
            'auth.user',
            'auth.group',
            'auth.permission',
            'contenttypes.contenttype',
            'sessions.session',
        }

        deleted_count = 0
        deleted_models = []

        # Get all models from all apps
        for model in apps.get_models():
            model_label = f'{model._meta.app_label}.{model._meta.model_name}'

            # Skip excluded models
            if model_label in exclude_models:
                continue

            # Delete all records from this model
            count, _ = model.objects.all().delete()
            if count > 0:
                deleted_count += count
                deleted_models.append(f'{model._meta.verbose_name_plural} ({count})')

        # Print results
        self.stdout.write(self.style.SUCCESS('\nData deletion completed!\n'))
        self.stdout.write(self.style.SUCCESS(f'Total records deleted: {deleted_count}\n'))

        if deleted_models:
            self.stdout.write(self.style.SUCCESS('Deleted from:'))
            for model_info in deleted_models:
                self.stdout.write(f'  - {model_info}')

        self.stdout.write(self.style.SUCCESS('\nUser accounts and authentication data preserved.\n'))
