from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.db import transaction
from django.forms import modelform_factory
from django.views.decorators.http import require_http_methods
from django.db.models import Sum, Q, F, Count
from django.utils import timezone
import json
from datetime import datetime
from io import BytesIO
from .models import BudgetCategory, Budget, Expense, ExpenseReport
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
from openpyxl.utils import get_column_letter
from accounts.decorators import module_permission_required


@login_required
@module_permission_required('budget', 'view')
def budget_dashboard(request):
    """Budget dashboard"""
    total_budgets = Budget.objects.count()
    total_expenses = Expense.objects.filter(status='paid').aggregate(total=Sum('amount'))['total'] or 0
    pending_expenses = Expense.objects.filter(status='pending').count()
    over_budget_count = Budget.objects.filter(spent_amount__gt=F('allocated_amount')).count()
    
    recent_expenses = Expense.objects.all()[:5]
    budgets = Budget.objects.all()[:10]
    
    context = {
        'total_budgets': total_budgets,
        'total_expenses': total_expenses,
        'pending_expenses': pending_expenses,
        'over_budget_count': over_budget_count,
        'recent_expenses': recent_expenses,
        'budgets': budgets,
    }
    return render(request, 'budget/dashboard.html', context)


@login_required
@module_permission_required('budget', 'view')
def budget_list(request):
    """List all budgets"""
    budgets = Budget.objects.all()
    return render(request, 'budget/budget_list.html', {'budgets': budgets})


@login_required
@module_permission_required('budget', 'view')
def expense_list(request):
    """List all expenses"""
    expenses = Expense.objects.all()
    return render(request, 'budget/expense_list.html', {'expenses': expenses})


@login_required
@module_permission_required('budget', 'view')
def category_list(request):
    """List budget categories"""
    categories = BudgetCategory.objects.filter(is_active=True)
    return render(request, 'budget/category_list.html', {'categories': categories})


@login_required
@module_permission_required('budget', 'view')
def category_detail(request, pk):
    """Category detail: budgets and expenses in this category"""
    category = get_object_or_404(BudgetCategory, pk=pk)
    budgets = Budget.objects.filter(category=category).order_by('-start_date')
    expenses = Expense.objects.filter(category=category).select_related('budget').order_by('-expense_date')[:50]
    return render(request, 'budget/category_detail.html', {
        'category': category,
        'budgets': budgets,
        'expenses': expenses,
    })


