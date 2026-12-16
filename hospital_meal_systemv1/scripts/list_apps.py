import os
import sys
from pathlib import Path
# ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'hospital_meal_system.settings')
import django
django.setup()
from django.apps import apps
print('\n'.join(sorted([a.name for a in apps.get_app_configs()])))
