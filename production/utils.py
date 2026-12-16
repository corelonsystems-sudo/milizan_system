from django.core.mail import send_mail
from django.db import transaction
from .models import Product
from django.conf import settings
from django.contrib.auth import get_user_model
import logging

logger = logging.getLogger(__name__)

User = get_user_model()


def send_low_stock_notification(product):
    """
    Send low stock notification to manager and director
    """
    try:
        # Get manager and director emails
        managers = User.objects.filter(groups__name='Manager', is_active=True)
        directors = User.objects.filter(groups__name='Director', is_active=True)
        
        recipient_emails = list(managers.values_list('email', flat=True)) + \
                          list(directors.values_list('email', flat=True))
        
        # Filter out empty emails
        recipient_emails = [email for email in recipient_emails if email]
        
        if not recipient_emails:
            logger.warning(f"No recipients found for low stock notification of {product.name}")
            return
        
        subject = f"⚠️ Low Stock Alert: {product.name}"
        
        message = f"""
        LOW STOCK ALERT
        
        Product: {product.name}
        Type: {product.get_product_type_display()}
        Current Stock: {product.current_stock} units
        Reserved Stock: {product.reserved_stock} units
        Available Stock: {product.available_stock} units
        Minimum Level: {product.minimum_stock_level} units
        Reorder Level: {product.reorder_level} units
        
        ⚠️ ATTENTION REQUIRED: Stock level has fallen below the minimum threshold!
        
        Action Required:
        - Review current production schedules
        - Plan for additional production batch
        - Check pending orders and adjust delivery timelines if necessary
        
        Please log in to the system to review and take appropriate action.
        
        ---
        Milizan Investments Management System
        """
        
        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            recipient_emails,
            fail_silently=False,
        )
        
        logger.info(f"Low stock notification sent for {product.name} to {len(recipient_emails)} recipients")
        
    except Exception as e:
        logger.error(f"Error sending low stock notification for {product.name}: {str(e)}")


def allocate_stock_from_batches(product, quantity_needed):
    """
    Allocate stock from available batches using FIFO (First In, First Out)
    Returns list of batch allocations: [(batch, quantity), ...]
    """
    from .models import ProductionBatch
    
    allocations = []
    remaining = quantity_needed
    
    # Get available batches (completed, with available quantity) ordered by production date
    available_batches = ProductionBatch.objects.filter(
        product=product,
        status='completed'
    ).order_by('production_date')
    
    for batch in available_batches:
        if remaining <= 0:
            break
        
        available = batch.quantity_available
        if available > 0:
            allocated = min(available, remaining)
            allocations.append((batch, allocated))
            remaining -= allocated
    
    if remaining > 0:
        raise ValueError(f"Insufficient stock. Need {quantity_needed}, only {quantity_needed - remaining} available")
    
    return allocations


def deduct_stock_for_sale(sale):
    from inventory.models import StockMovement
    from .models import Product, ProductionBatch

    for item in sale.items.order_by('product_id', 'pk'):
        product = Product.objects.select_for_update().get(pk=item.product_id)
        if not 0 < item.quantity <= product.available_stock:
            raise ValueError(f'Insufficient available stock for {product.name}')
        batches = ProductionBatch.objects.select_for_update().filter(product=product, status='completed')
        if item.batch_id:
            batches = batches.filter(pk=item.batch_id)
        remaining = item.quantity
        for batch in batches.order_by('production_date', 'pk'):
            units = min(remaining, max(0, batch.quantity_available))
            if units:
                batch.quantity_sold += units
                batch.save(update_fields=['quantity_sold'])
                StockMovement.objects.create(product=product, batch=batch, sale_item=item, movement_type='sale',
                                             quantity=-units, reference_number=sale.sale_number, recorded_by=sale.created_by)
                remaining -= units
            if not remaining:
                break
        if remaining:
            if item.batch_id:
                raise ValueError('Selected batch does not have enough available units.')
            StockMovement.objects.create(product=product, sale_item=item, movement_type='sale', quantity=-remaining,
                                         reference_number=sale.sale_number, recorded_by=sale.created_by)
        product.current_stock -= item.quantity
        product.save(update_fields=['current_stock'])
        if product.is_low_stock:
            transaction.on_commit(lambda p=product: send_low_stock_notification(p), robust=True)


def return_stock_for_sale(sale):
    from inventory.models import StockMovement
    from .models import Product, ProductionBatch

    for item in sale.items.order_by('product_id', 'pk'):
        product = Product.objects.select_for_update().get(pk=item.product_id)
        allocations = list(StockMovement.objects.filter(sale_item=item, movement_type='sale').values_list('batch_id', 'quantity'))
        if sum(-qty for _, qty in allocations) != item.quantity:
            raise ValueError('This delivery has no matching allocation ledger. Reconcile it before cancellation.')
        for batch_id, quantity in allocations:
            if batch_id:
                batch = ProductionBatch.objects.select_for_update().get(pk=batch_id)
                if batch.quantity_sold < -quantity:
                    raise ValueError('Batch sold balance does not match the delivery ledger.')
                batch.quantity_sold += quantity
                batch.save(update_fields=['quantity_sold'])
            StockMovement.objects.create(product=product, sale_item=item, batch_id=batch_id, movement_type='return',
                                         quantity=-quantity, reference_number=sale.sale_number, recorded_by=sale.created_by)
        product.current_stock += item.quantity
        product.save(update_fields=['current_stock'])


def reserve_stock_for_sale(sale):
    """
    Reserve stock for pending orders
    """
    for item in sale.items.order_by('product_id', 'pk'):
        product = Product.objects.select_for_update().get(pk=item.product_id)
        quantity = item.quantity
        
        # Check if enough stock is available to reserve
        if product.available_stock < quantity:
            raise ValueError(
                f"Insufficient stock to reserve for {product.name}. "
                f"Available: {product.available_stock}, Required: {quantity}"
            )
        
        # Reserve the stock
        product.reserved_stock += quantity
        product.save(update_fields=['reserved_stock'])
        
        logger.info(f"Reserved {quantity} units of {product.name} for sale {sale.sale_number}")


def release_reserved_stock(sale):
    """
    Release reserved stock when sale is cancelled
    """
    for item in sale.items.order_by('product_id', 'pk'):
        product = Product.objects.select_for_update().get(pk=item.product_id)
        quantity = item.quantity
        
        # Release the reservation
        if product.reserved_stock < quantity:
            raise ValueError('Reservation balance requires reconciliation.')
        product.reserved_stock -= quantity
        product.save(update_fields=['reserved_stock'])
        
        logger.info(f"Released {quantity} units of {product.name} from sale {sale.sale_number}")
