from django.apps import AppConfig


class MealRequestsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'meal_requests'

    def ready(self):
        from . import signals  # noqa: F401
        from . import logging_middleware  # noqa: F401
        from . import db_signals  # noqa: F401
