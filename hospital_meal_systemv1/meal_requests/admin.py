from django import forms
from django.contrib import admin
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserCreationForm, UserChangeForm
from django.db import models
from django.db import transaction
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path
from django.utils.html import format_html
from openpyxl import load_workbook
from .models import (
    UserProfile, MainDepartment, Department, Ward, MealType, DietType,
    MealRequest, MealRequestItem, SnackRequest,
    OrderConfirmation, MonthlyReport, InventoryItem, Supplier, StockHistory,
    FoodStockRequisition, FoodStockRequisitionItem, ItemSupplier,
    ProcurementSheet, ProcurementLine, ProcurementLineMonth,
    MealCategory, ItemCategory, ItemSubcategory,
    InventoryItemPriceHistory, ItemSupplierPriceHistory, InventoryBatch,
    PurchaseOrder, PurchaseOrderLine, GoodsReceipt, GoodsReceiptLine,
    InventoryStocktake, InventoryStocktakeLine, StockHistoryBatch
)
from .inventory_services import post_stock_movement


class BaseAdmin(admin.ModelAdmin):
    """Base admin class that removes related field buttons globally"""
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        formfield = super().formfield_for_foreignkey(db_field, request, **kwargs)
        # Remove all related field buttons (add, change, delete, view)
        if hasattr(formfield.widget, 'can_add_related'):
            formfield.widget.can_add_related = False
        if hasattr(formfield.widget, 'can_change_related'):
            formfield.widget.can_change_related = False
        if hasattr(formfield.widget, 'can_delete_related'):
            formfield.widget.can_delete_related = False
        if hasattr(formfield.widget, 'can_view_related'):
            formfield.widget.can_view_related = False
        return formfield

    class Media:
        css = {
            'all': ('admin/custom_admin.css',)
        }



class CustomUserChangeForm(UserChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'user_permissions' in self.fields:
            from .widgets import GroupedPermissionsWidget
            self.fields['user_permissions'].widget = GroupedPermissionsWidget()


class CustomUserCreationForm(UserCreationForm):
    role = forms.ChoiceField(
        choices=UserProfile.ROLE_CHOICES,
        initial='NURSE',
        label='Role',
        help_text='Role assigned to this user'
    )
    app = forms.ChoiceField(
        choices=UserProfile.APP_CHOICES,
        initial='MEALS',
        label='Application',
        help_text='Application this user is attached to. The user will only see links and resources for this application.'
    )
    assigned_main_department = forms.ModelChoiceField(
        queryset=MainDepartment.objects.filter(is_active=True).order_by('name'),
        required=False,
        label='Main Department',
        help_text='Main department this user belongs to. Grants access to all linked departments.'
    )
    assigned_department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True).select_related('main_department').order_by('main_department__name', 'name'),
        required=False,
        label='Department',
        help_text='Department this user belongs to. The user will only see request forms for this department.'
    )

    def clean(self):
        cleaned_data = super().clean()
        assigned_main_department = cleaned_data.get('assigned_main_department')
        assigned_department = cleaned_data.get('assigned_department')
        if assigned_main_department and assigned_department:
            if assigned_department.main_department_id != assigned_main_department.id:
                self.add_error('assigned_department', 'Selected department must belong to the selected main department.')
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            UserProfile.objects.update_or_create(
                user=user,
                defaults={
                    'role': self.cleaned_data['role'],
                    'app': self.cleaned_data['app'],
                    'assigned_main_department': self.cleaned_data.get('assigned_main_department'),
                    'assigned_department': self.cleaned_data.get('assigned_department'),
                }
            )
        return user


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    extra = 0
    fk_name = 'user'


class CustomUserAdmin(UserAdmin):
    form = CustomUserChangeForm
    add_form = CustomUserCreationForm
    inlines = (UserProfileInline,)
    fieldsets = (
        ('GENERAL', {'fields': ('username', 'password'), 'classes': ('tab-general',)}),
        ('PERSONAL INFO', {'fields': ('first_name', 'last_name', 'email'), 'classes': ('tab-personal',)}),
        ('PERMISSIONS', {
            'fields': (
                'is_active', 'is_staff', 'is_superuser',
                'groups', 'user_permissions',
            ),
            'classes': ('tab-permissions',),
        }),
        ('IMPORTANT DATES', {'fields': ('last_login', 'date_joined'), 'classes': ('tab-important',)}),
    )

    def get_inline_instances(self, request, obj=None):
        if obj is None:
            return []
        UserProfile.objects.get_or_create(user=obj, defaults={'role': 'NURSE'})
        return super().get_inline_instances(request, obj)

    add_fieldsets = (
        ('GENERAL', {
            'classes': ('tab-general',),
            'fields': ('username', 'password1', 'password2'),
        }),
        ('ROLE & APPLICATION', {
            'classes': ('tab-role',),
            'fields': ('role', 'app', 'assigned_main_department', 'assigned_department'),
        }),
        ('PERSONAL INFO', {
            'classes': ('tab-personal',),
            'fields': ('first_name', 'last_name', 'email'),
        }),
        ('PERMISSIONS', {
            'classes': ('tab-permissions',),
            'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions'),
        }),
    )


