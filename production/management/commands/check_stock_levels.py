from django.core.management.base import BaseCommand
from django.db.models import F
from production.models import Product
from production.utils import send_low_stock_notification


class Command(BaseCommand):
    help = 'Check stock levels and send notifications for low stock items'

    def handle(self, *args, **options):
        self.stdout.write('Checking stock levels...')
        
        # Get all active products with low stock
        low_stock_products = Product.objects.filter(
            is_active=True,
            current_stock__lte=F('minimum_stock_level')
        )
        
        if not low_stock_products.exists():
            self.stdout.write(self.style.SUCCESS('All products have adequate stock levels'))
            return
        
        self.stdout.write(f'Found {low_stock_products.count()} products with low stock:')
        
        for product in low_stock_products:
            self.stdout.write(
                f'  - {product.name}: {product.current_stock} units '
                f'(Min: {product.minimum_stock_level})'
            )
            
            # Send notification
            try:
                send_low_stock_notification(product)
                self.stdout.write(self.style.SUCCESS(f'    ✓ Notification sent'))
            except Exception as e:
                self.stdout.write(self.style.ERROR(f'    ✗ Failed to send notification: {str(e)}'))
        
        self.stdout.write(self.style.SUCCESS(f'\nCompleted stock level check'))
