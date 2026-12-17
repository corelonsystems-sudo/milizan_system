from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods
from django.db.models import Sum
from django.utils import timezone
from decimal import Decimal
import json
from io import BytesIO
from .models import Invoice, Payment, Receipt, TaxReport, CompanyProfile
from .emails import send_invoice_email, send_receipt_email
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
from openpyxl.utils import get_column_letter
from accounts.decorators import module_permission_required


@login_required
@module_permission_required('billing', 'view')
def billing_dashboard(request):
    """Billing dashboard"""
    from django.db.models import Sum
    invoices = Invoice.objects.all()
    payments = Payment.objects.select_related('invoice__sale__customer').order_by('-payment_date')[:8]
    outstanding = [inv for inv in invoices if inv.balance_due > 0]
    context = {
        'total_invoices': invoices.count(),
        'total_outstanding': sum(inv.balance_due for inv in outstanding),
        'overdue_count': sum(1 for inv in invoices if inv.is_overdue),
        'total_collected': payments.model.objects.aggregate(t=Sum('amount'))['t'] or 0,
        'recent_invoices': invoices.select_related('sale__customer').order_by('-created_at')[:8],
        'recent_payments': payments,
    }
    return render(request, 'billing/dashboard.html', context)


@login_required
@module_permission_required('billing', 'view')
def invoice_list(request):
    """List invoices"""
    invoices = Invoice.objects.select_related(
        'sale__customer',
        'created_by'
    ).prefetch_related(
        'payments'
    ).all()
    return render(request, 'billing/invoice_list.html', {'invoices': invoices})


@login_required
@module_permission_required('billing', 'view')
def invoice_detail(request, pk):
    """Invoice details"""
    invoice = get_object_or_404(
        Invoice.objects.select_related(
            'sale__customer',
            'created_by'
        ).prefetch_related(
            'sale__items__product',
            'payments'
        ),
        pk=pk
    )
    return render(request, 'billing/invoice_detail.html', {'invoice': invoice})


@login_required
@module_permission_required('billing', 'view')
def invoice_print(request, pk):
    """Print invoice"""
    invoice = get_object_or_404(
        Invoice.objects.select_related(
            'sale__customer',
            'created_by'
        ).prefetch_related(
            'sale__items__product',
            'payments'
        ),
        pk=pk
    )
    return render(request, 'billing/invoice_print.html', {'invoice': invoice})


@login_required
@module_permission_required('billing', 'edit')
@require_http_methods(["POST", "GET"])
def invoice_send_email(request, pk):
    """Send invoice email"""
    invoice = get_object_or_404(Invoice, pk=pk)
    
    if request.method == 'POST':
        recipient_email = request.POST.get('recipient_email')
        
        if send_invoice_email(invoice, recipient_email):
            messages.success(request, f'Invoice {invoice.invoice_number} sent successfully to {recipient_email or invoice.sale.customer.email}')
            # Update invoice status to 'sent' if it was 'draft'
            if invoice.status == 'draft':
                invoice.status = 'sent'
                invoice.save()
        else:
            messages.error(request, f'Failed to send invoice {invoice.invoice_number}')
        
        return redirect('billing:invoice_detail', pk=pk)
    
    # GET request - show confirmation page
    return render(request, 'billing/invoice_send_email.html', {'invoice': invoice})


@login_required
@module_permission_required('billing', 'view')
def payment_list(request):
    """List payments"""
    payments = Payment.objects.select_related(
        'invoice__sale__customer',
        'received_by'
    ).all()
    return render(request, 'billing/payment_list.html', {'payments': payments})


@login_required
@module_permission_required('billing', 'create')
def payment_create(request):
    """Create payment - payments are recorded against an invoice"""
    messages.info(request, 'Payments are recorded against an invoice. Choose an invoice below, then use Record Payment.')
    return redirect('billing:invoice_list')


@login_required
@module_permission_required('billing', 'view')
def receipt_print(request, pk):
    """Print receipt"""
    payment = get_object_or_404(
        Payment.objects.select_related(
            'invoice__sale__customer',
            'received_by'
        ),
        pk=pk
    )
    return render(request, 'billing/receipt_print.html', {'payment': payment})


@login_required
@module_permission_required('billing', 'edit')
@require_http_methods(["POST"])
def receipt_send_email(request, pk):
    """Send receipt email"""
    payment = get_object_or_404(Payment, pk=pk)
    recipient_email = request.POST.get('recipient_email')
    
    if send_receipt_email(payment, recipient_email):
        messages.success(request, f'Receipt sent successfully to {recipient_email or payment.invoice.sale.customer.email}')
    else:
        messages.error(request, f'Failed to send receipt for payment {payment.payment_number}')
    
    return redirect('billing:payment_list')


@login_required
@module_permission_required('billing', 'view')
def tax_report_list(request):
    """List tax reports"""
    reports = TaxReport.objects.all()
    
    # Calculate summary statistics
    total_tax_collected = reports.aggregate(total=Sum('total_tax'))['total'] or 0
    this_month_reports = reports.filter(
        start_date__month=timezone.now().month,
        start_date__year=timezone.now().year
    ).count()
    
    context = {
        'reports': reports,
        'total_tax_collected': total_tax_collected,
        'this_month_reports': this_month_reports,
    }
    return render(request, 'billing/tax_report_list.html', context)


