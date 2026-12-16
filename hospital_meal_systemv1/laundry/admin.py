from django.contrib import admin
from .models import (
    LaundryMachine, MachineType, FabricType, LaundryUsage, LaundryFabricRecord,
    Detergent, DetergentUsage, MachineDosingStandard, DetergentMonthlyConsumption,
    DetergentStockMovement, ShoeWashLog, WashProgram,
)


@admin.register(WashProgram)
class WashProgramAdmin(admin.ModelAdmin):
    list_display = ['code', 'name', 'is_active', 'created_at']
    list_filter = ['is_active']
    search_fields = ['code', 'name']


class LaundryFabricRecordInline(admin.TabularInline):
    model = LaundryFabricRecord
    extra = 1
    fields = ['fabric_type', 'weight_kg', 'notes']


class DetergentUsageInline(admin.TabularInline):
    model = DetergentUsage
    extra = 1
    fields = ['detergent', 'quantity_ml', 'quantity_liters', 'notes']


@admin.register(MachineType)
class MachineTypeAdmin(admin.ModelAdmin):
    list_display = ['name', 'created_at']
    search_fields = ['name', 'description']
    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'area', 'description')
        }),
        ('Additional Info', {
            'fields': ('notes',)
        }),
    )


@admin.register(LaundryMachine)
class LaundryMachineAdmin(admin.ModelAdmin):
    list_display = ['name', 'machine_type', 'model', 'capacity_kg', 'location', 'is_active', 'created_at']
    list_filter = ['machine_type', 'is_active', 'location', 'created_at']
    search_fields = ['name', 'model', 'location', 'machine_type__name']
    fieldsets = (
        ('Basic Information', {
            'fields': ('machine_type', 'name', 'model', 'capacity_kg', 'location')
        }),
        ('Status', {
            'fields': ('is_active', 'notes')
        }),
    )


@admin.register(FabricType)
class FabricTypeAdmin(admin.ModelAdmin):
    list_display = ['name', 'wash_program', 'wash_temperature', 'created_at']
    search_fields = ['name', 'description']
    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'description')
        }),
        ('Wash Settings', {
            'fields': ('wash_program', 'wash_temperature', 'notes')
        }),
    )


@admin.register(Detergent)
class DetergentAdmin(admin.ModelAdmin):
    list_display = ['name', 'brand', 'applied_program', 'created_at']
    search_fields = ['name', 'brand', 'description']
    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'brand', 'description')
        }),
        ('Dosing & Costs', {
            'fields': ('applied_program', 'standard_dose_grams_per_kg',
                       'container_size_liters', 'local_price_per_container', 'cost_per_liter_eur')
        }),
        ('Additional Info', {
            'fields': ('notes',)
        }),
    )


@admin.register(LaundryUsage)
class LaundryUsageAdmin(admin.ModelAdmin):
    list_display = ['machine', 'date', 'start_time', 'end_time', 'cycles', 'operator', 'created_at']
    list_filter = ['machine', 'date', 'operator', 'created_at']
    search_fields = ['machine__name', 'operator__username', 'notes']
    date_hierarchy = 'date'
    inlines = [LaundryFabricRecordInline, DetergentUsageInline]
    fieldsets = (
        ('Basic Information', {
            'fields': ('machine', 'date', 'start_time', 'end_time', 'cycles')
        }),
        ('Operator Information', {
            'fields': ('operator', 'notes')
        }),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('machine', 'operator')


@admin.register(LaundryFabricRecord)
class LaundryFabricRecordAdmin(admin.ModelAdmin):
    list_display = ['usage', 'fabric_type', 'weight_kg']
    list_filter = ['fabric_type', 'usage__date']
    search_fields = ['usage__machine__name', 'fabric_type__name']
    autocomplete_fields = ['usage', 'fabric_type']


@admin.register(DetergentUsage)
class DetergentUsageAdmin(admin.ModelAdmin):
    list_display = ['usage', 'detergent', 'quantity_ml', 'quantity_liters']
    list_filter = ['detergent', 'usage__date']
    search_fields = ['usage__machine__name', 'detergent__name']
    autocomplete_fields = ['usage', 'detergent']


@admin.register(MachineDosingStandard)
class MachineDosingStandardAdmin(admin.ModelAdmin):
    list_display = ['detergent', 'machine', 'applies_to', 'grams_per_cycle']
    list_filter = ['detergent', 'applies_to']
    search_fields = ['detergent__name', 'machine__name']


@admin.register(DetergentMonthlyConsumption)
class DetergentMonthlyConsumptionAdmin(admin.ModelAdmin):
    list_display = ['detergent', 'machine', 'year', 'month', 'liters']
    list_filter = ['detergent', 'machine', 'year', 'month']
    search_fields = ['detergent__name', 'machine__name']


@admin.register(DetergentStockMovement)
class DetergentStockMovementAdmin(admin.ModelAdmin):
    list_display = ['detergent', 'movement_type', 'date', 'liters', 'reference']
    list_filter = ['detergent', 'movement_type', 'date']
    search_fields = ['detergent__name', 'reference', 'notes']
    date_hierarchy = 'date'


@admin.register(ShoeWashLog)
class ShoeWashLogAdmin(admin.ModelAdmin):
    list_display = ['date', 'medical_pairs', 'non_medical_pairs', 'total', 'recorded_by']
    list_filter = ['date']
    date_hierarchy = 'date'
