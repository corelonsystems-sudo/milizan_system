from django.contrib import admin
from .models import Product, ProductionBatch, RawMaterial, MaterialUsage


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'product_type', 'dimensions', 'unit_price', 'production_cost', 'is_active']
    list_filter = ['product_type', 'is_active']
    search_fields = ['name', 'description']


@admin.register(ProductionBatch)
class ProductionBatchAdmin(admin.ModelAdmin):
    list_display = ['batch_number', 'product', 'quantity_planned', 'quantity_produced', 'status', 'production_date']
    list_filter = ['status', 'production_date']
    search_fields = ['batch_number', 'product__name']
    date_hierarchy = 'production_date'


@admin.register(RawMaterial)
class RawMaterialAdmin(admin.ModelAdmin):
    list_display = ['name', 'unit', 'unit_cost', 'current_stock', 'minimum_stock', 'is_low_stock', 'is_active']
    list_filter = ['is_active']
    search_fields = ['name', 'supplier_name']


@admin.register(MaterialUsage)
class MaterialUsageAdmin(admin.ModelAdmin):
    list_display = ['batch', 'material', 'quantity_used', 'recorded_by', 'recorded_at']
    list_filter = ['recorded_at']
    search_fields = ['batch__batch_number', 'material__name']
    date_hierarchy = 'recorded_at'