# Register User model with default admin site
admin.site.unregister(User)
admin.site.register(User, CustomUserAdmin)


@admin.register(UserProfile)
class UserProfileAdmin(BaseAdmin):
    list_display = ['user', 'role', 'app', 'assigned_main_department', 'assigned_department', 'department', 'phone', 'is_active', 'created_at']
    list_filter = ['role', 'app', 'assigned_main_department', 'assigned_department', 'is_active', 'created_at']
    search_fields = ['user__username', 'user__email', 'department', 'user__first_name', 'user__last_name']
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        ('User Information', {
            'fields': ('user', 'is_active')
        }),
        ('Role & Department', {
            'fields': ('role', 'app', 'assigned_main_department', 'assigned_department', 'department', 'phone')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def get_readonly_fields(self, request, obj=None):
        """Make user field readonly for existing profiles"""
        readonly = list(self.readonly_fields)
        if obj:
            readonly.append('user')
        return readonly


class DepartmentInline(admin.TabularInline):
    model = Department
    extra = 0
    fields = ('code', 'name', 'is_active')


@admin.register(MainDepartment)
class MainDepartmentAdmin(BaseAdmin):
    list_display = ['code', 'name', 'is_active', 'created_at']
    list_filter = ['is_active']
    search_fields = ['name', 'code']
    inlines = [DepartmentInline]


@admin.register(Department)
class DepartmentAdmin(BaseAdmin):
    list_display = ['code', 'name', 'main_department', 'is_active', 'created_at']
    list_filter = ['main_department', 'is_active']
    search_fields = ['name', 'code', 'main_department__name', 'main_department__code']
    list_select_related = ['main_department']


@admin.register(Ward)
class WardAdmin(BaseAdmin):
    list_display = ['name', 'ward_type', 'department', 'capacity', 'is_active']
    list_filter = ['ward_type', 'department', 'is_active']
    search_fields = ['name', 'department__name']


@admin.register(MealType)
class MealTypeAdmin(BaseAdmin):
    list_display = ['name', 'category', 'is_active']
    list_filter = ['category', 'is_active']
    search_fields = ['name', 'category__name']


@admin.register(MealCategory)
class MealCategoryAdmin(BaseAdmin):
    list_display = ['name', 'code', 'is_active']
    list_filter = ['is_active']
    search_fields = ['name', 'code']

    def get_search_results(self, request, queryset, search_term):
        queryset, use_distinct = super().get_search_results(request, queryset, search_term)
        return queryset, use_distinct


@admin.register(ItemCategory)
class ItemCategoryAdmin(BaseAdmin):
    list_display = ['name', 'code', 'is_active', 'subcategory_count']
    list_filter = ['is_active']
    search_fields = ['name', 'code']

    def formfield_for_dbfield(self, db_field, **kwargs):
        formfield = super().formfield_for_dbfield(db_field, **kwargs)
        if db_field.name in ['name', 'code']:
            formfield.widget.attrs.update({
                'style': 'width: 300px;',
                'class': 'vTextField'
            })
        return formfield

    class Media:
        css = {
            'all': ('admin/custom_admin.css',)
        }

    def subcategory_count(self, obj):
        count = obj.subcategories.count()
        return format_html('<strong>{}</strong>', count)
    subcategory_count.short_description = 'Subcategories'


@admin.register(ItemSubcategory)
class ItemSubcategoryAdmin(BaseAdmin):
    list_display = ['name', 'category', 'is_active']
    list_filter = ['category', 'is_active']
    search_fields = ['name', 'category__name']
    autocomplete_fields = ['category']

    def formfield_for_dbfield(self, db_field, **kwargs):
        formfield = super().formfield_for_dbfield(db_field, **kwargs)
        if db_field.name == 'name':
            formfield.widget.attrs.update({
                'style': 'width: 300px;',
                'class': 'vTextField'
            })
        if db_field.name == 'category':
            # Remove autocomplete icons for category field
            formfield.widget.can_add_related = False
            formfield.widget.can_change_related = False
            formfield.widget.can_delete_related = False
            formfield.widget.can_view_related = False
            formfield.widget.attrs.update({
                'style': 'width: 300px;'
            })
        return formfield

    class Media:
        css = {
            'all': ('admin/custom_admin.css',)
        }


@admin.register(DietType)
class DietTypeAdmin(BaseAdmin):
    list_display = ['name', 'code', 'is_active']
    list_filter = ['is_active']
    search_fields = ['name', 'code']


class MealRequestItemInline(admin.TabularInline):
    model = MealRequestItem
    extra = 1
    fields = ['meal_type', 'diet_type', 'normal_diet_qty', 'low_diet_qty',
              'high_diet_qty', 'liquid_diet_qty', 'children_4_plus_qty',
              'children_2_4_qty', 'relatives_qty']


class SnackRequestInline(admin.TabularInline):
    model = SnackRequest
    extra = 1


@admin.register(MealRequest)
class MealRequestAdmin(BaseAdmin):
    list_display = ['request_number', 'ward', 'department', 'date', 'status', 'requested_by', 'request_date']
    list_filter = ['status', 'department', 'ward', 'date']
    search_fields = ['request_number', 'nurse_name']
    readonly_fields = ['request_number', 'request_date', 'submitted_at', 'confirmed_at', 'finalized_at']
    inlines = [MealRequestItemInline, SnackRequestInline]

    class Media:
        css = {
            'all': ('admin/custom_admin.css',)
        }
    
    fieldsets = (
        ('Request Information', {
            'fields': ('request_number', 'ward', 'department', 'date', 'status')
        }),
        ('Requester Details', {
            'fields': ('requested_by', 'nurse_name', 'request_date')
        }),
        ('Extra Items', {
            'fields': ('extra_snacks_requested', 'snack_notes', 'special_requests_type', 
                      'special_requests_number', 'decaffeinated_mothers')
        }),
        ('Notes', {
            'fields': ('notes', 'kitchen_notes')
        }),
        ('Timestamps', {
            'fields': ('submitted_at', 'confirmed_at', 'finalized_at'),
            'classes': ('collapse',)
        }),
    )


@admin.register(MealRequestItem)
class MealRequestItemAdmin(BaseAdmin):
    list_display = ['meal_request', 'meal_type', 'get_meal_period', 'diet_type', 'get_total_quantity']
    list_filter = ['meal_type__category', 'diet_type']
    search_fields = ['meal_request__request_number', 'patient_name']

    def get_meal_period(self, obj):
        return obj.meal_period
    get_meal_period.short_description = 'Meal Period'


@admin.register(SnackRequest)
class SnackRequestAdmin(BaseAdmin):
    list_display = ['meal_request', 'snack_type', 'quantity', 'unit']
    list_filter = ['snack_type']
    search_fields = ['meal_request__request_number']


@admin.register(OrderConfirmation)
class OrderConfirmationAdmin(BaseAdmin):
    list_display = ['meal_request', 'confirmed_by', 'confirmed_at']
    list_filter = ['confirmed_at']
    search_fields = ['meal_request__request_number']
    readonly_fields = ['confirmed_at']


@admin.register(MonthlyReport)
class MonthlyReportAdmin(BaseAdmin):
    list_display = ['month', 'total_requests', 'total_meals_served', 'generated_by', 'generated_at']
    list_filter = ['month']
    readonly_fields = ['generated_at']
    search_fields = ['month']


class LowStockFilter(admin.SimpleListFilter):
    """Custom filter for low stock items"""
    title = 'stock level'
    parameter_name = 'stock_level'
    
    def lookups(self, request, model_admin):
        return (
            ('low', 'Low Stock'),
            ('ok', 'Adequate Stock'),
        )
    
    def queryset(self, request, queryset):
        from django.db.models import F
        if self.value() == 'low':
            return queryset.filter(current_stock__lte=F('minimum_stock'))
        if self.value() == 'ok':
            return queryset.filter(current_stock__gt=F('minimum_stock'))


@admin.register(Supplier)
class SupplierAdmin(BaseAdmin):
    list_display = ['name', 'contact_person', 'phone', 'email', 'is_active', 'created_at']
    list_filter = ['is_active', 'created_at']
    search_fields = ['name', 'contact_person', 'email']
    readonly_fields = ['created_at', 'updated_at']
    list_per_page = 50

    def has_delete_permission(self, request, obj=None):
        return False
    
    fieldsets = (
        ('Supplier Information', {
            'fields': ('name', 'is_active')
        }),
        ('Contact Details', {
            'fields': ('contact_person', 'phone', 'email', 'address')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )


class ItemSupplierInline(admin.TabularInline):
    """Inline to manage multiple suppliers per inventory item"""
    model = ItemSupplier
    extra = 1
    autocomplete_fields = ['supplier']
    fields = ['supplier', 'price', 'currency', 'lead_time_days', 'is_preferred', 'is_active', 'notes']
    can_delete = False
    verbose_name = 'Supplier'
    verbose_name_plural = 'Item Suppliers'

    formfield_overrides = {
        models.TextField: {
            'widget': forms.TextInput(attrs={'style': 'min-width: 220px; height: 38px; line-height: 38px; padding-top: 0; padding-bottom: 0;'})
        }
    }

    class Media:
        css = {
            'all': ('admin/css/widgets.css',)
        }

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        # Ensure supplier field is properly configured
        if 'supplier' in formset.form.base_fields:
            formset.form.base_fields['supplier'].widget.can_add_related = True
            formset.form.base_fields['supplier'].widget.can_change_related = True
            formset.form.base_fields['supplier'].widget.attrs.update({
                'style': 'min-width: 200px;'
            })
        if 'price' in formset.form.base_fields:
            formset.form.base_fields['price'].widget.attrs.update({'style': 'min-width: 120px;'})
        if 'lead_time_days' in formset.form.base_fields:
            formset.form.base_fields['lead_time_days'].widget.attrs.update({'style': 'min-width: 120px;'})
        if 'notes' in formset.form.base_fields:
            formset.form.base_fields['notes'].widget.attrs.update({'style': 'min-width: 220px;'})
        return formset


@admin.register(InventoryItem)
class InventoryItemAdmin(BaseAdmin):
    list_display = ['name', 'subcategory', 'category', 'current_stock', 'minimum_stock', 'unit', 'supplier_count', 'visible_in_food_stock', 'is_low_stock', 'last_updated']
    list_filter = ['category', 'subcategory', LowStockFilter, 'visible_in_food_stock']
    search_fields = ['name', 'category', 'subcategory__name', 'suppliers__name']
    readonly_fields = ['last_updated', 'is_low_stock_display', 'current_stock', 'price', 'price_currency']
    list_per_page = 50
    actions = ['mark_as_restocked', 'enable_food_requisition', 'disable_food_requisition']
    inlines = [ItemSupplierInline]

    def has_delete_permission(self, request, obj=None):
        return False

    class Media:
        css = {
            'all': ('admin/custom_admin.css',)
        }

    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'subcategory', 'category', 'unit', 'visible_in_food_stock'),
            'classes': ('tab-basic',)
        }),
        ('Stock Levels', {
            'fields': ('current_stock', 'minimum_stock', 'target_stock', 'is_low_stock_display'),
            'classes': ('tab-stock',)
        }),
        ('Base Pricing & Expiry', {
            'fields': ('price', 'price_currency', 'expiry_date'),
            'classes': ('tab-pricing',)
        }),
        ('Metadata', {
            'fields': ('last_updated',),
            'classes': ('tab-metadata', 'collapse')
        }),
    )

    def get_readonly_fields(self, request, obj=None):
        # Make category read-only if subcategory is set
        readonly = list(self.readonly_fields)
        if obj and obj.subcategory:
            readonly.append('category')
        return readonly

    def is_low_stock(self, obj):
        return obj.is_low_stock()
    is_low_stock.boolean = True
    is_low_stock.short_description = 'Low Stock'

    def is_low_stock_display(self, obj):
        if obj.is_low_stock():
            return format_html('<span style="color: #dc2626; font-weight: bold;">LOW STOCK</span>')
        return format_html('<span style="color: #059669; font-weight: bold;">OK</span>')
    is_low_stock_display.short_description = 'Stock Status'

    def supplier_count(self, obj):
        count = obj.supplier_links.filter(is_active=True).count()
        return format_html('<strong>{}</strong> supplier(s)', count)
    supplier_count.short_description = 'Suppliers'

    def mark_as_restocked(self, request, queryset):
        """Post restock movements to twice the minimum stock."""
        count = 0
        for item in queryset:
            if item.current_stock < item.minimum_stock:
                post_stock_movement(
                    item=item, action='ADD',
                    quantity=(item.minimum_stock * 2) - item.current_stock,
                    unit=item.unit, user=request.user,
                    notes='Admin restock action',
                    reference='ADMIN RESTOCK',
                )
                count += 1
        self.message_user(request, f'{count} item(s) marked as restocked.')
    mark_as_restocked.short_description = 'Mark as restocked (2x minimum)'

    def enable_food_requisition(self, request, queryset):
        updated = queryset.update(visible_in_food_stock=True)
        self.message_user(request, f'{updated} item(s) marked as available for food requisition.')
    enable_food_requisition.short_description = 'Enable for food requisition'

    def disable_food_requisition(self, request, queryset):
        updated = queryset.update(visible_in_food_stock=False)
        self.message_user(request, f'{updated} item(s) removed from food requisition.')
    disable_food_requisition.short_description = 'Disable for food requisition'


