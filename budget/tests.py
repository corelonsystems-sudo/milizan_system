import json
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import BudgetCategory, Budget, Expense


class ExpenseWorkflowTests(TestCase):
    def test_approval_payment_and_correction(self):
        category = BudgetCategory.objects.create(name='Operations')
        budget = Budget.objects.create(name='Annual', category=category, start_date=date.today(),
                                       end_date=date.today(), period_type='annual', allocated_amount=100)
        expense = Expense.objects.create(category=category, budget=budget, amount=30, expense_date=date.today())
        url = reverse('budget:expense_transition', args=[expense.pk])
        self.client.force_login(get_user_model().objects.create_user(username='seller', role='sales_staff'))
        self.assertEqual(self.client.post(url, {'status': 'paid'}).status_code, 403)
        self.client.force_login(get_user_model().objects.create_user(username='finance', role='accountant'))
        for status in ('approved', 'paid', 'paid'):
            self.client.post(url, {'status': status})
        budget.refresh_from_db()
        self.assertEqual(budget.spent_amount, 30)
        expense.refresh_from_db()
        self.assertTrue(expense.approved_by_id and expense.paid_by_id)
        expense.amount = 24
        expense.save()
        budget.refresh_from_db()
        self.assertEqual(budget.spent_amount, 24)


class BudgetCrudTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        self.User = get_user_model()
        self.admin = self.User.objects.create_user(username='badmin', role='admin', password='x')
        self.staff = self.User.objects.create_user(username='bstaff', role='sales_staff', password='x')
        self.client.force_login(self.admin)
        self.category = BudgetCategory.objects.create(name='Ops')
        self.budget = Budget.objects.create(name='FY26', category=self.category,
            start_date=date.today(), end_date=date.today(), period_type='annual', allocated_amount=100)

    def test_budget_update_and_delete_protection(self):
        from django.urls import reverse
        upd = reverse('budget:budget_update_ajax', args=[self.budget.pk])
        r = self.client.post(upd, json.dumps({'name': 'FY26 v2', 'allocated_amount': '250'}), content_type='application/json')
        self.assertTrue(r.json()['success'])
        self.budget.refresh_from_db()
        self.assertEqual(self.budget.name, 'FY26 v2')
        self.assertEqual(str(self.budget.allocated_amount), '250.00')
        # delete allowed while no expenses
        dele = reverse('budget:budget_delete_ajax', args=[self.budget.pk])
        r = self.client.post(dele)
        self.assertTrue(r.json()['success'])
        self.assertFalse(Budget.objects.filter(pk=self.budget.pk).exists())

    def test_category_update_delete_and_detail(self):
        from django.urls import reverse
        cat = self.category
        upd = reverse('budget:category_update_ajax', args=[cat.pk])
        r = self.client.post(upd, json.dumps({'name': 'Operations', 'is_active': 'on'}), content_type='application/json')
        self.assertTrue(r.json()['success'])
        cat.refresh_from_db()
        self.assertEqual(cat.name, 'Operations')
        # delete blocked while budgets exist
        dele = reverse('budget:category_delete_ajax', args=[cat.pk])
        Budget.objects.create(name='B', category=cat, start_date=date.today(),
            end_date=date.today(), period_type='annual', allocated_amount=10)
        r = self.client.post(dele)
        self.assertFalse(r.json()['success'])
        # detail page renders
        detail = self.client.get(reverse('budget:category_detail', args=[cat.pk]))
        self.assertEqual(detail.status_code, 200)

    def test_budget_endpoints_denied_without_permission(self):
        self.client.force_login(self.staff)
        upd = reverse('budget:budget_update_ajax', args=[self.budget.pk])
        r = self.client.post(upd, json.dumps({'name': 'X'}), content_type='application/json')
        self.assertEqual(r.status_code, 403)
