import json
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from production.models import Product
from .models import Customer, Sale, SaleItem

User = get_user_model()


class SaleUpdateTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin1', role='admin', password='x')
        self.clerk = User.objects.create_user(username='clerk1', role='inventory_clerk', password='x')
        self.customer = Customer.objects.create(name='Buyer', phone='0700000000')
        self.product = Product.objects.create(name='Brick', unit_price=8, production_cost=3)
        self.product.current_stock = 50
        self.product.save()
        self.sale = Sale.objects.create(
            customer=self.customer, sale_date=date.today(), delivery_address='Kampala',
            status='pending', created_by=self.admin)
        SaleItem.objects.create(sale=self.sale, product=self.product, quantity=5,
                                unit_price=8, discount_percent=0, total_price=40)
        self.sale.refresh_from_db()
        self.url = reverse('sales:sale_update_ajax', args=[self.sale.pk])

    def payload(self, **overrides):
        data = {
            'customer': self.customer.id,
            'sale_date': str(date.today()),
            'delivery_address': 'Jinja',
            'notes': 'updated',
            'product': [self.product.id],
            'quantity': ['10'],
            'unit_price': ['9'],
            'discount': ['0'],
            'batch': [''],
        }
        data.update(overrides)
        return json.dumps(data)

    def test_pending_sale_update_replaces_items_and_totals(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.url, self.payload(), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.subtotal, Decimal('90.00'))
        self.assertEqual(self.sale.tax_amount, Decimal('16.20'))
        self.assertEqual(self.sale.total_amount, Decimal('106.20'))
        self.assertEqual(self.sale.items.count(), 1)
        self.assertEqual(self.sale.items.first().quantity, 10)
        self.assertEqual(self.sale.delivery_address, 'Jinja')
        self.assertEqual(self.sale.status, 'pending')

    def test_confirmed_sale_cannot_be_edited(self):
        self.client.force_login(self.admin)
        self.sale.status = 'confirmed'
        self.sale.save()
        response = self.client.post(self.url, self.payload(), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('pending', response.json()['message'].lower())
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.items.count(), 1)
        self.assertEqual(self.sale.items.first().quantity, 5)

    def test_user_without_sales_edit_permission_denied(self):
        self.client.force_login(self.clerk)
        response = self.client.post(self.url, self.payload(), content_type='application/json')
        self.assertEqual(response.status_code, 403)
