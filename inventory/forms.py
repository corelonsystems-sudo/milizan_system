from django import forms

from .models import StockAdjustment


class AdjustmentForm(forms.ModelForm):
    quantity_after = forms.IntegerField(min_value=0, label='New physical count')

    class Meta:
        model = StockAdjustment
        fields = ['product', 'quantity_after', 'reason', 'notes']
