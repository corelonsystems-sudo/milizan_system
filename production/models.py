from django.core.exceptions import ValidationError
import logging
logger = logging.getLogger(__name__)

from django.core.exceptions import ValidationError
import logging
logger = logging.getLogger(__name__)
from django.db import models, transaction
from django.conf import settings
from decimal import Decimal


class Product(models.Model):
    """Product model for bricks and pavers"""
    
    PRODUCT_TYPE_CHOICES = [
        ('brick', 'Brick'),
        ('paver', 'Paver'),
        ('block', 'Block'),
        ('other', 'Other'),
    ]
    
    name = models.CharField(max_length=200)
    product_type = models.CharField(max_length=20, choices=PRODUCT_TYPE_CHOICES)
    description = models.TextField(blank=True)
    dimensions = models.CharField(max_length=100, blank=True, help_text="e.g., 9x4x3 inches")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    production_cost = models.DecimalField(max_digits=10, decimal_places=2, help_text="Cost per unit")
    weight_kg = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    
    # Stock tracking fields
    current_stock = models.IntegerField(default=0, help_text="Current available stock")
    reserved_stock = models.IntegerField(default=0, help_text="Stock reserved for pending orders")
    minimum_stock_level = models.IntegerField(default=100, help_text="Minimum stock level for alerts")
    reorder_level = models.IntegerField(default=200, help_text="Stock level to trigger reorder")
    
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['name']
    
    def __str__(self):
        return f"{self.name} - {self.get_product_type_display()}"

    @transaction.atomic
    def save(self, *args, **kwargs):
        from inventory.models import Stock

        super().save(*args, **kwargs)
        fields = kwargs.get('update_fields')
        if fields is None or {'current_stock', 'minimum_stock_level'}.intersection(fields):
            Stock.objects.update_or_create(product=self, defaults={
                'quantity': self.current_stock, 'minimum_level': self.minimum_stock_level,
            })
    
    @property
    def profit_margin(self):
        if self.production_cost > 0:
            return ((self.unit_price - self.production_cost) / self.production_cost) * 100
        return 0
    
    @property
    def available_stock(self):
        """Stock available for new orders"""
        return self.current_stock - self.reserved_stock
    
    @property
    def is_low_stock(self):
        """Check if stock is below minimum level"""
        return self.current_stock <= self.minimum_stock_level
    
    @property
    def needs_reorder(self):
        """Check if stock needs reordering"""
        return self.current_stock <= self.reorder_level


