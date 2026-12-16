from django import forms
from .models import (
    LaundryMachine, MachineType, FabricType, Detergent, ShoeWashLog,
    DetergentStockMovement, DetergentMonthlyConsumption, MachineDosingStandard,
)


class MachineTypeForm(forms.ModelForm):
    """Form for creating and editing machine types"""
    class Meta:
        model = MachineType
        fields = ['name', 'area', 'description', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Washing Machine, Hydroextractor, Dryer'
            }),
            'area': forms.Select(attrs={
                'class': 'form-select'
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Brief description of the machine type...'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Any additional notes...'
            }),
        }


class LaundryMachineForm(forms.ModelForm):
    """Form for creating and editing laundry machines"""
    class Meta:
        model = LaundryMachine
        fields = ['machine_type', 'name', 'model', 'capacity_kg', 'location', 'is_active', 'notes']
        widgets = {
            'machine_type': forms.Select(attrs={
                'class': 'form-select'
            }),
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Machine name/identifier'
            }),
            'model': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Machine model'
            }),
            'capacity_kg': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'placeholder': 'Maximum capacity in kg'
            }),
            'location': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Machine location'
            }),
            'is_active': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Any additional notes...'
            }),
        }


class FabricTypeForm(forms.ModelForm):
    """Form for creating and editing fabric types"""
    class Meta:
        model = FabricType
        fields = ['name', 'wash_program', 'description', 'wash_temperature', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Cotton, Polyester, Wool'
            }),
            'wash_program': forms.Select(attrs={
                'class': 'form-select'
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Brief description of the fabric type...'
            }),
            'wash_temperature': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., 30°C, 40°C, Cold'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Any additional notes...'
            }),
        }


class DetergentForm(forms.ModelForm):
    """Form for creating and editing detergents"""
    class Meta:
        model = Detergent
        fields = ['name', 'brand', 'applied_program', 'standard_dose_grams_per_kg',
                  'container_size_liters', 'local_price_per_container',
                  'cost_per_liter_eur', 'description', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Detergent name'
            }),
            'brand': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Brand name'
            }),
            'applied_program': forms.Select(attrs={
                'class': 'form-select'
            }),
            'standard_dose_grams_per_kg': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'placeholder': 'e.g., 10'
            }),
            'container_size_liters': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.001',
                'placeholder': 'e.g., 20'
            }),
            'local_price_per_container': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'placeholder': 'UGX per container'
            }),
            'cost_per_liter_eur': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.001',
                'placeholder': 'EUR per litre'
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Brief description...'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Any additional notes...'
            }),
        }


class ShoeWashLogForm(forms.ModelForm):
    """Form for recording a day of shoes washed"""
    class Meta:
        model = ShoeWashLog
        fields = ['date', 'medical_pairs', 'non_medical_pairs', 'notes']
        widgets = {
            'date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'medical_pairs': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'placeholder': 'Medical shoes (pcs)'
            }),
            'non_medical_pairs': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'placeholder': 'Non-medical shoes (pcs)'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Any additional notes...'
            }),
        }


class DetergentStockMovementForm(forms.ModelForm):
    """Form for recording a detergent stock movement"""
    class Meta:
        model = DetergentStockMovement
        fields = ['detergent', 'movement_type', 'date', 'liters', 'reference', 'unit_cost', 'notes']
        widgets = {
            'detergent': forms.Select(attrs={'class': 'form-select'}),
            'movement_type': forms.Select(attrs={'class': 'form-select'}),
            'date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'liters': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.001',
                'placeholder': 'Litres'
            }),
            'reference': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Container, cargo or purchase reference'
            }),
            'unit_cost': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'placeholder': 'UGX per litre (optional)'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Any additional notes...'
            }),
        }


class DetergentMonthlyConsumptionForm(forms.ModelForm):
    """Form for entering actual litres used on a machine in a month"""
    month = forms.ChoiceField(
        choices=[(i, label) for i, label in enumerate(
            ['January', 'February', 'March', 'April', 'May', 'June', 'July',
             'August', 'September', 'October', 'November', 'December'], start=1)],
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = DetergentMonthlyConsumption
        fields = ['detergent', 'machine', 'year', 'month', 'liters', 'notes']
        widgets = {
            'detergent': forms.Select(attrs={'class': 'form-select'}),
            'machine': forms.Select(attrs={'class': 'form-select'}),
            'year': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '2000',
                'placeholder': 'e.g., 2026'
            }),
            'liters': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.001',
                'placeholder': 'Litres used'
            }),
            'notes': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Optional note'
            }),
        }


class MachineDosingStandardForm(forms.ModelForm):
    """Form for setting standard grams dosed per cycle"""
    class Meta:
        model = MachineDosingStandard
        fields = ['detergent', 'machine', 'applies_to', 'grams_per_cycle']
        widgets = {
            'detergent': forms.Select(attrs={'class': 'form-select'}),
            'machine': forms.Select(attrs={'class': 'form-select'}),
            'applies_to': forms.Select(attrs={'class': 'form-select'}),
            'grams_per_cycle': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'placeholder': 'e.g., 260'
            }),
        }
