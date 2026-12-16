# Quick Deployment to PythonAnywhere - 30 Minutes

## Before You Start
1. Sign up at https://www.pythonanywhere.com/ (free account is fine)
2. Have your code on GitHub
3. Have Gmail app password ready (for email features)

## Steps

### 1. On PythonAnywhere - Open Bash Console

```bash
# Clone your repository
git clone https://github.com/yourusername/milizan_system.git
cd milizan_system

# Create virtual environment
mkvirtualenv --python=/usr/bin/python3.10 milizan_env

# Install packages (for free account, comment out celery/redis in requirements.txt first)
pip install -r requirements.txt
```

### 2. Create .env File

```bash
nano .env
```

Paste (replace with your values):
```env
SECRET_KEY=generate-a-new-secret-key-min-50-characters-long-very-secure
DEBUG=False
ALLOWED_HOSTS=yourusername.pythonanywhere.com
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-16-char-app-password
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
```

Save: `Ctrl+X`, `Y`, `Enter`

### 3. Set Up Database

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py collectstatic --noinput
```

### 4. Configure Web App

Go to **Web** tab on PythonAnywhere:

1. **Add a new web app** → Manual configuration → Python 3.10

2. **Virtualenv section:**
   - Enter: `/home/yourusername/.virtualenvs/milizan_env`

3. **WSGI file** - Click link and replace ALL content with:

```python
import os
import sys

path = '/home/yourusername/milizan_system'
if path not in sys.path:
    sys.path.insert(0, path)

os.environ['DJANGO_SETTINGS_MODULE'] = 'milizan_system.settings'

activate_this = '/home/yourusername/.virtualenvs/milizan_env/bin/activate_this.py'
with open(activate_this) as f:
    exec(f.read(), {'__file__': activate_this})

from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
```

**Replace `yourusername` with your actual username!**

4. **Static files section** - Add two mappings:

| URL | Directory |
|-----|-----------|
| `/static/` | `/home/yourusername/milizan_system/staticfiles` |
| `/media/` | `/home/yourusername/milizan_system/media` |

5. **Reload** - Click the green Reload button

### 5. Test Your Site

Visit: `https://yourusername.pythonanywhere.com`

- You should see the login page
- Log in with superuser credentials
- Access admin: `https://yourusername.pythonanywhere.com/admin/`

## That's It! 🎉

Your site is now live!

## Common Issues

**Problem: 500 Error**
- Check error log in Web tab
- Verify WSGI file has correct username
- Check .env file exists

**Problem: Static files not loading**
- Run `python manage.py collectstatic --noinput` again
- Check static files mappings in Web tab
- Reload web app

**Problem: Can't log in**
- Make sure you created superuser: `python manage.py createsuperuser`
- Check database exists: `ls -la db.sqlite3`

## Updating Your Site

When you make changes:
```bash
cd ~/milizan_system
git pull origin main
workon milizan_env
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
```

Then reload web app from Web tab.

## Free vs Paid Account

**Free Account:**
- ✅ Perfect for testing
- ✅ Your site URL: yourusername.pythonanywhere.com
- ⚠️ App sleeps after 3 months of inactivity
- ❌ No custom domain
- ❌ No scheduled tasks (Celery won't work)
- ❌ No always-on

**Paid Account ($5/month):**
- ✅ Custom domain (yourcompany.com)
- ✅ HTTPS/SSL included
- ✅ Always-on
- ✅ Scheduled tasks
- ✅ More CPU time

## Next Steps

1. Add initial data (customers, products, etc.)
2. Test all features
3. Set up custom domain (paid plan)
4. Configure automated backups
5. Monitor error logs regularly

## Need Help?

- PythonAnywhere Help: https://help.pythonanywhere.com/
- PythonAnywhere Forum: https://www.pythonanywhere.com/forums/
- Django Docs: https://docs.djangoproject.com/

---

**Your Deployment Info:**
- Date: _______________
- URL: https://_______________.pythonanywhere.com
- Superuser: _______________