@admin.register(ItemSupplier)
class ItemSupplierAdmin(BaseAdmin):
    list_display = ['inventory_item', 'supplier', 'price', 'currency', 'lead_time_days', 'is_preferred', 'is_active', 'created_at']
    list_filter = ['is_preferred', 'created_at', 'supplier']
    search_fields = ['inventory_item__name', 'supplier__name']
    autocomplete_fields = ['inventory_item', 'supplier']
    list_editable = ['price', 'lead_time_days', 'is_preferred', 'is_active']

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockHistory)
class StockHistoryAdmin(BaseAdmin):
    list_display = ['inventory_item', 'action', 'quantity_changed', 'previous_stock',
                    'new_stock', 'reference', 'changed_by', 'changed_at']
    list_filter = ['action', 'changed_at', 'inventory_item__category']
    search_fields = ['inventory_item__name', 'changed_by__username', 'notes']
    readonly_fields = ['inventory_item', 'action', 'quantity_changed', 'entered_quantity',
                       'unit_used', 'unit_cost', 'currency', 'previous_stock',
                       'new_stock', 'reference', 'food_stock_requisition',
                       'supplier', 'purchase_order', 'goods_receipt', 'stocktake',
                       'batch', 'changed_by', 'changed_at']
    autocomplete_fields = ['inventory_item']
    list_per_page = 100
    date_hierarchy = 'changed_at'
    
    fieldsets = (
        ('Stock Change Information', {
            'fields': ('inventory_item', 'action', 'quantity_changed', 'entered_quantity', 'unit_used')
        }),
        ('Stock Levels', {
            'fields': ('previous_stock', 'new_stock')
        }),
        ('Reference', {
            'fields': ('reference', 'food_stock_requisition', 'supplier', 'purchase_order',
                       'goods_receipt', 'stocktake', 'batch', 'unit_cost', 'currency', 'notes')
        }),
        ('Metadata', {
            'fields': ('changed_by', 'changed_at')
        }),
    )
    
    def has_add_permission(self, request):
        # Prevent manual creation of stock history - should be created automatically
        return False
    
    def has_delete_permission(self, request, obj=None):
        # Prevent deletion of stock history for audit trail
        return False


