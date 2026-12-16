from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta
from inventory.models import StockMovement, Stock
from production.models import Product
from django.contrib.auth import get_user_model

User = get_user_model()


class Command(BaseCommand):
    help = 'Populate stock movement history with sample data'

    def handle(self, *args, **kwargs):
        # Get or create a user for recording movements
        user = User.objects.filter(is_superuser=True).first()
        if not user:
            user = User.objects.first()
        
        if not user:
            self.stdout.write(self.style.ERROR('No users found. Please create a user first.'))
            return

        # Get all products
        products = Product.objects.filter(is_active=True)
        
        if not products.exists():
            self.stdout.write(self.style.ERROR('No products found. Please create products first.'))
            return

        # Check existing movements
        existing_count = StockMovement.objects.count()
        self.stdout.write(f'Found {existing_count} existing stock movements')

        # Create sample movements for the past 3 months
        now = timezone.now()
        movements_created = 0

        for product in products[:5]:  # Limit to first 5 products
            # Create movements for the past 90 days
            for days_ago in range(0, 90, 3):  # Every 3 days
                movement_date = now - timedelta(days=days_ago)
                
                # Determine movement type based on day pattern
                day_mod = days_ago % 15
                
                if day_mod < 3:
                    # Production movements (add stock)
                    movement = StockMovement.objects.create(
                        product=product,
                        movement_type='production',
                        quantity=50 + (days_ago % 100),
                        reference_number=f'BATCH-{product.id}-{days_ago}',
                        notes=f'Production batch completed',
                        recorded_by=user,
                    )
                    movement.recorded_at = movement_date
                    movement.save(update_fields=['recorded_at'])
                    movements_created += 1
                    
                elif day_mod < 8:
                    # Sale movements (reduce stock)
                    movement = StockMovement.objects.create(
                        product=product,
                        movement_type='sale',
                        quantity=-(10 + (days_ago % 30)),
                        reference_number=f'SALE-{product.id}-{days_ago}',
                        notes=f'Customer sale transaction',
                        recorded_by=user,
                    )
                    movement.recorded_at = movement_date
                    movement.save(update_fields=['recorded_at'])
                    movements_created += 1
                    
                elif day_mod < 11:
                    # Adjustment movements
                    movement = StockMovement.objects.create(
                        product=product,
                        movement_type='adjustment',
                        quantity=5 if days_ago % 2 == 0 else -5,
                        reference_number=f'ADJ-{product.id}-{days_ago}',
                        notes=f'Stock count adjustment',
                        recorded_by=user,
                    )
                    movement.recorded_at = movement_date
                    movement.save(update_fields=['recorded_at'])
                    movements_created += 1
                    
                elif day_mod < 13:
                    # Damage movements (reduce stock)
                    movement = StockMovement.objects.create(
                        product=product,
                        movement_type='damage',
                        quantity=-(2 + (days_ago % 5)),
                        reference_number=f'DMG-{product.id}-{days_ago}',
                        notes=f'Damaged during handling',
                        recorded_by=user,
                    )
                    movement.recorded_at = movement_date
                    movement.save(update_fields=['recorded_at'])
                    movements_created += 1
                    
                else:
                    # Return movements (add stock)
                    movement = StockMovement.objects.create(
                        product=product,
                        movement_type='return',
                        quantity=3 + (days_ago % 7),
                        reference_number=f'RET-{product.id}-{days_ago}',
                        notes=f'Customer return',
                        recorded_by=user,
                    )
                    movement.recorded_at = movement_date
                    movement.save(update_fields=['recorded_at'])
                    movements_created += 1

        total_movements = StockMovement.objects.count()
        self.stdout.write(
            self.style.SUCCESS(
                f'Successfully created {movements_created} stock movements. '
                f'Total movements in database: {total_movements}'
            )
        )
