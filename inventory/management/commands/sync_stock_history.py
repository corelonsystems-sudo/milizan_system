from django.core.management.base import BaseCommand
from django.utils import timezone
from inventory.models import StockMovement
from production.models import ProductionBatch, Product
from sales.models import Sale, SaleItem
from django.contrib.auth import get_user_model

User = get_user_model()


class Command(BaseCommand):
    help = 'Sync stock movement history from actual system data (production batches, sales, etc.)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Clear existing stock movements before syncing',
        )

    def handle(self, *args, **options):
        # Get system user for movements
        user = User.objects.filter(is_superuser=True).first()
        if not user:
            user = User.objects.first()
        
        if not user:
            self.stdout.write(self.style.ERROR('No users found. Please create a user first.'))
            return

        # Clear existing movements if requested
        if options['clear']:
            count = StockMovement.objects.count()
            StockMovement.objects.all().delete()
            self.stdout.write(self.style.WARNING(f'Cleared {count} existing stock movements'))

        movements_created = 0

        # 1. Create movements from Production Batches
        self.stdout.write('\n📦 Processing Production Batches...')
        batches = ProductionBatch.objects.filter(status='completed').select_related('product', 'supervisor')
        
        for batch in batches:
            # Check if movement already exists
            existing = StockMovement.objects.filter(
                movement_type='production',
                reference_number=batch.batch_number
            ).exists()
            
            if not existing and batch.quantity_produced > 0:
                movement = StockMovement.objects.create(
                    product=batch.product,
                    movement_type='production',
                    quantity=batch.quantity_produced,
                    reference_number=batch.batch_number,
                    notes=f'Production batch completed - {batch.product.name}',
                    recorded_by=batch.supervisor or user,
                )
                # Set the recorded date to batch completion date or production date
                batch_date = batch.completion_date or batch.production_date
                if batch_date:
                    # Use end of day for production movements
                    movement.recorded_at = timezone.make_aware(
                        timezone.datetime.combine(batch_date, timezone.datetime.max.time())
                    )
                    movement.save(update_fields=['recorded_at'])
                movements_created += 1
                self.stdout.write(f'  ✓ {batch.batch_number}: +{batch.quantity_produced} {batch.product.name} (Date: {batch_date})')

        # 2. Create movements from Sales
        self.stdout.write('\n💰 Processing Sales...')
        sales = Sale.objects.filter(status__in=['completed', 'invoiced']).prefetch_related('items__product')
        
        for sale in sales:
            for item in sale.items.all():
                # Check if movement already exists
                existing = StockMovement.objects.filter(
                    movement_type='sale',
                    reference_number=f'SALE-{sale.sale_number}'
                ).exists()
                
                if not existing and item.quantity > 0:
                    movement = StockMovement.objects.create(
                        product=item.product,
                        movement_type='sale',
                        quantity=-item.quantity,  # Negative for sales
                        reference_number=f'SALE-{sale.sale_number}',
                        notes=f'Sale to {sale.customer.name}' if sale.customer else 'Customer sale',
                        recorded_by=sale.sales_person or user,
                    )
                    # Set the recorded date to sale date
                    movement.recorded_at = timezone.make_aware(
                        timezone.datetime.combine(sale.sale_date, timezone.datetime.min.time())
                    )
                    movement.save(update_fields=['recorded_at'])
                    movements_created += 1
                    self.stdout.write(f'  ✓ {sale.sale_number}: -{item.quantity} {item.product.name}')

        # 3. Sync current stock levels (create adjustment if needed)
        self.stdout.write('\n🔄 Syncing Current Stock Levels...')
        from inventory.models import Stock
        
        for stock in Stock.objects.select_related('product').all():
            # Calculate total from movements
            movements = StockMovement.objects.filter(product=stock.product)
            calculated_stock = sum(m.quantity for m in movements)
            
            # If there's a difference, create an adjustment
            difference = stock.quantity - calculated_stock
            
            if difference != 0:
                movement = StockMovement.objects.create(
                    product=stock.product,
                    movement_type='adjustment',
                    quantity=difference,
                    reference_number=f'ADJ-SYNC-{stock.product.id}',
                    notes=f'Stock synchronization adjustment. System stock: {stock.quantity}, Calculated: {calculated_stock}',
                    recorded_by=user,
                )
                movements_created += 1
                self.stdout.write(f'  ✓ {stock.product.name}: Adjustment {difference:+d} (System: {stock.quantity}, Calculated: {calculated_stock})')

        # Summary
        total_movements = StockMovement.objects.count()
        self.stdout.write(
            self.style.SUCCESS(
                f'\n✅ Successfully created {movements_created} new stock movements. '
                f'Total movements in database: {total_movements}\n'
            )
        )
        
        # Show breakdown
        from django.db.models import Count
        self.stdout.write('📊 Movement Type Breakdown:')
        for item in StockMovement.objects.values('movement_type').annotate(count=Count('id')).order_by('-count'):
            self.stdout.write(f"   • {item['movement_type'].title()}: {item['count']}")