class FoodStockRequisitionItemInline(admin.TabularInline):
    model = FoodStockRequisitionItem
    extra = 1
    fields = ['item_number', 'item_description', 'unit', 'weekly_stock', 'in_stock', 'request_quantity', 'inventory_item']
    autocomplete_fields = ['inventory_item']


@admin.register(FoodStockRequisition)
class FoodStockRequisitionAdmin(BaseAdmin):
    list_display = ['requisition_number', 'ward', 'order_date', 'requestor_name', 
                    'colored_status', 'item_count', 'created_at']
    list_filter = ['status', 'ward', 'order_date', 'created_at']
    search_fields = ['requisition_number', 'requestor_name', 'requestor__username']
    readonly_fields = ['requisition_number', 'created_at', 'submitted_at', 
                       'hod_approved_at', 'kitchen_approved_at', 'received_at']
    autocomplete_fields = ['ward', 'requestor']
    inlines = [FoodStockRequisitionItemInline]
    list_per_page = 50
    date_hierarchy = 'order_date'
    
    fieldsets = (
        ('Requisition Information', {
            'fields': ('requisition_number', 'ward', 'order_date', 'status')
        }),
        ('Requestor Details', {
            'fields': ('requestor', 'requestor_name', 'created_at')
        }),
        ('Approval Details', {
            'fields': ('hod_name', 'hod_signature', 'hod_approved_at',
                      'kitchen_supervisor_name', 'kitchen_signature', 'kitchen_approved_at',
                      'receiver_name', 'receiver_signature', 'received_at'),
            'classes': ('collapse',)
        }),
        ('Notes', {
            'fields': ('notes',)
        }),
        ('Timestamps', {
            'fields': ('submitted_at',),
            'classes': ('collapse',)
        }),
    )
    
    def colored_status(self, obj):
        """Display status with color coding"""
        colors = {
            'DRAFT': 'gray',
            'SUBMITTED': 'blue',
            'HOD_APPROVED': 'cyan',
            'KITCHEN_APPROVED': 'green',
            'RECEIVED': 'darkgreen',
            'REJECTED': 'red',
        }
        color = colors.get(obj.status, 'black')
        return format_html(
            '<span style="color: {}; font-weight: bold;">{}</span>',
            color,
            obj.get_status_display()
        )
    colored_status.short_description = 'Status'
    colored_status.admin_order_field = 'status'
    
    def item_count(self, obj):
        """Display number of items in requisition"""
        count = obj.items.count()
        return format_html('<strong>{}</strong>', count)
    item_count.short_description = 'Items'
    
    def get_readonly_fields(self, request, obj=None):
        # Make certain fields read-only if the requisition is submitted
        if obj and obj.status != 'DRAFT':
            return list(self.readonly_fields) + ['ward', 'order_date', 'requestor']
        return self.readonly_fields
    
    actions = ['approve_requisitions', 'reject_requisitions', 'mark_as_received']
    
    def approve_requisitions(self, request, queryset):
        """Bulk approve requisitions"""
        from django.utils import timezone
        updated = queryset.filter(status__in=['SUBMITTED', 'HOD_APPROVED']).update(
            status='KITCHEN_APPROVED',
            kitchen_approved_at=timezone.now(),
            kitchen_supervisor_name=request.user.get_full_name() or request.user.username
        )
        self.message_user(request, f'{updated} requisition(s) approved successfully.')
    approve_requisitions.short_description = 'Approve selected requisitions'
    
    def reject_requisitions(self, request, queryset):
        """Bulk reject requisitions"""
        updated = queryset.exclude(status='RECEIVED').update(status='REJECTED')
        self.message_user(request, f'{updated} requisition(s) rejected.')
    reject_requisitions.short_description = 'Reject selected requisitions'
    
    def mark_as_received(self, request, queryset):
        """Mark requisitions as received"""
        from django.utils import timezone
        updated = queryset.filter(status='KITCHEN_APPROVED').update(
            status='RECEIVED',
            received_at=timezone.now(),
            receiver_name=request.user.get_full_name() or request.user.username
        )
        self.message_user(request, f'{updated} requisition(s) marked as received.')
    mark_as_received.short_description = 'Mark as received'


