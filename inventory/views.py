from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse
from django.db import transaction
from django.utils import timezone
from datetime import timedelta
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill
from .models import Stock, StockMovement, StockAdjustment
from .forms import AdjustmentForm
from production.models import Product
from accounts.decorators import module_permission_required


@login_required
@module_permission_required('inventory', 'view')
def inventory_dashboard(request):
    """Inventory dashboard"""
    return render(request, 'inventory/dashboard.html')


@login_required
@module_permission_required('inventory', 'view')
def stock_list(request):
    stocks = Stock.objects.select_related('product').all()
    return render(request, 'inventory/stock_list.html', {'stocks': stocks})


@login_required
@module_permission_required('inventory', 'view')
def movement_list(request):
    """List movements"""
    movements = StockMovement.objects.all()
    return render(request, 'inventory/movement_list.html', {'movements': movements})


@login_required
@module_permission_required('inventory', 'view')
def adjustment_list(request):
    """List adjustments"""
    adjustments = StockAdjustment.objects.all()
    return render(request, 'inventory/adjustment_list.html', {'adjustments': adjustments})


@login_required
@module_permission_required('inventory', 'create')
def adjustment_create(request):
    form = AdjustmentForm(request.POST or None, initial={'product': request.GET.get('product')})
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            adjustment = form.save(commit=False)
            product = Product.objects.select_for_update().get(pk=adjustment.product_id)
            adjustment.quantity_before = product.current_stock
            adjustment.adjusted_by = request.user
            if adjustment.quantity_after < product.reserved_stock or not adjustment.quantity_difference:
                form.add_error('quantity_after', 'Count must change and must cover all reserved units.')
            else:
                adjustment.save()
                product.current_stock = adjustment.quantity_after
                product.save(update_fields=['current_stock'])
                StockMovement.objects.create(product=product, quantity=adjustment.quantity_difference,
                                            movement_type='adjustment', reference_number=f'ADJ-{adjustment.pk}',
                                            notes=adjustment.notes, recorded_by=request.user)
                return redirect('inventory:adjustment_list')
    return render(request, 'includes/record_form.html', {'form': form, 'title': 'Record stock adjustment'})


@login_required
@module_permission_required('inventory', 'view')
def stock_detail(request, pk):
    """Stock detail page"""
    stock = get_object_or_404(Stock.objects.select_related('product'), pk=pk)
    
    # Get recent movements for this product
    movements = StockMovement.objects.filter(product=stock.product).order_by('-recorded_at')[:20]
    
    # Get recent adjustments for this product  
    adjustments = StockAdjustment.objects.filter(product=stock.product).order_by('-adjusted_at')[:20]
    
    context = {
        'stock': stock,
        'movements': movements,
        'adjustments': adjustments,
    }
    return render(request, 'inventory/stock_detail.html', context)


