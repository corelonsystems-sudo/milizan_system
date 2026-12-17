from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.conf import settings
from sales.models import Sale
from decimal import Decimal


class Invoice(models.Model):
    """Invoice model"""
    
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('sent', 'Sent'),
        ('paid', 'Paid'),
        ('partially_paid', 'Partially Paid'),
        ('overdue', 'Overdue'),
        ('cancelled', 'Cancelled'),
    ]
    
    invoice_number = models.CharField(max_length=50, unique=True, blank=True)
    sale = models.OneToOneField(Sale, on_delete=models.CASCADE, related_name='invoice')
    invoice_date = models.DateField()
    due_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-invoice_date']
    
    def __str__(self):
        return f"{self.invoice_number} - {self.sale.customer.name}"
    
    def save(self, *args, **kwargs):
        """Auto-generate invoice number if not provided"""
        if not self.invoice_number:
            self.invoice_number = self.generate_invoice_number()
        super().save(*args, **kwargs)
    
    @staticmethod
    def generate_invoice_number():
        """Generate unique invoice number in format INV-YYYY-XXXX"""
        from datetime import date
        year = date.today().year
        
        # Get the last invoice for this year
        last_invoice = Invoice.objects.filter(
            invoice_number__startswith=f'INV-{year}-'
        ).order_by('-invoice_number').first()
        
        if last_invoice:
            # Extract the sequence number and increment
            last_sequence = int(last_invoice.invoice_number.split('-')[-1])
            new_sequence = last_sequence + 1
        else:
            # First invoice of the year
            new_sequence = 1
        
        return f'INV-{year}-{new_sequence:04d}'
    
    @property
    def balance_due(self):
        return self.total_amount - self.amount_paid
    
    @property
    def is_fully_paid(self):
        return self.amount_paid >= self.total_amount

    @property
    def is_overdue(self):
        """Invoice is unpaid/partially paid and past its due date"""
        from django.utils import timezone
        return self.balance_due > 0 and self.due_date < timezone.now().date()
    
    def update_payment_status(self):
        """Update invoice status based on payments"""
        if self.amount_paid >= self.total_amount:
            self.status = 'paid'
        elif self.amount_paid > 0:
            self.status = 'partially_paid'
        elif self.status in ('paid', 'partially_paid'):
            self.status = 'sent'
        self.save()


