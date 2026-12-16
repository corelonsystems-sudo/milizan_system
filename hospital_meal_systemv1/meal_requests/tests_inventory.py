from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .inventory_services import post_stock_movement
from .models import (
    Department, FoodStockRequisition, FoodStockRequisitionItem, GoodsReceipt,
    InventoryBatch, InventoryItem, InventoryStocktake, ItemSupplier,
    PurchaseOrder, StockHistory, Supplier, UserProfile, Ward,
)


class StockLedgerServiceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='inventory-operator', password='test-pass')
        self.item = InventoryItem.objects.create(
            name='Rice', unit='KG', unit2='BAG', unit2_conversion_rate=Decimal('25'),
            current_stock=Decimal('100'), minimum_stock=Decimal('10'))

    def test_secondary_unit_is_converted_and_original_entry_is_retained(self):
        movement = post_stock_movement(
            item=self.item, action='ADD', quantity='2', unit='BAG',
            user=self.user, reference='DEL-1', unit_cost='50000', currency='UGX')
        self.item.refresh_from_db()
        self.assertEqual(self.item.current_stock, Decimal('150'))
        self.assertEqual(movement.quantity_changed, Decimal('50'))
        self.assertEqual(movement.entered_quantity, Decimal('2'))
        self.assertEqual(movement.unit_used, 'BAG')
        self.assertEqual(movement.unit_cost, Decimal('2000'))

    def test_adjustment_writes_delta_without_null_quantity(self):
        movement = post_stock_movement(
            item=self.item, action='ADJUST', quantity='65', unit='KG',
            user=self.user, reference='COUNT-1')
        self.item.refresh_from_db()
        self.assertEqual(self.item.current_stock, Decimal('65'))
        self.assertEqual(movement.quantity_changed, Decimal('35'))
        self.assertEqual(movement.previous_stock, Decimal('100'))
        self.assertEqual(movement.new_stock, Decimal('65'))

    def test_deduction_cannot_make_balance_negative(self):
        with self.assertRaisesMessage(Exception, 'Insufficient stock'):
            post_stock_movement(
                item=self.item, action='DEDUCT', quantity='101',
                unit='KG', user=self.user)
        self.item.refresh_from_db()
        self.assertEqual(self.item.current_stock, Decimal('100'))
        self.assertEqual(StockHistory.objects.count(), 0)


class LogisticsStockControlPageTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.logistics = User.objects.create_user(
            username='logistics-operator', password='test-pass')
        UserProfile.objects.update_or_create(
            user=self.logistics, defaults={'role': 'LOGISTICS', 'app': 'MEALS'})
        self.admin = User.objects.create_superuser(
            username='stock-admin', email='admin@example.com', password='test-pass')
        UserProfile.objects.update_or_create(
            user=self.admin, defaults={'role': 'ADMIN', 'app': 'BOTH'})
        self.hod = User.objects.create_user(username='stock-hod', password='test-pass')
        UserProfile.objects.update_or_create(
            user=self.hod, defaults={'role': 'HOD', 'app': 'MEALS'})
        self.supplier = Supplier.objects.create(name='Primary Supplier')
        self.item = InventoryItem.objects.create(
            name='Gloves', unit='BOX', current_stock=Decimal('10'),
            minimum_stock=Decimal('2'), price=Decimal('12'), price_currency='UGX')
        self.client = Client()
        self.client.force_login(self.logistics)

    def test_purchase_order_partial_receipts_post_stock_and_cost_snapshots(self):
        response = self.client.post(reverse('logistics_purchase_orders'), {
            'supplier': self.supplier.pk,
            'order_date': '2026-11-11',
            'expected_date': '2026-11-20',
            'currency': 'USD',
            'item_0': self.item.pk,
            'quantity_0': '10',
            'cost_0': '4.25',
        })
        order = PurchaseOrder.objects.latest('id')
        line = order.lines.get()
        self.assertRedirects(response, reverse('logistics_purchase_order_detail', args=[order.pk]))
        self.assertEqual(order.status, 'DRAFT')

        hod_client = Client()
        hod_client.force_login(self.hod)
        hod_client.post(reverse('logistics_purchase_order_detail', args=[order.pk]), {
            'action': 'approve',
        })
        self.assertEqual(PurchaseOrder.objects.get(pk=order.pk).status, 'APPROVED')
        self.client.force_login(self.logistics)

        self.client.post(reverse('logistics_purchase_order_detail', args=[order.pk]), {
            'action': 'receive', f'receive_{line.pk}': '4',
            f'batch_{line.pk}': 'LOT-A', f'expiry_{line.pk}': '2027-01-01',
            'supplier_reference': 'INV-01',
            'invoice_number': 'SUP-INV-01', 'invoice_date': '2026-11-11',
            'invoice_total': '18', 'invoice_currency': 'USD',
            f'actual_cost_{line.pk}': '4.50',
        })
        self.item.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(self.item.current_stock, Decimal('14'))
        self.assertEqual(order.status, 'PARTIAL')
        self.assertEqual(GoodsReceipt.objects.filter(purchase_order=order).count(), 1)
        movement = StockHistory.objects.filter(purchase_order=order).get()
        self.assertEqual(movement.unit_cost, Decimal('4.5000'))
        self.assertEqual(movement.currency, 'USD')
        self.assertEqual(GoodsReceipt.objects.get(purchase_order=order).invoice_number, 'SUP-INV-01')
        self.assertEqual(movement.batch.batch_number, 'LOT-A')
        self.assertEqual(InventoryBatch.objects.get(batch_number='LOT-A').quantity_remaining, Decimal('4'))

        self.client.post(reverse('logistics_purchase_order_detail', args=[order.pk]), {
            'action': 'receive', f'receive_{line.pk}': '6',
            f'batch_{line.pk}': 'LOT-B',
        })
        self.item.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(self.item.current_stock, Decimal('20'))
        self.assertEqual(order.status, 'RECEIVED')
        self.assertEqual(GoodsReceipt.objects.filter(purchase_order=order).count(), 2)

    def test_large_stocktake_variance_requires_approval_and_posts_once(self):
        response = self.client.post(reverse('logistics_stocktakes'), {'notes': 'Annual count'})
        stocktake = InventoryStocktake.objects.latest('id')
        line = stocktake.lines.get(inventory_item=self.item)
        self.client.post(reverse('logistics_stocktake_detail', args=[stocktake.pk]), {
            'action': 'post', f'count_{line.pk}': '1',
        })
        stocktake.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(stocktake.status, 'PENDING_APPROVAL')
        self.assertEqual(self.item.current_stock, Decimal('10'))

        admin_client = Client()
        admin_client.force_login(self.admin)
        response = admin_client.post(reverse('logistics_stocktake_detail', args=[stocktake.pk]), {
            'action': 'approve_post',
        })
        stocktake.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(stocktake.status, 'POSTED')
        self.assertEqual(self.item.current_stock, Decimal('1'))
        self.assertEqual(StockHistory.objects.filter(stocktake=stocktake).count(), 1)

        admin_client.post(reverse('logistics_stocktake_detail', args=[stocktake.pk]), {
            'action': 'approve_post',
        })
        self.item.refresh_from_db()
        self.assertEqual(self.item.current_stock, Decimal('1'))

    def test_logistics_pages_render_and_ledger_is_available(self):
        for route in (
            'logistics_dashboard', 'inventory_planning', 'logistics_stocktakes',
            'logistics_inventory_batches', 'logistics_purchase_orders',
            'logistics_supplier_quotes', 'logistics_price_control',
            'logistics_price_history', 'logistics_inventory_movements',
        ):
            response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 200, route)
        response = self.client.get(reverse('logistics_item_ledger', args=[self.item.pk]))
        self.assertEqual(response.status_code, 200)
        response = self.client.get(
            reverse('logistics_item_ledger', args=[self.item.pk]), {'format': 'csv'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))

    def test_price_update_keeps_price_history_currency_consistent(self):
        response = self.client.post(
            reverse('logistics_update_item_price', args=[self.item.pk]),
            {'price': '3.75', 'currency': 'USD', 'effective_date': timezone.localdate().isoformat()},
        )
        self.assertEqual(response.status_code, 200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.price, Decimal('3.75'))
        self.assertEqual(self.item.price_currency, 'USD')
        history = self.item.price_history.filter(end_date__isnull=True).get()
        self.assertEqual(history.currency, 'USD')
        self.assertEqual(history.price, Decimal('3.75'))

    def test_direct_batch_receipt_and_supplier_quote_page(self):
        response = self.client.post(reverse('logistics_inventory_batches'), {
            'item': self.item.pk, 'quantity': '3', 'unit': 'BOX',
            'batch_number': 'BATCH-02', 'expiry_date': '2027-02-01',
            'received_date': '2026-11-11', 'supplier': self.supplier.pk,
            'unit_cost': '2.25', 'currency': 'USD', 'reference': 'INV-22',
        })
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.current_stock, Decimal('13'))
        self.assertEqual(
            InventoryBatch.objects.get(batch_number='BATCH-02').quantity_remaining,
            Decimal('3'))
        ItemSupplier.objects.create(
            inventory_item=self.item, supplier=self.supplier,
            price=Decimal('2.25'), currency='USD', is_preferred=True)
        self.assertEqual(self.client.get(reverse('logistics_supplier_quotes')).status_code, 200)

    def test_food_requisition_receipt_deducts_once_and_writes_ledger(self):
        department = Department.objects.create(name='Test Ward Dept', code='TST')
        ward = Ward.objects.create(name='Test Ward', ward_type='WARD', department=department)
        req = FoodStockRequisition.objects.create(
            ward=ward, requestor_name='Operator', requestor=self.logistics,
            status='KITCHEN_APPROVED')
        FoodStockRequisitionItem.objects.create(
            requisition=req, inventory_item=self.item, item_number=1,
            item_description=self.item.name, unit=self.item.unit,
            request_quantity=Decimal('2'), delivered_quantity=Decimal('2'))
        url = reverse('kitchen_view_food_requisition', args=[req.pk])
        self.client.post(url, {'action': 'received'})
        self.client.post(url, {'action': 'received'})
        self.item.refresh_from_db()
        req.refresh_from_db()
        self.assertEqual(req.status, 'RECEIVED')
        self.assertEqual(self.item.current_stock, Decimal('8'))
        movements = StockHistory.objects.filter(food_stock_requisition=req)
        self.assertEqual(movements.count(), 1)
        self.assertEqual(movements.get().action, 'DEDUCT')

    def test_supplier_deactivation_preserves_supplier_and_quote_history(self):
        link = ItemSupplier.objects.create(
            inventory_item=self.item, supplier=self.supplier,
            price=Decimal('9.50'), currency='UGX', is_preferred=True)
        response = self.client.post(
            reverse('logistics_delete_supplier', args=[self.supplier.pk]))
        self.assertEqual(response.status_code, 302)
        self.supplier.refresh_from_db()
        link.refresh_from_db()
        self.assertFalse(self.supplier.is_active)
        self.assertFalse(link.is_active)
        self.assertTrue(link.price_history.exists())

    def test_kitchen_stock_in_and_out_use_shared_units_costs_and_batch_ledger(self):
        self.item.unit2 = 'PACK'
        self.item.unit2_conversion_rate = Decimal('6')
        self.item.save(update_fields=['unit2', 'unit2_conversion_rate'])
        response = self.client.post(reverse('record_inventory_movement'), {
            'item_id': self.item.pk, 'movement_action': 'ADD',
            'quantity': '2', 'unit_used': 'PACK', 'supplier_id': self.supplier.pk,
            'unit_cost': '7.50', 'currency': 'USD', 'batch_number': 'PACK-LOT',
            'expiry_date': '2027-04-01', 'reference': 'DEL-100',
        })
        self.assertEqual(response.status_code, 200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.current_stock, Decimal('22'))
        receipt = StockHistory.objects.get(reference='DEL-100')
        self.assertEqual(receipt.entered_quantity, Decimal('2'))
        self.assertEqual(receipt.quantity_changed, Decimal('12'))
        self.assertEqual(receipt.unit_cost, Decimal('1.2500'))
        self.assertEqual(receipt.currency, 'USD')
        self.assertEqual(receipt.batch.quantity_remaining, Decimal('12'))

        response = self.client.post(reverse('record_inventory_movement'), {
            'item_id': self.item.pk, 'movement_action': 'DEDUCT',
            'quantity': '1', 'unit_used': 'PACK',
        })
        self.assertEqual(response.status_code, 200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.current_stock, Decimal('16'))
        receipt.batch.refresh_from_db()
        self.assertEqual(receipt.batch.quantity_remaining, Decimal('6'))
        outflow = StockHistory.objects.get(action='DEDUCT')
        self.assertEqual(outflow.batch_allocations.get().quantity, Decimal('6'))

    def test_logistics_item_creation_posts_opening_balance_and_lot(self):
        response = self.client.post(reverse('add_logistics_inventory_item'), {
            'name': 'Initial Flour', 'brand': 'Test brand',
            'category': '', 'subcategory': '', 'unit': 'KG',
            'unit2': 'BAG', 'unit2_conversion_rate': '25',
            'current_stock': '15', 'minimum_stock': '3', 'target_stock': '20',
            'price': '2.50', 'price_currency': 'USD',
            'expiry_date': '2027-02-01', 'batch_number': 'OPEN-LOT',
            'visible_in_food_stock': 'on',
        })
        self.assertEqual(response.status_code, 302)
        item = InventoryItem.objects.get(name='Initial Flour')
        self.assertEqual(item.current_stock, Decimal('15'))
        movement = item.stock_history.get(reference='OPENING BALANCE')
        self.assertEqual(movement.action, 'ADJUST')
        self.assertEqual(movement.new_stock, Decimal('15'))
        self.assertEqual(movement.batch.batch_number, 'OPEN-LOT')
        self.assertEqual(movement.batch.quantity_remaining, Decimal('15'))

    def test_item_edit_reconciles_stock_without_overwriting_supplier_quote(self):
        link = ItemSupplier.objects.create(
            inventory_item=self.item, supplier=self.supplier,
            price=Decimal('9.50'), currency='USD', lead_time_days=8,
            is_preferred=True)
        response = self.client.post(
            reverse('edit_logistics_inventory_item', args=[self.item.pk]), {
                'name': self.item.name, 'brand': 'Edited brand',
                'category': '', 'subcategory': '', 'unit': self.item.unit,
                'unit2': '', 'unit2_conversion_rate': '1',
                'current_stock': '7', 'minimum_stock': '2', 'target_stock': '10',
                'price': '12', 'price_currency': 'UGX', 'expiry_date': '',
                'suppliers': [str(self.supplier.pk)], 'visible_in_food_stock': 'on',
            })
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        link.refresh_from_db()
        self.assertEqual(self.item.current_stock, Decimal('7'))
        self.assertEqual(link.price, Decimal('9.50'))
        self.assertEqual(link.currency, 'USD')
        self.assertEqual(link.lead_time_days, 8)
        self.assertTrue(link.is_active)
        movement = StockHistory.objects.get(
            inventory_item=self.item, action='ADJUST')
        self.assertEqual(movement.quantity_changed, Decimal('3'))
        self.assertEqual(movement.new_stock, Decimal('7'))

    def test_primary_unit_change_is_blocked_after_stock_activity(self):
        post_stock_movement(
            item=self.item, action='ADD', quantity='5', user=self.logistics)
        response = self.client.post(
            reverse('edit_logistics_inventory_item', args=[self.item.pk]), {
                'name': self.item.name, 'unit': 'CARTON', 'unit2': '',
                'unit2_conversion_rate': '1', 'current_stock': '15',
                'minimum_stock': '2', 'target_stock': '10', 'price': '12',
                'price_currency': 'UGX', 'suppliers': [],
            })
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.unit, 'BOX')
        self.assertEqual(self.item.current_stock, Decimal('15'))

    def test_kitchen_item_creation_posts_opening_batch(self):
        response = self.client.post(reverse('add_inventory_item'), {
            'name': 'Kitchen Beans', 'brand': 'Farm', 'category': '',
            'subcategory': '', 'unit': 'KG', 'unit2': 'SACK',
            'unit2_conversion_rate': '50', 'current_stock': '20',
            'minimum_stock': '4', 'target_stock': '25', 'price': '5',
            'price_currency': 'USD', 'expiry_date': '2027-05-01',
            'batch_number': 'BEAN-LOT', 'visible_in_food_stock': 'on',
        })
        self.assertEqual(response.status_code, 302)
        item = InventoryItem.objects.get(name='Kitchen Beans')
        self.assertEqual(item.current_stock, Decimal('20'))
        movement = item.stock_history.get(reference='OPENING BALANCE')
        self.assertEqual(movement.batch.batch_number, 'BEAN-LOT')
        self.assertEqual(movement.currency, 'USD')
