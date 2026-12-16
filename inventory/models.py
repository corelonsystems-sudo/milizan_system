from django.db import models
from django.conf import settings
from production.models import Product


class Stock(models.Model):
    """Inventory stock tracking"""
    
    product = models.OneToOneField(Product, on_delete=models.CASCADE, related_name='stock')
    quantity = models.IntegerField(default=0)
    minimum_level = models.IntegerField(default=100, help_text="Minimum stock level before reorder")
    location = models.CharField(max_length=200, blank=True, help_text="Storage location")
    last_updated = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['product__name']
    
    def __str__(self):
        return f"{self.product.name} - {self.quantity} units"
    
    @property
    def is_low_stock(self):
        return self.quantity <= self.minimum_level
    
    @property
    def stock_value(self):
        return self.quantity * self.product.unit_price


class StockMovement(models.Model):
    """Track all stock movements"""
    
    MOVEMENT_TYPE_CHOICES = [
        ('production', 'Production'),
        ('sale', 'Sale'),
        ('adjustment', 'Adjustment'),
        ('damage', 'Damage'),
        ('return', 'Return'),
    ]
    
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='movements')
    movement_type = models.CharField(max_length=20, choices=MOVEMENT_TYPE_CHOICES)
    quantity = models.IntegerField()
    reference_number = models.CharField(max_length=100, blank=True, help_text="Batch number, invoice number, etc.")
    sale_item = models.ForeignKey('sales.SaleItem', null=True, blank=True, on_delete=models.PROTECT)
    batch = models.ForeignKey('production.ProductionBatch', null=True, blank=True, on_delete=models.PROTECT)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    recorded_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-recorded_at']
    
    def __str__(self):
        return f"{self.get_movement_type_display()} - {self.product.name} ({self.quantity})"


class StockAdjustment(models.Model):
    """Stock adjustments and corrections"""
    
    REASON_CHOICES = [
        ('count_correction', 'Physical Count Correction'),
        ('damage', 'Damaged Goods'),
        ('theft', 'Theft/Loss'),
        ('quality_issue', 'Quality Issue'),
        ('other', 'Other'),
    ]
    
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='adjustments')
    quantity_before = models.IntegerField()
    quantity_after = models.IntegerField()
    reason = models.CharField(max_length=50, choices=REASON_CHOICES)
    notes = models.TextField()
    adjusted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    adjusted_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-adjusted_at']
    
    def __str__(self):
        return f"{self.product.name} - {self.get_reason_display()}"
    
    @property
    def quantity_difference(self):
        return self.quantity_after - self.quantity_before
