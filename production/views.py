from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import F
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_http_methods
from django.utils import timezone
import json
import logging
from datetime import datetime
from io import BytesIO
from .models import Product, ProductionBatch, RawMaterial, MaterialUsage
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
from openpyxl.utils import get_column_letter
from accounts.decorators import module_permission_required

logger = logging.getLogger(__name__)


@login_required
@module_permission_required('production', 'view')
def production_dashboard(request):
    """Production dashboard view"""
    context = {
        'total_products': Product.objects.filter(is_active=True).count(),
        'active_batches': ProductionBatch.objects.filter(status__in=['planned', 'in_progress', 'curing']).count(),
        'low_materials': RawMaterial.objects.filter(current_stock__lte=F('minimum_stock')).count(),
    }
    return render(request, 'production/dashboard.html', context)


@login_required
@module_permission_required('production', 'view')
def product_list(request):
    """List all products"""
    products = Product.objects.filter(is_active=True)
    return render(request, 'production/product_list.html', {'products': products})


@login_required
@module_permission_required('production', 'view')
def product_detail(request, pk):
    """Product detail page with sale and production history"""
    from sales.models import SaleItem, Sale
    
    product = get_object_or_404(Product, pk=pk)
    
    # Get sale history for this product
    sale_items = SaleItem.objects.filter(
        product=product
    ).select_related('sale', 'sale__customer').order_by('-sale__sale_date')[:20]
    
    # Get production history for this product
    production_batches = ProductionBatch.objects.filter(
        product=product
    ).order_by('-production_date')[:20]
    
    # Get confirmed sales holding reserved stock for this product
    confirmed_sales = SaleItem.objects.filter(
        product=product,
        sale__status='confirmed'
    ).select_related('sale', 'sale__customer')
    
    context = {
        'product': product,
        'sale_items': sale_items,
        'production_batches': production_batches,
        'confirmed_sales': confirmed_sales,
    }
    return render(request, 'production/product_detail.html', context)


@login_required
@module_permission_required('production', 'edit')
@require_http_methods(["POST"])
@transaction.atomic
def clear_reserved_stock(request, pk):
    """Clear reserved stock for a product (admin action)"""
    from sales.models import SaleItem
    product = get_object_or_404(Product.objects.select_for_update(), pk=pk)
    if SaleItem.objects.filter(product=product, sale__status='confirmed').exists():
        return JsonResponse({'success': False, 'message': 'Confirmed orders still reserve this product.'}, status=409)
    
    old_reserved = product.reserved_stock
    product.reserved_stock = 0
    product.save(update_fields=['reserved_stock'])
    
    return JsonResponse({
        'success': True,
        'message': f'Cleared {old_reserved} reserved units for {product.name}',
        'new_reserved': 0,
        'new_available': product.available_stock
    })


@login_required
@module_permission_required('production', 'view')
def product_sales_history(request, pk):
    """Full sales history page for a product with date filters"""
    from sales.models import SaleItem
    from datetime import timedelta
    from django.db.models import Sum
    
    product = get_object_or_404(Product, pk=pk)
    
    # Get date filters from request
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    
    # Base queryset
    sale_items = SaleItem.objects.filter(
        product=product
    ).select_related('sale', 'sale__customer').order_by('-sale__sale_date')
    
    # Apply date filters if provided
    if start_date:
        sale_items = sale_items.filter(sale__sale_date__gte=start_date)
    if end_date:
        sale_items = sale_items.filter(sale__sale_date__lte=end_date)
    
    # Calculate totals for filtered results
    total_quantity = sum(item.quantity for item in sale_items)
    total_revenue = sum(item.total_price for item in sale_items)
    
    # Calculate today, weekly, monthly stats (from all sales, not filtered)
    today = timezone.now().date()
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)
    
    all_sales = SaleItem.objects.filter(product=product).select_related('sale')
    
    today_sales = all_sales.filter(sale__sale_date=today)
    today_quantity = sum(item.quantity for item in today_sales)
    today_revenue = sum(item.total_price for item in today_sales)
    
    weekly_sales = all_sales.filter(sale__sale_date__gte=week_start)
    weekly_quantity = sum(item.quantity for item in weekly_sales)
    weekly_revenue = sum(item.total_price for item in weekly_sales)
    
    monthly_sales = all_sales.filter(sale__sale_date__gte=month_start)
    monthly_quantity = sum(item.quantity for item in monthly_sales)
    monthly_revenue = sum(item.total_price for item in monthly_sales)
    
    context = {
        'product': product,
        'sale_items': sale_items,
        'total_quantity': total_quantity,
        'total_revenue': total_revenue,
        'today_quantity': today_quantity,
        'today_revenue': today_revenue,
        'weekly_quantity': weekly_quantity,
        'weekly_revenue': weekly_revenue,
        'monthly_quantity': monthly_quantity,
        'monthly_revenue': monthly_revenue,
        'start_date': start_date or '',
        'end_date': end_date or '',
    }
    return render(request, 'production/product_sales_history.html', context)


