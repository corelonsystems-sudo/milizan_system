from django.contrib import admin
from django.db import transaction
from django.contrib import messages
from django.utils.html import format_html
from django.urls import reverse, path
from django.shortcuts import redirect
from django.http import HttpResponseRedirect
from .models import Invoice, Payment, Receipt, TaxReport
from .emails import send_invoice_email, send_receipt_email


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ['invoice_number', 'sale', 'customer_email_status', 'invoice_date', 'due_date', 'status', 'total_amount', 'balance_due', 'email_actions']
    list_filter = ['status', 'invoice_date']
    search_fields = ['invoice_number', 'sale__sale_number', 'sale__customer__name']
    date_hierarchy = 'invoice_date'
    actions = ['send_invoice_emails']
    
    def customer_email_status(self, obj):
        """Show if customer has email"""
        if obj.sale.customer.email:
            return format_html(
                '<span style="color: green;">✓ {}</span>',
                obj.sale.customer.email
            )
        return format_html('<span style="color: red;">✗ No email</span>')
    customer_email_status.short_description = 'Customer Email'
    
    def email_actions(self, obj):
        """Display email action button"""
        url = reverse('admin:billing_invoice_send_email', args=[obj.pk])
        return format_html(
            '<a class="button" href="{}">📧 Send Email</a>',
            url
        )
    email_actions.short_description = 'Actions'
    
    def get_urls(self):
        """Add custom admin URLs"""
        urls = super().get_urls()
        custom_urls = [
            path(
                '<int:invoice_id>/send-email/',
                self.admin_site.admin_view(self.send_email_view),
                name='billing_invoice_send_email',
            ),
        ]
        return custom_urls + urls
    
    def send_email_view(self, request, invoice_id):
        """Custom admin view to send invoice email"""
        try:
            invoice = Invoice.objects.get(pk=invoice_id)
            
            # Check if customer has email
            if not invoice.sale.customer.email:
                self.message_user(
                    request,
                    f'Cannot send invoice {invoice.invoice_number}: Customer {invoice.sale.customer.name} has no email address. Please add an email in the customer record.',
                    messages.ERROR
                )
                return HttpResponseRedirect(reverse('admin:billing_invoice_changelist'))
            
            if send_invoice_email(invoice):
                self.message_user(
                    request,
                    f'✅ Invoice {invoice.invoice_number} sent successfully to {invoice.sale.customer.email}',
                    messages.SUCCESS
                )
                # Update status if draft
                if invoice.status == 'draft':
                    invoice.status = 'sent'
                    invoice.save()
            else:
                self.message_user(
                    request,
                    f'❌ Failed to send invoice {invoice.invoice_number}. Check logs for details.',
                    messages.ERROR
                )
        except Invoice.DoesNotExist:
            self.message_user(
                request,
                f'Invoice with ID {invoice_id} not found.',
                messages.ERROR
            )
        except Exception as e:
            self.message_user(
                request,
                f'Error sending invoice: {str(e)}',
                messages.ERROR
            )
        
        # Redirect back to invoice list
        return HttpResponseRedirect(reverse('admin:billing_invoice_changelist'))
    
    def send_invoice_emails(self, request, queryset):
        """Admin action to send invoice emails"""
        sent_count = 0
        failed_count = 0
        
        for invoice in queryset:
            if send_invoice_email(invoice):
                sent_count += 1
            else:
                failed_count += 1
        
        if sent_count > 0:
            self.message_user(
                request,
                f'Successfully sent {sent_count} invoice email(s).',
                messages.SUCCESS
            )
        if failed_count > 0:
            self.message_user(
                request,
                f'Failed to send {failed_count} invoice email(s).',
                messages.ERROR
            )
    send_invoice_emails.short_description = 'Send invoice emails to customers'


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ['payment_number', 'invoice', 'payment_date', 'amount', 'payment_method', 'received_by']
    list_filter = ['payment_method', 'payment_date']
    search_fields = ['payment_number', 'invoice__invoice_number', 'reference_number']
    date_hierarchy = 'payment_date'
    actions = ['send_receipt_emails']
    
    def send_receipt_emails(self, request, queryset):
        """Admin action to send receipt emails"""
        sent_count = 0
        failed_count = 0
        
        for payment in queryset:
            if send_receipt_email(payment):
                sent_count += 1
            else:
                failed_count += 1
        
        if sent_count > 0:
            self.message_user(
                request,
                f'Successfully sent {sent_count} receipt email(s).',
                messages.SUCCESS
            )
        if failed_count > 0:
            self.message_user(
                request,
                f'Failed to send {failed_count} receipt email(s).',
                messages.ERROR
            )
    send_receipt_emails.short_description = 'Send receipt emails to customers'


@admin.register(Receipt)
class ReceiptAdmin(admin.ModelAdmin):
    list_display = ['receipt_number', 'payment', 'receipt_date', 'issued_by']
    list_filter = ['receipt_date']
    search_fields = ['receipt_number', 'payment__payment_number']
    date_hierarchy = 'receipt_date'


@admin.register(TaxReport)
class TaxReportAdmin(admin.ModelAdmin):
    list_display = ['report_number', 'period_type', 'start_date', 'end_date', 'total_sales', 'total_tax', 'status', 'generated_by']
    list_filter = ['period_type', 'status', 'start_date', 'end_date']
    search_fields = ['report_number']
    date_hierarchy = 'end_date'
    readonly_fields = ['generated_by', 'generated_at']
