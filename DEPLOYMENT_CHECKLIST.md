# PythonAnywhere Deployment Checklist

## Pre-Deployment
- [ ] Test application locally
- [ ] Update requirements.txt
- [ ] Create .env.example file
- [ ] Commit and push to GitHub
- [ ] Create PythonAnywhere account

## On PythonAnywhere

### 1. Setup (15 minutes)
- [ ] Open Bash console
- [ ] Clone repository: `git clone https://github.com/yourusername/milizan_system.git`
- [ ] Create virtual environment: `mkvirtualenv --python=/usr/bin/python3.10 milizan_env`
- [ ] Install packages: `pip install -r requirements.txt`

### 2. Web App Configuration (10 minutes)
- [ ] Create new web app (Manual configuration, Python 3.10)
- [ ] Set virtualenv path: `/home/yourusername/.virtualenvs/milizan_env`
- [ ] Configure WSGI file (see DEPLOYMENT_GUIDE.md)
- [ ] Add static files mapping: `/static/` → `/home/yourusername/milizan_system/staticfiles`
- [ ] Add media files mapping: `/media/` → `/home/yourusername/milizan_system/media`

### 3. Environment Setup (5 minutes)
- [ ] Create .env file with production settings
- [ ] Generate new SECRET_KEY
- [ ] Set DEBUG=False
- [ ] Set ALLOWED_HOSTS=yourusername.pythonanywhere.com

### 4. Database (10 minutes)
- [ ] Run: `python manage.py migrate`
- [ ] Run: `python manage.py createsuperuser`
- [ ] Run: `python manage.py collectstatic --noinput`

### 5. Go Live (2 minutes)
- [ ] Reload web app
- [ ] Visit: https://yourusername.pythonanywhere.com
- [ ] Test login
- [ ] Test admin panel: /admin/

## Post-Deployment
- [ ] Create initial data (customers, products, categories)
- [ ] Test all major features
- [ ] Configure email settings
- [ ] Set up error monitoring
- [ ] Document deployment details

## Common Commands

```bash
# Activate environment
workon milizan_env

# Update code
cd ~/milizan_system
git pull origin main
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput

# Then reload web app from Web tab
```

## Quick Reference

**Your Details:**
- Username: _______________
- URL: https://_______________. pythonanywhere.com
- Virtual env: `/home/_______________/.virtualenvs/milizan_env`
- Project path: `/home/_______________/milizan_system`

**Important URLs:**
- Dashboard: https://www.pythonanywhere.com/user/_______________/
- Web app: https://www.pythonanywhere.com/user/_______________/webapps/
- Files: https://www.pythonanywhere.com/user/_______________/files/
- Consoles: https://www.pythonanywhere.com/user/_______________/consoles/

**Support:**
- Help: https://help.pythonanywhere.com/
- Forum: https://www.pythonanywhere.com/forums/
