from django.db import models, transaction
from django.conf import settings
from production.models import Product
from decimal import Decimal


class Customer(models.Model):
    """Customer model"""
    
    CUSTOMER_TYPE_CHOICES = [
        ('individual', 'Individual'),
        ('company', 'Company'),
        ('contractor', 'Contractor'),
    ]
    
    name = models.CharField(max_length=200)
    customer_type = models.CharField(max_length=20, choices=CUSTOMER_TYPE_CHOICES, default='individual')
    phone = models.CharField(max_length=15)
    email = models.EmailField(blank=True)
    address = models.TextField()
    tin_number = models.CharField(max_length=50, blank=True, help_text="Tax Identification Number")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['name']
    
    def __str__(self):
        return f"{self.name} ({self.get_customer_type_display()})"


class Sale(models.Model):
    """Sales transactions"""
    
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('confirmed', 'Confirmed'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
    ]
    
    sale_number = models.CharField(max_length=50, unique=True, blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='sales')
    sale_date = models.DateField()
    delivery_date = models.DateField(null=True, blank=True)
    delivery_address = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='sales_created')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-sale_date']
    
    def __str__(self):
        return f"{self.sale_number} - {self.customer.name}"
    
    @transaction.atomic
    def save(self, *args, **kwargs):
        """Auto-generate sale number and handle stock management"""
        from production.utils import reserve_stock_for_sale, deduct_stock_for_sale, release_reserved_stock
        import logging
        
        logger = logging.getLogger(__name__)
        
        # Auto-generate sale number if not provided
        if not self.sale_number:
            self.sale_number = self.generate_sale_number()
        
        # Track status changes
        old_status = None
        if self.pk:
            try:
                old_sale = Sale.objects.select_for_update().get(pk=self.pk)
                old_status = old_sale.status
            except Sale.DoesNotExist:
                pass
        
        super().save(*args, **kwargs)
        
        # Handle stock management based on status changes
        logger.info(f"Sale {self.sale_number}: old_status={old_status}, new_status={self.status}")
        
        try:
            # When sale is confirmed, reserve stock
            if old_status == 'pending' and self.status == 'confirmed':
                reserve_stock_for_sale(self)
                logger.info(f"Stock reserved for sale {self.sale_number}")
            
            # When sale is delivered, deduct actual stock
            elif self.status == 'delivered' and old_status != 'delivered':
                logger.info(f"Processing delivery for sale {self.sale_number}")
                # If it was confirmed, release reservation first
                if old_status == 'confirmed':
                    release_reserved_stock(self)
                # Then deduct from actual stock (function also updates batch quantity_sold)
                deduct_stock_for_sale(self)
                logger.info(f"Stock deducted for sale {self.sale_number}")
            
            # When sale is cancelled, release reserved stock if any
            elif old_status == 'confirmed' and self.status in ('pending', 'cancelled'):
                if old_status == 'confirmed':
                    release_reserved_stock(self)
                logger.info(f"Stock released for cancelled sale {self.sale_number}")
            
            # When delivered sale is cancelled, revert batch quantity_sold
            elif old_status == 'delivered' and self.status == 'cancelled':
                from production.utils import return_stock_for_sale
                return_stock_for_sale(self)

        except Exception as e:
            logger.error(f"Error in stock management for sale {self.sale_number}: {str(e)}")
            # Re-raise the exception so the transaction can be rolled back
            raise
    
    @staticmethod
    def generate_sale_number():
        """Generate unique sale number in format SALE-YYYY-XXXX"""
        from datetime import date
        year = date.today().year
        
        # Get the last sale for this year
        last_sale = Sale.objects.filter(
            sale_number__startswith=f'SALE-{year}-'
        ).order_by('-sale_number').first()
        
        if last_sale:
            # Extract the sequence number and increment
            last_sequence = int(last_sale.sale_number.split('-')[-1])
            new_sequence = last_sequence + 1
        else:
            # First sale of the year
            new_sequence = 1
        
        return f'SALE-{year}-{new_sequence:04d}'
    
    def calculate_totals(self):
        """Calculate subtotal, tax, and total"""
        self.subtotal = sum(item.total_price for item in self.items.all())
        self.tax_amount = self.subtotal * Decimal('0.18')  # 18% VAT
        self.total_amount = self.subtotal + self.tax_amount
        self.save()


