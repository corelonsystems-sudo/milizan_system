from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.contrib.auth import get_user_model
from django.core.validators import MinValueValidator
from decimal import Decimal

User = get_user_model()


class BudgetCategory(models.Model):
    """Budget categories for organizing expenses"""
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Budget Categories'
    
    def __str__(self):
        return self.name


class Budget(models.Model):
    """Annual or periodic budgets"""
    PERIOD_CHOICES = [
        ('monthly', 'Monthly'),
        ('quarterly', 'Quarterly'),
        ('annual', 'Annual'),
    ]
    
    name = models.CharField(max_length=200)
    category = models.ForeignKey(BudgetCategory, on_delete=models.CASCADE, related_name='budgets')
    period_type = models.CharField(max_length=20, choices=PERIOD_CHOICES)
    start_date = models.DateField()
    end_date = models.DateField()
    allocated_amount = models.DecimalField(max_digits=15, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    spent_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='budgets_created')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-start_date']
    
    def __str__(self):
        return f"{self.name} ({self.start_date} to {self.end_date})"
    
    @property
    def remaining_amount(self):
        return self.allocated_amount - self.spent_amount
    
    @property
    def utilization_percentage(self):
        if self.allocated_amount > 0:
            return (self.spent_amount / self.allocated_amount) * 100
        return 0
    
    @property
    def is_over_budget(self):
        return self.spent_amount > self.allocated_amount


class Expense(models.Model):
    """Track all company expenses"""
    EXPENSE_TYPE_CHOICES = [
        ('raw_materials', 'Raw Materials'),
        ('utilities', 'Utilities'),
        ('salaries', 'Salaries & Wages'),
        ('transport', 'Transport'),
        ('maintenance', 'Maintenance'),
        ('marketing', 'Marketing'),
        ('rent', 'Rent'),
        ('equipment', 'Equipment'),
        ('supplies', 'Office Supplies'),
        ('other', 'Other'),
    ]
    
    PAYMENT_METHOD_CHOICES = [
        ('cash', 'Cash'),
        ('bank_transfer', 'Bank Transfer'),
        ('mobile_money', 'Mobile Money'),
        ('cheque', 'Cheque'),
        ('card', 'Card'),
    ]
    
    STATUS_CHOICES = [
        ('pending', 'Pending Approval'),
        ('approved', 'Approved'),
        ('paid', 'Paid'),
        ('rejected', 'Rejected'),
    ]
    
    expense_number = models.CharField(max_length=50, unique=True)
    category = models.ForeignKey(BudgetCategory, on_delete=models.SET_NULL, null=True, related_name='expenses')
    budget = models.ForeignKey(Budget, on_delete=models.SET_NULL, null=True, blank=True, related_name='expenses')
    expense_type = models.CharField(max_length=50, choices=EXPENSE_TYPE_CHOICES)
    description = models.TextField()
    amount = models.DecimalField(max_digits=15, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    expense_date = models.DateField()
    payment_method = models.CharField(max_length=50, choices=PAYMENT_METHOD_CHOICES, blank=True)
    payment_reference = models.CharField(max_length=100, blank=True)
    vendor = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    receipt_number = models.CharField(max_length=100, blank=True)
    receipt_file = models.FileField(upload_to='expense_receipts/', blank=True, null=True)
    notes = models.TextField(blank=True)
    requested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='expenses_requested')
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='expenses_approved')
    paid_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='expenses_paid')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-expense_date', '-created_at']
    
    def __str__(self):
        return f"{self.expense_number} - {self.description[:50]}"
    
    @transaction.atomic
    def save(self, *args, **kwargs):
        old = Expense.objects.select_for_update().filter(pk=self.pk).first() if self.pk else None
        self.amount = self._meta.get_field('amount').clean(self.amount, self)
        super().save(*args, **kwargs)
        current = Expense.objects.get(pk=self.pk)
        if old and old.status == 'paid' and old.budget_id:
            Budget.objects.filter(pk=old.budget_id).update(spent_amount=models.F('spent_amount') - old.amount)
        if current.status == 'paid' and current.budget_id:
            Budget.objects.filter(pk=current.budget_id).update(spent_amount=models.F('spent_amount') + current.amount)


@receiver(post_delete, sender=Expense)
def remove_paid_expense(sender, instance, **kwargs):
    if instance.status == 'paid' and instance.budget_id:
        Budget.objects.filter(pk=instance.budget_id).update(spent_amount=models.F('spent_amount') - instance.amount)


class ExpenseReport(models.Model):
    """Periodic expense reports"""
    report_number = models.CharField(max_length=50, unique=True)
    title = models.CharField(max_length=200)
    period_start = models.DateField()
    period_end = models.DateField()
    total_expenses = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    total_budgeted = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    summary = models.TextField(blank=True)
    generated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    generated_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-period_end']
    
    def __str__(self):
        return f"{self.report_number} - {self.title}"
    
    @property
    def variance(self):
        return self.total_budgeted - self.total_expenses
    
    @property
    def variance_percentage(self):
        if self.total_budgeted > 0:
            return (self.variance / self.total_budgeted) * 100
        return 0
