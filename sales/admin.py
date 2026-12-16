from django.contrib import admin
from django.db import transaction
from .models import Customer, Sale, SaleItem, Quotation, QuotationItem


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 1


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ['name', 'customer_type', 'phone', 'email', 'is_active']
    list_filter = ['customer_type', 'is_active']
    search_fields = ['name', 'phone', 'email', 'tin_number']


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ['sale_number', 'customer', 'sale_date', 'status', 'total_amount']
    list_filter = ['status', 'sale_date']
    search_fields = ['sale_number', 'customer__name']
    date_hierarchy = 'sale_date'
    @transaction.atomic
    def save_model(self, request, obj, form, change):
        obj.save()
    inlines = [SaleItemInline]


class QuotationItemInline(admin.TabularInline):
    model = QuotationItem
    extra = 1


@admin.register(Quotation)
class QuotationAdmin(admin.ModelAdmin):
    list_display = ['quotation_number', 'customer', 'quotation_date', 'valid_until', 'status', 'total_amount']
    list_filter = ['status', 'quotation_date']
    search_fields = ['quotation_number', 'customer__name']
    date_hierarchy = 'quotation_date'
    inlines = [QuotationItemInline]