@login_required
@module_permission_required('inventory', 'view')
def stock_history(request):
    """Stock history page with filtering"""
    from production.models import Product
    
    # Get filter parameters
    date_range = request.GET.get('date_range', 'this_month')
    product_id = request.GET.get('product')
    movement_type = request.GET.get('movement_type')
    
    # Calculate date range
    now = timezone.now()
    start_date = None
    end_date = None
    apply_date_filter = True
    
    if date_range == 'today':
        start_date = now.date()
        end_date = now.date()
    elif date_range == 'this_week':
        start_date = (now - timedelta(days=now.weekday())).date()
        end_date = now.date()
    elif date_range == 'this_month':
        start_date = now.replace(day=1).date()
        end_date = now.date()
    elif date_range == 'last_month':
        first_day_this_month = now.replace(day=1)
        last_day_last_month = first_day_this_month - timedelta(days=1)
        start_date = last_day_last_month.replace(day=1)
        end_date = last_day_last_month.date()
    elif date_range == 'this_year':
        start_date = now.replace(month=1, day=1).date()
        end_date = now.date()
    elif date_range == 'custom':
        custom_start = request.GET.get('start_date')
        custom_end = request.GET.get('end_date')
        if custom_start and custom_end:
            from datetime import datetime
            start_date = datetime.strptime(custom_start, '%Y-%m-%d').date()
            end_date = datetime.strptime(custom_end, '%Y-%m-%d').date()
    elif date_range == 'all':
        apply_date_filter = False
    
    # Query movements
    movements = StockMovement.objects.select_related('product', 'recorded_by').all()
    
    # Apply filters
    if apply_date_filter and start_date and end_date:
        movements = movements.filter(recorded_at__date__gte=start_date, recorded_at__date__lte=end_date)
    
    if product_id:
        movements = movements.filter(product_id=product_id)
    
    if movement_type:
        movements = movements.filter(movement_type=movement_type)
    
    # Get total count before limiting
    total_movements = movements.count()
    
    # Calculate running balance if single product is selected
    from production.models import ProductionBatch
    movements_with_balance = []
    if product_id:
        try:
            product = Product.objects.get(id=product_id)
            # Get movements in chronological order for balance calculation
            movements_ordered = movements.order_by('recorded_at')[:500]
            movements_list = list(movements_ordered)
            
            # Calculate starting balance by working backwards from current stock
            running_balance = product.current_stock
            for movement in reversed(movements_list):
                running_balance -= movement.quantity
            
            # Calculate balance after each movement and add batch details
            for movement in movements_list:
                running_balance += movement.quantity
                movement.balance_after = running_balance  # Add balance as attribute
                
                # Add batch details if it's a production movement
                if movement.movement_type == 'production' and movement.reference_number:
                    try:
                        batch = ProductionBatch.objects.get(batch_number=movement.reference_number)
                        movement.batch_details = batch
                    except ProductionBatch.DoesNotExist:
                        movement.batch_details = None
                else:
                    movement.batch_details = None
            
            # Reverse to show newest first
            movements_with_balance = list(reversed(movements_list))
        except Product.DoesNotExist:
            movements_with_balance = movements.order_by('-recorded_at')[:500]
    else:
        # For all products view, still add batch details but no balance
        movements_list = list(movements.order_by('-recorded_at')[:500])
        for movement in movements_list:
            if movement.movement_type == 'production' and movement.reference_number:
                try:
                    batch = ProductionBatch.objects.get(batch_number=movement.reference_number)
                    movement.batch_details = batch
                except ProductionBatch.DoesNotExist:
                    movement.batch_details = None
            else:
                movement.batch_details = None
        movements_with_balance = movements_list
    
    # Get all products for filter dropdown
    products = Product.objects.filter(is_active=True).order_by('name')
    
    # Get selected product name if filtered
    selected_product_name = None
    selected_product_current_stock = None
    if product_id:
        try:
            product = Product.objects.get(id=product_id)
            selected_product_name = product.name
            selected_product_current_stock = product.current_stock
        except Product.DoesNotExist:
            pass
    
    context = {
        'movements': movements_with_balance,
        'products': products,
        'total_movements': total_movements,
        'date_range': date_range,
        'selected_product': product_id,
        'selected_product_name': selected_product_name,
        'selected_product_current_stock': selected_product_current_stock,
        'selected_movement_type': movement_type,
        'start_date': start_date,
        'end_date': end_date,
    }
    return render(request, 'inventory/stock_history.html', context)


@login_required
@module_permission_required('inventory', 'view')
def get_product_movements_ajax(request, product_id):
    """Get movements for a specific product via AJAX"""
    from django.http import JsonResponse
    from production.models import Product
    
    try:
        product = get_object_or_404(Product, id=product_id)
        
        # Get recent movements (last 50) - ordered by date ascending for balance calculation
        movements = StockMovement.objects.filter(
            product=product
        ).select_related('recorded_by').order_by('recorded_at')[:50]
        
        # Get recent adjustments
        adjustments = StockAdjustment.objects.filter(
            product=product
        ).select_related('adjusted_by').order_by('-adjusted_at')[:20]
        
        # Calculate running balance for movements
        # Start with current stock and work backwards
        movements_list = list(movements)
        running_balance = product.current_stock
        
        # Calculate balance after each movement (working backwards from current)
        for movement in reversed(movements_list):
            running_balance -= movement.quantity
        
        # Now go forward and calculate balance after each transaction
        from production.models import ProductionBatch
        movements_data = []
        for movement in movements_list:
            running_balance += movement.quantity
            
            # Try to get production batch details if it's a production movement
            batch_info = None
            if movement.movement_type == 'production' and movement.reference_number:
                try:
                    batch = ProductionBatch.objects.get(batch_number=movement.reference_number)
                    batch_info = {
                        'id': batch.id,
                        'batch_number': batch.batch_number,
                        'quantity_produced': batch.quantity_produced,
                        'quantity_defective': batch.quantity_defective,
                        'quantity_good': batch.quantity_good,
                        'status': batch.get_status_display()
                    }
                except ProductionBatch.DoesNotExist:
                    pass
            
            movements_data.append({
                'id': movement.id,
                'date': movement.recorded_at.strftime('%d %b %Y %H:%M'),
                'type': movement.get_movement_type_display(),
                'quantity': movement.quantity,
                'balance': running_balance,  # Balance after this movement
                'reference': movement.reference_number or 'N/A',
                'notes': movement.notes or '',
                'recorded_by': movement.recorded_by.get_full_name() if movement.recorded_by else 'System',
                'batch': batch_info  # Production batch details if applicable
            })
        
        # Reverse to show newest first
        movements_data.reverse()
        
        # Format adjustments data
        adjustments_data = []
        for adjustment in adjustments:
            adjustments_data.append({
                'id': adjustment.id,
                'date': adjustment.adjusted_at.strftime('%d %b %Y %H:%M'),
                'reason': adjustment.get_reason_display(),
                'quantity_before': adjustment.quantity_before,
                'quantity_after': adjustment.quantity_after,
                'quantity_difference': adjustment.quantity_difference,
                'notes': adjustment.notes or '',
                'adjusted_by': adjustment.adjusted_by.get_full_name() if adjustment.adjusted_by else 'System'
            })
        
        return JsonResponse({
            'success': True,
            'product': {
                'id': product.id,
                'name': product.name,
                'current_stock': product.current_stock
            },
            'movements': movements_data,
            'adjustments': adjustments_data,
            'total_movements': movements.count()
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        }, status=400)


