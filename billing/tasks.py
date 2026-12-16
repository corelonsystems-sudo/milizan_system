from celery import shared_task
from django.utils import timezone
from datetime import date, timedelta
from django.db.models import Sum, Count
from .emails import send_daily_sales_report_email
from .models import Invoice, Payment
from sales.models import Sale
from inventory.models import Stock


@shared_task
def send_daily_sales_report():
    """
    Celery task to send daily sales and stock report at 10:00 PM
    """
    today = date.today()
    
    # Get today's sales
    daily_sales = Sale.objects.filter(
        sale_date__date=today
    ).select_related('customer').prefetch_related('items__product')
    
    # Calculate sales statistics
    total_sales_count = daily_sales.count()
    total_sales_amount = daily_sales.aggregate(
        total=Sum('total_amount')
    )['total'] or 0
    
    # Get today's invoices
    daily_invoices = Invoice.objects.filter(
        invoice_date__date=today
    ).select_related('sale__customer')
    
    total_invoices = daily_invoices.count()
    total_invoiced_amount = daily_invoices.aggregate(
        total=Sum('total_amount')
    )['total'] or 0
    
    # Get today's payments
    daily_payments = Payment.objects.filter(
        payment_date__date=today
    ).select_related('invoice__sale__customer')
    
    total_payments = daily_payments.count()
    total_payment_amount = daily_payments.aggregate(
        total=Sum('amount')
    )['total'] or 0
    
    # Get low stock items (below 20% of reorder level)
    low_stock_items = Stock.objects.filter(
        quantity__lte=20
    ).select_related('product')[:10]
    
    # Get out of stock items
    out_of_stock = Stock.objects.filter(
        quantity=0
    ).select_related('product')[:10]
    
    # Prepare report data
    report_data = {
        'date': today,
        'sales': {
            'count': total_sales_count,
            'amount': total_sales_amount,
            'list': daily_sales[:10],  # Top 10 sales
        },
        'invoices': {
            'count': total_invoices,
            'amount': total_invoiced_amount,
            'list': daily_invoices[:10],
        },
        'payments': {
            'count': total_payments,
            'amount': total_payment_amount,
            'list': daily_payments[:10],
        },
        'stock': {
            'low_stock': low_stock_items,
            'out_of_stock': out_of_stock,
        }
    }
    
    # Send email
    send_daily_sales_report_email(report_data)
    
    return f"Daily report sent for {today}"


@shared_task
def send_invoice_email_task(invoice_id):
    """Async task to send invoice email"""
    from .models import Invoice
    from .emails import send_invoice_email
    
    try:
        invoice = Invoice.objects.get(id=invoice_id)
        send_invoice_email(invoice)
        return f"Invoice email sent for {invoice.invoice_number}"
    except Invoice.DoesNotExist:
        return f"Invoice {invoice_id} not found"


@shared_task
def send_receipt_email_task(payment_id):
    """Async task to send receipt email"""
    from .models import Payment
    from .emails import send_receipt_email
    
    try:
        payment = Payment.objects.get(id=payment_id)
        send_receipt_email(payment)
        return f"Receipt email sent for {payment.payment_number}"
    except Payment.DoesNotExist:
        return f"Payment {payment_id} not found"


@shared_task
def send_sale_notification_task(sale_id):
    """Async task to send sale notification"""
    from sales.models import Sale
    from .emails import send_sale_notification
    
    try:
        sale = Sale.objects.get(id=sale_id)
        send_sale_notification(sale)
        return f"Sale notification sent for {sale.sale_number}"
    except Sale.DoesNotExist:
        return f"Sale {sale_id} not found"
