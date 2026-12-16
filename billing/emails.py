from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.conf import settings
from django.utils.html import strip_tags
from django.contrib.auth import get_user_model
import logging
import os
from io import BytesIO

logger = logging.getLogger(__name__)

# Try to import PDF generation library
try:
    from xhtml2pdf import pisa
    PDF_AVAILABLE = True
except ImportError:
    PDF_AVAILABLE = False
    logger.warning("xhtml2pdf not available, PDFs will not be attached to emails")


def get_users_emails_by_role(roles):
    """Get email addresses for users with specific roles"""
    try:
        User = get_user_model()
        emails = list(User.objects.filter(
            role__in=roles, 
            is_active=True
        ).exclude(email='').values_list('email', flat=True))
        return list(set(emails))
    except Exception as e:
        logger.error(f"Error fetching system emails: {e}")
        return []


def generate_invoice_pdf(invoice):
    """
    Generate a PDF invoice from the template
    """
    if not PDF_AVAILABLE:
        logger.warning("PDF generation not available - xhtml2pdf not installed")
        return None
        
    try:
        # Ensure we have all required data
        if not hasattr(invoice, 'sale') or not hasattr(invoice.sale, 'customer'):
            logger.error(f"Invoice {invoice.id} is missing sale or customer data")
            return None

        # Prepare context with all required data
        context = {
            'invoice': invoice,
            'customer': invoice.sale.customer,
            'items': getattr(invoice.sale, 'items', []).all(),
            'payments': getattr(invoice, 'payments', []).all(),
            'site_name': 'Milizan Investments',
            'site_url': 'https://milizan.com',
        }
        
        # Add calculated fields to context
        context.update({
            'total_quantity': sum(item.quantity for item in context['items']),
            'subtotal': sum(item.total_price for item in context['items']),
            'tax_amount': getattr(invoice, 'tax_amount', 0),
            'total_amount': getattr(invoice, 'total_amount', 0),
            'amount_paid': getattr(invoice, 'amount_paid', 0),
            'balance_due': getattr(invoice, 'balance_due', 0),
        })
        
        # Render the HTML template
        html_string = render_to_string('billing/invoice_pdf_template.html', context)
        
        # Create a BytesIO buffer for the PDF
        pdf_buffer = BytesIO()
        
        # Convert HTML to PDF with additional options
        pisa_status = pisa.CreatePDF(
            html_string,
            dest=pdf_buffer,
            encoding='UTF-8',
            link_callback=None
        )
        
        # Check if PDF generation was successful
        if pisa_status.err:
            logger.error(f"PDF generation failed: {pisa_status.err}")
            return None
                
        # Get the PDF content
        pdf_content = pdf_buffer.getvalue()
        pdf_buffer.close()
        
        if not pdf_content:
            logger.error("Generated PDF is empty")
            return None
            
        logger.info(f"PDF generated successfully for invoice {invoice.invoice_number}, size: {len(pdf_content)} bytes")
        return pdf_content
        
    except Exception as e:
        logger.error(f"Error generating PDF: {str(e)}", exc_info=True)
        return None