class ProductionBatch(models.Model):
    """Production batch tracking"""
    
    STATUS_CHOICES = [
        ('planned', 'Planned'),
        ('in_progress', 'In Progress'),
        ('curing', 'Curing'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]
    
    batch_number = models.CharField(max_length=50, unique=True, blank=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='batches')
    quantity_planned = models.IntegerField()
    quantity_produced = models.IntegerField(default=0)
    quantity_defective = models.IntegerField(default=0)
    quantity_sold = models.IntegerField(default=0, help_text="Quantity sold from this batch")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='planned')
    production_date = models.DateField()
    completion_date = models.DateField(null=True, blank=True)
    supervisor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='supervised_batches')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-production_date']
        verbose_name_plural = 'Production Batches'
    
    def __str__(self):
        return f"{self.batch_number} - {self.product.name}"
    
    @property
    def quantity_good(self):
        return self.quantity_produced - self.quantity_defective
    
    @property
    def quantity_available(self):
        """Available quantity from this batch"""
        return self.quantity_good - self.quantity_sold
    
    @property
    def defect_rate(self):
        if self.quantity_produced > 0:
            return (self.quantity_defective / self.quantity_produced) * 100
        return 0
    
    @property
    def total_cost(self):
        return self.quantity_produced * self.product.production_cost
    
    @property
    def estimated_cost(self):
        """Estimated cost based on planned quantity and production cost"""
        return self.quantity_planned * self.product.production_cost
    
    @property
    def actual_cost(self):
        """Actual cost from material usage records"""
        return sum(usage.cost for usage in self.material_usage.all())
    
    @property
    def cost_per_unit(self):
        """Cost per unit produced"""
        if self.quantity_produced > 0:
            return self.actual_cost / self.quantity_produced
        return 0
    
    @staticmethod
    def generate_batch_number():
        """Generate unique batch number in format BATCH-YYYY-XXXX"""
        from datetime import date
        year = date.today().year
        
        # Get the last batch for this year
        last_batch = ProductionBatch.objects.filter(
            batch_number__startswith=f'BATCH-{year}-'
        ).order_by('-batch_number').first()
        
        if last_batch:
            # Extract the sequence number and increment
            try:
                last_sequence = int(last_batch.batch_number.split('-')[-1])
                new_sequence = last_sequence + 1
            except (ValueError, IndexError):
                # If parsing fails, start from 1
                new_sequence = 1
        else:
            # First batch of the year
            new_sequence = 1
        
        return f'BATCH-{year}-{new_sequence:04d}'
    
    @transaction.atomic
    def save(self, *args, **kwargs):
        """Update product stock when batch is completed"""
        from django.utils import timezone
        from django.core.exceptions import ValidationError
        
        # Auto-generate batch number if not provided
        if not self.batch_number:
            self.batch_number = self.generate_batch_number()
        
        old_status = None
        if self.pk:
            old_batch = ProductionBatch.objects.select_for_update().get(pk=self.pk)
            old_status = old_batch.status
            if old_status == 'completed' and (
                self.status != old_status or self.quantity_good != old_batch.quantity_good
                or self.product_id != old_batch.product_id
            ):
                raise ValidationError('Completed output is posted. Record a stock adjustment instead.')
        if self.status not in dict(self.STATUS_CHOICES) or not 0 <= self.quantity_defective <= self.quantity_produced:
            raise ValidationError('Invalid batch status or defective quantity.')
        
        # Automatically set completion_date when status changes to 'completed'
        if old_status != 'completed' and self.status == 'completed':
            if not self.completion_date:
                self.completion_date = timezone.now().date()
            
            # Validate that quantity_produced is set
            if self.quantity_produced <= 0:
                raise ValidationError(
                    "Cannot complete batch without setting quantity_produced. "
                    "Please update the produced quantity before marking as completed."
                )
        
        super().save(*args, **kwargs)
        
        # Add to stock when batch is completed
        if old_status != 'completed' and self.status == 'completed':
            quantity_to_add = self.quantity_good
            if quantity_to_add > 0:
                self.product = Product.objects.select_for_update().get(pk=self.product_id)
                self.product.current_stock += quantity_to_add
                self.product.save(update_fields=['current_stock'])
                
                # Automatically record stock movement
                from inventory.models import StockMovement
                StockMovement.objects.create(
                    product=self.product,
                    movement_type='production',
                    quantity=quantity_to_add,
                    reference_number=self.batch_number,
                    notes=f'Production batch completed - {self.product.name} (Produced: {self.quantity_produced}, Defective: {self.quantity_defective})',
                    recorded_by=self.supervisor
                )
                
                # Log stock addition (optional - for audit trail)
                logger.info(f"Added {quantity_to_add} units of {self.product.name} to stock (Batch: {self.batch_number})")
            
            # Check if stock is low and send notifications
            if self.product.is_low_stock:
                from .utils import send_low_stock_notification
                send_low_stock_notification(self.product)


class RawMaterial(models.Model):
    """Raw materials for production"""
    
    name = models.CharField(max_length=200)
    unit = models.CharField(max_length=50, help_text="e.g., kg, bags, liters")
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2)
    current_stock = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    minimum_stock = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    supplier_name = models.CharField(max_length=200, blank=True)
    supplier_contact = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['name']
    
    def __str__(self):
        return f"{self.name} ({self.unit})"
    
    @property
    def is_low_stock(self):
        return self.current_stock <= self.minimum_stock


class MaterialUsage(models.Model):
    """Track material usage in production"""
    
    batch = models.ForeignKey(ProductionBatch, on_delete=models.CASCADE, related_name='material_usage')
    material = models.ForeignKey(RawMaterial, on_delete=models.CASCADE)
    quantity_used = models.DecimalField(max_digits=10, decimal_places=2)
    unit_cost_at_use = models.DecimalField(max_digits=10, decimal_places=2, null=True, editable=False)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    recorded_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)
    
    class Meta:
        ordering = ['-recorded_at']
    
    def __str__(self):
        return f"{self.material.name} - {self.quantity_used} {self.material.unit}"
    
    @property
    def cost(self):
        unit_cost = self.unit_cost_at_use if self.unit_cost_at_use is not None else self.material.unit_cost
        return self.quantity_used * unit_cost

    @transaction.atomic
    def save(self, *args, **kwargs):
        material = RawMaterial.objects.select_for_update().get(pk=self.material_id)
        if not self._state.adding:
            old = MaterialUsage.objects.select_for_update().get(pk=self.pk)
            if old.material_id != self.material_id or old.quantity_used != self.quantity_used or old.batch_id != self.batch_id:
                raise ValidationError('Posted material usage cannot be reassigned or edited.')
        else:
            self.quantity_used = self._meta.get_field('quantity_used').clean(self.quantity_used, self)
            if not 0 < self.quantity_used <= material.current_stock:
                raise ValidationError('Usage must be positive and cannot exceed available material.')
            self.unit_cost_at_use = material.unit_cost
            material.current_stock -= self.quantity_used
            material.save(update_fields=['current_stock'])
        super().save(*args, **kwargs)
