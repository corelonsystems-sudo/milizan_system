import json
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from inventory.models import Stock, StockMovement
from sales.models import Customer, Sale, SaleItem
from .models import MaterialUsage, Product, ProductionBatch, RawMaterial


class ProductionLedgerTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(name='Brick', unit_price=8, production_cost=3)
        self.batch = ProductionBatch.objects.create(product=self.product, status='completed',
            quantity_planned=10, quantity_produced=10, production_date=date.today())
        self.sale = Sale.objects.create(customer=Customer.objects.create(name='Customer'), sale_date=date.today())
        self.item = SaleItem.objects.create(sale=self.sale, product=self.product, quantity=7, unit_price=8)

    def transition(self, status):
        self.sale.status = status
        self.sale.save(update_fields=['status'])

    def test_delivery_and_fifo_return_reconcile_all_balances(self):
        self.transition('confirmed')
        self.transition('pending')
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_stock, 0)
        self.transition('confirmed')
        self.transition('delivered')
        self.assertEqual(Stock.objects.get(product=self.product).quantity, 3)
        self.transition('cancelled')
        self.batch.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual((self.batch.quantity_sold, self.product.current_stock, self.product.reserved_stock), (0, 10, 0))
        self.assertEqual(StockMovement.objects.get(movement_type='return').quantity, 7)

    def test_failed_second_item_rolls_back_first_and_status(self):
        SaleItem.objects.create(sale=self.sale, product=self.product, quantity=4, unit_price=8)
        with self.assertRaises(ValueError):
            self.transition('delivered')
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.status, 'pending')
        self.assertFalse(StockMovement.objects.filter(movement_type='sale').exists())
        self.assertEqual(Stock.objects.get(product=self.product).quantity, 10)

    def test_usage_snapshots_cost_and_rejects_overdraw(self):
        m = RawMaterial.objects.create(name='Sand', unit='kg', unit_cost=5, current_stock=9)
        usage = MaterialUsage.objects.create(material=m, batch=self.batch, quantity_used='4.50')
        m.refresh_from_db()
        self.assertEqual(m.current_stock, Decimal('4.50'))
        m.unit_cost = 8
        m.save()
        usage.refresh_from_db()
        self.assertEqual(usage.cost, Decimal('22.50'))
        with self.assertRaises(ValidationError):
            MaterialUsage.objects.create(material=m, batch=self.batch, quantity_used=6)
        self.assertEqual(MaterialUsage.objects.count(), 1)


class CrudEndpointTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        self.User = get_user_model()
        self.admin = self.User.objects.create_user(username='padmin', role='admin', password='x')
        self.staff = self.User.objects.create_user(username='pstaff', role='sales_staff', password='x')
        self.client.force_login(self.admin)
        self.product = Product.objects.create(name='Paver', unit_price=10, production_cost=4)
        self.material = RawMaterial.objects.create(name='Cement', unit='bags', unit_cost=5, current_stock=20)

    def test_product_update_changes_fields_not_stock(self):
        url = reverse('production:product_update_ajax', args=[self.product.pk])
        response = self.client.post(url, json.dumps({
            'name': 'Paver XL', 'product_type': 'paver', 'unit_price': '12',
            'production_cost': '5', 'is_active': 'on',
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, 'Paver XL')
        self.assertEqual(str(self.product.unit_price), '12.00')

    def test_product_update_denied_for_sales_staff(self):
        self.client.force_login(self.staff)
        url = reverse('production:product_update_ajax', args=[self.product.pk])
        response = self.client.post(url, json.dumps({'name': 'Hacked'}), content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_material_adjust_add_remove_set(self):
        url = reverse('production:material_adjust_ajax', args=[self.material.pk])
        r = self.client.post(url, json.dumps({'adjustment_type': 'add', 'quantity': '5', 'reason': 'purchase'}), content_type='application/json')
        self.assertTrue(r.json()['success'])
        self.material.refresh_from_db()
        self.assertEqual(str(self.material.current_stock), '25.00')
        r = self.client.post(url, json.dumps({'adjustment_type': 'remove', 'quantity': '30', 'reason': 'damage'}), content_type='application/json')
        self.assertFalse(r.json()['success'])
        r = self.client.post(url, json.dumps({'adjustment_type': 'set', 'quantity': '7', 'reason': 'correction'}), content_type='application/json')
        self.assertTrue(r.json()['success'])
        self.material.refresh_from_db()
        self.assertEqual(str(self.material.current_stock), '7.00')
