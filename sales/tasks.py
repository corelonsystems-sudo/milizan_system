"""
Celery tasks for the sales app
"""
import logging
from celery import shared_task
from django.db import transaction
from .models import Sale
from billing.models import Invoice
from billing.emails import send_sale_notification

logger = logging.getLogger(__name__)

@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def process_sale_after_commit(self, sale_id, is_async=True):
    """
    Process sale after the transaction is committed
    Handles invoice creation, notifications, and other post-sale operations
    
    Args:
        sale_id: ID of the sale to process
        is_async: If True, runs as a Celery task. If False, runs synchronously.
    """
    try:
        if is_async:
            # If running asynchronously, queue the task
            return _process_sale_task.delay(sale_id)
        # Otherwise run synchronously
        return _process_sale_impl(sale_id)
    except Exception as exc:
        # If we're in a Celery task, retry on failure
        if hasattr(process_sale_after_commit, 'retry'):
            raise self.retry(exc=exc)
        raise

@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def _process_sale_task(self, sale_id):
    """Wrapper task for Celery to handle retries"""
    try:
        return _process_sale_impl(sale_id)
    except Exception as e:
        logger.error(f"Error in process_sale_task: {str(e)}", exc_info=True)
        # Retry the task with exponential backoff
        raise self.retry(exc=e, countdown=60 * self.request.retries)

def _process_sale_impl(sale_id):
    """Actual implementation of the sale processing logic"""
    try:
        logger.info(f"Processing post-sale operations for sale {sale_id}")
        
        # Get the sale with related data
        try:
            sale = Sale.objects.select_related('customer', 'created_by').get(id=sale_id)
        except Sale.DoesNotExist:
            logger.error(f"Sale {sale_id} not found")
            return False
        
        # 1. Create invoice if it doesn't exist
        try:
            if not hasattr(sale, 'invoice'):
                from datetime import timedelta
                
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
                logger.info(f"Created invoice {invoice.invoice_number} for sale {sale.sale_number}")
            else:
                logger.info(f"Invoice {sale.invoice.invoice_number} already exists for sale {sale.sale_number}")
        except Exception as e:
            logger.error(f"Error creating invoice for sale {sale.sale_number}: {str(e)}", exc_info=True)
        
        # 2. Send notification email
        try:
            send_sale_notification(sale)
            logger.info(f"Sent notification for sale {sale.sale_number}")
        except Exception as e:
            logger.error(f"Error sending notification for sale {sale.sale_number}: {str(e)}", exc_info=True)
            
        # 3. Update sale status if needed
        if sale.status == 'pending':
            try:
                sale.status = 'confirmed'
                sale.save(update_fields=['status'])
                logger.info(f"Updated sale {sale.sale_number} status to 'confirmed'")
            except Exception as e:
                logger.error(f"Error updating sale status: {str(e)}", exc_info=True)
        
        return True
        
    except Exception as e:
        logger.error(f"Error in _process_sale_impl: {str(e)}", exc_info=True)
        raise  # Re-raise the exception to be handled by the caller


def send_sale_notification(sale):
    """
    Send notification about a new sale
    This is a synchronous version that can be called from views
    """
    try:
        # Check if we should send the notification
        if not hasattr(sale, 'customer') or not sale.customer.email:
            logger.warning(f"No email address for customer {sale.customer_id}")
            return False
            
        from django.core.mail import send_mail
        from django.conf import settings
        from django.template.loader import render_to_string
        from django.utils.html import strip_tags
        
        subject = f"New Sale #{sale.sale_number} - {sale.customer.name}"
        
        # Render HTML email
        html_message = render_to_string('sales/emails/sale_notification.html', {
            'sale': sale,
            'site_name': settings.SITE_NAME or 'Milizan System'
        })
        
        # Create plain text version
        plain_message = strip_tags(html_message)
        
        # Send email
        send_mail(
            subject=subject,
            message=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[sale.customer.email],
            html_message=html_message,
            fail_silently=False,
        )
        
        logger.info(f"Sent sale notification email for sale {sale.sale_number} to {sale.customer.email}")
        return True
        
    except Exception as e:
        logger.error(f"Error sending sale notification: {str(e)}", exc_info=True)
        return False
