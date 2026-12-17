import logging
import json
from decimal import Decimal
from io import BytesIO

# Set up logging at module level
logger = logging.getLogger(__name__)
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_http_methods
from django.db import transaction
from django.db.models import Sum, Count, Avg, Q
from django.utils import timezone
from django.conf import settings
from datetime import timedelta
from django.http import JsonResponse
from .models import Customer, Sale, SaleItem, Quotation
from production.models import Product
from billing.emails import send_sale_notification
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
from openpyxl.utils import get_column_letter
from accounts.decorators import module_permission_required


@login_required
@module_permission_required('sales', 'view')
def sales_dashboard(request):
    """Sales dashboard"""
    return render(request, 'sales/dashboard.html')


@login_required
@module_permission_required('sales', 'view')
def customer_list(request):
    """List customers"""
    customers = Customer.objects.filter(is_active=True)
    return render(request, 'sales/customer_list.html', {'customers': customers})


@login_required
@module_permission_required('sales', 'create')
def customer_create(request):
    """Create customer - redirect to customer list and auto-open the creation modal"""
    return redirect(reverse('sales:customer_list') + '?new=1')


@login_required
@module_permission_required('sales', 'view')
def sale_list(request):
    """List sales with datatables"""
    return render(request, 'sales/sale_list.html')


@login_required
@module_permission_required('sales', 'create')
def sale_create(request):
    """Create sale - redirect to sales list and auto-open the creation modal"""
    return redirect(reverse('sales:sale_list') + '?new=1')


@login_required
@module_permission_required('sales', 'view')
def sale_detail(request, pk):
    """Sale details"""
    sale = get_object_or_404(
        Sale.objects.select_related(
            'customer',
            'created_by'
        ).prefetch_related(
            'items__product',
            'items__batch'
        ),
        pk=pk
    )
    return render(request, 'sales/sale_detail.html', {'sale': sale})


@login_required
@module_permission_required('sales', 'edit')
@require_http_methods(["POST"])
def update_sale_status(request, pk):
    """Update sale status via AJAX"""
    try:
        data = json.loads(request.body)
        new_status = data.get('status')
        
        if new_status not in ['pending', 'confirmed', 'delivered', 'cancelled']:
            return JsonResponse({'success': False, 'message': 'Invalid status'}, status=400)
        
        sale = get_object_or_404(Sale, pk=pk)
        old_status = sale.status
        
        # Prevent certain status transitions
        if old_status == 'cancelled' and new_status != 'cancelled':
            return JsonResponse({'success': False, 'message': 'Cannot change status of cancelled sale'}, status=400)
        
        if old_status == 'delivered' and new_status not in ['delivered', 'cancelled']:
            return JsonResponse({'success': False, 'message': 'Delivered sales can only be cancelled'}, status=400)
        
        sale.status = new_status
        sale.save()
        
        return JsonResponse({
            'success': True,
            'message': f'Sale status updated to {sale.get_status_display()}',
            'old_status': old_status,
            'new_status': new_status,
            'new_status_display': sale.get_status_display()
        })
        
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('sales', 'view')
def quotation_list(request):
    """List quotations"""
    quotations = Quotation.objects.select_related(
        'customer',
        'created_by'
    ).prefetch_related(
        'items__product'
    ).all()
    return render(request, 'sales/quotation_list.html', {'quotations': quotations})


@login_required
@module_permission_required('sales', 'create')
def quotation_create(request):
    """Quotation creation happens via the dashboard modal"""
    return redirect('sales:dashboard')


@login_required
@module_permission_required('sales', 'view')
def get_product_batches(request, product_id):
    """Get available batches for a product"""
    from production.models import ProductionBatch
    
    batches = ProductionBatch.objects.filter(
        product_id=product_id,
        status='completed'
    ).order_by('-production_date')
    
    batch_list = []
    for batch in batches:
        available = batch.quantity_available
        if available > 0:
            batch_list.append({
                'id': batch.id,
                'batch_number': batch.batch_number,
                'production_date': batch.production_date.strftime('%d %b %Y'),
                'quantity_good': batch.quantity_good,
                'quantity_sold': batch.quantity_sold,
                'quantity_available': available,
            })
    
    return JsonResponse({'batches': batch_list})


@login_required
@module_permission_required('sales', 'view')
def quotation_print(request, pk):
    """Printable quotation view"""
    quotation = get_object_or_404(
        Quotation.objects.select_related('customer', 'created_by')
                         .prefetch_related('items__product'),
        pk=pk
    )
    return render(request, 'sales/quotation_print.html', {'quotation': quotation})


