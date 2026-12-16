# Invoice Email Sending Guide

## Overview
The billing system now supports sending invoices via email with comprehensive invoice information including PDF attachments.

## Invoice Email Information Included

When an invoice email is sent, it contains:

### Invoice Details
- **Invoice Number**: Unique invoice identifier
- **Invoice Date**: Date the invoice was created
- **Due Date**: Payment due date
- **Status**: Current invoice status (draft, sent, paid, partially_paid, overdue, cancelled)

### Financial Information
- **Subtotal**: Total before tax
- **Tax Amount**: Calculated tax
- **Total Amount**: Final amount due
- **Amount Paid**: Total payments received
- **Balance Due**: Remaining amount to be paid

### Customer Information
- **Customer Name**: From the associated sale
- **Customer Email**: Recipient email address
- **Customer Details**: Full customer information from the sale

### Sale Items
- **Product Details**: All items from the sale
- **Quantities**: Item quantities
- **Prices**: Individual item prices

### Additional Features
- **PDF Attachment**: Professional invoice PDF (if xhtml2pdf is installed)
- **HTML Email**: Formatted email template
- **Plain Text Fallback**: For email clients that don't support HTML
- **CC to Manager**: Automatic copy to manager email

## How to Send Invoice Emails

### Method 1: Django Admin Panel

1. **Single Invoice**:
   - Go to the Invoice admin page
   - Click the "Send Email" button next to the invoice
   - The email will be sent to the customer's email address

2. **Multiple Invoices (Bulk Action)**:
   - Go to the Invoice admin list
   - Select multiple invoices using checkboxes
   - Choose "Send invoice emails to customers" from the Actions dropdown
   - Click "Go"
   - Success/failure messages will be displayed

### Method 2: Web Interface

1. **From Invoice Detail Page**:
   ```
   URL: /billing/invoices/<invoice_id>/send-email/
   ```
   - Navigate to the invoice detail page
   - Click "Send Email" button
   - Optionally specify a different recipient email
   - Submit the form

2. **Direct POST Request**:
   ```python
   # In your view or form
   from django.shortcuts import redirect
   from django.urls import reverse
   
   return redirect('billing:invoice_send_email', pk=invoice.id)
   ```

### Method 3: AJAX Request

```javascript
// Send invoice email via AJAX
fetch(`/billing/ajax/invoice/${invoiceId}/send-email/`, {
    method: 'POST',
    headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrfToken
    },
    body: JSON.stringify({
        recipient_email: 'custom@email.com'  // Optional
    })
})
.then(response => response.json())
.then(data => {
    if (data.success) {
        console.log('Invoice sent successfully');
    }
});
```

### Method 4: Python Code

```python
from billing.models import Invoice
from billing.emails import send_invoice_email

# Get the invoice
invoice = Invoice.objects.get(pk=1)

# Send to customer's email
send_invoice_email(invoice)

# Or send to a specific email
send_invoice_email(invoice, recipient_email='custom@email.com')
```

## Automatic Status Update

When an invoice email is sent:
- If the invoice status is 'draft', it will automatically be updated to 'sent'
- This helps track which invoices have been sent to customers

## Email Configuration

Make sure these settings are configured in your Django settings:

```python
# Email settings
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'smtp.gmail.com'  # Your SMTP host
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = 'your-email@gmail.com'
EMAIL_HOST_PASSWORD = 'your-app-password'
DEFAULT_FROM_EMAIL = 'Milizan Investments <noreply@milizan.com>'
MANAGER_EMAIL = 'manager@milizan.com'
```

## PDF Attachment

To enable PDF attachments, install xhtml2pdf:

```bash
pip install xhtml2pdf
```

The PDF will be automatically generated and attached to the email using the template:
`billing/templates/billing/invoice_print.html`

## Email Templates

The invoice email uses the template:
`billing/templates/billing/emails/invoice_email.html`

You can customize this template to change the email content and styling.

## Receipt Emails

Similar functionality exists for sending payment receipts:

### Admin Panel
- Select payments and use "Send receipt emails to customers" action

### Web Interface
```
URL: /billing/payments/<payment_id>/send-receipt/
```

### Python Code
```python
from billing.emails import send_receipt_email

send_receipt_email(payment)
send_receipt_email(payment, recipient_email='custom@email.com')
```

## Troubleshooting

### Email Not Sending
1. Check email configuration in settings
2. Verify customer has an email address
3. Check logs for error messages
4. Ensure email service is properly configured

### PDF Not Attaching
1. Install xhtml2pdf: `pip install xhtml2pdf`
2. Check invoice_print.html template exists
3. Review logs for PDF generation errors

### Status Not Updating
- Ensure the invoice status is 'draft' before sending
- Check that the save() method is being called

## Logging

All email operations are logged. Check your logs for:
- Successful sends: `Invoice email sent successfully to {email}`
- Failures: `Error sending invoice email: {error}`
- PDF issues: `PDF not attached - PDF generation not available`