@login_required
@module_permission_required('production', 'view')
def product_production_history(request, pk):
    """Full production history page for a product with date filters"""
    from datetime import timedelta
    
    product = get_object_or_404(Product, pk=pk)
    
    # Get date filters from request
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    
    batches = ProductionBatch.objects.filter(product=product).order_by('-production_date')
    
    # Apply date filters if provided
    if start_date:
        batches = batches.filter(production_date__gte=start_date)
    if end_date:
        batches = batches.filter(production_date__lte=end_date)
    
    # Calculate totals for filtered results
    total_planned = sum(b.quantity_planned for b in batches)
    total_produced = sum(b.quantity_produced for b in batches)
    total_defective = sum(b.quantity_defective for b in batches)
    total_good = sum(b.quantity_good for b in batches)
    
    # Calculate today, weekly, monthly stats
    today = timezone.now().date()
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)
    
    all_batches = ProductionBatch.objects.filter(product=product)
    
    today_batches = all_batches.filter(production_date=today)
    today_produced = sum(b.quantity_produced for b in today_batches)
    today_good = sum(b.quantity_good for b in today_batches)
    
    weekly_batches = all_batches.filter(production_date__gte=week_start)
    weekly_produced = sum(b.quantity_produced for b in weekly_batches)
    weekly_good = sum(b.quantity_good for b in weekly_batches)
    
    monthly_batches = all_batches.filter(production_date__gte=month_start)
    monthly_produced = sum(b.quantity_produced for b in monthly_batches)
    monthly_good = sum(b.quantity_good for b in monthly_batches)
    
    context = {
        'product': product,
        'batches': batches,
        'total_planned': total_planned,
        'total_produced': total_produced,
        'total_defective': total_defective,
        'total_good': total_good,
        'today_produced': today_produced,
        'today_good': today_good,
        'weekly_produced': weekly_produced,
        'weekly_good': weekly_good,
        'monthly_produced': monthly_produced,
        'monthly_good': monthly_good,
        'start_date': start_date or '',
        'end_date': end_date or '',
    }
    return render(request, 'production/product_production_history.html', context)


@login_required
@module_permission_required('production', 'create')
def product_create(request):
    """Product creation happens via the list-page modal"""
    return redirect('production:product_list')


@login_required
@module_permission_required('production', 'view')
def batch_list(request):
    """List all production batches"""
    batches = ProductionBatch.objects.all()
    return render(request, 'production/batch_list.html', {'batches': batches})


@login_required
@module_permission_required('production', 'view')
def product_get_ajax(request, pk):
    """Get single product for edit forms"""
    product = get_object_or_404(Product, pk=pk)
    return JsonResponse({
        'success': True,
        'product': {
            'id': product.id,
            'name': product.name,
            'product_type': product.product_type,
            'dimensions': product.dimensions,
            'unit_price': str(product.unit_price),
            'production_cost': str(product.production_cost),
            'weight_kg': str(product.weight_kg) if product.weight_kg is not None else '',
            'description': product.description,
            'is_active': product.is_active,
        }
    })


