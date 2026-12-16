from django import forms
from django.forms import inlineformset_factory
from .models import (
    MealRequest, MealRequestItem, SnackRequest, SpecialRequest,
    Department, Ward, DietType,
    FoodStockRequisition, FoodStockRequisitionItem,
    InventoryItem
)


class KitchenManualMealRequestForm(forms.ModelForm):
    """Form for kitchen staff to manually enter meal requests from paper forms"""
    
    class Meta:
        model = MealRequest
        fields = [
            'ward', 'department', 'date', 'nurse_name',
            'extra_snacks_requested', 'snack_notes',
            'decaffeinated_mothers', 'notes'
        ]
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'ward': forms.Select(attrs={'class': 'form-select'}),
            'department': forms.Select(attrs={'class': 'form-select'}),
            'nurse_name': forms.TextInput(attrs={'class': 'form-control'}),
            'snack_notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'e.g., 5 litres milk, 5 bananas, 5 yoghurts'
            }),
            'decaffeinated_mothers': forms.NumberInput(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
        labels = {
            'ward': 'Ward/Unit',
            'department': 'Department',
            'date': 'Date',
            'nurse_name': 'Nurse Name',
            'snack_notes': 'Snack Details',
            'decaffeinated_mothers': 'Breastfeeding Mothers',
            'notes': 'Additional Notes',
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


class MealRequestForm(forms.ModelForm):
    """Main meal request form matching the hospital form"""
    
    class Meta:
        model = MealRequest
        fields = [
            'ward', 'department', 'date', 'nurse_name',
            'extra_snacks_requested', 'snack_notes',
            'decaffeinated_mothers', 'notes'
        ]
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'ward': forms.Select(attrs={'class': 'form-select'}),
            'department': forms.Select(attrs={'class': 'form-select'}),
            'nurse_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nurse name'}),
            # 'extra_snacks_requested': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'snack_notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'e.g., 5 litres milk, 5 bananas, 5 yoghurts'
            }),
            'special_requests_type': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Specify type'
            }),
            'special_requests_number': forms.NumberInput(attrs={'class': 'form-control'}),
            'decaffeinated_mothers': forms.NumberInput(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
        labels = {
            'ward': 'Ward/Unit',
            'department': 'Department',
            'date': 'Date',
            'nurse_name': 'Nurse Name',
            # 'extra_snacks_requested': 'Extra Snacks Requested?',
            'snack_notes': 'Snack Details',
            'special_requests_type': 'Special Requests (Type)',
            'special_requests_number': 'Special Requests (Number)',
            'decaffeinated_mothers': 'Brestfeeding Mothers ',
            'notes': 'Additional Notes',
        }


class MealRequestItemForm(forms.ModelForm):
    """Individual meal item form"""
    
    # Meal period is derived from meal_type, shown as read-only info
    meal_period_display = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'readonly': 'readonly',
            'placeholder': 'Auto-filled from meal type'
        }),
        label='Meal Period'
    )
    
    class Meta:
        model = MealRequestItem
        fields = [
            'meal_type',
            # Old fields (kept for backward compatibility)
            'normal_diet_qty', 'low_diet_qty', 'high_diet_qty',
            'liquid_diet_qty', 'children_4_plus_qty', 'children_2_4_qty',
            'relatives_qty',
            # New cross-tabulation fields
            'child4_normal_qty', 'child4_smatched_qty', 'child4_light_qty', 'child4_liquid_qty',
            'child24_normal_qty', 'child24_smatched_qty', 'child24_light_qty', 'child24_liquid_qty',
            'relatives_normal_qty', 'relatives_smatched_qty', 'relatives_light_qty', 'relatives_liquid_qty',
            # Other fields
            'patient_breakfast',
            'dinner_breakfast_combo', 'notes'
        ]
        widgets = {
            'meal_type': forms.Select(attrs={'class': 'form-select'}),
            # Old diet fields
            'normal_diet_qty': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'low_diet_qty': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'high_diet_qty': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'liquid_diet_qty': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'children_4_plus_qty': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'children_2_4_qty': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'relatives_qty': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            # New cross-tabulation fields
            'child4_normal_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'child4_smatched_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'child4_light_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'child4_liquid_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'child24_normal_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'child24_smatched_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'child24_light_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'child24_liquid_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'relatives_normal_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'relatives_smatched_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'relatives_light_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            'relatives_liquid_qty': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 0}),
            # Other fields
            'patient_breakfast': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'dinner_breakfast_combo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }


class SnackRequestForm(forms.ModelForm):
    """Extra snack request form"""
    
    class Meta:
        model = SnackRequest
        fields = ['snack_type', 'quantity', 'unit', 'notes']
        widgets = {
            'snack_type': forms.Select(attrs={'class': 'form-select'}),
            'quantity': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'unit': forms.TextInput(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }


class SpecialRequestForm(forms.ModelForm):
    """Individual special request form"""
    class Meta:
        model = SpecialRequest
        fields = ['request_type', 'consumer_type', 'quantity']
        widgets = {
            'request_type': forms.Select(attrs={'class': 'form-select'}),
            'consumer_type': forms.Select(attrs={'class': 'form-select'}),
            'quantity': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
        }
        labels = {
            'request_type': 'Special Request',
            'consumer_type': 'Consumer',
            'quantity': 'Quantity',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Special requests are optional; skip fully-empty extra forms.
        for field in self.fields.values():
            field.required = False


# Formsets for inline forms
MealRequestItemFormSet = inlineformset_factory(
    MealRequest,
    MealRequestItem,
    form=MealRequestItemForm,
    extra=1,  # Start with 1 meal item, user can add more
    can_delete=True,
    can_delete_extra=True
)

# Kitchen-specific formsets with more extra forms for manual entry
KitchenMealRequestItemFormSet = inlineformset_factory(
    MealRequest,
    MealRequestItem,
    form=MealRequestItemForm,
    extra=1,  # Start with 1 meal item for manual entry
    can_delete=True,
    can_delete_extra=True
)

KitchenSnackRequestFormSet = inlineformset_factory(
    MealRequest,
    SnackRequest,
    form=SnackRequestForm,
    extra=1,  # Start with 1 snack item for manual entry
    can_delete=True,
    can_delete_extra=True
)

KitchenSpecialRequestFormSet = inlineformset_factory(
    MealRequest,
    SpecialRequest,
    form=SpecialRequestForm,
    extra=1,  # Start with 1 special request for manual entry
    can_delete=True,
    can_delete_extra=True
)

SnackRequestFormSet = inlineformset_factory(
    MealRequest,
    SnackRequest,
    form=SnackRequestForm,
    extra=1,  # Start with 1 snack item, user can add more
    can_delete=True,
    can_delete_extra=True  # Allow deleting extra forms (newly added items)
)

SpecialRequestFormSet = inlineformset_factory(
    MealRequest,
    SpecialRequest,
    form=SpecialRequestForm,
    extra=1,
    can_delete=True,
    can_delete_extra=True
)


class KitchenConfirmationForm(forms.Form):
    """Kitchen staff confirmation form"""
    status = forms.ChoiceField(
        choices=[
            ('CONFIRMED', 'Confirm Order'),
            ('REJECTED', 'Reject Order'),
            ('FINALIZED', 'Finalize Order'),
            ('DELIVERED', 'Mark as Delivered'),
        ],
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    kitchen_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        label='Kitchen Notes'
    )
    rejection_reason = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2,
                                     'placeholder': 'Required when rejecting an order'}),
        label='Rejection Reason'
    )

    estimated_time = forms.DurationField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g., 1:30:00 for 1.5 hours'
        }),
        label='Estimated Preparation Time'
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('status') == 'REJECTED' and not cleaned.get('rejection_reason', '').strip():
            self.add_error('rejection_reason', 'A rejection reason is required when rejecting an order.')
        return cleaned