@login_required
@module_permission_required('inventory', 'export')
def export_stock_history_excel(request):
    """Export stock history to Excel"""
    from production.models import Product
    
    # Get filter parameters (same as stock_history view)
    date_range = request.GET.get('date_range', 'this_month')
    product_id = request.GET.get('product')
    movement_type = request.GET.get('movement_type')
    
    # Calculate date range
    now = timezone.now()
    start_date = None
    end_date = None
    apply_date_filter = True
    
    if date_range == 'today':
        start_date = now.date()
        end_date = now.date()
    elif date_range == 'this_week':
        start_date = (now - timedelta(days=now.weekday())).date()
        end_date = now.date()
    elif date_range == 'this_month':
        start_date = now.replace(day=1).date()
        end_date = now.date()
    elif date_range == 'last_month':
        first_day_this_month = now.replace(day=1)
        last_day_last_month = first_day_this_month - timedelta(days=1)
        start_date = last_day_last_month.replace(day=1)
        end_date = last_day_last_month.date()
    elif date_range == 'this_year':
        start_date = now.replace(month=1, day=1).date()
        end_date = now.date()
    elif date_range == 'custom':
        custom_start = request.GET.get('start_date')
        custom_end = request.GET.get('end_date')
        if custom_start and custom_end:
            from datetime import datetime
            start_date = datetime.strptime(custom_start, '%Y-%m-%d').date()
            end_date = datetime.strptime(custom_end, '%Y-%m-%d').date()
    elif date_range == 'all':
        apply_date_filter = False
    
    # Query movements
    movements = StockMovement.objects.select_related('product', 'recorded_by').all()
    
    # Apply filters
    if apply_date_filter and start_date and end_date:
        movements = movements.filter(recorded_at__date__gte=start_date, recorded_at__date__lte=end_date)
    
    if product_id:
        movements = movements.filter(product_id=product_id)
    
    if movement_type:
        movements = movements.filter(movement_type=movement_type)
    
    movements = movements.order_by('-recorded_at')
    
    # Create workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Stock History"
    
    # Define styles
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=12)
    header_alignment = Alignment(horizontal="center", vertical="center")
    
    # Add title
    ws.merge_cells('A1:H1')
    title_cell = ws['A1']
    title_cell.value = "STOCK HISTORY REPORT"
    title_cell.font = Font(bold=True, size=16)
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    
    # Add report info
    ws['A2'] = f"Generated: {now.strftime('%d %b %Y %H:%M')}"
    if start_date and end_date:
        ws['A3'] = f"Period: {start_date} to {end_date}"
    ws['A4'] = f"Total Records: {movements.count()}"
    
    # Add headers (row 6)
    headers = ['Date & Time', 'Product', 'Movement Type', 'Quantity', 'Reference', 'Notes', 'Recorded By', 'Status']
    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=6, column=col_num)
        cell.value = header
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_alignment
    
    # Add data
    row_num = 7
    for movement in movements:
        ws.cell(row=row_num, column=1, value=movement.recorded_at.strftime('%d %b %Y %H:%M'))
        ws.cell(row=row_num, column=2, value=movement.product.name)
        ws.cell(row=row_num, column=3, value=movement.get_movement_type_display())
        ws.cell(row=row_num, column=4, value=movement.quantity)
        ws.cell(row=row_num, column=5, value=movement.reference_number or 'N/A')
        ws.cell(row=row_num, column=6, value=movement.notes or 'N/A')
        ws.cell(row=row_num, column=7, value=movement.recorded_by.get_full_name() if movement.recorded_by else 'System')
        
        # Color code quantity
        qty_cell = ws.cell(row=row_num, column=4)
        if movement.quantity > 0:
            qty_cell.font = Font(color="008000")  # Green
        else:
            qty_cell.font = Font(color="FF0000")  # Red
        
        row_num += 1
    
    # Adjust column widths
    ws.column_dimensions['A'].width = 18
    ws.column_dimensions['B'].width = 30
    ws.column_dimensions['C'].width = 15
    ws.column_dimensions['D'].width = 12
    ws.column_dimensions['E'].width = 20
    ws.column_dimensions['F'].width = 30
    ws.column_dimensions['G'].width = 20
    ws.column_dimensions['H'].width = 15
    
    # Prepare response
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    filename = f'stock_history_{now.strftime("%Y%m%d_%H%M%S")}.xlsx'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    # Save workbook to response
    wb.save(response)
    
    return response