class SaleItem(models.Model):
    """Individual items in a sale"""
    from production.models import ProductionBatch
    
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    batch = models.ForeignKey('production.ProductionBatch', on_delete=models.SET_NULL, null=True, blank=True, related_name='sale_items', help_text="Production batch this item was sold from")
    quantity = models.IntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    total_price = models.DecimalField(max_digits=12, decimal_places=2)
    
    class Meta:
        ordering = ['id']
    
    def __str__(self):
        return f"{self.product.name} x {self.quantity}"
    
    def save(self, *args, **kwargs):
        # Track old quantity for batch updates
        old_quantity = 0
        old_batch = None
        if self.pk:
            try:
                old_item = SaleItem.objects.get(pk=self.pk)
                old_quantity = old_item.quantity
                old_batch = old_item.batch
            except SaleItem.DoesNotExist:
                pass
        
        # Calculate total price with discount
        subtotal = self.quantity * self.unit_price
        discount_amount = subtotal * (self.discount_percent / 100)
        self.total_price = subtotal - discount_amount
        super().save(*args, **kwargs)
        
        # Update batch quantity_sold if batch is assigned and sale is delivered
        if self.batch and self.sale.status == 'delivered':
            # If batch changed, revert old batch
            if old_batch and old_batch != self.batch:
                old_batch.quantity_sold -= old_quantity
                old_batch.save(update_fields=['quantity_sold'])
            
            # Update new/current batch
            quantity_diff = self.quantity - old_quantity if old_batch == self.batch else self.quantity
            if quantity_diff != 0:
                self.batch.quantity_sold += quantity_diff
                self.batch.save(update_fields=['quantity_sold'])
    
    def delete(self, *args, **kwargs):
        # Revert batch quantity_sold when item is deleted
        if self.batch and self.sale.status == 'delivered':
            self.batch.quantity_sold -= self.quantity
            self.batch.save(update_fields=['quantity_sold'])
        super().delete(*args, **kwargs)


class Quotation(models.Model):
    """Sales quotations"""
    
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('sent', 'Sent'),
        ('accepted', 'Accepted'),
        ('rejected', 'Rejected'),
        ('expired', 'Expired'),
    ]
    
    PAYMENT_TERMS_CHOICES = [
        ('immediate', 'Immediate'),
        ('net_7', 'Net 7 Days'),
        ('net_15', 'Net 15 Days'),
        ('net_30', 'Net 30 Days'),
        ('net_60', 'Net 60 Days'),
        ('net_90', 'Net 90 Days'),
    ]
    
    quotation_number = models.CharField(max_length=50, unique=True, blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='quotations')
    quotation_date = models.DateField()
    valid_until = models.DateField()
    delivery_address = models.TextField(blank=True)
    payment_terms = models.CharField(max_length=20, choices=PAYMENT_TERMS_CHOICES, default='net_30')
    terms_conditions = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-quotation_date']
    
    def __str__(self):
        return f"{self.quotation_number} - {self.customer.name}"
    
    def save(self, *args, **kwargs):
        """Auto-generate quotation number if not provided"""
        if not self.quotation_number:
            self.quotation_number = self.generate_quotation_number()
        super().save(*args, **kwargs)
    
    @staticmethod
    def generate_quotation_number():
        """Generate unique quotation number in format QUO-YYYY-XXXX"""
        from datetime import date
        year = date.today().year
        
        # Get the last quotation for this year
        last_quotation = Quotation.objects.filter(
            quotation_number__startswith=f'QUO-{year}-'
        ).order_by('-quotation_number').first()
        
        if last_quotation:
            # Extract the sequence number and increment
            last_sequence = int(last_quotation.quotation_number.split('-')[-1])
            new_sequence = last_sequence + 1
        else:
            # First quotation of the year
            new_sequence = 1
        
        return f'QUO-{year}-{new_sequence:04d}'


class QuotationItem(models.Model):
    """Items in a quotation"""
    
    quotation = models.ForeignKey(Quotation, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.IntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    discount_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    total_price = models.DecimalField(max_digits=12, decimal_places=2)
    
    class Meta:
        ordering = ['id']
    
    def __str__(self):
        return f"{self.product.name} x {self.quantity}"
    
    def save(self, *args, **kwargs):
        # Calculate total with discount
        item_total = self.quantity * self.unit_price
        discount_amount = (item_total * self.discount_percentage) / 100
        self.total_price = item_total - discount_amount
        super().save(*args, **kwargs)
