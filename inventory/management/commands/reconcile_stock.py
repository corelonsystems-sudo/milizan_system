from django.core.management.base import BaseCommand
from django.db import models
from django.db.models import Sum

from production.models import Product, MaterialUsage
from sales.models import Sale, SaleItem
from inventory.models import Stock, StockMovement


class Command(BaseCommand):
    help = ('Report-only reconciliation of stock, reservations, and material costs. '
            'Lists discrepancies for manual review; changes no data.')

    def handle(self, *args, **options):
        issues = 0

        # 1. Product.current_stock vs Stock.quantity
        for p in Product.objects.all():
            stock = getattr(p, 'stock', None)
            if stock is None:
                self.stdout.write(self.style.WARNING(
                    f'PRODUCT {p.id} {p.name}: no Stock row (current_stock={p.current_stock})'))
                issues += 1
            elif stock.quantity != p.current_stock:
                self.stdout.write(self.style.WARNING(
                    f'PRODUCT {p.id} {p.name}: current_stock={p.current_stock} '
                    f'but Stock.quantity={stock.quantity}'))
                issues += 1

        # 2. Product.reserved_stock vs confirmed sales
        for p in Product.objects.all():
            reserved = SaleItem.objects.filter(
                sale__status='confirmed', product=p).aggregate(t=Sum('quantity'))['t'] or 0
            if reserved != p.reserved_stock:
                self.stdout.write(self.style.WARNING(
                    f'PRODUCT {p.id} {p.name}: reserved_stock={p.reserved_stock} '
                    f'but confirmed sales need {reserved}'))
                issues += 1

        # 3. Delivered sale items without a matching 'sale' stock movement
        delivered_items = SaleItem.objects.filter(sale__status='delivered').select_related('sale', 'product')
        for item in delivered_items:
            has_movement = StockMovement.objects.filter(
                sale_item=item, movement_type='sale').exists()
            if not has_movement:
                self.stdout.write(self.style.WARNING(
                    f'SALE ITEM {item.id} ({item.sale.sale_number} / {item.product.name} x{item.quantity}): '
                    'delivered but no sale stock movement recorded'))
                issues += 1

        # 4. MaterialUsage rows without a captured unit cost (pre-migration records)
        unpriced = MaterialUsage.objects.filter(unit_cost_at_use__isnull=True).select_related('material')
        for u in unpriced:
            self.stdout.write(self.style.WARNING(
                f'MATERIAL USAGE {u.id}: {u.material.name} x{u.quantity_used} has no unit_cost_at_use '
                f'(current price UGX {u.material.unit_cost} used for cost display)'))
            issues += 1

        # 5. Material stock vs sum of usage deductions cannot be verified
        #    historically; just report materials at/below minimum.
        from production.models import RawMaterial
        for m in RawMaterial.objects.filter(is_active=True, current_stock__lte=models.F('minimum_stock')):
            self.stdout.write(self.style.WARNING(
                f'MATERIAL {m.id} {m.name}: stock {m.current_stock} {m.unit} '
                f'at/below minimum {m.minimum_stock}'))
            issues += 1

        if issues == 0:
            self.stdout.write(self.style.SUCCESS('Reconciliation clean: no discrepancies found.'))
        else:
            self.stdout.write(self.style.WARNING(f'{issues} discrepancy item(s) need manual review.'))
