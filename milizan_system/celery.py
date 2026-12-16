import os
from celery import Celery
from celery.schedules import crontab

# Set the default Django settings module
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'milizan_system.settings')

app = Celery('milizan_system')

# Load config from Django settings
app.config_from_object('django.conf:settings', namespace='CELERY')

# Auto-discover tasks in all installed apps
app.autodiscover_tasks()

# Celery Beat Schedule for periodic tasks
app.conf.beat_schedule = {
    'send-daily-sales-report': {
        'task': 'billing.tasks.send_daily_sales_report',
        'schedule': crontab(hour=22, minute=0),  # 10:00 PM every day
    },
}

@app.task(bind=True)
def debug_task(self):
    print(f'Request: {self.request!r}')
