# Milizan Investments - PythonAnywhere Deployment Guide

## Prerequisites
- PythonAnywhere account (free or paid)
- GitHub account (recommended for code deployment)
- Your project code ready

## Step 1: Prepare Your Project

### 1.1 Create a .env file template
Create `.env` file locally (DO NOT commit to Git):
```env
SECRET_KEY=your-secret-key-here
DEBUG=False
ALLOWED_HOSTS=yourusername.pythonanywhere.com,www.yourdomain.com
DATABASE_URL=sqlite:///db.sqlite3

# Email Configuration (Gmail example)
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-app-password

# Redis (for Celery - only on paid plans)
# REDIS_URL=redis://localhost:6379/0
```

### 1.2 Update settings.py for production
Ensure your `milizan_system/settings.py` has:
```python
import os
from pathlib import Path

SECRET_KEY = os.environ.get('SECRET_KEY', 'django-insecure-fallback-key')
DEBUG = os.environ.get('DEBUG', 'False') == 'True'
ALLOWED_HOSTS = os.environ.get('ALLOWED_HOSTS', '').split(',')

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')
```

### 1.3 Push to GitHub (Recommended)
```bash
git init
git add .
git commit -m "Initial commit for deployment"
git branch -M main
git remote add origin https://github.com/yourusername/milizan_system.git
git push -u origin main
```

## Step 2: Set Up PythonAnywhere Account

1. Go to https://www.pythonanywhere.com/
2. Sign up for a free account (or paid for more features)
3. Confirm your email
4. Log in to your dashboard

## Step 3: Upload Your Code

### Option A: Using Git (Recommended)
1. Open a **Bash console** from PythonAnywhere dashboard
2. Clone your repository:
```bash
git clone https://github.com/yourusername/milizan_system.git
cd milizan_system
```

### Option B: Upload Files Manually
1. Go to **Files** tab
2. Create a directory: `milizan_system`
3. Upload files via the web interface (slower for many files)

## Step 4: Set Up Virtual Environment

In your Bash console:
```bash
# Navigate to your project directory
cd ~/milizan_system

# Create virtual environment with Python 3.10
mkvirtualenv --python=/usr/bin/python3.10 milizan_env

# Activate virtual environment
workon milizan_env

# Install requirements
pip install -r requirements.txt

# Note: Celery/Redis won't work on free accounts
# For free accounts, comment out celery lines in requirements.txt
```

## Step 5: Configure Web App

1. Go to **Web** tab in PythonAnywhere dashboard
2. Click **Add a new web app**
3. Choose **Manual configuration** (NOT Django)
4. Select **Python 3.10**
5. Click through to create the web app

### 5.1 Configure WSGI File
1. In the Web tab, click on the WSGI configuration file link
2. Replace the entire content with:

```python
import os
import sys

# Add your project directory to the sys.path
path = '/home/yourusername/milizan_system'
if path not in sys.path:
    sys.path.insert(0, path)

# Set environment variable for Django settings
os.environ['DJANGO_SETTINGS_MODULE'] = 'milizan_system.settings'

# Activate virtual environment
activate_this = '/home/yourusername/.virtualenvs/milizan_env/bin/activate_this.py'
with open(activate_this) as f:
    exec(f.read(), {'__file__': activate_this})

# Import Django WSGI application
from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
```

**IMPORTANT:** Replace `yourusername` with your actual PythonAnywhere username!

### 5.2 Set Virtual Environment Path
In the Web tab:
1. Find the **Virtualenv** section
2. Enter: `/home/yourusername/.virtualenvs/milizan_env`
3. Replace `yourusername` with your actual username

### 5.3 Configure Static Files
In the Web tab, scroll to **Static files** section:

| URL | Directory |
|-----|-----------|
| `/static/` | `/home/yourusername/milizan_system/staticfiles` |
| `/media/` | `/home/yourusername/milizan_system/media` |

## Step 6: Set Environment Variables

