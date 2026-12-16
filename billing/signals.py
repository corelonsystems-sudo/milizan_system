from django.db.models.signals import post_save, post_delete
from django.db.models import Sum
from django.dispatch import receiver
from django.db import transaction
from .models import Invoice, Payment
from sales.models import Sale
import logging

logger = logging.getLogger(__name__)

# Try to import Celery tasks, fall back to direct email sending if not available
try:
    from .tasks import send_invoice_email_task, send_receipt_email_task, send_sale_notification_task
    CELERY_AVAILABLE = True
except ImportError:
    CELERY_AVAILABLE = False
    logger.warning("Celery not available, email notifications will not be sent")


@receiver(post_save, sender=Sale)
def sale_created_handler(sender, instance, created, **kwargs):
    """
    Automatically create invoice and queue notification email AFTER sale is saved
    Uses transaction.on_commit() to ensure sale is recorded first
    """
    if created:
        # Create invoice automatically
        def create_invoice_and_notify():
            try:
                from datetime import date, timedelta
                import traceback
                
                # Double check if sale exists in database
                try:
                    sale = Sale.objects.get(id=instance.id)
                except Sale.DoesNotExist:
                    logger.error(f"Sale {instance.sale_number} not found in database")
                    return
                
                # Check if invoice already exists
                if hasattr(sale, 'invoice'):
                    logger.info(f"Invoice already exists for sale {sale.sale_number} - {sale.invoice.invoice_number}")
                    return
                
                logger.info(f"Creating invoice for sale {sale.sale_number}...")
                
                # Ensure we have all required data
                if not hasattr(sale, 'subtotal') or sale.subtotal is None:
                    sale.calculate_totals()
                
                # Create invoice for this sale
                invoice = Invoice.objects.create(
                    sale=sale,
                    invoice_date=sale.sale_date,
                    due_date=sale.sale_date + timedelta(days=30),  # 30 days payment term
                    status='draft',
                    subtotal=sale.subtotal,
                    tax_amount=sale.tax_amount,
                    total_amount=sale.total_amount,
                    created_by=sale.created_by
                )
                
                logger.info(f"Successfully created invoice {invoice.invoice_number} for sale {sale.sale_number}")
                
                # Update sale status to 'confirmed' if it's 'pending'
                if sale.status == 'pending':
                    sale.status = 'confirmed'
                    sale.save(update_fields=['status'])
                    logger.info(f"Updated sale {sale.sale_number} status to 'confirmed'")
                
                # Queue sale notification email if Celery is available
                if CELERY_AVAILABLE:
                    try:
                        send_sale_notification_task.delay(sale.id)
                        logger.info(f"Queued notification email for sale {sale.sale_number}")
                    except Exception as e:
                        logger.error(f"Failed to queue sale notification: {e}")
                        logger.error(traceback.format_exc())
                        
            except Exception as e:
                logger.error(f"Failed to auto-create invoice for sale {instance.sale_number if hasattr(instance, 'sale_number') else 'unknown'}: {e}")
                logger.error(traceback.format_exc())
        
        # Execute after transaction commits to ensure sale is fully saved
        transaction.on_commit(create_invoice_and_notify)


@receiver(post_save, sender=Invoice)
def invoice_created_handler(sender, instance, created, **kwargs):
    """
    Send invoice email to customer when invoice is created
    """
    def notify():
        if CELERY_AVAILABLE:
            # Send async email with PDF attachment
            try:
                send_invoice_email_task.delay(instance.id)
            except Exception as e:
                logger.error(f"Failed to queue invoice email: {e}")
                # Fall back to direct sending
                from .emails import send_invoice_email
                send_invoice_email(instance)
        else:
            # Send email directly
            from .emails import send_invoice_email
            send_invoice_email(instance)

    if created:
        transaction.on_commit(notify, robust=True)


@receiver(post_delete, sender=Payment)
def recalculate_after_removal(sender, instance, **kwargs):
    invoice = Invoice.objects.select_for_update().filter(pk=instance.invoice_id).first()
    if invoice:
        invoice.amount_paid = invoice.payments.aggregate(total=Sum('amount'))['total'] or 0
        invoice.update_payment_status()

@receiver(post_save, sender=Payment)
def payment_created_handler(sender, instance, created, **kwargs):
    """
    Send receipt email to customer when payment is received
    """
    def notify():
        if CELERY_AVAILABLE:
            # Send async receipt email
            try:
                send_receipt_email_task.delay(instance.id)
            except Exception as e:
                logger.error(f"Failed to queue receipt email: {e}")
                # Fall back to direct sending
                from .emails import send_receipt_email
                send_receipt_email(instance)
        else:
            # Send email directly
            from .emails import send_receipt_email
            send_receipt_email(instance)

    if created:
        transaction.on_commit(notify, robust=True)