def send_invoice_email(invoice, recipient_email=None):
    """Send invoice email to customer"""
    try:
        if not recipient_email:
            recipient_email = invoice.sale.customer.email
        
        if not recipient_email:
            logger.warning(f"No email address for customer {invoice.sale.customer.name}")
            return False
        
        subject = f'Invoice {invoice.invoice_number} - Milizan Investments'
        
        # Prepare context with all required data
        context = {
            'invoice': invoice,
            'customer': invoice.sale.customer,
            'site_name': 'Milizan Investments',
            'site_url': 'https://milizan.com',
        }
        
        # Try to render the main template first
        try:
            html_content = render_to_string('billing/emails/invoice_email.html', context)
            logger.info(f"Rendered HTML content length: {len(html_content) if html_content else 0} chars")
            
            # If content is empty or too short, use test template
            if not html_content or len(html_content.strip()) < 10:
                logger.error("Main template rendered empty or too short, using test template")
                html_content = render_to_string('billing/emails/test_email.html', context)
                
        except Exception as e:
            logger.error(f"Error rendering main template: {str(e)}")
            logger.info("Falling back to test template")
            try:
                html_content = render_to_string('billing/emails/test_email.html', context)
            except Exception as test_e:
                logger.error(f"Error rendering test template: {str(test_e)}")
                # Last resort - use a simple string
                html_content = "<h1>Invoice Details</h1><p>Please find your invoice attached.</p>"
                html_content += f"<p>Invoice Number: {invoice.invoice_number}</p>"
                html_content += f"<p>Amount: {invoice.total_amount}</p>"
        
        # Render Text email (fallback)
        try:
            text_content = render_to_string('billing/emails/invoice_email.txt', {
                'invoice': invoice,
                'customer': invoice.sale.customer,
            })
        except Exception:
            # Fallback if text template is missing
            text_content = strip_tags(html_content)
        
        # Prepare CC list from system managers
        cc_list = get_users_emails_by_role(['manager'])
        
        # Create email with proper headers for HTML content
        email = EmailMultiAlternatives(
            subject=subject,
            body=text_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient_email],
            cc=cc_list,
            headers={
                'Content-Type': 'text/html',
                'X-Priority': '1',
            }
        )
        
        # Attach HTML content as alternative
        email.attach_alternative(html_content, "text/html")
        
        # Generate and attach PDF
        pdf_content = generate_invoice_pdf(invoice)
        if pdf_content:
            email.attach(
                f'invoice_{invoice.invoice_number}.pdf',
                pdf_content,
                'application/pdf'
            )
        
        # Set extra headers to ensure HTML is displayed properly
        email.mixed_subtype = 'related'
        email.content_subtype = 'html'
        
        # Send the email
        email.send(fail_silently=False)
        logger.info(f"Invoice email sent successfully to {recipient_email}")
        return True
    except Exception as e:
        logger.error(f"Error sending invoice email: {e}", exc_info=True)
        return False


def send_receipt_email(payment, recipient_email=None):
    """Send payment receipt email to customer"""
    try:
        if not recipient_email:
            recipient_email = payment.invoice.sale.customer.email
        
        if not recipient_email:
            logger.warning(f"No email address for customer {payment.invoice.sale.customer.name}")
            return False
        
        subject = f'Payment Receipt - {payment.payment_number} - Milizan Investments'
        
        # Render HTML email
        html_content = render_to_string('billing/emails/receipt_email.html', {
            'payment': payment,
            'invoice': payment.invoice,
            'customer': payment.invoice.sale.customer,
        })
        
        # Render Text email
        try:
            text_content = render_to_string('billing/emails/receipt_email.txt', {
                'payment': payment,
                'invoice': payment.invoice,
                'customer': payment.invoice.sale.customer,
            })
        except Exception:
            text_content = strip_tags(html_content)
        
        # Prepare CC list from system managers
        cc_list = get_users_emails_by_role(['manager'])
        
        # Create email
        email = EmailMultiAlternatives(
            subject=subject,
            body=text_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient_email],
            cc=cc_list,
        )
        email.attach_alternative(html_content, "text/html")
        
        email.send()
        logger.info(f"Receipt email sent successfully to {recipient_email}")
        return True
    except Exception as e:
        logger.error(f"Error sending receipt email: {e}", exc_info=True)
        return False


def send_sale_notification(sale):
    """Send sale notification to manager and admin"""
    subject = f'New Sale Created - {sale.sale_number}'
    
    # Render HTML email
    html_content = render_to_string('billing/emails/sale_notification.html', {
        'sale': sale,
        'customer': sale.customer,
    })
    text_content = strip_tags(html_content)
    
    # Get recipients from system (managers and admins)
    recipients = get_users_emails_by_role(['manager', 'admin'])
    
    if not recipients:
        logger.warning("No managers or admins found to send sale notification to")
        return False

    # Create email
    email = EmailMultiAlternatives(
        subject=subject,
        body=text_content,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=recipients,
    )
    email.attach_alternative(html_content, "text/html")
    
    try:
        email.send()
        return True
    except Exception as e:
        print(f"Error sending sale notification: {e}")
        return False


def send_daily_sales_report_email(report_data):
    """Send daily sales and stock report to manager and admin"""
    from datetime import date
    
    subject = f'Daily Sales Report - {date.today().strftime("%B %d, %Y")}'
    
    # Render HTML email
    html_content = render_to_string('billing/emails/daily_report.html', report_data)
    text_content = strip_tags(html_content)
    
    # Get recipients from system (managers and admins)
    recipients = get_users_emails_by_role(['manager', 'admin'])
    
    if not recipients:
        logger.warning("No managers or admins found to send daily report to")
        return False

    # Create email
    email = EmailMultiAlternatives(
        subject=subject,
        body=text_content,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=recipients,
    )
    email.attach_alternative(html_content, "text/html")
    
    try:
        email.send()
        return True
    except Exception as e:
        print(f"Error sending daily report: {e}")
        return False
