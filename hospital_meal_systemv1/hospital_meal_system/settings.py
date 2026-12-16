"""
Django settings for hospital_meal_system project.
"""

from pathlib import Path
import os

# Try to import decouple, fall back to os.environ if not available
try:
    from decouple import config, Csv
except ImportError:
    def config(key, default=None, cast=None):
        value = os.environ.get(key, default)
        if cast and value:
            return cast(value)
        return value
    
    class Csv:
        def __call__(self, value):
            return [item.strip() for item in value.split(',')]
    
    Csv = Csv()

try:
    import channels  # noqa: F401
    HAS_CHANNELS = True
except ImportError:
    HAS_CHANNELS = False

try:
    import daphne  # noqa: F401
    HAS_DAPHNE = True
except ImportError:
    HAS_DAPHNE = False

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = config('SECRET_KEY', default='django-insecure-dev-key-change-in-production')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = config('DEBUG', default=True, cast=bool)

ALLOWED_HOSTS = ['*','172.16.61.101', '192.168.100.120', '172.16.61.116', '10.249.204.138', '127.0.0.1', 'localhost', '10.44.141.138']

# CSRF Trusted Origins for cross-origin requests
CSRF_TRUSTED_ORIGINS = [
    'http://172.16.61.28:8001',
    'http://172.16.61.28:8000',
    'http://192.168.100.179',
    'http://172.16.61.120',
    'http://10.249.204.138',
    'http://127.0.0.1',
    'http://localhost',
    'http://10.44.141.138',
]

# Application definition
INSTALLED_APPS = [
    'print_requests.apps.PrintRequestsConfig',
    'meal_requests.apps.MealRequestsConfig',
    'laundry.apps.LaundryConfig',
    'jet',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'crispy_forms',
    'crispy_bootstrap5',
]

if HAS_DAPHNE:
    INSTALLED_APPS.insert(0, 'daphne')
if HAS_CHANNELS:
    insert_index = 1 if HAS_DAPHNE else 0
    INSTALLED_APPS.insert(insert_index, 'channels')

MIDDLEWARE = [
    'meal_requests.timing_middleware.SlowRequestLoggingMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'meal_requests.middleware.UserProfileMiddleware',
    'meal_requests.middleware.RoleBasedAccessMiddleware',
    'meal_requests.logging_middleware.ActivityLoggingMiddleware',
]

ROOT_URLCONF = 'hospital_meal_system.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'meal_requests' / 'templates', BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'meal_requests.context_processors.user_roles_context',
                'meal_requests.context_processors.admin_dashboard_stats',
            ],
        },
    },
]

WSGI_APPLICATION = 'hospital_meal_system.wsgi.application'
ASGI_APPLICATION = 'hospital_meal_system.asgi.application'

REDIS_URL = config('REDIS_URL', default='')

if HAS_CHANNELS and REDIS_URL:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels_redis.core.RedisChannelLayer',
            'CONFIG': {
                'hosts': [REDIS_URL],
            },
        },
    }
elif HAS_CHANNELS:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels.layers.InMemoryChannelLayer',
        },
    }

# Database
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        'OPTIONS': {'timeout': 20},
    }
}

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Africa/Nairobi'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Media files
MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Crispy Forms
CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"
CRISPY_TEMPLATE_PACK = "bootstrap5"

# Login URLs
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'

# Custom user model (optional - using default for now)
# AUTH_USER_MODEL = 'meal_requests.CustomUser'

# Django Jet Reboot Configuration
JET_DEFAULT_THEME = 'light-blue'
JET_SIDE_MENU_COMPACT = True
JET_CHANGE_FORM_SIBLING_LINKS = False

JET_CUSTOM_CSS = 'admin/custom_admin.css'