@admin.register(FoodStockRequisitionItem)
class FoodStockRequisitionItemAdmin(BaseAdmin):
    list_display = ['requisition', 'item_number', 'item_description', 'unit', 
                    'weekly_stock', 'in_stock', 'request_quantity', 'inventory_item']
    list_filter = ['requisition__status', 'unit']
    search_fields = ['item_description', 'requisition__requisition_number']
    autocomplete_fields = ['inventory_item', 'requisition']


class ProcurementLineInline(admin.TabularInline):
    model = ProcurementLine
    extra = 0
    fields = [
        'row_number',
        'meal_category',
        'supplier',
        'order_type',
        'food_category',
        'food',
        'uom',
        'unit_cost',
        'inventory_item',
    ]
    autocomplete_fields = ['supplier', 'inventory_item']
    ordering = ['row_number']


@admin.register(ProcurementSheet)
class ProcurementSheetAdmin(BaseAdmin):
    change_list_template = 'admin/meal_requests/procurementsheet/change_list.html'
    list_display = ['project', 'hospital', 'currency', 'year', 'valid_from', 'valid_to', 'updated_at']
    list_filter = ['year', 'currency']
    search_fields = ['project', 'hospital', 'igk', 'cdc']
    readonly_fields = ['created_at', 'updated_at']
    inlines = [ProcurementLineInline]

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                'import-excel/',
                self.admin_site.admin_view(self.import_excel_view),
                name='meal_requests_procurementsheet_import_excel',
            ),
        ]
        return custom_urls + urls

    def import_excel_view(self, request):
        class ImportExcelForm(forms.Form):
            file = forms.FileField()
            create_new_sheet = forms.BooleanField(required=False, initial=True)
            sheet_id = forms.ModelChoiceField(
                queryset=ProcurementSheet.objects.all().order_by('-year', 'project'),
                required=False,
                help_text='Used only if Create new sheet is unchecked.',
            )

        if request.method == 'POST':
            form = ImportExcelForm(request.POST, request.FILES)
            if form.is_valid():
                f = form.cleaned_data['file']
                create_new_sheet = form.cleaned_data['create_new_sheet']
                selected_sheet = form.cleaned_data['sheet_id']

                try:
                    wb = load_workbook(filename=f, data_only=True)
                    ws = wb.active

                    def _norm(v):
                        if v is None:
                            return ''
                        return str(v).strip()

                    header_map = {}
                    scan_max_rows = min(60, ws.max_row or 60)
                    scan_max_cols = min(30, ws.max_column or 30)
                    for r in range(1, scan_max_rows + 1):
                        for c in range(1, scan_max_cols + 1):
                            val = _norm(ws.cell(row=r, column=c).value).upper()
                            if val in {'PROJECT', 'IGK', 'CDC', 'HOSPITAL', 'CURRENCY', 'YEAR', 'VALID FROM', 'VALID FROM/TO', 'VALID FROM TO', 'VALID TO'}:
                                header_map[val] = (r, c)

                    def _adjacent_value(key):
                        pos = header_map.get(key)
                        if not pos:
                            return None
                        r, c = pos
                        return ws.cell(row=r, column=c + 1).value

                    project = _adjacent_value('PROJECT')
                    igk = _adjacent_value('IGK')
                    cdc = _adjacent_value('CDC')
                    hospital = _adjacent_value('HOSPITAL')
                    currency = _adjacent_value('CURRENCY')
                    year = _adjacent_value('YEAR')
                    valid_from = _adjacent_value('VALID FROM')
                    valid_to = _adjacent_value('VALID TO')

                    if not year:
                        for v in [ws.cell(row=1, column=1).value, ws.cell(row=2, column=1).value]:
                            try:
                                y = int(str(v).strip())
                                year = y
                                break
                            except Exception:
                                continue

                    with transaction.atomic():
                        if create_new_sheet:
                            if not year:
                                raise ValueError('Could not determine YEAR from the Excel file. Please ensure a YEAR header exists.')
                            sheet = ProcurementSheet.objects.create(
                                project=_norm(project) or 'Procurement Sheet',
                                igk=_norm(igk),
                                cdc=_norm(cdc),
                                hospital=_norm(hospital),
                                currency=_norm(currency) or 'UGX',
                                year=int(year),
                                valid_from=valid_from if hasattr(valid_from, 'year') else None,
                                valid_to=valid_to if hasattr(valid_to, 'year') else None,
                            )
                        else:
                            if not selected_sheet:
                                raise ValueError('Select an existing sheet, or check Create new sheet.')
                            sheet = selected_sheet

                        header_row = None
                        col_index = {}
                        required_headers = {'MEAL CATEGORY', 'SUPPLIER', 'ORDER TYPE', 'FOOD CATEGORY', 'FOOD'}
                        month_headers = {
                            'JANUARY': 1,
                            'FEBRUARY': 2,
                            'MARCH': 3,
                            'APRIL': 4,
                            'MAY': 5,
                            'JUNE': 6,
                            'JULY': 7,
                            'AUGUST': 8,
                            'SEPTEMBER': 9,
                            'OCTOBER': 10,
                            'NOVEMBER': 11,
                            'DECEMBER': 12,
                        }

                        for r in range(1, min(ws.max_row or 2000, 200) + 1):
                            row_vals = [_norm(ws.cell(row=r, column=c).value).upper() for c in range(1, scan_max_cols + 1)]
                            if required_headers.issubset(set(row_vals)):
                                header_row = r
                                for idx, name in enumerate(row_vals, start=1):
                                    if name in required_headers or name in {'UOM', 'U/M', 'UM', 'UNIT COST', 'COST'} or name in month_headers:
                                        col_index[name] = idx
                                break

                        if not header_row:
                            raise ValueError('Could not find the table header row. Make sure the Excel contains MEAL CATEGORY, SUPPLIER, ORDER TYPE, FOOD CATEGORY, FOOD.')

                        def _col(*names):
                            for n in names:
                                if n in col_index:
                                    return col_index[n]
                            return None

                        c_meal = _col('MEAL CATEGORY')
                        c_supplier = _col('SUPPLIER')
                        c_order_type = _col('ORDER TYPE')
                        c_food_cat = _col('FOOD CATEGORY')
                        c_food = _col('FOOD')
                        c_uom = _col('UOM', 'U/M', 'UM')
                        c_cost = _col('UNIT COST', 'COST')

                        created_lines = 0
                        row_number = 1
                        for r in range(header_row + 1, (ws.max_row or header_row) + 1):
                            food_val = ws.cell(row=r, column=c_food).value if c_food else None
                            if food_val is None or _norm(food_val) == '':
                                continue

                            supplier_name = _norm(ws.cell(row=r, column=c_supplier).value) if c_supplier else ''
                            supplier_obj = None
                            if supplier_name:
                                supplier_obj, _ = Supplier.objects.get_or_create(name=supplier_name)

                            order_type = (_norm(ws.cell(row=r, column=c_order_type).value) or 'WEEKLY').upper()
                            if order_type not in {'WEEKLY', 'MONTHLY', 'ON_DEMAND'}:
                                order_type = 'WEEKLY'

                            unit_cost = ws.cell(row=r, column=c_cost).value if c_cost else 0
                            try:
                                unit_cost = float(unit_cost or 0)
                            except Exception:
                                unit_cost = 0

                            line = ProcurementLine.objects.create(
                                sheet=sheet,
                                row_number=row_number,
                                meal_category=_norm(ws.cell(row=r, column=c_meal).value) if c_meal else '',
                                supplier=supplier_obj,
                                order_type=order_type,
                                food_category=_norm(ws.cell(row=r, column=c_food_cat).value) if c_food_cat else '',
                                food=_norm(food_val),
                                uom=_norm(ws.cell(row=r, column=c_uom).value) if c_uom else '',
                                unit_cost=unit_cost,
                            )

                            months_to_create = []
                            for label, month_num in month_headers.items():
                                col = col_index.get(label)
                                if not col:
                                    continue
                                v = ws.cell(row=r, column=col).value
                                qty = 0
                                if v is not None and str(v).strip() != '':
                                    try:
                                        qty = float(v)
                                    except Exception:
                                        qty = 0
                                months_to_create.append(
                                    ProcurementLineMonth(line=line, month=month_num, quantity=qty)
                                )

                            existing_months = {m.month for m in months_to_create}
                            for m in range(1, 13):
                                if m not in existing_months:
                                    months_to_create.append(ProcurementLineMonth(line=line, month=m, quantity=0))

                            ProcurementLineMonth.objects.bulk_create(months_to_create)

                            created_lines += 1
                            row_number += 1

                    self.message_user(
                        request,
                        f'Imported {created_lines} line(s) successfully.',
                        level=messages.SUCCESS,
                    )
                    return HttpResponseRedirect('../')
                except Exception as e:
                    self.message_user(request, f'Import failed: {e}', level=messages.ERROR)
        else:
            form = ImportExcelForm()

        context = dict(
            self.admin_site.each_context(request),
            opts=self.model._meta,
            form=form,
            title='Import Excel',
        )
        return TemplateResponse(request, 'admin/meal_requests/procurementsheet/import_excel.html', context)

    fieldsets = (
        ('Sheet Header', {
            'fields': ('project', 'hospital', 'currency', 'year', 'valid_from', 'valid_to')
        }),
        ('Codes', {
            'fields': ('igk', 'cdc'),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )


class ProcurementLineMonthInline(admin.TabularInline):
    model = ProcurementLineMonth
    extra = 0
    fields = ['month', 'quantity']
    ordering = ['month']


@admin.register(ProcurementLine)
class ProcurementLineAdmin(BaseAdmin):
    list_display = ['sheet', 'row_number', 'meal_category', 'food_category', 'food', 'uom', 'unit_cost', 'supplier']
    list_filter = ['sheet__year', 'order_type', 'meal_category', 'food_category', 'supplier']
    search_fields = ['food', 'food_category', 'supplier__name', 'sheet__project']
    autocomplete_fields = ['sheet', 'supplier', 'inventory_item']
    inlines = [ProcurementLineMonthInline]
    ordering = ['sheet', 'row_number']

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        line = form.instance
        existing = set(line.months.values_list('month', flat=True))
        missing = [m for m in range(1, 13) if m not in existing]
        ProcurementLineMonth.objects.bulk_create(
            [ProcurementLineMonth(line=line, month=m, quantity=0) for m in missing]
        )


@admin.register(ProcurementLineMonth)
class ProcurementLineMonthAdmin(admin.ModelAdmin):
    list_display = ['line', 'month', 'quantity']
    list_filter = ['month', 'line__sheet__year']
    search_fields = ['line__food', 'line__sheet__project']


class InventoryItemPriceHistoryInline(admin.TabularInline):
    """Inline to display price history for inventory items"""
    model = InventoryItemPriceHistory
    extra = 0
    fields = ['price', 'currency', 'effective_date', 'end_date', 'changed_by', 'notes']
    readonly_fields = ['created_at', 'changed_by']
    can_delete = False
    verbose_name = 'Price History'
    verbose_name_plural = 'Price Histories'


class ItemSupplierPriceHistoryInline(admin.TabularInline):
    """Inline to display price history for supplier-specific pricing"""
    model = ItemSupplierPriceHistory
    extra = 0
    fields = ['price', 'currency', 'effective_date', 'end_date', 'changed_by', 'notes']
    readonly_fields = ['created_at', 'changed_by']
    can_delete = False
    verbose_name = 'Price History'
    verbose_name_plural = 'Price Histories'


@admin.register(InventoryItemPriceHistory)
class InventoryItemPriceHistoryAdmin(BaseAdmin):
    list_display = ['inventory_item', 'price', 'currency', 'effective_date', 'end_date', 'changed_by', 'created_at']
    list_filter = ['effective_date', 'inventory_item__category']
    search_fields = ['inventory_item__name', 'changed_by__username']
    readonly_fields = ['inventory_item', 'price', 'currency', 'effective_date', 'end_date', 'changed_by', 'notes', 'created_at']
    date_hierarchy = 'effective_date'
    ordering = ['-effective_date']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
    
    fieldsets = (
        ('Item & Price', {
            'fields': ('inventory_item', 'price', 'currency')
        }),
        ('Period', {
            'fields': ('effective_date', 'end_date')
        }),
        ('Change Details', {
            'fields': ('changed_by', 'notes')
        }),
        ('Metadata', {
            'fields': ('created_at',),
            'classes': ('collapse',)
        }),
    )


@admin.register(ItemSupplierPriceHistory)
class ItemSupplierPriceHistoryAdmin(BaseAdmin):
    list_display = ['item_supplier', 'supplier_name', 'price', 'currency', 'effective_date', 'end_date', 'changed_by']
    list_filter = ['effective_date', 'item_supplier__supplier']
    search_fields = ['item_supplier__inventory_item__name', 'item_supplier__supplier__name', 'changed_by__username']
    readonly_fields = ['item_supplier', 'price', 'currency', 'effective_date', 'end_date', 'changed_by', 'notes', 'created_at']
    date_hierarchy = 'effective_date'
    ordering = ['-effective_date']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
    
    fieldsets = (
        ('Supplier & Item', {
            'fields': ('item_supplier', 'price', 'currency')
        }),
        ('Period', {
            'fields': ('effective_date', 'end_date')
        }),
        ('Change Details', {
            'fields': ('changed_by', 'notes')
        }),
        ('Metadata', {
            'fields': ('created_at',),
            'classes': ('collapse',)
        }),
    )
    
    def supplier_name(self, obj):
        return obj.item_supplier.supplier.name
    supplier_name.short_description = 'Supplier'


class PurchaseOrderLineInline(admin.TabularInline):
    model = PurchaseOrderLine
    extra = 0
    readonly_fields = ['inventory_item', 'quantity_ordered', 'quantity_received', 'unit', 'unit_cost']
    can_delete = False


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(BaseAdmin):
    list_display = ['order_number', 'supplier', 'status', 'order_date', 'expected_date', 'currency', 'created_by']
    list_filter = ['status', 'supplier', 'order_date']
    search_fields = ['order_number', 'supplier__name']
    readonly_fields = ['order_number', 'status', 'created_by', 'approved_by', 'approved_at']
    inlines = [PurchaseOrderLineInline]


@admin.register(InventoryBatch)
class InventoryBatchAdmin(BaseAdmin):
    list_display = ['inventory_item', 'batch_number', 'supplier', 'received_date', 'expiry_date', 'quantity_remaining', 'currency', 'unit_cost']
    list_filter = ['expiry_date', 'supplier', 'inventory_item__category']
    search_fields = ['inventory_item__name', 'batch_number', 'supplier__name']
    readonly_fields = ['inventory_item', 'batch_number', 'supplier', 'received_date', 'expiry_date', 'quantity_received', 'quantity_remaining', 'unit_cost', 'currency', 'notes', 'created_at']

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class InventoryStocktakeLineInline(admin.TabularInline):
    model = InventoryStocktakeLine
    extra = 0
    readonly_fields = ['inventory_item', 'system_quantity', 'counted_quantity', 'notes']
    can_delete = False


@admin.register(InventoryStocktake)
class InventoryStocktakeAdmin(BaseAdmin):
    list_display = ['reference', 'status', 'opened_by', 'opened_at', 'posted_by', 'posted_at']
    list_filter = ['status', 'opened_at']
    search_fields = ['reference', 'notes']
    readonly_fields = ['reference', 'status', 'opened_by', 'opened_at', 'posted_by', 'posted_at']
    inlines = [InventoryStocktakeLineInline]


@admin.register(GoodsReceipt)
class GoodsReceiptAdmin(BaseAdmin):
    list_display = ['receipt_number', 'purchase_order', 'invoice_number', 'invoice_total', 'currency', 'received_at', 'received_by']
    list_filter = ['received_at', 'purchase_order__supplier']
    search_fields = ['receipt_number', 'purchase_order__order_number', 'supplier_reference']
    readonly_fields = ['receipt_number', 'purchase_order', 'received_by', 'received_at',
                       'supplier_reference', 'invoice_number', 'invoice_date',
                       'invoice_total', 'currency', 'notes']

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