@login_required
@module_permission_required('production', 'edit')
@require_http_methods(["POST"])
def product_update_ajax(request, pk):
    """Update product via AJAX (stock is managed by sales/production events)"""
    product = get_object_or_404(Product.objects.select_for_update(), pk=pk)
    try:
        data = json.loads(request.body)
        product.name = data.get('name', product.name)
        if data.get('product_type') in dict(Product.PRODUCT_TYPE_CHOICES):
            product.product_type = data['product_type']
        product.dimensions = data.get('dimensions', product.dimensions)
        if data.get('unit_price') not in (None, ''):
            product.unit_price = data['unit_price']
        if data.get('production_cost') not in (None, ''):
            product.production_cost = data['production_cost']
        weight = data.get('weight_kg')
        product.weight_kg = None if weight in (None, '') else weight
        product.description = data.get('description', product.description)
        if 'is_active' in data:
            product.is_active = data['is_active'] in (True, 'on', 'true', '1')
        product.full_clean(exclude=[
            'created_at', 'updated_at', 'current_stock', 'reserved_stock',
            'minimum_stock_level', 'reorder_level', 'stock',
        ])
        product.save()
        return JsonResponse({'success': True, 'message': 'Product updated successfully'})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('production', 'view')
def material_get_ajax(request, pk):
    """Get single raw material for stock adjustment forms"""
    material = get_object_or_404(RawMaterial, pk=pk)
    return JsonResponse({
        'success': True,
        'material': {
            'id': material.id,
            'name': material.name,
            'unit': material.unit,
            'current_stock': str(material.current_stock),
            'minimum_stock': str(material.minimum_stock),
        }
    })


@login_required
@module_permission_required('production', 'edit')
@require_http_methods(["POST"])
def material_adjust_ajax(request, pk):
    """Adjust raw material stock with a recorded reason"""
    from django.core.exceptions import ValidationError
    from decimal import Decimal

    material = get_object_or_404(RawMaterial.objects.select_for_update(), pk=pk)
    try:
        data = json.loads(request.body)
        adjustment_type = data.get('adjustment_type')
        quantity = Decimal(str(data.get('quantity', '0')))
        reason = data.get('reason', '')
        notes = data.get('notes', '')

        if adjustment_type not in ('add', 'remove', 'set'):
            raise ValidationError('Invalid adjustment type.')
        if quantity < 0:
            raise ValidationError('Quantity cannot be negative.')

        if adjustment_type == 'add':
            new_stock = material.current_stock + quantity
        elif adjustment_type == 'remove':
            new_stock = material.current_stock - quantity
            if new_stock < 0:
                raise ValidationError(f'Cannot remove {quantity} {material.unit}: only {material.current_stock} available.')
        else:
            new_stock = quantity

        material.current_stock = new_stock
        material.full_clean()
        material.save(update_fields=['current_stock', 'updated_at'])
        return JsonResponse({
            'success': True,
            'message': f'Stock adjusted to {new_stock} {material.unit} ({reason.replace("_", " ")})',
            'current_stock': str(new_stock),
        })
    except (ValidationError, Exception) as e:
        message = e.messages[0] if hasattr(e, 'messages') else str(e)
        return JsonResponse({'success': False, 'message': message}, status=400)


@login_required
@module_permission_required('production', 'create')
def batch_create(request):
    """Batch creation happens via the list-page modal"""
    return redirect('production:batch_list')


@login_required
@module_permission_required('production', 'view')
def batch_detail(request, pk):
    """View batch details"""
    from sales.models import SaleItem
    from django.db.models import Sum
    
    batch = get_object_or_404(ProductionBatch, pk=pk)
    
    # Get all sale items linked to this batch with related data
    batch_sales = SaleItem.objects.filter(batch=batch).select_related(
        'sale', 'sale__customer'
    ).order_by('-sale__sale_date')
    
    # Calculate total revenue from non-cancelled sales
    total_revenue = batch_sales.exclude(
        sale__status='cancelled'
    ).aggregate(
        total=Sum('total_price')
    )['total'] or 0
    
    context = {
        'batch': batch,
        'batch_sales': batch_sales,
        'batch_sales_revenue': total_revenue,
    }
    return render(request, 'production/batch_detail.html', context)


@login_required
@module_permission_required('production', 'view')
def material_list(request):
    """List all raw materials"""
    materials = RawMaterial.objects.filter(is_active=True)
    return render(request, 'production/material_list.html', {'materials': materials})