class Payment(models.Model):
    """Payment records"""
    
    PAYMENT_METHOD_CHOICES = [
        ('cash', 'Cash'),
        ('bank_transfer', 'Bank Transfer'),
        ('mobile_money', 'Mobile Money'),
        ('cheque', 'Cheque'),
        ('card', 'Card'),
    ]
    
    payment_number = models.CharField(max_length=50, unique=True)
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='payments')
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES)
    reference_number = models.CharField(max_length=100, blank=True, help_text="Transaction reference, cheque number, etc.")
    notes = models.TextField(blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-payment_date']
    
    def __str__(self):
        return f"{self.payment_number} - UGX {self.amount}"
    
    @transaction.atomic
    def save(self, *args, **kwargs):
        invoice = Invoice.objects.select_for_update().get(pk=self.invoice_id)
        if invoice.status == 'cancelled':
            raise ValidationError('Cannot post a payment to a cancelled invoice.')
        if self.pk and Payment.objects.filter(pk=self.pk).exclude(invoice=invoice).exists():
            raise ValidationError('A posted payment cannot be moved to another invoice.')
        self.amount = self._meta.get_field('amount').clean(self.amount, self)
        other_paid = invoice.payments.exclude(pk=self.pk).aggregate(total=models.Sum('amount'))['total'] or Decimal(0)
        if not 0 < self.amount <= invoice.total_amount - other_paid:
            raise ValidationError('Payment must be positive and cannot exceed the outstanding balance.')
        self._meta.get_field('payment_method').clean(self.payment_method, self)
        if not self.payment_number:
            self.payment_number = self.generate_payment_number()
        
        super().save(*args, **kwargs)
        # Update invoice amount paid
        invoice.amount_paid = other_paid + self.amount
        invoice.update_payment_status()
        Receipt.objects.get_or_create(payment=self, defaults={
            'receipt_number': f'REC-{self.payment_number}', 'receipt_date': self.payment_date,
            'issued_by': self.received_by,
        })
    
    @staticmethod
    def generate_payment_number():
        """Generate unique payment number in format PAY-YYYY-XXXX"""
        from datetime import date
        year = date.today().year
        
        # Get the last payment for this year
        last_payment = Payment.objects.filter(
            payment_number__startswith=f'PAY-{year}-'
        ).order_by('-payment_number').first()
        
        if last_payment:
            # Extract the sequence number and increment
            last_sequence = int(last_payment.payment_number.split('-')[-1])
            new_sequence = last_sequence + 1
        else:
            # First payment of the year
            new_sequence = 1
        
        return f'PAY-{year}-{new_sequence:04d}'


class Receipt(models.Model):
    """Payment receipts"""
    
    receipt_number = models.CharField(max_length=50, unique=True)
    payment = models.OneToOneField(Payment, on_delete=models.CASCADE, related_name='receipt')
    receipt_date = models.DateField()
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-receipt_date']
    
    def __str__(self):
        return f"{self.receipt_number} - {self.payment.invoice.sale.customer.name}"


class TaxReport(models.Model):
    """Tax reporting"""
    
    PERIOD_TYPE_CHOICES = [
        ('monthly', 'Monthly'),
        ('quarterly', 'Quarterly'),
        ('annual', 'Annual'),
    ]
    
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('approved', 'Approved'),
    ]
    
    report_number = models.CharField(max_length=50, unique=True)
    period_type = models.CharField(max_length=20, choices=PERIOD_TYPE_CHOICES, default='monthly')
    start_date = models.DateField()
    end_date = models.DateField()
    
    # Sales/Revenue figures
    total_sales = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    taxable_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    
    # Expense figures
    total_expenses = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Total expenses for the period")
    deductible_expenses = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Tax-deductible expenses")
    
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    generated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    generated_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)
    
    class Meta:
        ordering = ['-end_date']
    
    def __str__(self):
        return f"Tax Report {self.report_number} ({self.start_date} to {self.end_date})"
    
    @property
    def operating_result(self):
        """Sales minus total expenses"""
        return self.taxable_amount - self.total_expenses
    
    @property
    def taxable_income(self):
        """Sales minus deductible expenses"""
        return self.taxable_amount - self.deductible_expenses
    
    @property
    def profit_margin(self):
        """Profit margin percentage"""
        if self.taxable_amount > 0:
            return (self.operating_result / self.taxable_amount) * 100
        return 0

    def estimated_cogs(self):
        """Estimated cost of goods sold for delivered sales in the period.

        Uses each product's current production_cost as a proxy; this is an
        estimate, not ledger-accurate costing.
        """
        from django.db.models import Sum, F, DecimalField
        from django.db.models.functions import Coalesce
        from sales.models import SaleItem

        result = SaleItem.objects.filter(
            sale__status='delivered',
            sale__sale_date__gte=self.start_date,
            sale__sale_date__lte=self.end_date,
        ).annotate(
            line_cost=F('quantity') * F('product__production_cost')
        ).aggregate(total=Coalesce(Sum('line_cost'), Decimal('0'), output_field=DecimalField(max_digits=14, decimal_places=2)))
        return result['total']

    @property
    def gross_profit_estimate(self):
        """Taxable sales minus estimated COGS (excludes operating expenses)."""
        return self.taxable_amount - self.estimated_cogs()

    @property
    def gross_margin_estimate(self):
        if self.taxable_amount > 0:
            return (self.gross_profit_estimate / self.taxable_amount) * 100
        return 0
    
    # Compatibility properties
    @property
    def period_start(self):
        return self.start_date
    
    @property
    def period_end(self):
        return self.end_date
    
    @property
    def tax_collected(self):
        return self.total_tax

class CompanyProfile(models.Model):
    """Singleton-ish company details used on printed documents and tax settings"""

    company_name = models.CharField(max_length=200, default='Milizan Investments')
    tagline = models.CharField(max_length=200, blank=True, default='Bricks & Pavers Production')
    address = models.CharField(max_length=300, blank=True, default='Kampala, Uganda')
    phone = models.CharField(max_length=50, blank=True, default='')
    email = models.EmailField(blank=True, default='info@milizan.com')
    tin = models.CharField(max_length=50, blank=True, verbose_name='Tax ID (TIN)')
    vat_number = models.CharField(max_length=50, blank=True, verbose_name='VAT Registration Number')
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=18)
    withholding_rate = models.DecimalField(max_digits=5, decimal_places=2, default=6)
    excise_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'Company profile'

    def __str__(self):
        return self.company_name

    @classmethod
    def get(cls):
        """Get the (single) company profile, creating it with defaults if missing"""
        obj = cls.objects.first()
        if obj is None:
            obj = cls.objects.create()
        return obj

