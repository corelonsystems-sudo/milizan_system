from django.contrib import admin
from .models import Stock, StockMovement, StockAdjustment


@admin.register(Stock)
class StockAdmin(admin.ModelAdmin):
    list_display = ['product', 'quantity', 'minimum_level', 'is_low_stock', 'location', 'last_updated']
    list_filter = ['last_updated']
    search_fields = ['product__name', 'location']


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ['product', 'movement_type', 'quantity', 'reference_number', 'recorded_by', 'recorded_at']
    list_filter = ['movement_type', 'recorded_at']
    search_fields = ['product__name', 'reference_number']
    date_hierarchy = 'recorded_at'


@admin.register(StockAdjustment)
class StockAdjustmentAdmin(admin.ModelAdmin):
    list_display = ['product', 'quantity_before', 'quantity_after', 'quantity_difference', 'reason', 'adjusted_by', 'adjusted_at']
    list_filter = ['reason', 'adjusted_at']
    search_fields = ['product__name']
    date_hierarchy = 'adjusted_at'