JET_THEMES = [
    {'theme': 'default', 'color': '#47bac1', 'title': 'Teal (Default)'},
    {'theme': 'green', 'color': '#5cb85c', 'title': 'Green'},
    {'theme': 'light-green', 'color': '#8bc34a', 'title': 'Light Green'},
    {'theme': 'light-blue', 'color': '#5dade2', 'title': 'Light Blue'},
    {'theme': 'light-gray', 'color': '#95a5a6', 'title': 'Light Gray'},
    {'theme': 'light-violet', 'color': '#9b59b6', 'title': 'Light Violet'},
]

# Allow popup windows to be embedded in iframes
X_FRAME_OPTIONS = 'SAMEORIGIN'

JET_SIDE_MENU_ITEMS = [
    {'label': 'Dashboard', 'items': [
        {'label': 'Home', 'url': '/admin/', 'url_blank': False},
        {'label': 'Main Dashboard', 'url': '/dashboard/', 'url_blank': False},
        {'label': 'Statistics', 'url': '/stats/', 'url_blank': False},
    ]},
    {'label': 'Data Tools', 'items': [
        {'label': 'Excel Import / Templates', 'url': '/admin/data-tools/', 'url_blank': False},
        {'label': 'Database Management', 'url': '/admin/database/', 'url_blank': False},
    ]},
    {'label': 'Clinical', 'items': [
        {'label': 'Meal Requests', 'url': '/admin/meal_requests/mealrequest/', 'url_blank': False},
        {'label': 'Snacks', 'url': '/admin/meal_requests/snackrequest/', 'url_blank': False},
        {'label': 'Order Confirmations', 'url': '/admin/meal_requests/orderconfirmation/', 'url_blank': False},
    ]},
    {'label': 'Operations', 'items': [
        {'label': 'Departments', 'url': '/admin/meal_requests/department/', 'url_blank': False},
        {'label': 'Wards', 'url': '/admin/meal_requests/ward/', 'url_blank': False},
        {'label': 'Meal Types', 'url': '/admin/meal_requests/mealtype/', 'url_blank': False},
        {'label': 'Diet Types', 'url': '/admin/meal_requests/diettype/', 'url_blank': False},
    ]},
    {'label': 'Inventory', 'items': [
        {'label': 'Inventory Items', 'url': '/admin/meal_requests/inventoryitem/', 'url_blank': False},
        {'label': 'Suppliers', 'url': '/admin/meal_requests/supplier/', 'url_blank': False},
        {'label': 'Stock History', 'url': '/admin/meal_requests/stockhistory/', 'url_blank': False},
        {'label': 'Requisitions', 'url': '/admin/meal_requests/foodstockrequisition/', 'url_blank': False},
    ]},
    {'label': 'Reports', 'items': [
        {'label': 'Monthly Reports', 'url': '/admin/meal_requests/monthlyreport/', 'url_blank': False},
    ]},
    {'label': 'System', 'items': [
        {'label': 'User Profiles', 'url': '/admin/meal_requests/userprofile/', 'url_blank': False},
        {'label': 'Users', 'url': '/admin/auth/user/', 'url_blank': False},
        {'label': 'Groups', 'url': '/admin/auth/group/', 'url_blank': False},
        {'label': 'Database Management', 'url': '/admin/database/', 'url_blank': False},
    ]},
]

# Slow request logging
SLOW_REQUEST_THRESHOLD = config('SLOW_REQUEST_THRESHOLD', default=3.0, cast=float)

(BASE_DIR / 'logs').mkdir(exist_ok=True)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'standard': {
            'format': '%(asctime)s %(levelname)s %(name)s %(message)s',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'standard',
        },
        'performance_file': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': BASE_DIR / 'logs' / 'performance.log',
            'maxBytes': 5 * 1024 * 1024,
            'backupCount': 5,
            'encoding': 'utf-8',
            'delay': True,
            'formatter': 'standard',
        },
    },
    'loggers': {
        'hospital.performance': {
            'handlers': ['console', 'performance_file'],
            'level': 'INFO',
            'propagate': False,
        },
        'hospital.notifications': {
            'handlers': ['console', 'performance_file'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}
