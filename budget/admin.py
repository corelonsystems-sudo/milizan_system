from django.db import transaction
from django.contrib import admin
from django.db import transaction
from .models import BudgetCategory, Budget, Expense, ExpenseReport


@admin.register(BudgetCategory)
class BudgetCategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'is_active', 'created_at']
    list_filter = ['is_active']
    search_fields = ['name', 'description']


@admin.register(Budget)
class BudgetAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'period_type', 'start_date', 'end_date', 'allocated_amount', 'spent_amount', 'remaining_amount']
    list_filter = ['period_type', 'category']
    search_fields = ['name']
    date_hierarchy = 'start_date'


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ['expense_number', 'expense_type', 'description', 'amount', 'expense_date', 'status', 'vendor']
    @transaction.atomic
    def save_model(self, request, obj, form, change):
        obj.save()
    @transaction.atomic
    def delete_model(self, request, obj):
        obj.delete()
    list_filter = ['status', 'expense_type', 'expense_date']
    search_fields = ['expense_number', 'description', 'vendor']
    date_hierarchy = 'expense_date'


@admin.register(ExpenseReport)
class ExpenseReportAdmin(admin.ModelAdmin):
    list_display = ['report_number', 'title', 'period_start', 'period_end', 'total_expenses', 'total_budgeted']
    date_hierarchy = 'period_end'