# AJAX Views
@login_required
@module_permission_required('sales', 'create')
@require_http_methods(["POST"])
def customer_create_ajax(request):
    """Create customer via AJAX"""
    try:
        data = json.loads(request.body)
        customer = Customer.objects.create(
            name=data['name'],
            customer_type=data['customer_type'],
            phone=data['phone'],
            email=data.get('email', ''),
            address=data.get('address', ''),
            tin_number=data.get('tin_number', '')
        )
        return JsonResponse({
            'success': True,
            'message': 'Customer created successfully',
            'customer': {
                'id': customer.id,
                'name': customer.name,
                'phone': customer.phone
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('sales', 'create')
@require_http_methods(["POST"])
def sale_create_ajax(request):
    """Create sale with items via AJAX"""
    from django.db import transaction, OperationalError
    import time
    from django.db.models import F
    
    # Retry logic for database locking
    max_retries = 2  
    retry_delay = 0.2  
    
    start_time = time.time()
    logging.getLogger(__name__).info(f"Sale creation request received at {start_time}")
    
    try:
        data = json.loads(request.body)
        logging.getLogger(__name__).debug(f"Received sale data: {data}")
    except json.JSONDecodeError as e:
        logger.error(f"JSON decode error: {str(e)}. Request body: {request.body}")
        return JsonResponse({'success': False, 'message': 'Invalid JSON data'}, status=400)
    
    # Validate required fields first
    if not data.get('customer'):
        return JsonResponse({'success': False, 'message': 'Customer is required'}, status=400)
    if not data.get('sale_date'):
        return JsonResponse({'success': False, 'message': 'Sale date is required'}, status=400)
    if not data.get('status'):
        return JsonResponse({'success': False, 'message': 'Status is required'}, status=400)
    
    # Validate items
    products = data.get('product', [])
    quantities = data.get('quantity', [])
    unit_prices = data.get('unit_price', [])
    discounts = data.get('discount', [])
    batches = data.get('batch', [])  # Batch IDs for each item
    
    if not products or len(products) == 0:
        return JsonResponse({'success': False, 'message': 'At least one product is required'}, status=400)
    
    for attempt in range(max_retries):
        try:
            with transaction.atomic():
                # 0. Validate stock availability first
                product_ids = [int(p) for p in products if p]
                products_dict = {
                    p.id: p for p in 
                    Product.objects.filter(id__in=product_ids).select_related()
                }
                
                # Check stock for each product
                stock_errors = []
                for i in range(len(products)):
                    if not products[i]:
                        continue
                    
                    product = products_dict.get(int(products[i]))
                    if not product:
                        stock_errors.append(f'Product {products[i]} not found')
                        continue
                    
                    quantity_needed = int(quantities[i] or '0')
                    
                    # Check available stock (current stock - reserved stock)
                    available = product.current_stock - product.reserved_stock
                    
                    if available < quantity_needed:
                        stock_errors.append(
                            f'{product.name}: Insufficient stock. '
                            f'Available: {available}, Required: {quantity_needed}'
                        )
                
                if stock_errors:
                    return JsonResponse({
                        'success': False,
                        'message': 'Stock validation failed',
                        'errors': stock_errors
                    }, status=400)
                
                # 1. Create sale record (minimal fields first)
                sale = Sale.objects.create(
                    customer_id=data['customer'],
                    sale_date=data['sale_date'],
                    delivery_address=data.get('delivery_address', ''),
                    status='pending',
                    created_by=request.user,
                    subtotal=0,  
                    tax_amount=0,  
                    total_amount=0  
                )
                
                # 2. Prepare sale items and calculate totals
                
                sale_items = []
                subtotal = Decimal('0')
                
                for i in range(len(products)):
                    if not products[i]:
                        continue
                        
                    product = products_dict.get(int(products[i]))
                    if not product:
                        raise ValueError(f'Product {products[i]} not found')
                    
                    quantity = Decimal(quantities[i] or '0')
                    unit_price = Decimal(unit_prices[i] or '0')
                    discount = Decimal(discounts[i]) if (i < len(discounts) and discounts[i]) else Decimal('0')
                    
                    if quantity <= 0:
                        raise ValueError(f'Invalid quantity for {product.name}')
                    
                    item_total = quantity * unit_price
                    discount_amount = (item_total * discount) / 100
                    final_total = item_total - discount_amount
                    
                    # Get batch if provided
                    batch_id = batches[i] if i < len(batches) and batches[i] else None
                    
                    sale_items.append(SaleItem(
                        sale=sale,
                        product=product,
                        batch_id=batch_id,
                        quantity=int(quantity),
                        unit_price=unit_price,
                        discount_percent=discount,
                        total_price=final_total
                    ))
                    subtotal += final_total
                
                # 3. Bulk create all items
                SaleItem.objects.bulk_create(sale_items)
                
                # 4. Update sale with calculated totals
                tax_amount = (subtotal * Decimal('0.18'))  
                total_amount = subtotal + tax_amount
                
                # Use update_fields to only update the necessary fields
                Sale.objects.filter(id=sale.id).update(
                    subtotal=subtotal,
                    tax_amount=tax_amount,
                    total_amount=total_amount
                )
                
                # Refresh sale object with updated values
                sale.refresh_from_db()
                
                if data['status'] not in dict(Sale.STATUS_CHOICES):
                    raise ValueError('Invalid sale status')
                if data['status'] != 'pending':
                    sale.status = data['status']
                    sale.save(update_fields=['status'])

                # Log completion
                end_time = time.time()
                logger.info(f"Sale {sale.sale_number} created in {end_time - start_time:.3f} seconds")
                
                # Return success response immediately
                response_data = {
                    'success': True,
                    'message': f'Sale {sale.sale_number} created successfully',
                    'sale': {
                        'id': sale.id,
                        'sale_number': sale.sale_number,
                        'customer_name': sale.customer.name,
                        'sale_date': str(sale.sale_date),
                        'status': sale.status,
                        'status_display': sale.get_status_display(),
                        'total_amount': str(sale.total_amount),
                        'created_by': sale.created_by.username if sale.created_by else 'Unknown'
                    }
                }
                
                # Try to run background task, but don't fail the sale if it doesn't work
                def run_post_sale_tasks(sid):
                    try:
                        from .tasks import process_sale_after_commit
                        process_sale_after_commit.delay(sid)
                    except Exception as task_error:
                        logger.warning(f"Background task failed, skipping: {str(task_error)}")
                        # Don't fail the sale - just skip the background task
                
                try:
                    sale_id_copy = sale.id  # Capture the ID
                    transaction.on_commit(lambda: run_post_sale_tasks(sale_id_copy))
                except Exception as e:
                    logger.warning(f"Could not schedule post-sale task: {str(e)}")
                
                return JsonResponse(response_data)
                
        except OperationalError as e:
            if 'database is locked' in str(e).lower() and attempt < max_retries - 1:
                logger.warning(f"Database locked, retry {attempt + 1}/{max_retries}")
                time.sleep(retry_delay)
                continue
            else:
                print(f"Database lock error after {attempt + 1} attempts: {str(e)}")
                return JsonResponse({'success': False, 'message': f'Database is busy after {max_retries} attempts. Please close any other operations and try again.'}, status=400)
                
        except KeyError as e:
            return JsonResponse({'success': False, 'message': f'Missing required field: {str(e)}'}, status=400)
            
        except Product.DoesNotExist:
            return JsonResponse({'success': False, 'message': 'Selected product not found'}, status=400)
            
        except Exception as e:
            import traceback
            error_detail = traceback.format_exc()
            logger.error(f"Sale creation error: {error_detail}")
            return JsonResponse({
                'success': False, 
                'message': 'Error creating sale',
                'error': str(e),
                'error_type': e.__class__.__name__,
                'traceback': error_detail if settings.DEBUG else None
            }, status=400)
    
    # If we exhausted all retries
    return JsonResponse({'success': False, 'message': 'Database is busy. Please try again in a moment.'}, status=400)


@login_required
@module_permission_required('sales', 'create')
@require_http_methods(["POST"])
def customer_create_ajax(request):
    """Create customer via AJAX"""
    try:
        data = json.loads(request.body)
        customer = Customer.objects.create(
            name=data['name'],
            phone=data['phone'],
            email=data.get('email', ''),
            address=data.get('address', ''),
            customer_type=data.get('customer_type', 'individual'),
            tin_number=data.get('tin_number', ''),
            is_active=data.get('is_active', True)
        )
        return JsonResponse({
            'success': True,
            'message': 'Customer created successfully',
            'customer': {
                'id': customer.id,
                'name': customer.name,
                'phone': customer.phone
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('sales', 'view')
def get_customers_ajax(request):
    """Get all customers for dropdowns"""
    customers = Customer.objects.filter(is_active=True).values('id', 'name', 'phone', 'customer_type')
    return JsonResponse({'customers': list(customers)})


@login_required
@module_permission_required('sales', 'create')
@require_http_methods(["POST"])
@transaction.atomic
def quotation_create_ajax(request):
    """Create quotation with items via AJAX"""
    try:
        data = json.loads(request.body)
        
        # Create quotation
        quotation = Quotation.objects.create(
            quotation_number=data.get('quotation_number', ''),
            customer_id=data['customer'],
            quotation_date=data['quotation_date'],
            valid_until=data['valid_until'],
            delivery_address=data.get('delivery_address', ''),
            payment_terms=data.get('payment_terms', 'net_30'),
            terms_conditions=data.get('terms_conditions', ''),
            status=data.get('status', 'draft'),
            notes=data.get('notes', ''),
            created_by=request.user
        )
        
        # Create quotation items
        from sales.models import QuotationItem
        products = data.get('product', [])
        quantities = data.get('quantity', [])
        unit_prices = data.get('unit_price', [])
        discounts = data.get('discount', [])
        
        subtotal = Decimal('0')
        for i in range(len(products)):
            product = Product.objects.get(id=products[i])
            quantity = int(quantities[i])
            unit_price = Decimal(unit_prices[i])
            discount = Decimal(discounts[i]) if discounts[i] else Decimal('0')
            
            item = QuotationItem.objects.create(
                quotation=quotation,
                product=product,
                quantity=quantity,
                unit_price=unit_price,
                discount_percentage=discount
            )
            subtotal += item.total_price
        
        # Calculate tax and total
        tax_amount = (subtotal * Decimal('0.18'))  # 18% VAT
        quotation.subtotal = subtotal
        quotation.tax_amount = tax_amount
        quotation.total_amount = subtotal + tax_amount
        quotation.save()
        
        return JsonResponse({
            'success': True,
            'message': 'Quotation created successfully',
            'quotation': {
                'id': quotation.id,
                'quotation_number': quotation.quotation_number,
                'total_amount': str(quotation.total_amount)
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('sales', 'view')
def get_sale_ajax(request, pk):
    """Get single sale details via AJAX"""
    try:
        sale = Sale.objects.get(pk=pk)
        
        # Get items
        items = []
        for item in sale.items.all():
            items.append({
                'id': item.id,
                'product_id': item.product_id,
                'batch_id': item.batch_id,
                'product_name': item.product.name,
                'quantity': item.quantity,
                'unit_price': str(item.unit_price),
                'discount_percent': str(item.discount_percent),
                'total_price': str(item.total_price)
            })
            
        return JsonResponse({
            'success': True,
            'sale': {
                'id': sale.id,
                'sale_number': sale.sale_number,
                'customer_id': sale.customer_id,
                'customer_name': sale.customer.name,
                'sale_date': str(sale.sale_date),
                'delivery_address': sale.delivery_address,
                'notes': sale.notes,
                'status': sale.status,
                'status_display': sale.get_status_display(),
                'total_amount': str(sale.total_amount),
                'items': items
            }
        })
    except Sale.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Sale not found'}, status=404)
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('sales', 'edit')
@require_http_methods(["POST"])
def sale_update_ajax(request, pk):
    """Update a pending sale's details and items via AJAX.

    Only pending sales are editable: confirmed sales hold stock reservations
    and delivered/cancelled sales have posted stock movements.
    """
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'message': 'Invalid JSON data'}, status=400)

    if not data.get('customer'):
        return JsonResponse({'success': False, 'message': 'Customer is required'}, status=400)
    if not data.get('sale_date'):
        return JsonResponse({'success': False, 'message': 'Sale date is required'}, status=400)

    products = data.get('product', [])
    quantities = data.get('quantity', [])
    unit_prices = data.get('unit_price', [])
    discounts = data.get('discount', [])
    batches = data.get('batch', [])

    if not products or not any(products):
        return JsonResponse({'success': False, 'message': 'At least one product is required'}, status=400)

    try:
        with transaction.atomic():
            sale = Sale.objects.select_for_update().get(pk=pk)
            if sale.status != 'pending':
                return JsonResponse({
                    'success': False,
                    'message': f'Only pending sales can be edited. This sale is {sale.get_status_display()}.'
                }, status=400)

            product_ids = [int(p) for p in products if p]
            products_dict = {p.id: p for p in Product.objects.filter(id__in=product_ids)}

            stock_errors = []
            new_items = []
            subtotal = Decimal('0')
            for i in range(len(products)):
                if not products[i]:
                    continue
                product = products_dict.get(int(products[i]))
                if not product:
                    stock_errors.append(f'Product {products[i]} not found')
                    continue
                quantity = Decimal(str(quantities[i] or '0'))
                if quantity <= 0:
                    stock_errors.append(f'{product.name}: quantity must be positive')
                    continue
                available = product.current_stock - product.reserved_stock
                if available < quantity:
                    stock_errors.append(
                        f'{product.name}: insufficient stock. Available: {available}, Required: {quantity}')
                    continue
                unit_price = Decimal(str(unit_prices[i] or '0'))
                discount = Decimal(str(discounts[i])) if i < len(discounts) and discounts[i] else Decimal('0')
                item_total = quantity * unit_price
                final_total = item_total - (item_total * discount / 100)
                batch_id = batches[i] if i < len(batches) and batches[i] else None
                new_items.append(SaleItem(
                    sale=sale, product=product, batch_id=batch_id,
                    quantity=int(quantity), unit_price=unit_price,
                    discount_percent=discount, total_price=final_total))
                subtotal += final_total

            if stock_errors:
                return JsonResponse({
                    'success': False,
                    'message': 'Stock validation failed',
                    'errors': stock_errors,
                }, status=400)
            if not new_items:
                return JsonResponse({'success': False, 'message': 'At least one valid item is required'}, status=400)

            sale.customer_id = data['customer']
            sale.sale_date = data['sale_date']
            sale.delivery_address = data.get('delivery_address', sale.delivery_address)
            sale.notes = data.get('notes', sale.notes)
            sale.subtotal = subtotal
            sale.tax_amount = subtotal * Decimal('0.18')
            sale.total_amount = subtotal + sale.tax_amount
            sale.save(update_fields=['customer', 'sale_date', 'delivery_address', 'notes',
                                     'subtotal', 'tax_amount', 'total_amount', 'updated_at'])

            sale.items.all().delete()
            SaleItem.objects.bulk_create(new_items)

            return JsonResponse({
                'success': True,
                'message': f'Sale {sale.sale_number} updated successfully',
                'sale': {'id': sale.id, 'total_amount': str(sale.total_amount)}
            })
    except Sale.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Sale not found'}, status=404)
    except Exception as e:
        logger.error(f"Error updating sale {pk}: {e}")
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('sales', 'view')
def ajax_sales_list(request):
    """AJAX endpoint for DataTables to fetch sales with server-side processing"""
    draw = int(request.GET.get('draw', 1))
    start = int(request.GET.get('start', 0))
    length = int(request.GET.get('length', 10))
    search_value = request.GET.get('search[value]', '')
    order_column = int(request.GET.get('order[0][column]', 0))
    order_dir = request.GET.get('order[0][dir]', 'asc')
    
    # Get filter parameters
    date_range = request.GET.get('date_range', 'this_month')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    status = request.GET.get('status')
    
    logger.info(f"AJAX sales list request - draw: {draw}, start: {start}, length: {length}")
    logger.info(f"Filters - date_range: {date_range}, status: {status}, search: {search_value}")
    
    # Base queryset
    sales = Sale.objects.select_related('customer').prefetch_related('items')
    
    # Apply filters
    if status:
        sales = sales.filter(status=status)
    
    # Apply date range filter
    now = timezone.now()
    if date_range == 'today':
        sales = sales.filter(created_at__date=now.date())
    elif date_range == 'yesterday':
        yesterday = now - timedelta(days=1)
        sales = sales.filter(created_at__date=yesterday.date())
    elif date_range == 'this_week':
        start_of_week = now - timedelta(days=now.weekday())
        sales = sales.filter(created_at__date__gte=start_of_week.date())
    elif date_range == 'last_week':
        end_of_last_week = now - timedelta(days=now.weekday() + 7)
        start_of_last_week = end_of_last_week - timedelta(days=6)
        sales = sales.filter(created_at__date__range=(start_of_last_week.date(), end_of_last_week.date()))
    elif date_range == 'this_month':
        sales = sales.filter(created_at__month=now.month, created_at__year=now.year)
    elif date_range == 'last_month':
        last_month = now.month - 1 if now.month > 1 else 12
        year = now.year if now.month > 1 else now.year - 1
        sales = sales.filter(created_at__month=last_month, created_at__year=year)
    elif date_range == 'this_year':
        sales = sales.filter(created_at__year=now.year)
    elif date_range == 'custom' and start_date and end_date:
        sales = sales.filter(created_at__date__range=(start_date, end_date))
    
    # Apply search
    if search_value:
        sales = sales.filter(
            Q(sale_number__icontains=search_value) |
            Q(customer__name__icontains=search_value) |
            Q(notes__icontains=search_value)
        )
    
    # Apply ordering
    order_columns = ['sale_number', 'created_at', 'customer__name', 'total_amount', 'status']
    order_field = order_columns[order_column] if order_column < len(order_columns) else 'created_at'
    if order_dir == 'desc':
        order_field = f'-{order_field}'
    sales = sales.order_by(order_field)
    
    # Pagination
    total_records = sales.count()
    sales_list = sales[start:start + length]
    
    logger.info(f"Total records: {total_records}, returning {len(sales_list)} records")
    
    # Prepare data for DataTables
    data = []
    for sale in sales_list:
        data.append({
            'id': sale.id,
            'sale_number': sale.sale_number or f"SALE-{sale.id}",
            'sale_date': sale.created_at.strftime('%Y-%m-%d'),
            'customer_name': str(sale.customer) if sale.customer else 'No Customer',
            'total_amount': str(sale.total_amount),
            'status': sale.status,
            'actions': f'''
                <a href="/sales/sales/{sale.id}/" class="btn btn-sm btn-outline-primary">
                    <i class="bi bi-eye"></i>
                </a>
                <button class="btn btn-sm btn-outline-secondary print-invoice" data-id="{sale.id}">
                    <i class="bi bi-printer"></i>
                </button>
            '''
        })
    
    response = {
        'draw': draw,
        'recordsTotal': total_records,
        'recordsFiltered': total_records,
        'data': data
    }
    
    logger.info(f"Response: {response}")
    return JsonResponse(response)


@login_required
@module_permission_required('sales', 'view')
def ajax_dashboard_stats(request):
    """AJAX endpoint to get dashboard statistics"""
    # Get filter parameters
    date_range = request.GET.get('date_range', 'this_week')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    status = request.GET.get('status')
    
    logger.info(f"Dashboard stats request - date_range: {date_range}, status: {status}")
    
    # Base queryset
    sales = Sale.objects.all()
    
    # Apply date range filter
    now = timezone.now()
    if date_range == 'today':
        sales = sales.filter(created_at__date=now.date())
    elif date_range == 'yesterday':
        yesterday = now - timedelta(days=1)
        sales = sales.filter(created_at__date=yesterday.date())
    elif date_range == 'this_week':
        start_of_week = now - timedelta(days=now.weekday())
        sales = sales.filter(created_at__date__gte=start_of_week.date())
    elif date_range == 'last_week':
        end_of_last_week = now - timedelta(days=now.weekday() + 7)
        start_of_last_week = end_of_last_week - timedelta(days=6)
        sales = sales.filter(created_at__date__range=(start_of_last_week.date(), end_of_last_week.date()))
    elif date_range == 'this_month':
        sales = sales.filter(created_at__month=now.month, created_at__year=now.year)
    elif date_range == 'last_month':
        last_month = now.month - 1 if now.month > 1 else 12
        year = now.year if now.month > 1 else now.year - 1
        sales = sales.filter(created_at__month=last_month, created_at__year=year)
    elif date_range == 'this_year':
        sales = sales.filter(created_at__year=now.year)
    elif date_range == 'custom' and start_date and end_date:
        sales = sales.filter(created_at__date__range=(start_date, end_date))
    
    # Apply status filter
    if status:
        sales = sales.filter(status=status)
    
    # Calculate statistics
    total_sales = sales.aggregate(total=Sum('total_amount'))['total'] or 0
    delivered_orders = sales.filter(status='delivered').count()
    pending_orders = sales.filter(status='pending').count()
    avg_order_value = sales.aggregate(avg=Avg('total_amount'))['avg'] or 0
    total_customers = Customer.objects.filter(is_active=True).count()
    pending_quotations = Quotation.objects.filter(status='pending').count()
    
    logger.info(f"Stats - total_sales: {total_sales}, delivered: {delivered_orders}, pending: {pending_orders}")
    
    response_data = {
        'monthly_sales': float(total_sales),
        'completed_orders': delivered_orders,
        'pending_orders': pending_orders,
        'avg_order_value': float(avg_order_value),
        'total_customers': total_customers,
        'pending_quotations': pending_quotations
    }
    
    # Add chart data if requested
    if request.GET.get('include_charts'):
        # Sales Trend Data (last 7 days)
        from datetime import datetime
        trend_labels = []
        trend_data = []
        
        for i in range(6, -1, -1):
            date = now.date() - timedelta(days=i)
            trend_labels.append(date.strftime('%b %d'))
            day_sales = sales.filter(created_at__date=date).aggregate(total=Sum('total_amount'))['total'] or 0
            trend_data.append(float(day_sales))
        
        response_data['sales_trend'] = {
            'labels': trend_labels,
            'data': trend_data
        }
        
        # Sales by Status
        response_data['sales_by_status'] = {
            'pending': sales.filter(status='pending').count(),
            'confirmed': sales.filter(status='confirmed').count(),
            'delivered': sales.filter(status='delivered').count(),
            'cancelled': sales.filter(status='cancelled').count()
        }
        
        # Sales by Product
        product_sales = sales.values('items__product__name').annotate(
            total=Sum('items__total_price')
        ).order_by('-total')[:5]
        
        product_labels = []
        product_data = []
        for item in product_sales:
            if item['items__product__name']:
                product_labels.append(item['items__product__name'])
                product_data.append(float(item['total'] or 0))
        
        response_data['sales_by_product'] = {
            'labels': product_labels,
            'data': product_data
        }
        
        # Top 5 Customers
        top_customers = sales.values('customer__name').annotate(
            total=Sum('total_amount')
        ).order_by('-total')[:5]
        
        customer_labels = []
        customer_data = []
        for item in top_customers:
            if item['customer__name']:
                customer_labels.append(item['customer__name'])
                customer_data.append(float(item['total'] or 0))
        
        response_data['top_customers'] = {
            'labels': customer_labels,
            'data': customer_data
        }
    
    return JsonResponse(response_data)


@login_required
@module_permission_required('sales', 'view')
def debug_sales(request):
    """Debug view to check sales data"""
    from django.http import JsonResponse
    
    all_sales = Sale.objects.all()
    sales_data = []
    
    for sale in all_sales:
        sales_data.append({
            'id': sale.id,
            'sale_number': sale.sale_number,
            'customer': str(sale.customer) if sale.customer else 'No Customer',
            'status': sale.status,
            'total_amount': str(sale.total_amount),
            'created_at': sale.created_at.isoformat() if sale.created_at else None
        })
    
    return JsonResponse({
        'total_count': all_sales.count(),
        'sales': sales_data
    })


@login_required
@module_permission_required('sales', 'export')
def export_sales(request):
    """Export sales to Excel"""
    from django.http import HttpResponse
    import pandas as pd
    from io import BytesIO
    
    # Get filter parameters
    date_range = request.GET.get('date_range', 'this_week')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    status = request.GET.get('status')
    search = request.GET.get('search', '')
    
    # Apply filters (similar to ajax_sales_list)
    sales = Sale.objects.select_related('customer').all()
    
    # Apply date range filter (same as in ajax_sales_list)
    now = timezone.now()
    if date_range == 'today':
        sales = sales.filter(created_at__date=now.date())
    elif date_range == 'yesterday':
        yesterday = now - timedelta(days=1)
        sales = sales.filter(created_at__date=yesterday.date())
    elif date_range == 'this_week':
        start_of_week = now - timedelta(days=now.weekday())
        sales = sales.filter(created_at__date__gte=start_of_week.date())
    elif date_range == 'last_week':
        end_of_last_week = now - timedelta(days=now.weekday() + 7)
        start_of_last_week = end_of_last_week - timedelta(days=6)
        sales = sales.filter(created_at__date__range=(start_of_last_week.date(), end_of_last_week.date()))
    elif date_range == 'this_month':
        sales = sales.filter(created_at__month=now.month, created_at__year=now.year)
    elif date_range == 'last_month':
        last_month = now.month - 1 if now.month > 1 else 12
        year = now.year if now.month > 1 else now.year - 1
        sales = sales.filter(created_at__month=last_month, created_at__year=year)
    elif date_range == 'this_year':
        sales = sales.filter(created_at__year=now.year)
    elif date_range == 'custom' and start_date and end_date:
        sales = sales.filter(created_at__date__range=(start_date, end_date))
    
    if status:
        sales = sales.filter(status=status)
    
    if search:
        sales = sales.filter(
            Q(sale_number__icontains=search) |
            Q(customer__name__icontains=search) |
            Q(notes__icontains=search)
        )
    
    # Prepare data for Excel
    data = []
    for sale in sales:
        data.append({
            'Sale Number': sale.sale_number,
            'Date': sale.created_at.strftime('%Y-%m-%d'),
            'Customer': str(sale.customer),
            'Total Amount': float(sale.total_amount),
            'Status': sale.status,
            'Notes': sale.notes or ''
        })
    
    # Create DataFrame
    df = pd.DataFrame(data)
    
    # Create Excel file in memory
    output = BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, sheet_name='Sales', index=False)
        
        # Get the xlsxwriter workbook and worksheet objects
        workbook = writer.book
        worksheet = writer.sheets['Sales']
        
        # Add a format for the header
        header_format = workbook.add_format({
            'bold': True,
            'text_wrap': True,
            'valign': 'top',
            'fg_color': '#D7E4BC',
            'border': 1
        })
        
        # Write the column headers with the defined format
        for col_num, value in enumerate(df.columns.values):
            worksheet.write(0, col_num, value, header_format)
        
        # Set column widths
        worksheet.set_column('A:A', 15)  # Sale Number
        worksheet.set_column('B:B', 12)  # Date
        worksheet.set_column('C:C', 30)  # Customer
        worksheet.set_column('D:D', 15)  # Total Amount
        worksheet.set_column('E:E', 15)  # Status
        worksheet.set_column('F:F', 40)  # Notes
    
    # Prepare response
    output.seek(0)
    response = HttpResponse(
        output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename=sales_export.xlsx'
    return response


@login_required
@module_permission_required('sales', 'view')
def get_quotation_ajax(request, pk):
    """Get single quotation details via AJAX"""
    try:
        quotation = Quotation.objects.get(pk=pk)
        
        # Get items
        items = []
        for item in quotation.items.all():
            items.append({
                'product_name': item.product.name,
                'quantity': item.quantity,
                'unit_price': str(item.unit_price),
                'discount_percentage': str(item.discount_percentage),
                'total_price': str(item.total_price)
            })
            
        return JsonResponse({
            'success': True,
            'quotation': {
                'id': quotation.id,
                'quotation_number': quotation.quotation_number,
                'customer_name': quotation.customer.name,
                'quotation_date': str(quotation.quotation_date),
                'valid_until': str(quotation.valid_until),
                'status': quotation.status,
                'payment_terms': quotation.get_payment_terms_display(),
                'total_amount': str(quotation.total_amount),
                'items': items
            }
        })
    except Quotation.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Quotation not found'}, status=404)
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=400)


@login_required
@module_permission_required('sales', 'view')
@require_http_methods(["POST"])
def quotation_send_email(request, pk):
    """Send quotation to customer via email"""
    from .emails import send_quotation_email
    quotation = get_object_or_404(Quotation, pk=pk)
    recipient = request.POST.get('recipient_email') or quotation.customer.email
    if not recipient:
        return JsonResponse({'success': False, 'message': 'Customer has no email address.'}, status=400)
    if send_quotation_email(quotation, recipient):
        if quotation.status == 'draft':
            quotation.status = 'sent'
            quotation.save(update_fields=['status'])
        return JsonResponse({'success': True, 'message': f'Quotation sent to {recipient}'})
    return JsonResponse({'success': False, 'message': 'Failed to send email. Check email configuration.'}, status=500)


@login_required
@module_permission_required('sales', 'create')
@require_http_methods(["POST"])
@transaction.atomic
def convert_quotation_to_sale(request, pk):
    """Convert a quotation to a sale"""
    try:
        # Get the quotation
        quotation = Quotation.objects.select_related('customer').prefetch_related('items__product').get(pk=pk)
        
        # Check if quotation is in an acceptable status for conversion
        if quotation.status not in ['draft', 'sent', 'accepted']:
            return JsonResponse({
                'success': False,
                'message': f'Cannot convert quotation with status: {quotation.get_status_display()}'
            }, status=400)
        
        # Create the sale from quotation
        sale = Sale.objects.create(
            customer=quotation.customer,
            sale_date=timezone.now().date(),
            delivery_date=None,
            delivery_address=quotation.delivery_address,
            status='pending',
            subtotal=quotation.subtotal,
            tax_amount=quotation.tax_amount,
            total_amount=quotation.total_amount,
            notes=f"Converted from Quotation {quotation.quotation_number}. {quotation.notes}".strip(),
            created_by=request.user
        )
        
        # Create sale items from quotation items
        for quotation_item in quotation.items.all():
            SaleItem.objects.create(
                sale=sale,
                product=quotation_item.product,
                quantity=quotation_item.quantity,
                unit_price=quotation_item.unit_price,
                discount_percent=quotation_item.discount_percentage,
                total_price=quotation_item.total_price
            )
        
        # Update quotation status to accepted
        quotation.status = 'accepted'
        quotation.save()
        
        logger.info(f"Quotation {quotation.quotation_number} converted to Sale {sale.sale_number} by user {request.user.username}")
        
        return JsonResponse({
            'success': True,
            'message': f'Quotation converted to sale successfully!',
            'sale': {
                'id': sale.id,
                'sale_number': sale.sale_number,
                'total_amount': str(sale.total_amount)
            }
        })
        
    except Quotation.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Quotation not found'}, status=404)
    except Exception as e:
        logger.error(f"Error converting quotation to sale: {str(e)}")
        return JsonResponse({'success': False, 'message': f'Error: {str(e)}'}, status=400)


@login_required
@module_permission_required('sales', 'export')
def export_sales_excel(request):
    """Export all sales to Excel with product details"""
    sales = Sale.objects.select_related('customer', 'created_by').prefetch_related('items__product').order_by('-sale_date')
    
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
    
    # Sheet 1: Sales Summary
    ws_summary = wb.active
    ws_summary.title = "Sales Summary"
    
    summary_headers = ['Sale #', 'Date', 'Customer', 'Customer Type', 'Status', 'Subtotal', 'Tax', 'Total', 'Created By']
    for col, header in enumerate(summary_headers, 1):
        cell = ws_summary.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    
    for row, sale in enumerate(sales, 2):
        ws_summary.cell(row=row, column=1, value=sale.sale_number).border = thin_border
        ws_summary.cell(row=row, column=2, value=sale.sale_date.strftime('%d %b %Y') if sale.sale_date else '').border = thin_border
        ws_summary.cell(row=row, column=3, value=sale.customer.name if sale.customer else '').border = thin_border
        ws_summary.cell(row=row, column=4, value=sale.customer.get_customer_type_display() if sale.customer else '').border = thin_border
        ws_summary.cell(row=row, column=5, value=sale.get_status_display()).border = thin_border
        ws_summary.cell(row=row, column=6, value=float(sale.subtotal or 0)).border = thin_border
        ws_summary.cell(row=row, column=7, value=float(sale.tax_amount or 0)).border = thin_border
        ws_summary.cell(row=row, column=8, value=float(sale.total_amount or 0)).border = thin_border
        ws_summary.cell(row=row, column=9, value=sale.created_by.get_full_name() if sale.created_by else '').border = thin_border
    
    # Auto-fit columns for Sales Summary
    for col_idx, header in enumerate(summary_headers, 1):
        max_length = len(str(header))
        col_letter = get_column_letter(col_idx)
        for row_idx in range(2, ws_summary.max_row + 1):
            cell_value = ws_summary.cell(row=row_idx, column=col_idx).value
            if cell_value:
                max_length = max(max_length, len(str(cell_value)))
        ws_summary.column_dimensions[col_letter].width = max_length + 3
    
    # Sheet 2: Sale Items (Product Details)
    ws_items = wb.create_sheet("Sale Items")
    
    items_headers = ['Sale #', 'Date', 'Customer', 'Product', 'Type', 'Quantity', 'Unit Price', 'Discount %', 'Line Total']
    for col, header in enumerate(items_headers, 1):
        cell = ws_items.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    
    row = 2
    for sale in sales:
        for item in sale.items.all():
            ws_items.cell(row=row, column=1, value=sale.sale_number).border = thin_border
            ws_items.cell(row=row, column=2, value=sale.sale_date.strftime('%d %b %Y') if sale.sale_date else '').border = thin_border
            ws_items.cell(row=row, column=3, value=sale.customer.name if sale.customer else '').border = thin_border
            ws_items.cell(row=row, column=4, value=item.product.name if item.product else '').border = thin_border
            ws_items.cell(row=row, column=5, value=item.product.get_product_type_display() if item.product else '').border = thin_border
            ws_items.cell(row=row, column=6, value=item.quantity or 0).border = thin_border
            ws_items.cell(row=row, column=7, value=float(item.unit_price or 0)).border = thin_border
            ws_items.cell(row=row, column=8, value=float(item.discount_percent or 0)).border = thin_border
            ws_items.cell(row=row, column=9, value=float(item.total_price or 0)).border = thin_border
            row += 1
    
    # Auto-fit columns for Sale Items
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
    response['Content-Disposition'] = f'attachment; filename="sales_export_{timezone.now().strftime("%Y%m%d")}.xlsx"'
    return response


@login_required
@module_permission_required('sales', 'export')
def export_customers_excel(request):
    """Export all customers to Excel"""
    customers = Customer.objects.filter(is_active=True).order_by('name')
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Customers"
    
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
    headers = ['Name', 'Type', 'Phone', 'Email', 'Address', 'TIN Number', 'Created']
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    
    # Data rows
    for row, customer in enumerate(customers, 2):
        ws.cell(row=row, column=1, value=customer.name).border = thin_border
        ws.cell(row=row, column=2, value=customer.get_customer_type_display()).border = thin_border
        ws.cell(row=row, column=3, value=customer.phone or '').border = thin_border
        ws.cell(row=row, column=4, value=customer.email or '').border = thin_border
        ws.cell(row=row, column=5, value=customer.address or '').border = thin_border
        ws.cell(row=row, column=6, value=customer.tin_number or '').border = thin_border
        ws.cell(row=row, column=7, value=customer.created_at.strftime('%d %b %Y') if customer.created_at else '').border = thin_border
    
    # Auto-width columns
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 18
    
    # Create response
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="customers_export_{timezone.now().strftime("%Y%m%d")}.xlsx"'
    return response
