import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'hospital_meal_system.settings')
django.setup()

from meal_requests.forms import MealRequestForm, SpecialRequestFormSet
from meal_requests.models import Department, Ward
from django.contrib.auth.models import User

ward = Ward.objects.first()
department = Department.objects.first()
user = User.objects.first()
print('ward', ward is not None, 'department', department is not None, 'user', user is not None)
if not (ward and department and user):
    raise SystemExit('Missing test data')

post = {
    'ward': str(ward.id),
    'department': str(department.id),
    'date': '2026-05-26',
    'nurse_name': 'Test',
    'extra_snacks_requested': '',
    'snack_notes': '',
    'decaffeinated_mothers': '0',
    'notes': 'test',
    'special_requests-TOTAL_FORMS': '2',
    'special_requests-INITIAL_FORMS': '0',
    'special_requests-MIN_NUM_FORMS': '0',
    'special_requests-MAX_NUM_FORMS': '1000',
    'special_requests-0-request_type': 'HIGH_PROTEIN',
    'special_requests-0-quantity': '3',
    'special_requests-1-request_type': 'LOW_SODIUM',
    'special_requests-1-quantity': '5',
}

form = MealRequestForm(post)
meal_request = form.instance
formset = SpecialRequestFormSet(post, instance=meal_request, prefix='special_requests')
print('form valid', form.is_valid())
print('form errors', form.errors)
print('formset valid', formset.is_valid())
print('formset errors', formset.errors)
print('num forms', len(formset.forms))
for f in formset.forms:
    print('form', f.prefix, 'changed', f.has_changed(), 'values', f.data.get(f'{f.prefix}-request_type'), f.data.get(f'{f.prefix}-quantity'))

if form.is_valid() and formset.is_valid():
    parent = form.save(commit=False)
    parent.requested_by = user
    parent.status = 'DRAFT'
    parent.save()
    formset.instance = parent
    instances = formset.save(commit=False)
    print('saved instances count', len(instances))
    for inst in instances:
        print(inst.request_type, inst.quantity)
    # Save to DB and print actual saved items
    formset.save()
    print('db count', parent.special_requests.count())
    for item in parent.special_requests.all():
        print('db:', item.request_type, item.quantity)