@login_required
@module_permission_required('production', 'view')
def material_detail(request, pk):
    """Material detail page"""
    material = get_object_or_404(RawMaterial, pk=pk)
    
    # Get usage history for this material
    usage_history = MaterialUsage.objects.filter(
        material=material
    ).select_related('batch').order_by('-recorded_at')[:30]
    
    context = {
        'material': material,
        'usage_history': usage_history,
    }
    return render(request, 'production/material_detail.html', context)


# AJAX Views
@login_required
@module_permission_required('production', 'create')
@require_http_methods(["POST"])
def product_create_ajax(request):
    """Create product via AJAX"""
    try:
        data = json.loads(request.body)
        
        # Handle optional weight_kg
        weight_kg = data.get('weight_kg')
        if weight_kg == '':
            weight_kg = None
            
        # Handle is_active checkbox (sends 'on' if checked, missing if unchecked)
        is_active = data.get('is_active') == 'on'
            
        product = Product.objects.create(
            name=data['name'],
            product_type=data['product_type'],
            dimensions=data.get('dimensions', ''),
            unit_price=data['unit_price'],
            production_cost=data['production_cost'],
            weight_kg=weight_kg,
            description=data.get('description', ''),
            is_active=is_active
        )
        return JsonResponse({
            'success': True,
            'message': 'Product created successfully',
            'product': {
                'id': product.id,
                'name': product.name,
                'product_type': product.get_product_type_display(),
                'unit_price': str(product.unit_price),
                'is_active': product.is_active
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('production', 'create')
@require_http_methods(["POST"])
def batch_create_ajax(request):
    """Create production batch via AJAX"""
    from django.core.exceptions import ValidationError
    
    try:
        # Handle both JSON and form data
        content_type = request.content_type
        if 'application/json' in content_type:
            data = json.loads(request.body)
        else:
            # Form data submitted
            data = request.POST.dict()
        
        # Prepare batch data
        supervisor_id = data.get('supervisor')
        batch_data = {
            'product_id': data['product'],
            'quantity_planned': data['quantity_planned'],
            'production_date': data['production_date'],
            'status': data['status'],
            'supervisor_id': supervisor_id if supervisor_id else None,
            'notes': data.get('notes', '')
        }
        
        # Add batch_number if provided (otherwise auto-generated by model)
        if data.get('batch_number') and data['batch_number'].strip():
            batch_data['batch_number'] = data['batch_number'].strip()
        
        # Add quantity_produced if provided (needed for 'completed' status)
        if 'quantity_produced' in data and data['quantity_produced']:
            batch_data['quantity_produced'] = int(data['quantity_produced'])
        
        # Add quantity_defective if provided
        if 'quantity_defective' in data and data['quantity_defective']:
            batch_data['quantity_defective'] = int(data['quantity_defective'])
        
        # Create batch
        batch = ProductionBatch.objects.create(**batch_data)
        
        # Prepare success message
        message = f'Production batch {batch.batch_number} created successfully'
        if batch.status == 'completed':
            message += f'. {batch.quantity_good} units added to stock!'
        
        return JsonResponse({
            'success': True,
            'message': message,
            'batch': {
                'id': batch.id,
                'batch_number': batch.batch_number,
                'product': batch.product.name,
                'status': batch.get_status_display()
            }
        })
    except ValidationError as e:
        # Handle validation errors cleanly
        error_message = e.message if hasattr(e, 'message') else str(e.messages[0]) if hasattr(e, 'messages') else str(e)
        return JsonResponse({
            'success': False,
            'message': error_message
        }, status=400)
    except KeyError as e:
        return JsonResponse({
            'success': False, 
            'message': f'Missing required field: {str(e)}'
        }, status=400)
    except Exception as e:
        import traceback
        logger.error(f"Batch creation error: {str(e)}\n{traceback.format_exc()}")
        return JsonResponse({
            'success': False, 
            'message': f'Error creating batch: {str(e)}'
        }, status=400)


@login_required
@module_permission_required('production', 'create')
@require_http_methods(["POST"])
def material_create_ajax(request):
    """Create raw material via AJAX"""
    try:
        data = json.loads(request.body)
        material = RawMaterial.objects.create(
            name=data['name'],
            unit=data.get('unit_of_measure', data.get('unit', 'pieces')),
            current_stock=data['current_stock'],
            minimum_stock=data['minimum_stock'],
            unit_cost=data['unit_cost'],
            supplier=data.get('supplier', ''),
            description=data.get('description', '')
        )
        return JsonResponse({
            'success': True,
            'message': 'Raw material created successfully',
            'material': {
                'id': material.id,
                'name': material.name,
                'current_stock': str(material.current_stock),
                'unit': material.unit
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required(('production', 'sales', 'inventory'), 'view')
def get_products_ajax(request):
    """Get all products for dropdowns"""
    products = Product.objects.filter(is_active=True)
    product_list = []
    for p in products:
        product_list.append({
            'id': p.id,
            'name': p.name,
            'unit_price': str(p.unit_price),
            'product_type': p.product_type,
            'current_stock': p.current_stock,
            'reserved_stock': p.reserved_stock,
            'available_stock': p.available_stock,  # current_stock - reserved_stock
        })
    return JsonResponse({'products': product_list})


@login_required
@module_permission_required('production', 'view')
def get_materials_ajax(request):
    """Get all materials for dropdowns"""
    materials = RawMaterial.objects.filter(is_active=True).values('id', 'name', 'unit_cost', 'unit')
    return JsonResponse({'materials': list(materials)})


@login_required
@module_permission_required('production', 'create')
@require_http_methods(["POST"])
def material_usage_create_ajax(request):
    """Record material usage via AJAX"""
    try:
        data = json.loads(request.body)
        print(f"DEBUG material_usage_create_ajax received data: {data}")
        
        batch_id = data.get('batch_id') or data.get('batch')
        if not batch_id:
            return JsonResponse({'success': False, 'message': 'Batch ID is required'}, status=400)
        
        usage = MaterialUsage.objects.create(
            batch_id=batch_id,
            material_id=data['material'],
            quantity_used=data['quantity_used'],
            notes=data.get('notes', ''),
            recorded_by=request.user
        )
        return JsonResponse({
            'success': True,
            'message': 'Material usage recorded successfully'
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('production', 'edit')
@require_http_methods(["POST"])
def batch_update_ajax(request, pk):
    """Update production batch via AJAX"""
    from django.core.exceptions import ValidationError
    
    try:
        batch = get_object_or_404(ProductionBatch, pk=pk)
        data = json.loads(request.body)
        
        # Store old status for comparison
        old_status = batch.status
        
        # Update batch fields
        if 'status' in data:
            batch.status = data['status']
        
        if 'quantity_produced' in data and data['quantity_produced']:
            batch.quantity_produced = int(data['quantity_produced'])
        
        if 'quantity_defective' in data and data['quantity_defective']:
            batch.quantity_defective = int(data['quantity_defective'])
        
        # Calculate defective quantity if defect_rate is provided
        if 'defect_rate' in data and data['defect_rate'] and batch.quantity_produced > 0:
            defect_rate = float(data['defect_rate'])
            batch.quantity_defective = int((defect_rate / 100) * batch.quantity_produced)
        
        # Save the batch (this will trigger stock update if status changed to 'completed')
        batch.save()
        
        # Prepare response message
        message = 'Batch status updated successfully'
        if old_status != 'completed' and batch.status == 'completed':
            message += f'. {batch.quantity_good} units added to stock!'
        
        return JsonResponse({
            'success': True,
            'message': message,
            'batch': {
                'id': batch.id,
                'batch_number': batch.batch_number,
                'status': batch.get_status_display(),
                'quantity_produced': batch.quantity_produced,
                'quantity_defective': batch.quantity_defective,
                'quantity_good': batch.quantity_good,
                'product_stock': batch.product.current_stock
            }
        })
    except ValidationError as e:
        # Handle validation errors cleanly
        error_message = e.message if hasattr(e, 'message') else str(e.messages[0]) if hasattr(e, 'messages') else str(e)
        return JsonResponse({
            'success': False,
            'message': error_message
        }, status=400)
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        }, status=400)


@login_required
@module_permission_required('production', 'export')
def export_products_excel(request):
    """Export all products to Excel"""
    products = Product.objects.filter(is_active=True).order_by('name')
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Products"
    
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
    headers = ['Name', 'SKU', 'Category', 'Unit Price', 'Current Stock', 'Reorder Level', 'Status']
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    
    # Data rows
    for row, product in enumerate(products, 2):
        ws.cell(row=row, column=1, value=product.name).border = thin_border
        ws.cell(row=row, column=2, value=product.sku or '').border = thin_border
        ws.cell(row=row, column=3, value=product.category.name if product.category else '').border = thin_border
        ws.cell(row=row, column=4, value=float(product.unit_price or 0)).border = thin_border
        ws.cell(row=row, column=5, value=product.current_stock or 0).border = thin_border
        ws.cell(row=row, column=6, value=product.reorder_level or 0).border = thin_border
        ws.cell(row=row, column=7, value='Active' if product.is_active else 'Inactive').border = thin_border
    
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
    response['Content-Disposition'] = f'attachment; filename="products_export_{timezone.now().strftime("%Y%m%d")}.xlsx"'
    return response


@login_required
@module_permission_required('production', 'export')
def product_sales_excel(request, pk):
    """Export product sales history to Excel with date filters"""
    from sales.models import SaleItem
    
    product = get_object_or_404(Product, pk=pk)
    
    # Get date filters from request
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    
    sale_items = SaleItem.objects.filter(
        product=product
    ).select_related('sale', 'sale__customer').order_by('-sale__sale_date')
    
    # Apply date filters if provided
    if start_date:
        sale_items = sale_items.filter(sale__sale_date__gte=start_date)
    if end_date:
        sale_items = sale_items.filter(sale__sale_date__lte=end_date)
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Sales History"
    
    # Styles
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="4a90e2", end_color="4a90e2", fill_type="solid")
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    
    # Title
    ws.merge_cells('A1:F1')
    ws['A1'] = f"Sales History - {product.name}"
    ws['A1'].font = Font(bold=True, size=14)
    ws['A1'].alignment = Alignment(horizontal='center')
    
    ws.merge_cells('A2:F2')
    ws['A2'] = f"Generated: {timezone.now().strftime('%d %b %Y %H:%M')}"
    ws['A2'].alignment = Alignment(horizontal='center')
    
    # Headers
    headers = ['Sale #', 'Customer', 'Quantity', 'Unit Price (UGX)', 'Total (UGX)', 'Date']
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=4, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = thin_border
        cell.alignment = Alignment(horizontal='center')
    
    # Data
    for row, item in enumerate(sale_items, 5):
        ws.cell(row=row, column=1, value=item.sale.sale_number).border = thin_border
        ws.cell(row=row, column=2, value=item.sale.customer.name).border = thin_border
        ws.cell(row=row, column=3, value=item.quantity).border = thin_border
        ws.cell(row=row, column=4, value=float(item.unit_price)).border = thin_border
        ws.cell(row=row, column=5, value=float(item.total_price)).border = thin_border
        ws.cell(row=row, column=6, value=item.sale.sale_date.strftime('%d %b %Y') if item.sale.sale_date else '').border = thin_border
    
    # Auto-width columns
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 18
    
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{product.name}_sales_history_{timezone.now().strftime("%Y%m%d")}.xlsx"'
    return response


@login_required
@module_permission_required('production', 'export')
def product_sales_pdf(request, pk):
    """Export product sales history to PDF with date filters"""
    from sales.models import SaleItem
    from django.template.loader import render_to_string
    
    product = get_object_or_404(Product, pk=pk)
    
    # Get date filters from request
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    
    sale_items = SaleItem.objects.filter(
        product=product
    ).select_related('sale', 'sale__customer').order_by('-sale__sale_date')
    
    # Apply date filters if provided
    if start_date:
        sale_items = sale_items.filter(sale__sale_date__gte=start_date)
    if end_date:
        sale_items = sale_items.filter(sale__sale_date__lte=end_date)
    
    # Calculate totals
    total_quantity = sum(item.quantity for item in sale_items)
    total_revenue = sum(item.total_price for item in sale_items)
    
    context = {
        'product': product,
        'sale_items': sale_items,
        'total_quantity': total_quantity,
        'total_revenue': total_revenue,
        'generated_at': timezone.now(),
        'start_date': start_date,
        'end_date': end_date,
    }
    
    html = render_to_string('production/product_sales_pdf.html', context)
    return HttpResponse(html, content_type='text/html')


@login_required
@module_permission_required('production', 'export')
def product_production_excel(request, pk):
    """Export product production history to Excel with date filters"""
    product = get_object_or_404(Product, pk=pk)
    
    # Get date filters from request
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    
    batches = ProductionBatch.objects.filter(product=product).order_by('-production_date')
    
    # Apply date filters if provided
    if start_date:
        batches = batches.filter(production_date__gte=start_date)
    if end_date:
        batches = batches.filter(production_date__lte=end_date)
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Production History"
    
    # Styles
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="28a745", end_color="28a745", fill_type="solid")
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    
    # Title
    ws.merge_cells('A1:G1')
    ws['A1'] = f"Production History - {product.name}"
    ws['A1'].font = Font(bold=True, size=14)
    ws['A1'].alignment = Alignment(horizontal='center')
    
    ws.merge_cells('A2:G2')
    ws['A2'] = f"Generated: {timezone.now().strftime('%d %b %Y %H:%M')}"
    ws['A2'].alignment = Alignment(horizontal='center')
    
    # Headers
    headers = ['Batch #', 'Planned', 'Produced', 'Defective', 'Good', 'Status', 'Date']
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=4, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = thin_border
        cell.alignment = Alignment(horizontal='center')
    
    # Data
    for row, batch in enumerate(batches, 5):
        ws.cell(row=row, column=1, value=batch.batch_number).border = thin_border
        ws.cell(row=row, column=2, value=batch.quantity_planned).border = thin_border
        ws.cell(row=row, column=3, value=batch.quantity_produced).border = thin_border
        ws.cell(row=row, column=4, value=batch.quantity_defective).border = thin_border
        ws.cell(row=row, column=5, value=batch.quantity_good).border = thin_border
        ws.cell(row=row, column=6, value=batch.get_status_display()).border = thin_border
        ws.cell(row=row, column=7, value=batch.production_date.strftime('%d %b %Y') if batch.production_date else '').border = thin_border
    
    # Auto-width columns
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 15
    
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{product.name}_production_history_{timezone.now().strftime("%Y%m%d")}.xlsx"'
    return response


@login_required
@module_permission_required('production', 'export')
def product_production_pdf(request, pk):
    """Export product production history to PDF with date filters"""
    from django.template.loader import render_to_string
    
    product = get_object_or_404(Product, pk=pk)
    
    # Get date filters from request
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    
    batches = ProductionBatch.objects.filter(product=product).order_by('-production_date')
    
    # Apply date filters if provided
    if start_date:
        batches = batches.filter(production_date__gte=start_date)
    if end_date:
        batches = batches.filter(production_date__lte=end_date)
    
    # Calculate totals
    total_planned = sum(b.quantity_planned for b in batches)
    total_produced = sum(b.quantity_produced for b in batches)
    total_defective = sum(b.quantity_defective for b in batches)
    total_good = sum(b.quantity_good for b in batches)
    
    context = {
        'product': product,
        'batches': batches,
        'total_planned': total_planned,
        'total_produced': total_produced,
        'total_defective': total_defective,
        'total_good': total_good,
        'generated_at': timezone.now(),
        'start_date': start_date,
        'end_date': end_date,
    }
    
    html = render_to_string('production/product_production_pdf.html', context)
    return HttpResponse(html, content_type='text/html')


@login_required
@module_permission_required('production', 'export')
def export_batch_sales_excel(request, pk):
    """Export batch sales details to Excel"""
    from sales.models import SaleItem
    from django.db.models import Sum
    
    batch = get_object_or_404(ProductionBatch, pk=pk)
    
    # Get all sale items for this batch
    batch_sales = SaleItem.objects.filter(batch=batch).select_related(
        'sale', 'sale__customer', 'product'
    ).order_by('-sale__sale_date')
    
    # Calculate totals
    total_qty_sold = batch_sales.aggregate(total=Sum('quantity'))['total'] or 0
    total_revenue = batch_sales.exclude(sale__status='cancelled').aggregate(
        total=Sum('total_price')
    )['total'] or 0
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Batch Sales"
    
    # Styles
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="2C3E50", end_color="2C3E50", fill_type="solid")
    info_fill = PatternFill(start_color="E8F4FD", end_color="E8F4FD", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center")
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    
    # Batch Information Section
    ws.merge_cells('A1:G1')
    ws['A1'] = f"BATCH SALES REPORT - {batch.batch_number}"
    ws['A1'].font = Font(bold=True, size=14)
    ws['A1'].alignment = Alignment(horizontal="center")
    
    # Batch details
    info_rows = [
        ('Batch Number:', batch.batch_number, 'Product:', batch.product.name),
        ('Production Date:', batch.production_date.strftime('%d %b %Y') if batch.production_date else 'N/A', 
         'Status:', batch.get_status_display()),
        ('Qty Planned:', f"{batch.quantity_planned} pcs", 'Qty Produced:', f"{batch.quantity_produced} pcs"),
        ('Qty Good:', f"{batch.quantity_good} pcs", 'Qty Defective:', f"{batch.quantity_defective} pcs"),
        ('Qty Sold:', f"{batch.quantity_sold} pcs", 'Qty Remaining:', f"{batch.quantity_available} pcs"),
        ('Supervisor:', batch.supervisor.get_full_name() if batch.supervisor else 'N/A', '', ''),
    ]
    
    row = 3
    for info in info_rows:
        ws.cell(row=row, column=1, value=info[0]).font = Font(bold=True)
        ws.cell(row=row, column=2, value=info[1])
        ws.cell(row=row, column=4, value=info[2]).font = Font(bold=True)
        ws.cell(row=row, column=5, value=info[3])
        for col in range(1, 6):
            ws.cell(row=row, column=col).fill = info_fill
        row += 1
    
    row += 1  # Empty row
    
    # Sales Table Header
    ws.merge_cells(f'A{row}:G{row}')
    ws[f'A{row}'] = "SALES FROM THIS BATCH"
    ws[f'A{row}'].font = Font(bold=True, size=12)
    ws[f'A{row}'].alignment = Alignment(horizontal="center")
    row += 1
    
    # Table headers
    headers = ['Sale #', 'Customer', 'Date', 'Quantity', 'Unit Price (UGX)', 'Total (UGX)', 'Status']
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    row += 1
    
    # Sales data
    for item in batch_sales:
        ws.cell(row=row, column=1, value=item.sale.sale_number).border = thin_border
        ws.cell(row=row, column=2, value=item.sale.customer.name).border = thin_border
        ws.cell(row=row, column=3, value=item.sale.sale_date.strftime('%d %b %Y') if item.sale.sale_date else '').border = thin_border
        ws.cell(row=row, column=4, value=item.quantity).border = thin_border
        ws.cell(row=row, column=5, value=float(item.unit_price)).border = thin_border
        ws.cell(row=row, column=6, value=float(item.total_price)).border = thin_border
        ws.cell(row=row, column=7, value=item.sale.get_status_display()).border = thin_border
        row += 1
    
    # Totals row
    if batch_sales:
        ws.cell(row=row, column=1, value="TOTAL").font = Font(bold=True)
        ws.cell(row=row, column=1).border = thin_border
        ws.cell(row=row, column=2, value="").border = thin_border
        ws.cell(row=row, column=3, value="").border = thin_border
        ws.cell(row=row, column=4, value=total_qty_sold).font = Font(bold=True)
        ws.cell(row=row, column=4).border = thin_border
        ws.cell(row=row, column=5, value="").border = thin_border
        ws.cell(row=row, column=6, value=float(total_revenue)).font = Font(bold=True)
        ws.cell(row=row, column=6).border = thin_border
        ws.cell(row=row, column=7, value="").border = thin_border
    else:
        ws.merge_cells(f'A{row}:G{row}')
        ws[f'A{row}'] = "No sales recorded for this batch"
        ws[f'A{row}'].alignment = Alignment(horizontal="center")
    
    # Adjust column widths
    ws.column_dimensions['A'].width = 18
    ws.column_dimensions['B'].width = 25
    ws.column_dimensions['C'].width = 15
    ws.column_dimensions['D'].width = 12
    ws.column_dimensions['E'].width = 18
    ws.column_dimensions['F'].width = 18
    ws.column_dimensions['G'].width = 12
    
    # Generate response
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    
    filename = f"batch_sales_{batch.batch_number}_{timezone.now().strftime('%Y%m%d')}.xlsx"
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response
