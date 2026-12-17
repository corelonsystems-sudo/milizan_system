"""Email functionality for sales module (quotations)."""
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags
import logging

logger = logging.getLogger(__name__)


def send_quotation_email(quotation, recipient_email=None):
    """Send quotation email to customer"""
    try:
        if not recipient_email:
            recipient_email = quotation.customer.email

        if not recipient_email:
            logger.warning(f"No email address for customer {quotation.customer.name}")
            return False

        subject = f'Quotation {quotation.quotation_number} - Milizan Investments'

        context = {
            'quotation': quotation,
            'customer': quotation.customer,
            'items': quotation.items.select_related('product').all(),
            'site_name': 'Milizan Investments',
        }

        html_content = render_to_string('sales/emails/quotation_email.html', context)
        text_content = strip_tags(html_content)

        email = EmailMultiAlternatives(
            subject=subject,
            body=text_content,
            to=[recipient_email],
        )
        email.attach_alternative(html_content, "text/html")
        email.send(fail_silently=False)

        logger.info(f"Quotation {quotation.quotation_number} sent to {recipient_email}")
        return True

    except Exception as e:
        logger.error(f"Error sending quotation email: {str(e)}", exc_info=True)
        return False