class OrderFilterForm(forms.Form):
    """Filter form for orders"""
    status = forms.ChoiceField(
        required=False,
        choices=[('', 'All Status')] + MealRequest.STATUS_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True),
        required=False,
        empty_label="All Departments",
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    ward = forms.ModelChoiceField(
        queryset=Ward.objects.filter(is_active=True),
        required=False,
        empty_label="All Wards",
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    date_from = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})
    )
    date_to = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})
    )


class ReportGenerationForm(forms.Form):
    """Form for generating monthly reports"""
    month = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'month', 'class': 'form-control'}),
        label='Select Month'
    )
    include_charts = forms.BooleanField(
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        label='Include Charts'
    )
    format = forms.ChoiceField(
        choices=[
            ('PDF', 'PDF'),
            ('EXCEL', 'Excel'),
        ],
        widget=forms.Select(attrs={'class': 'form-select'}),
        label='Report Format'
    )


class FoodStockRequisitionForm(forms.ModelForm):
    """Weekly Food Stock Requisition Form"""
    
    class Meta:
        model = FoodStockRequisition
        fields = [
            'ward', 'order_date', 'requestor_name', 'notes'
        ]
        widgets = {
            'ward': forms.Select(attrs={'class': 'form-select'}),
            'order_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'requestor_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter your name'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Additional notes (optional)'}),
        }
        labels = {
            'ward': 'Ward',
            'order_date': 'Order Date',
            'requestor_name': 'Requestor Name',
            'notes': 'Notes',
        }


class FoodStockRequisitionItemForm(forms.ModelForm):
    """Individual food stock requisition item form"""
    
    inventory_item = forms.ModelChoiceField(
        queryset=InventoryItem.objects.filter(visible_in_food_stock=True).order_by('name'),
        required=False,
        widget=forms.Select(attrs={'class': 'form-select inventory-item-select'}),
        label='Inventory Item'
    )
    
    class Meta:
        model = FoodStockRequisitionItem
        fields = [
            'inventory_item', 'item_number', 'item_description', 'unit',
            'weekly_stock', 'in_stock', 'request_quantity', 'delivered_quantity', 'delivery_notes'
        ]
        widgets = {
            'item_number': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'item_description': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., SUGAR, BLACK TEA'}),
            'unit': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., KGS, BOX'}),
            'weekly_stock': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'step': '0.01'}),
            'in_stock': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'step': '0.01'}),
            'request_quantity': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'step': '0.01'}),
        }
        labels = {
            'item_number': 'NO',
            'item_description': 'Item Description',
            'unit': 'Units',
            'weekly_stock': 'Weekly Stock',
            'in_stock': 'In Stock',
            'request_quantity': 'Request',
        }


# Formset for inline food stock requisition items
FoodStockRequisitionItemFormSet = inlineformset_factory(
    FoodStockRequisition,
    FoodStockRequisitionItem,
    form=FoodStockRequisitionItemForm,
    extra=5,  # Start with 5 items
    can_delete=True,
    can_delete_extra=True
)