# AJAX Views
@login_required
@module_permission_required('budget', 'create')
@require_http_methods(["POST"])
def category_create_ajax(request):
    """Create budget category via AJAX"""
    try:
        data = json.loads(request.body)
        category = BudgetCategory.objects.create(
            name=data['name'],
            description=data.get('description', '')
        )
        return JsonResponse({
            'success': True,
            'message': 'Category created successfully',
            'category': {'id': category.id, 'name': category.name}
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('budget', 'view')
def category_get_ajax(request, pk):
    category = get_object_or_404(BudgetCategory, pk=pk)
    return JsonResponse({'success': True, 'category': {
        'id': category.id, 'name': category.name,
        'description': category.description, 'is_active': category.is_active,
    }})


@login_required
@module_permission_required('budget', 'edit')
@require_http_methods(["POST"])
def category_update_ajax(request, pk):
    category = get_object_or_404(BudgetCategory, pk=pk)
    try:
        data = json.loads(request.body)
        category.name = data.get('name', category.name)
        category.description = data.get('description', category.description)
        if 'is_active' in data:
            category.is_active = data['is_active'] in (True, 'on', 'true', '1')
        category.full_clean()
        category.save()
        return JsonResponse({'success': True, 'message': 'Category updated successfully'})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('budget', 'delete')
@require_http_methods(["POST"])
def category_delete_ajax(request, pk):
    category = get_object_or_404(BudgetCategory, pk=pk)
    if category.budgets.exists() or category.expenses.exists():
        return JsonResponse({
            'success': False,
            'message': 'Cannot delete a category that has budgets or expenses. Deactivate it instead.',
        }, status=400)
    category.delete()
    return JsonResponse({'success': True, 'message': 'Category deleted'})


@login_required
@module_permission_required('budget', 'view')
def budget_get_ajax(request, pk):
    budget = get_object_or_404(Budget, pk=pk)
    return JsonResponse({'success': True, 'budget': {
        'id': budget.id, 'name': budget.name, 'category_id': budget.category_id,
        'period_type': budget.period_type,
        'start_date': str(budget.start_date), 'end_date': str(budget.end_date),
        'allocated_amount': str(budget.allocated_amount), 'notes': budget.notes,
    }})


@login_required
@module_permission_required('budget', 'edit')
@require_http_methods(["POST"])
def budget_update_ajax(request, pk):
    budget = get_object_or_404(Budget.objects.select_for_update(), pk=pk)
    try:
        data = json.loads(request.body)
        budget.name = data.get('name', budget.name)
        if data.get('category'):
            budget.category_id = data['category']
        if data.get('period_type') in dict(Budget.PERIOD_CHOICES):
            budget.period_type = data['period_type']
        budget.start_date = data.get('start_date', budget.start_date)
        budget.end_date = data.get('end_date', budget.end_date)
        if data.get('allocated_amount') not in (None, ''):
            budget.allocated_amount = data['allocated_amount']
        budget.notes = data.get('notes', budget.notes)
        budget.full_clean(exclude=['created_by'])
        budget.save()
        return JsonResponse({'success': True, 'message': 'Budget updated successfully'})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('budget', 'delete')
@require_http_methods(["POST"])
def budget_delete_ajax(request, pk):
    budget = get_object_or_404(Budget, pk=pk)
    if budget.expenses.exists():
        return JsonResponse({
            'success': False,
            'message': 'Cannot delete a budget with recorded expenses.',
        }, status=400)
    budget.delete()
    return JsonResponse({'success': True, 'message': 'Budget deleted'})


@login_required
@module_permission_required('budget', 'create')
@require_http_methods(["POST"])
def budget_create_ajax(request):
    """Create budget via AJAX"""
    try:
        data = json.loads(request.body)
        budget = Budget.objects.create(
            name=data['name'],
            category_id=data['category'],
            period_type=data['period_type'],
            start_date=data['start_date'],
            end_date=data['end_date'],
            allocated_amount=data['allocated_amount'],
            notes=data.get('notes', ''),
            created_by=request.user
        )
        return JsonResponse({
            'success': True,
            'message': 'Budget created successfully',
            'budget': {
                'id': budget.id,
                'name': budget.name,
                'allocated_amount': str(budget.allocated_amount)
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('budget', 'create')
@require_http_methods(["POST"])
def expense_create_ajax(request):
    """Create expense via AJAX"""
    try:
        data = json.loads(request.body)
        expense = Expense.objects.create(
            expense_number=data['expense_number'],
            category_id=data['category'],
            budget_id=data.get('budget') or None,
            expense_type=data['expense_type'],
            description=data['description'],
            amount=data['amount'],
            expense_date=data['expense_date'],
            payment_method=data.get('payment_method', ''),
            payment_reference=data.get('payment_reference', ''),
            vendor=data.get('vendor', ''),
            status='pending',
            notes=data.get('notes', ''),
            requested_by=request.user
        )
        return JsonResponse({
            'success': True,
            'message': 'Expense recorded successfully',
            'expense': {
                'id': expense.id,
                'expense_number': expense.expense_number,
                'amount': str(expense.amount)
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('budget', 'view')
def expense_detail(request, pk):
    return render(request, 'budget/expense_detail.html', {'expense': get_object_or_404(Expense, pk=pk)})


@login_required
@module_permission_required('budget', 'edit')
@transaction.atomic
def expense_edit(request, pk):
    expense = get_object_or_404(Expense.objects.select_for_update(), pk=pk)
    if expense.status != 'pending':
        messages.error(request, 'Only pending expenses can be edited.')
        return redirect('budget:expense_detail', pk=pk)
    form_class = modelform_factory(Expense, fields=['category', 'budget', 'expense_type', 'expense_date',
                                                    'description', 'amount', 'vendor', 'payment_method', 'notes'])
    form = form_class(request.POST or None, instance=expense)
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('budget:expense_detail', pk=pk)
    return render(request, 'includes/record_form.html', {'form': form, 'title': 'Edit pending expense'})


@login_required
@module_permission_required('budget', 'approve')
@require_http_methods(['POST'])
@transaction.atomic
def expense_transition(request, pk):
    expense = get_object_or_404(Expense.objects.select_for_update(), pk=pk)
    target = request.POST.get('status')
    if (expense.status, target) not in [('pending', 'approved'), ('approved', 'paid')]:
        messages.error(request, 'The expense is no longer in the required state.')
    else:
        expense.status = target
        if target == 'approved':
            expense.approved_by = request.user
        else:
            expense.paid_by = request.user
        expense.save()
    return redirect('budget:expense_detail', pk=pk)


@login_required
@module_permission_required('budget', 'view')
def get_categories_ajax(request):
    """Get all categories for dropdowns"""
    categories = BudgetCategory.objects.filter(is_active=True).values('id', 'name')
    return JsonResponse({'categories': list(categories)})


@login_required
@module_permission_required('budget', 'view')
def get_budgets_ajax(request):
    """Get all budgets for dropdowns"""
    budgets = Budget.objects.all().values('id', 'name', 'allocated_amount', 'spent_amount')
    return JsonResponse({'budgets': list(budgets)})


@login_required
@module_permission_required('budget', 'view')
def budget_detail(request, budget_id):
    """View detailed information about a specific budget"""
    budget = get_object_or_404(Budget, id=budget_id)
    
    # Get all expenses related to this budget
    expenses = Expense.objects.filter(budget=budget).order_by('-expense_date')
    
    # Calculate summary statistics
    paid_expenses = expenses.filter(status='paid').aggregate(
        total=Sum('amount'),
        count=Count('id')
    )
    pending_expenses = expenses.filter(status='pending').aggregate(
        total=Sum('amount'),
        count=Count('id')
    )
    approved_expenses = expenses.filter(status='approved').aggregate(
        total=Sum('amount'),
        count=Count('id')
    )
    
    # Get expenses by type
    expenses_by_type_raw = expenses.filter(status='paid').values('expense_type').annotate(
        total=Sum('amount'),
        count=Count('id')
    ).order_by('-total')
    
    # Format expense types for display
    expenses_by_type = []
    for item in expenses_by_type_raw:
        expense_type_display = item['expense_type'].replace('_', ' ').title()
        expenses_by_type.append({
            'expense_type': item['expense_type'],
            'expense_type_display': expense_type_display,
            'total': item['total'],
            'count': item['count']
        })
    
    context = {
        'budget': budget,
        'expenses': expenses,
        'paid_total': paid_expenses['total'] or 0,
        'paid_count': paid_expenses['count'] or 0,
        'pending_total': pending_expenses['total'] or 0,
        'pending_count': pending_expenses['count'] or 0,
        'approved_total': approved_expenses['total'] or 0,
        'approved_count': approved_expenses['count'] or 0,
        'expenses_by_type': expenses_by_type,
        'budget_json': json.dumps({
            'name': budget.name,
            'category_id': budget.category_id,
            'period_type': budget.period_type,
            'start_date': str(budget.start_date),
            'end_date': str(budget.end_date),
            'allocated_amount': str(budget.allocated_amount),
            'notes': budget.notes,
        }),
    }
    
    return render(request, 'budget/budget_detail.html', context)


@login_required
@module_permission_required('budget', 'export')
def export_expenses_excel(request):
    """Export all expenses to Excel"""
    expenses = Expense.objects.select_related('budget', 'created_by').order_by('-expense_date')
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Expenses"
    
    # Styles
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="2C3E50", end_color="2C3E50", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center")
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    
    # Headers
    headers = ['Date', 'Description', 'Type', 'Budget', 'Vendor', 'Status', 'Amount', 'Created By']
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    
    # Data rows
    for row, expense in enumerate(expenses, 2):
        ws.cell(row=row, column=1, value=expense.expense_date.strftime('%d %b %Y') if expense.expense_date else '').border = thin_border
        ws.cell(row=row, column=2, value=expense.description or '').border = thin_border
        ws.cell(row=row, column=3, value=expense.get_expense_type_display() if hasattr(expense, 'get_expense_type_display') else '').border = thin_border
        ws.cell(row=row, column=4, value=expense.budget.name if expense.budget else '').border = thin_border
        ws.cell(row=row, column=5, value=expense.vendor or '').border = thin_border
        ws.cell(row=row, column=6, value=expense.get_status_display()).border = thin_border
        ws.cell(row=row, column=7, value=float(expense.amount or 0)).border = thin_border
        ws.cell(row=row, column=8, value=expense.created_by.get_full_name() if expense.created_by else '').border = thin_border
    
    # Auto-width columns
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 16
    
    # Create response
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="expenses_export_{timezone.now().strftime("%Y%m%d")}.xlsx"'
    return response
