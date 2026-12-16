"""Test-only settings: disables app migrations so the test database is built
with syncdb (the accounts migration history is incomplete). Never use in
production."""
from .settings import *  # noqa: F401,F403

MIGRATION_MODULES = {app: None for app in ('accounts', 'production', 'sales', 'inventory', 'billing', 'budget')}