@login_required
@module_permission_required('billing', 'create')
def generate_tax_report(request):
    """Generate tax report"""
    messages.info(request, 'Tax report generation - Use the Generate Report button on the page')
    return redirect('billing:tax_report_list')


@login_required
@module_permission_required('billing', 'view')
def tax_report_detail(request, pk):
    """Tax report detail page"""
    from budget.models import Expense
    
    report = get_object_or_404(TaxReport, pk=pk)
    
    # Get invoices in this period for detailed breakdown
    invoices = Invoice.objects.filter(
        invoice_date__gte=report.start_date,
        invoice_date__lte=report.end_date,
        status__in=['sent', 'paid', 'partially_paid']
    ).select_related('sale__customer').order_by('-invoice_date')
    
    # Get expenses in this period for detailed breakdown
    expenses = Expense.objects.filter(
        expense_date__gte=report.start_date,
        expense_date__lte=report.end_date,
        status__in=['approved', 'paid']
    ).select_related('category').order_by('-expense_date')
    
    context = {
        'report': report,
        'invoices': invoices,
        'invoice_count': invoices.count(),
        'expenses': expenses,
        'expense_count': expenses.count()
    }
    return render(request, 'billing/tax_report_detail.html', context)


# AJAX Views
@login_required
@module_permission_required('billing', 'create')
@require_http_methods(["POST"])
def payment_create_ajax(request):
    """Create payment via AJAX"""
    try:
        data = json.loads(request.body)
        payment = Payment.objects.create(
            # payment_number auto-generated in model save method
            invoice_id=data['invoice'],
            payment_date=data['payment_date'],
            amount=data['amount'],
            payment_method=data['payment_method'],
            reference_number=data.get('reference_number', ''),
            notes=data.get('notes', ''),
            received_by=request.user
        )
        
        return JsonResponse({
            'success': True,
            'message': 'Payment recorded successfully',
            'payment': {
                'id': payment.id,
                'payment_number': payment.payment_number,
                'amount': str(payment.amount)
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('billing', 'edit')
@require_http_methods(["POST"])
def invoice_send_email_ajax(request, pk):
    """Send invoice email via AJAX"""
    try:
        invoice = get_object_or_404(Invoice, pk=pk)
        data = json.loads(request.body)
        recipient_email = data.get('recipient_email')
        
        if send_invoice_email(invoice, recipient_email):
            # Update invoice status to 'sent' if it was 'draft'
            if invoice.status == 'draft':
                invoice.status = 'sent'
                invoice.save()
            
            return JsonResponse({
                'success': True,
                'message': f'Invoice {invoice.invoice_number} sent successfully'
            })
        else:
            return JsonResponse({
                'success': False,
                'message': 'Failed to send invoice email'
            }, status=400)
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('billing', 'view')
def get_sales_ajax(request):
    """Get all sales without invoices for dropdowns"""
    from sales.models import Sale
    # Get sales that don't have invoices yet or are not fully invoiced
    sales = Sale.objects.filter(
        status__in=['confirmed', 'delivered'],
        invoice__isnull=True  # Only sales without invoices
    ).select_related('customer').values(
        'id', 'sale_number', 'customer__name', 'total_amount', 'sale_date'
    ).order_by('-sale_date')
    
    # Format the response
    sales_list = []
    for sale in sales:
        sales_list.append({
            'id': sale['id'],
            'sale_number': sale['sale_number'],
            'customer_name': sale['customer__name'],
            'total_amount': str(sale['total_amount']),
            'sale_date': sale['sale_date'].strftime('%Y-%m-%d') if sale['sale_date'] else ''
        })
    
    return JsonResponse({'sales': sales_list})


@login_required
@module_permission_required('billing', 'create')
@require_http_methods(["POST"])
def invoice_create_ajax(request):
    """Create invoice via AJAX"""
    try:
        from sales.models import Sale
        data = json.loads(request.body)
        
        # Get the sale
        sale = Sale.objects.get(id=data['sale'])
        
        # Check if invoice already exists
        if hasattr(sale, 'invoice'):
            return JsonResponse({'success': False, 'message': f'Invoice already exists for Sale {sale.sale_number}'}, status=400)
        
        # Calculate amounts from sale
        subtotal = sale.subtotal
        tax_amount = sale.tax_amount
        total_amount = sale.total_amount
        
        # Create invoice (invoice_number will be auto-generated)
        invoice = Invoice.objects.create(
            sale=sale,
            invoice_date=data['invoice_date'],
            due_date=data['due_date'],
            subtotal=subtotal,
            tax_amount=tax_amount,
            total_amount=total_amount,
            notes=data.get('notes', ''),
            status='sent',
            created_by=request.user
        )
        
        return JsonResponse({
            'success': True,
            'message': f'Invoice {invoice.invoice_number} created successfully',
            'invoice': {
                'id': invoice.id,
                'invoice_number': invoice.invoice_number,
                'total_amount': str(invoice.total_amount)
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('billing', 'create')
@require_http_methods(["POST"])
def tax_report_generate_ajax(request):
    """Generate tax report via AJAX"""
    try:
        from budget.models import Expense
        from datetime import datetime
        
        data = json.loads(request.body)
        
        # Calculate totals for the period
        start_date = data['start_date']
        end_date = data['end_date']
        
        # Auto-generate unique report number
        # Format: TAX-YYYY-MM-NNN where NNN is sequential
        now = datetime.now()
        year_month = now.strftime('%Y-%m')
        
        # Get the latest report number for this month
        latest_report = TaxReport.objects.filter(
            report_number__startswith=f'TAX-{year_month}'
        ).order_by('-report_number').first()
        
        if latest_report:
            # Extract the last number and increment
            try:
                last_num = int(latest_report.report_number.split('-')[-1])
                next_num = last_num + 1
            except (ValueError, IndexError):
                next_num = 1
        else:
            next_num = 1
        
        report_number = f'TAX-{year_month}-{next_num:03d}'
        
        # Get all invoices in the period (Sales Revenue)
        invoices = Invoice.objects.filter(
            invoice_date__gte=start_date,
            invoice_date__lte=end_date,
            status__in=['sent', 'paid', 'partially_paid']
        )
        
        # Calculate sales totals
        total_sales = invoices.aggregate(total=Sum('total_amount'))['total'] or Decimal('0')
        taxable_amount = invoices.aggregate(total=Sum('subtotal'))['total'] or Decimal('0')
        total_tax = invoices.aggregate(total=Sum('tax_amount'))['total'] or Decimal('0')
        
        # Get all paid/approved expenses in the period
        expenses = Expense.objects.filter(
            expense_date__gte=start_date,
            expense_date__lte=end_date,
            status__in=['approved', 'paid']
        )
        
        # Calculate expense totals
        total_expenses = expenses.aggregate(total=Sum('amount'))['total'] or Decimal('0')
        
        # Deductible expenses (exclude salaries for VAT purposes, but include for income tax)
        # In Uganda, most business expenses are deductible for corporate tax
        deductible_expense_types = [
            'raw_materials', 'utilities', 'transport', 'maintenance', 
            'marketing', 'rent', 'equipment', 'supplies', 'salaries'
        ]
        deductible_expenses = expenses.filter(
            expense_type__in=deductible_expense_types
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')
        
        # Create tax report with sales and expenses
        tax_report = TaxReport.objects.create(
            report_number=report_number,
            period_type=data['period_type'],
            start_date=start_date,
            end_date=end_date,
            total_sales=total_sales,
            taxable_amount=taxable_amount,
            total_tax=total_tax,
            total_expenses=total_expenses,
            deductible_expenses=deductible_expenses,
            status='draft',
            generated_by=request.user
        )
        
        return JsonResponse({
            'success': True,
            'message': f'Tax Report {tax_report.report_number} generated successfully',
            'report': {
                'id': tax_report.id,
                'report_number': tax_report.report_number,
                'total_sales': str(tax_report.total_sales),
                'total_expenses': str(tax_report.total_expenses),
                'operating_result': str(tax_report.operating_result),
                'total_tax': str(tax_report.total_tax)
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('billing', 'view')
def tax_report_detail_ajax(request, pk):
    """Get tax report details via AJAX"""
    try:
        report = TaxReport.objects.get(pk=pk)
        
        return JsonResponse({
            'success': True,
            'report': {
                'id': report.id,
                'report_number': report.report_number,
                'period_type': report.get_period_type_display(),
                'start_date': report.start_date.strftime('%Y-%m-%d'),
                'end_date': report.end_date.strftime('%Y-%m-%d'),
                'total_sales': str(report.total_sales),
                'taxable_amount': str(report.taxable_amount),
                'total_tax': str(report.total_tax),
                'status': report.status
            }
        })
    except TaxReport.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Tax report not found'}, status=404)
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('billing', 'export')
def tax_report_export_excel(request, pk):
    """Export tax report to Excel with multiple sheets"""
    import pandas as pd
    from io import BytesIO
    from budget.models import Expense
    
    report = get_object_or_404(TaxReport, pk=pk)
    
    # Get invoices in this period
    invoices = Invoice.objects.filter(
        invoice_date__gte=report.start_date,
        invoice_date__lte=report.end_date,
        status__in=['sent', 'paid', 'partially_paid']
    ).select_related('sale__customer').order_by('-invoice_date')
    
    # Get expenses in this period
    expenses = Expense.objects.filter(
        expense_date__gte=report.start_date,
        expense_date__lte=report.end_date,
        status__in=['approved', 'paid']
    ).select_related('category').order_by('-expense_date')
    
    # Create Excel file in memory
    output = BytesIO()
    
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        workbook = writer.book
        
        # Define formats
        header_format = workbook.add_format({
            'bold': True,
            'text_wrap': True,
            'valign': 'top',
            'fg_color': '#4472C4',
            'font_color': 'white',
            'border': 1
        })
        money_format = workbook.add_format({'num_format': '#,##0', 'align': 'right'})
        date_format = workbook.add_format({'num_format': 'dd/mm/yyyy'})
        bold_format = workbook.add_format({'bold': True})
        title_format = workbook.add_format({'bold': True, 'font_size': 14})
        subtitle_format = workbook.add_format({'bold': True, 'font_size': 11, 'fg_color': '#D9E2F3'})
        
        # ========== Sheet 1: Summary (Quotation Style) ==========
        worksheet_summary = workbook.add_worksheet('Tax Report')
        
        # Define additional formats for quotation style
        company_name_format = workbook.add_format({
            'bold': True, 'font_size': 16, 'font_color': '#1F4E79'
        })
        company_slogan_format = workbook.add_format({
            'italic': True, 'font_size': 10, 'font_color': '#1F4E79'
        })
        title_large_format = workbook.add_format({
            'bold': True, 'font_size': 24, 'font_color': '#1F4E79', 'align': 'center'
        })
        label_format = workbook.add_format({
            'font_size': 10, 'font_color': '#666666'
        })
        value_format = workbook.add_format({
            'font_size': 10, 'bold': True
        })
        section_header_format = workbook.add_format({
            'bold': True, 'font_size': 10, 'font_color': '#1F4E79',
            'bottom': 1, 'bottom_color': '#1F4E79'
        })
        table_header_format = workbook.add_format({
            'bold': True, 'font_size': 9, 'font_color': 'white',
            'bg_color': '#1F4E79', 'border': 1, 'align': 'center'
        })
        table_cell_format = workbook.add_format({
            'font_size': 9, 'border': 1
        })
        table_money_format = workbook.add_format({
            'font_size': 9, 'border': 1, 'num_format': '#,##0', 'align': 'right'
        })
        currency_format = workbook.add_format({
            'font_size': 9, 'border': 1, 'align': 'center'
        })
        totals_label_format = workbook.add_format({
            'font_size': 10, 'align': 'right', 'bold': True
        })
        totals_currency_format = workbook.add_format({
            'font_size': 10, 'align': 'center'
        })
        totals_value_format = workbook.add_format({
            'font_size': 10, 'num_format': '#,##0', 'align': 'right', 'bold': True
        })
        totals_box_format = workbook.add_format({
            'font_size': 10, 'num_format': '#,##0', 'align': 'right', 'bold': True,
            'bg_color': '#FFF2CC', 'border': 1
        })
        footer_format = workbook.add_format({
            'font_size': 9, 'font_color': '#666666'
        })
        thank_you_format = workbook.add_format({
            'bold': True, 'font_size': 11, 'font_color': '#C00000', 'align': 'center'
        })
        
        # Set column widths
        worksheet_summary.set_column('A:A', 12)
        worksheet_summary.set_column('B:B', 20)
        worksheet_summary.set_column('C:C', 12)
        worksheet_summary.set_column('D:D', 15)
        worksheet_summary.set_column('E:E', 12)
        worksheet_summary.set_column('F:F', 8)
        worksheet_summary.set_column('G:G', 15)
        
        # Row 1-2: Company Name and Title (with merged cells)
        worksheet_summary.merge_range('A1:C1', 'Milizan Investments', company_name_format)
        worksheet_summary.merge_range('A2:C2', 'Building Materials Manufacturer', company_slogan_format)
        worksheet_summary.merge_range('D1:G1', 'Tax Report', title_large_format)
        
        # Row 3-4: Date and Report Info
        worksheet_summary.write('D3', 'DATE', label_format)
        worksheet_summary.merge_range('E3:G3', report.generated_at.strftime('%d/%m/%Y'), value_format)
        worksheet_summary.write('D4', 'Report #', label_format)
        worksheet_summary.merge_range('E4:G4', report.report_number, value_format)
        
        # Row 4-5: Company Address (merged)
        worksheet_summary.merge_range('A4:C4', 'Kampala, Uganda', label_format)
        worksheet_summary.merge_range('A5:C5', f'Phone: {CompanyProfile.get().phone or "not set"}', label_format)
        
        # Row 7: Report For section
        worksheet_summary.merge_range('A7:C7', 'Report For:', section_header_format)
        worksheet_summary.write('D7', 'Report valid until:', label_format)
        worksheet_summary.merge_range('E7:G7', report.end_date.strftime('%d/%m/%Y'), value_format)
        
        # Row 8-11: Period Info (merged cells)
        worksheet_summary.write('A8', 'Period Type:', label_format)
        worksheet_summary.merge_range('B8:C8', report.get_period_type_display(), value_format)
        worksheet_summary.write('A9', 'Start Date:', label_format)
        worksheet_summary.merge_range('B9:C9', report.start_date.strftime('%d/%m/%Y'), value_format)
        worksheet_summary.write('A10', 'End Date:', label_format)
        worksheet_summary.merge_range('B10:C10', report.end_date.strftime('%d/%m/%Y'), value_format)
        worksheet_summary.write('A11', 'Status:', label_format)
        worksheet_summary.merge_range('B11:C11', report.get_status_display(), value_format)
        
        worksheet_summary.write('D9', 'Prepared by:', label_format)
        worksheet_summary.merge_range('E9:G9', report.generated_by.get_full_name() if report.generated_by else 'N/A', value_format)
        
        # Row 14: Table Headers (merged for description)
        row = 14
        worksheet_summary.write(row, 0, 'ITEM', table_header_format)
        worksheet_summary.merge_range(row, 1, row, 2, 'DESCRIPTION', table_header_format)
        worksheet_summary.merge_range(row, 3, row, 4, 'DETAILS', table_header_format)
        worksheet_summary.write(row, 5, 'UGX', table_header_format)
        worksheet_summary.write(row, 6, 'AMOUNT', table_header_format)
        
        # Data rows with formulas - Row 16 is Taxable Sales (G16), Row 17 is VAT (G17)
        # Row 16: Taxable Sales
        worksheet_summary.write(15, 0, '1', table_cell_format)
        worksheet_summary.merge_range(15, 1, 15, 2, 'Taxable Sales (Subtotal)', table_cell_format)
        worksheet_summary.merge_range(15, 3, 15, 4, 'Revenue', table_cell_format)
        worksheet_summary.write(15, 5, 'UGX', currency_format)
        worksheet_summary.write(15, 6, float(report.taxable_amount), table_money_format)
        
        # Row 17: VAT - Formula: =G16*0.18
        worksheet_summary.write(16, 0, '2', table_cell_format)
        worksheet_summary.merge_range(16, 1, 16, 2, 'VAT Collected @ 18%', table_cell_format)
        worksheet_summary.merge_range(16, 3, 16, 4, 'Tax (18% of Subtotal)', table_cell_format)
        worksheet_summary.write(16, 5, 'UGX', currency_format)
        worksheet_summary.write(16, 6, float(report.total_tax), table_money_format)
        
        # Row 18: Total Sales - Formula: =G16+G17
        worksheet_summary.write(17, 0, '3', table_cell_format)
        worksheet_summary.merge_range(17, 1, 17, 2, 'Total Sales (Inc. VAT)', table_cell_format)
        worksheet_summary.merge_range(17, 3, 17, 4, 'Revenue + Tax', table_cell_format)
        worksheet_summary.write(17, 5, 'UGX', currency_format)
        worksheet_summary.write_formula(17, 6, '=G16+G17', table_money_format, float(report.total_sales))
        
        # Row 19: Total Expenses
        worksheet_summary.write(18, 0, '4', table_cell_format)
        worksheet_summary.merge_range(18, 1, 18, 2, 'Total Expenses', table_cell_format)
        worksheet_summary.merge_range(18, 3, 18, 4, 'Paid/Approved', table_cell_format)
        worksheet_summary.write(18, 5, 'UGX', currency_format)
        worksheet_summary.write(18, 6, float(report.total_expenses), table_money_format)
        
        # Row 20: Deductible Expenses
        worksheet_summary.write(19, 0, '5', table_cell_format)
        worksheet_summary.merge_range(19, 1, 19, 2, 'Deductible Expenses', table_cell_format)
        worksheet_summary.merge_range(19, 3, 19, 4, 'Tax Deductible', table_cell_format)
        worksheet_summary.write(19, 5, 'UGX', currency_format)
        worksheet_summary.write(19, 6, float(report.deductible_expenses), table_money_format)
        
        # Row 21: Operating Result - Formula: =G16-G19
        worksheet_summary.write(20, 0, '6', table_cell_format)
        worksheet_summary.merge_range(20, 1, 20, 2, 'Operating Result', table_cell_format)
        worksheet_summary.merge_range(20, 3, 20, 4, 'Total Sales excl. VAT - Expenses', table_cell_format)
        worksheet_summary.write(20, 5, 'UGX', currency_format)
        worksheet_summary.write_formula(20, 6, '=G16-G19', table_money_format, float(report.operating_result))
        
        # Row 22: Estimated Taxable Income - Formula: =G16-G20
        worksheet_summary.write(21, 0, '7', table_cell_format)
        worksheet_summary.merge_range(21, 1, 21, 2, 'Estimated Taxable Income', table_cell_format)
        worksheet_summary.merge_range(21, 3, 21, 4, 'Sales excl. VAT - Deductible', table_cell_format)
        worksheet_summary.write(21, 5, 'UGX', currency_format)
        worksheet_summary.write_formula(21, 6, '=G16-G20', table_money_format, float(report.taxable_income))
        
        # Totals section with formulas
        row = 24
        worksheet_summary.merge_range(row, 3, row, 4, 'SUBTOTAL', totals_label_format)
        worksheet_summary.write(row, 5, 'UGX', totals_currency_format)
        worksheet_summary.write_formula(row, 6, '=G16', totals_value_format, float(report.taxable_amount))
        
        row = 25
        worksheet_summary.merge_range(row, 3, row, 4, 'TAX RATE', totals_label_format)
        worksheet_summary.write(row, 5, '', totals_currency_format)
        worksheet_summary.write(row, 6, '18%', totals_value_format)
        
        row = 26
        worksheet_summary.merge_range(row, 3, row, 4, 'VAT COLLECTED', totals_label_format)
        worksheet_summary.write(row, 5, 'UGX', totals_currency_format)
        worksheet_summary.write_formula(row, 6, '=G17', totals_box_format, float(report.total_tax))
        
        row = 27
        worksheet_summary.merge_range(row, 3, row, 4, 'EXPENSES', totals_label_format)
        worksheet_summary.write(row, 5, 'UGX', totals_currency_format)
        worksheet_summary.write_formula(row, 6, '=G19', totals_value_format, float(report.total_expenses))
        
        row = 28
        worksheet_summary.merge_range(row, 3, row, 4, 'OPERATING RESULT', totals_label_format)
        worksheet_summary.write(row, 5, 'UGX', totals_currency_format)
        worksheet_summary.write_formula(row, 6, '=G16-G19', totals_box_format, float(report.operating_result))
        
        row = 29
        worksheet_summary.merge_range(row, 3, row, 4, 'PROFIT MARGIN', totals_label_format)
        worksheet_summary.write(row, 5, '', totals_currency_format)
        percent_format = workbook.add_format({
            'font_size': 10, 'num_format': '0.0%', 'align': 'right', 'bold': True,
            'bg_color': '#C6EFCE', 'border': 1
        })
        worksheet_summary.write_formula(row, 6, '=IF(G16>0,G29/G16,0)', percent_format, report.profit_margin/100)
        
        # Footer (merged)
        row = 32
        worksheet_summary.merge_range(row, 0, row, 6, 'If you have any questions concerning this report, contact the accounts department.', footer_format)
        
        row = 34
        worksheet_summary.merge_range(row, 0, row, 6, 'THANK YOU FOR YOUR BUSINESS!', thank_you_format)
        
        # ========== Sheet 2: Sales/Invoices ==========
        worksheet_invoices = workbook.add_worksheet('Sales-Invoices')
        
        # Set column widths
        worksheet_invoices.set_column('A:A', 15)
        worksheet_invoices.set_column('B:B', 12)
        worksheet_invoices.set_column('C:C', 30)
        worksheet_invoices.set_column('D:D', 15)
        worksheet_invoices.set_column('E:E', 15)
        worksheet_invoices.set_column('F:F', 15)
        worksheet_invoices.set_column('G:G', 15)
        
        # Headers
        headers = ['Invoice #', 'Date', 'Customer', 'Status', 'Subtotal (UGX)', 'VAT (UGX)', 'Total (UGX)']
        for col, header in enumerate(headers):
            worksheet_invoices.write(0, col, header, table_header_format)
        
        # Data rows with formulas
        row = 1
        for inv in invoices:
            worksheet_invoices.write(row, 0, inv.invoice_number, table_cell_format)
            worksheet_invoices.write(row, 1, inv.invoice_date.strftime('%d/%m/%Y'), table_cell_format)
            worksheet_invoices.write(row, 2, inv.sale.customer.name if inv.sale and inv.sale.customer else 'N/A', table_cell_format)
            worksheet_invoices.write(row, 3, inv.get_status_display(), table_cell_format)
            worksheet_invoices.write(row, 4, float(inv.subtotal), table_money_format)
            # VAT formula: =E{row}*0.18
            worksheet_invoices.write_formula(row, 5, f'=E{row+1}*0.18', table_money_format, float(inv.tax_amount))
            # Total formula: =E{row}+F{row}
            worksheet_invoices.write_formula(row, 6, f'=E{row+1}+F{row+1}', table_money_format, float(inv.total_amount))
            row += 1
        
        # Totals row with SUM formulas
        if invoices.count() > 0:
            total_row = row
            worksheet_invoices.write(total_row, 3, 'TOTALS:', bold_format)
            # SUM formulas for totals
            worksheet_invoices.write_formula(total_row, 4, f'=SUM(E2:E{row})', totals_box_format, float(report.taxable_amount))
            worksheet_invoices.write_formula(total_row, 5, f'=SUM(F2:F{row})', totals_box_format, float(report.total_tax))
            worksheet_invoices.write_formula(total_row, 6, f'=SUM(G2:G{row})', totals_box_format, float(report.total_sales))
        
        # ========== Sheet 3: Expenses ==========
        worksheet_expenses = workbook.add_worksheet('Expenses')
        
        # Set column widths
        worksheet_expenses.set_column('A:A', 15)
        worksheet_expenses.set_column('B:B', 12)
        worksheet_expenses.set_column('C:C', 15)
        worksheet_expenses.set_column('D:D', 40)
        worksheet_expenses.set_column('E:E', 20)
        worksheet_expenses.set_column('F:F', 12)
        worksheet_expenses.set_column('G:G', 15)
        
        # Headers
        exp_headers = ['Expense #', 'Date', 'Type', 'Description', 'Vendor', 'Status', 'Amount (UGX)']
        for col, header in enumerate(exp_headers):
            worksheet_expenses.write(0, col, header, table_header_format)
        
        # Data rows
        row = 1
        for exp in expenses:
            worksheet_expenses.write(row, 0, exp.expense_number, table_cell_format)
            worksheet_expenses.write(row, 1, exp.expense_date.strftime('%d/%m/%Y'), table_cell_format)
            worksheet_expenses.write(row, 2, exp.get_expense_type_display(), table_cell_format)
            worksheet_expenses.write(row, 3, exp.description[:50] if exp.description else '', table_cell_format)
            worksheet_expenses.write(row, 4, exp.vendor or 'N/A', table_cell_format)
            worksheet_expenses.write(row, 5, exp.get_status_display(), table_cell_format)
            worksheet_expenses.write(row, 6, float(exp.amount), table_money_format)
            row += 1
        
        # Totals row with SUM formula
        if expenses.count() > 0:
            total_row = row
            worksheet_expenses.write(total_row, 5, 'TOTAL:', bold_format)
            worksheet_expenses.write_formula(total_row, 6, f'=SUM(G2:G{row})', totals_box_format, float(report.total_expenses))
        
        # ========== Sheet 4: Tax Calculation ==========
        worksheet_tax = workbook.add_worksheet('Tax Calculation')
        
        # Set column widths
        worksheet_tax.set_column('A:A', 35)
        worksheet_tax.set_column('B:B', 20)
        
        # Title format
        tax_title_format = workbook.add_format({
            'bold': True, 'font_size': 14, 'font_color': '#1F4E79'
        })
        tax_section_format = workbook.add_format({
            'bold': True, 'font_size': 11, 'font_color': '#1F4E79', 'bottom': 1
        })
        tax_label_format = workbook.add_format({'font_size': 10})
        tax_value_format = workbook.add_format({'font_size': 10, 'num_format': '#,##0', 'align': 'right'})
        tax_result_format = workbook.add_format({
            'font_size': 10, 'num_format': '#,##0', 'align': 'right', 
            'bold': True, 'bg_color': '#FFF2CC', 'border': 1
        })
        tax_percent_format = workbook.add_format({'font_size': 10, 'align': 'right'})
        
        # Title
        worksheet_tax.write(0, 0, 'TAX CALCULATION WORKSHEET', tax_title_format)
        worksheet_tax.write(2, 0, 'Period:', tax_label_format)
        worksheet_tax.write(2, 1, f'{report.start_date.strftime("%d/%m/%Y")} to {report.end_date.strftime("%d/%m/%Y")}', tax_label_format)
        
        # OUTPUT VAT Section
        worksheet_tax.write(4, 0, 'OUTPUT VAT (Sales)', tax_section_format)
        worksheet_tax.write(5, 0, 'Total Taxable Sales:', tax_label_format)
        worksheet_tax.write(5, 1, float(report.taxable_amount), tax_value_format)
        worksheet_tax.write(6, 0, 'VAT Rate:', tax_label_format)
        worksheet_tax.write(6, 1, '18%', tax_percent_format)
        worksheet_tax.write(7, 0, 'VAT Collected:', tax_label_format)
        # Formula: =B6*0.18
        worksheet_tax.write_formula(7, 1, '=B6*0.18', tax_result_format, float(report.total_tax))
        
        # INPUT VAT Section
        worksheet_tax.write(9, 0, 'INPUT VAT (Purchases/Expenses)', tax_section_format)
        worksheet_tax.write(10, 0, 'Total Deductible Expenses:', tax_label_format)
        worksheet_tax.write(10, 1, float(report.deductible_expenses), tax_value_format)
        worksheet_tax.write(11, 0, 'Estimated Input VAT (18%):', tax_label_format)
        # Formula: =B11*0.18
        worksheet_tax.write_formula(11, 1, '=B11*0.18', tax_result_format, float(report.deductible_expenses) * 0.18)
        
        # NET VAT Section
        worksheet_tax.write(13, 0, 'NET VAT PAYABLE', tax_section_format)
        worksheet_tax.write(14, 0, 'Output VAT:', tax_label_format)
        # Formula: =B8
        worksheet_tax.write_formula(14, 1, '=B8', tax_value_format, float(report.total_tax))
        worksheet_tax.write(15, 0, 'Less: Input VAT:', tax_label_format)
        # Formula: =B12
        worksheet_tax.write_formula(15, 1, '=B12', tax_value_format, float(report.deductible_expenses) * 0.18)
        worksheet_tax.write(16, 0, 'Net VAT Payable:', tax_label_format)
        # Formula: =B15-B16
        worksheet_tax.write_formula(16, 1, '=B15-B16', tax_result_format, float(report.total_tax) - float(report.deductible_expenses) * 0.18)
        
        # CORPORATE TAX Section
        worksheet_tax.write(18, 0, 'CORPORATE TAX ESTIMATE', tax_section_format)
        worksheet_tax.write(19, 0, 'Estimated Taxable Income:', tax_label_format)
        worksheet_tax.write(19, 1, float(report.taxable_income), tax_value_format)
        worksheet_tax.write(20, 0, 'Corporate Tax Rate:', tax_label_format)
        worksheet_tax.write(20, 1, '30%', tax_percent_format)
        worksheet_tax.write(21, 0, 'Estimated Corporate Tax:', tax_label_format)
        # Formula: =B20*0.30
        worksheet_tax.write_formula(21, 1, '=B20*0.30', tax_result_format, float(report.taxable_income) * 0.30)
    
    # Prepare response
    output.seek(0)
    filename = f'Tax_Report_{report.report_number}_{report.start_date.strftime("%Y%m%d")}_{report.end_date.strftime("%Y%m%d")}.xlsx'
    
    response = HttpResponse(
        output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required
@module_permission_required('billing', 'edit')
@require_http_methods(["POST"])
def tax_report_submit_ura(request, pk):
    """Mark a tax report as submitted to URA.

    The actual filing happens on the URA portal; this records the filing
    in the system so the report lifecycle (draft -> submitted -> approved)
    is tracked.
    """
    report = get_object_or_404(TaxReport, pk=pk)
    if report.status == 'draft':
        report.status = 'submitted'
        report.save(update_fields=['status'])
        return JsonResponse({'success': True, 'message': f'Report {report.report_number} marked as submitted to URA.'})
    return JsonResponse({'success': False, 'message': f'Report is already {report.get_status_display().lower()}.'}, status=400)


@login_required
@module_permission_required('billing', 'edit')
@require_http_methods(["POST"])
def tax_settings_update(request):
    """Save company tax settings (TIN, VAT number, rates) on the company profile"""
    profile = CompanyProfile.get()
    profile.tin = request.POST.get('tax_id', '').strip()
    profile.vat_number = request.POST.get('vat_number', '').strip()
    for field in ('vat_rate', 'withholding_rate', 'excise_rate'):
        value = request.POST.get(field)
        if value not in (None, ''):
            try:
                setattr(profile, field, Decimal(value))
            except Exception:
                pass
    profile.save()
    return JsonResponse({'success': True, 'message': 'Tax settings saved'})


@login_required
@module_permission_required('billing', 'export')
def export_invoices_excel(request):
    """Export all invoices to Excel with sale item details"""
    invoices = Invoice.objects.select_related('sale__customer', 'created_by').prefetch_related('payments', 'sale__items__product').order_by('-invoice_date')
    
    wb = Workbook()
    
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
    
    # Sheet 1: Invoice Summary
    ws_summary = wb.active
    ws_summary.title = "Invoice Summary"
    
    summary_headers = ['Invoice #', 'Sale #', 'Date', 'Due Date', 'Customer', 'Status', 'Total', 'Paid', 'Balance', 'Created By']
    for col, header in enumerate(summary_headers, 1):
        cell = ws_summary.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    
    for row, invoice in enumerate(invoices, 2):
        ws_summary.cell(row=row, column=1, value=invoice.invoice_number).border = thin_border
        ws_summary.cell(row=row, column=2, value=invoice.sale.sale_number if invoice.sale else '').border = thin_border
        ws_summary.cell(row=row, column=3, value=invoice.invoice_date.strftime('%d %b %Y') if invoice.invoice_date else '').border = thin_border
        ws_summary.cell(row=row, column=4, value=invoice.due_date.strftime('%d %b %Y') if invoice.due_date else '').border = thin_border
        ws_summary.cell(row=row, column=5, value=invoice.sale.customer.name if invoice.sale and invoice.sale.customer else '').border = thin_border
        ws_summary.cell(row=row, column=6, value=invoice.get_status_display()).border = thin_border
        ws_summary.cell(row=row, column=7, value=float(invoice.total_amount or 0)).border = thin_border
        ws_summary.cell(row=row, column=8, value=float(invoice.amount_paid or 0)).border = thin_border
        ws_summary.cell(row=row, column=9, value=float(invoice.balance_due or 0)).border = thin_border
        ws_summary.cell(row=row, column=10, value=invoice.created_by.get_full_name() if invoice.created_by else '').border = thin_border
    
    # Auto-fit columns for Invoice Summary
    for col_idx, header in enumerate(summary_headers, 1):
        max_length = len(str(header))
        col_letter = get_column_letter(col_idx)
        for row_idx in range(2, ws_summary.max_row + 1):
            cell_value = ws_summary.cell(row=row_idx, column=col_idx).value
            if cell_value:
                max_length = max(max_length, len(str(cell_value)))
        ws_summary.column_dimensions[col_letter].width = max_length + 3
    
    # Sheet 2: Invoice Items (Product Details)
    ws_items = wb.create_sheet("Invoice Items")
    
    items_headers = ['Invoice #', 'Date', 'Customer', 'Product', 'Type', 'Quantity', 'Unit Price', 'Discount %', 'Line Total']
    for col, header in enumerate(items_headers, 1):
        cell = ws_items.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    
    row = 2
    for invoice in invoices:
        if invoice.sale:
            for item in invoice.sale.items.all():
                ws_items.cell(row=row, column=1, value=invoice.invoice_number).border = thin_border
                ws_items.cell(row=row, column=2, value=invoice.invoice_date.strftime('%d %b %Y') if invoice.invoice_date else '').border = thin_border
                ws_items.cell(row=row, column=3, value=invoice.sale.customer.name if invoice.sale.customer else '').border = thin_border
                ws_items.cell(row=row, column=4, value=item.product.name if item.product else '').border = thin_border
                ws_items.cell(row=row, column=5, value=item.product.get_product_type_display() if item.product else '').border = thin_border
                ws_items.cell(row=row, column=6, value=item.quantity or 0).border = thin_border
                ws_items.cell(row=row, column=7, value=float(item.unit_price or 0)).border = thin_border
                ws_items.cell(row=row, column=8, value=float(item.discount_percent or 0)).border = thin_border
                ws_items.cell(row=row, column=9, value=float(item.total_price or 0)).border = thin_border
                row += 1
    
    # Auto-fit columns for Invoice Items
    for col_idx, header in enumerate(items_headers, 1):
        max_length = len(str(header))
        col_letter = get_column_letter(col_idx)
        for row_idx in range(2, ws_items.max_row + 1):
            cell_value = ws_items.cell(row=row_idx, column=col_idx).value
            if cell_value:
                max_length = max(max_length, len(str(cell_value)))
        ws_items.column_dimensions[col_letter].width = max_length + 3
    
    # Create response
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="invoices_export_{timezone.now().strftime("%Y%m%d")}.xlsx"'
    return response


@login_required
@module_permission_required('billing', 'export')
def export_payments_excel(request):
    """Export all payments to Excel"""
    payments = Payment.objects.select_related('invoice__sale__customer').order_by('-payment_date')
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Payments"
    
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
    headers = ['Payment #', 'Date', 'Invoice #', 'Customer', 'Method', 'Reference', 'Amount']
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    
    # Data rows
    for row, payment in enumerate(payments, 2):
        ws.cell(row=row, column=1, value=payment.payment_number).border = thin_border
        ws.cell(row=row, column=2, value=payment.payment_date.strftime('%d %b %Y') if payment.payment_date else '').border = thin_border
        ws.cell(row=row, column=3, value=payment.invoice.invoice_number if payment.invoice else '').border = thin_border
        ws.cell(row=row, column=4, value=payment.invoice.sale.customer.name if payment.invoice and payment.invoice.sale and payment.invoice.sale.customer else '').border = thin_border
        ws.cell(row=row, column=5, value=payment.get_payment_method_display()).border = thin_border
        ws.cell(row=row, column=6, value=payment.reference_number or '').border = thin_border
        ws.cell(row=row, column=7, value=float(payment.amount or 0)).border = thin_border
    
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
    response['Content-Disposition'] = f'attachment; filename="payments_export_{timezone.now().strftime("%Y%m%d")}.xlsx"'
    return response