1. In the Web tab, scroll to **Environment variables** section (only on paid plans)
2. OR create a `.env` file in your project directory:

```bash
cd ~/milizan_system
nano .env
```

Paste your environment variables:
```env
SECRET_KEY=your-very-secret-key-change-this
DEBUG=False
ALLOWED_HOSTS=yourusername.pythonanywhere.com
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-app-password
```

Save with `Ctrl+X`, `Y`, `Enter`

### 6.1 Load environment variables in settings.py
Add to the top of `settings.py`:
```python
from dotenv import load_dotenv
load_dotenv()
```

## Step 7: Database Setup

In your Bash console:
```bash
cd ~/milizan_system
workon milizan_env

# Run migrations
python manage.py migrate

# Create superuser
python manage.py createsuperuser

# Collect static files
python manage.py collectstatic --noinput
```

## Step 8: Reload Web App

1. Go back to the **Web** tab
2. Click the big green **Reload** button
3. Your site should now be live at: `https://yourusername.pythonanywhere.com`

## Step 9: Post-Deployment Tasks

### 9.1 Test the Application
- Visit your site URL
- Log in with superuser credentials
- Test all major features
- Check admin panel at `/admin/`

### 9.2 Create Initial Data
```bash
cd ~/milizan_system
workon milizan_env
python manage.py shell
```

Then in Python shell:
```python
from accounts.models import User
from sales.models import Customer
from inventory.models import Product, Category

# Create sample data or import from fixtures
```

### 9.3 Set Up Error Logging
Check error logs at: `/var/log/yourusername.pythonanywhere.com.error.log`

## Troubleshooting

### Common Issues

**1. ImportError / Module not found**
```bash
workon milizan_env
pip install -r requirements.txt
```

**2. Static files not loading**
- Check static files mapping in Web tab
- Run `python manage.py collectstatic`
- Ensure STATIC_ROOT is correct

**3. Database errors**
```bash
python manage.py migrate
python manage.py makemigrations
python manage.py migrate
```

**4. 500 Internal Server Error**
- Check error log: Web tab → Log files
- Check WSGI file configuration
- Verify virtual environment path

**5. CSS/JS not loading (CORS errors)**
Add to settings.py:
```python
SECURE_CROSS_ORIGIN_OPENER_POLICY = None
```

## Updating Your Application

When you make changes:
```bash
cd ~/milizan_system
git pull origin main
workon milizan_env
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
```

Then reload the web app from the Web tab.

## Important Notes

### Free Account Limitations:
- ❌ No HTTPS for custom domains
- ❌ No scheduled tasks (Celery)
- ❌ Limited CPU time daily
- ❌ Apps sleep after inactivity
- ✅ Great for testing and small projects

### Paid Account Benefits:
- ✅ Custom domains with HTTPS
- ✅ Scheduled tasks
- ✅ Always-on web apps
- ✅ More CPU time
- ✅ SSH access

## Security Checklist

- [ ] Change SECRET_KEY to a strong random value
- [ ] Set DEBUG=False in production
- [ ] Configure ALLOWED_HOSTS properly
- [ ] Use environment variables for sensitive data
- [ ] Never commit .env file to Git
- [ ] Set up proper email with app passwords
- [ ] Regularly backup your database
- [ ] Keep dependencies updated

## Support

For PythonAnywhere-specific issues:
- Help pages: https://help.pythonanywhere.com/
- Forum: https://www.pythonanywhere.com/forums/
- Email: support@pythonanywhere.com

For Django issues:
- Django docs: https://docs.djangoproject.com/
- Stack Overflow

## Next Steps

After deployment:
1. Set up custom domain (paid plans)
2. Configure SSL certificate
3. Set up automated backups
4. Monitor application performance
5. Set up email notifications for errors
6. Configure scheduled tasks for reports

---

**Deployment Date:** _______________
**Deployed By:** _______________
**PythonAnywhere Username:** _______________
**Live URL:** https://_______________. pythonanywhere.com
