import os
import django
import sys

sys.path.append(os.getcwd())
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'hospital_meal_system.settings')
django.setup()

from django.test import Client
c = Client()
resp = c.get('/nurse/request/new/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
print('STATUS:', resp.status_code)
print('CONTENT (truncated):')
print(resp.content.decode('utf-8')[:2000])
