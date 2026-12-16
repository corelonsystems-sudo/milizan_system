from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.db import models
from django.db.models import Sum, Count, Q
from datetime import datetime, timedelta
from collections import defaultdict
from production.models import Product, ProductionBatch
from sales.models import Sale, Customer, SaleItem
from inventory.models import Stock
from billing.models import Invoice, Payment
import json


@login_required
def dashboard(request):
    """Main dashboard view - renders role-specific dashboards"""
    
    user = request.user
    role = user.role
    
    # Determine which dashboard template to use based on role
    if role == 'admin' or user.is_superuser:
        return admin_dashboard(request)
    elif role in ['production_manager', 'production_staff']:
        return production_dashboard(request)
    elif role in ['sales_manager', 'sales_staff']:
        return sales_dashboard(request)
    elif role == 'accountant':
        return accountant_dashboard(request)
    elif role == 'inventory_clerk':
        return inventory_dashboard(request)
    elif role == 'manager':
        return manager_dashboard(request)
    else:
        # Default to basic dashboard
        return basic_dashboard(request)


def get_common_context():
    """Get common date ranges and context for dashboards"""
    today = datetime.now().date()
    this_month_start = today.replace(day=1)
    last_month_start = (this_month_start - timedelta(days=1)).replace(day=1)
    last_6_months = today - timedelta(days=180)
    last_30_days = today - timedelta(days=30)
    
    return {
        'today': today,
        'this_month_start': this_month_start,
        'last_month_start': last_month_start,
        'last_6_months': last_6_months,
        'last_30_days': last_30_days,
    }


@login_required
def admin_dashboard(request):
    """Full admin dashboard with all metrics"""
    
    dates = get_common_context()
    today = dates['today']
    this_month_start = dates['this_month_start']
    last_6_months = dates['last_6_months']
    last_30_days = dates['last_30_days']
    
    # Get date ranges
    today = datetime.now().date()
    this_month_start = today.replace(day=1)
    last_month_start = (this_month_start - timedelta(days=1)).replace(day=1)
    last_6_months = today - timedelta(days=180)
    last_30_days = today - timedelta(days=30)
    
    # Production statistics
    total_products = Product.objects.filter(is_active=True).count()
    active_batches = ProductionBatch.objects.filter(status__in=['planned', 'in_progress', 'curing']).count()
    completed_this_month = ProductionBatch.objects.filter(
        status='completed',
        completion_date__gte=this_month_start
    ).count()
    
    # Sales statistics
    total_customers = Customer.objects.filter(is_active=True).count()
    sales_this_month = Sale.objects.filter(sale_date__gte=this_month_start).count()
    revenue_this_month = Sale.objects.filter(
        sale_date__gte=this_month_start
    ).aggregate(total=Sum('total_amount'))['total'] or 0
    
    # Chart Data: Sales Trend (Last 30 days)
    # Group by date in Python for SQLite compatibility
    daily_sales = defaultdict(lambda: {'count': 0, 'revenue': 0})
    
    recent_sales = Sale.objects.filter(
        sale_date__gte=last_30_days
    ).values('sale_date', 'total_amount')
    
    for sale in recent_sales:
        date_key = sale['sale_date']
        daily_sales[date_key]['count'] += 1
        daily_sales[date_key]['revenue'] += sale['total_amount']
    
    # Sort by date and format
    sorted_sales = sorted(daily_sales.items())
    sales_dates = [date.strftime('%d %b') for date, _ in sorted_sales]
    sales_counts = [data['count'] for _, data in sorted_sales]
    sales_revenues = [float(data['revenue']) for _, data in sorted_sales]
    
    # Chart Data: Production Trend (Last 6 months)
    # Calculate manually since quantity_good is a property
    completed_batches = ProductionBatch.objects.filter(
        completion_date__gte=last_6_months,
        status='completed'
    ).values('completion_date', 'quantity_produced', 'quantity_defective')
    
    monthly_production = defaultdict(lambda: {'count': 0, 'total_good': 0})
    
    for batch in completed_batches:
        month_key = batch['completion_date'].replace(day=1)
        quantity_good = batch['quantity_produced'] - batch['quantity_defective']
        monthly_production[month_key]['count'] += 1
        monthly_production[month_key]['total_good'] += quantity_good
    
    # Sort by month and format
    sorted_months = sorted(monthly_production.items())
    production_months = [month.strftime('%b %Y') for month, _ in sorted_months]
    production_counts = [data['count'] for _, data in sorted_months]
    production_quantities = [data['total_good'] for _, data in sorted_months]
    
    # Chart Data: Revenue by Month (Last 6 months)
    # Group by month in Python for SQLite compatibility
    monthly_revenue = defaultdict(lambda: 0)
    
    revenue_sales = Sale.objects.filter(
        sale_date__gte=last_6_months
    ).values('sale_date', 'total_amount')
    
    for sale in revenue_sales:
        month_key = sale['sale_date'].replace(day=1)
        monthly_revenue[month_key] += sale['total_amount']
    
    # Sort by month and format
    sorted_revenue = sorted(monthly_revenue.items())
    revenue_months = [month.strftime('%b %Y') for month, _ in sorted_revenue]
    revenue_amounts = [float(amount) for _, amount in sorted_revenue]
    
    # Chart Data: Top Products by Sales (SQLite-compatible)
    # Calculate product revenues manually for SQLite compatibility
    product_sales = {}
    recent_sale_items = SaleItem.objects.filter(
        sale__sale_date__gte=last_6_months
    ).select_related('product', 'sale').values('product__name', 'quantity', 'unit_price')
    
    for item in recent_sale_items:
        product_name = item['product__name']
        revenue = item['quantity'] * item['unit_price']
        if product_name in product_sales:
            product_sales[product_name] += revenue
        else:
            product_sales[product_name] = revenue
    
    # Get top 5 products
    sorted_products = sorted(product_sales.items(), key=lambda x: x[1], reverse=True)[:5]
    product_names = [name for name, _ in sorted_products]
    product_revenues = [float(revenue) for _, revenue in sorted_products]
    
    # Inventory statistics - Calculate manually for SQLite compatibility
    low_stock_items = 0
    total_stock_value = 0
    stocks = Stock.objects.select_related('product').all()
    for stock in stocks:
        # Count low stock items
        if stock.quantity <= stock.minimum_level:
            low_stock_items += 1
        # Calculate total stock value
        total_stock_value += stock.quantity * stock.product.unit_price
    
    # Billing statistics
    pending_invoices = Invoice.objects.filter(status__in=['sent', 'partially_paid']).count()
    overdue_invoices = Invoice.objects.filter(status='overdue').count()
    payments_this_month = Payment.objects.filter(payment_date__gte=this_month_start).count()
    
    # Recent activities
    recent_sales = Sale.objects.select_related('customer').order_by('-created_at')[:5]
    recent_batches = ProductionBatch.objects.select_related('product').order_by('-created_at')[:5]
    recent_payments = Payment.objects.select_related('invoice__sale__customer').order_by('-created_at')[:5]
    
    context = {
        'total_products': total_products,
        'active_batches': active_batches,
        'completed_this_month': completed_this_month,
        'total_customers': total_customers,
        'sales_this_month': sales_this_month,
        'revenue_this_month': revenue_this_month,
        'low_stock_items': low_stock_items,
        'total_stock_value': total_stock_value,
        'pending_invoices': pending_invoices,
        'overdue_invoices': overdue_invoices,
        'payments_this_month': payments_this_month,
        'recent_sales': recent_sales,
        'recent_batches': recent_batches,
        'recent_payments': recent_payments,
        # Chart data
        'sales_dates_json': json.dumps(sales_dates),
        'sales_counts_json': json.dumps(sales_counts),
        'sales_revenues_json': json.dumps(sales_revenues),
        'production_months_json': json.dumps(production_months),
        'production_quantities_json': json.dumps(production_quantities),
        'revenue_months_json': json.dumps(revenue_months),
        'revenue_amounts_json': json.dumps(revenue_amounts),
        'product_names_json': json.dumps(product_names),
        'product_revenues_json': json.dumps(product_revenues),
    }
    
    return render(request, 'dashboards/admin_dashboard.html', context)


@login_required
def production_dashboard(request):
    """Dashboard for production managers and staff"""
    
    dates = get_common_context()
    today = dates['today']
    this_month_start = dates['this_month_start']
    last_30_days = dates['last_30_days']
    
    # Production statistics
    total_products = Product.objects.filter(is_active=True).count()
    active_batches = ProductionBatch.objects.filter(status__in=['planned', 'in_progress', 'curing']).count()
    completed_this_month = ProductionBatch.objects.filter(
        status='completed',
        completion_date__gte=this_month_start
    ).count()
    
    # Batches by status
    planned_batches = ProductionBatch.objects.filter(status='planned').count()
    in_progress_batches = ProductionBatch.objects.filter(status='in_progress').count()
    curing_batches = ProductionBatch.objects.filter(status='curing').count()
    
    # Recent batches
    recent_batches = ProductionBatch.objects.select_related('product').order_by('-created_at')[:10]
    
    # My batches (if staff)
    my_batches = ProductionBatch.objects.filter(
        status__in=['planned', 'in_progress', 'curing']
    ).select_related('product').order_by('-created_at')[:5]
    
    # Low stock raw materials
    from production.models import RawMaterial
    low_stock_materials = RawMaterial.objects.filter(
        current_stock__lte=models.F('minimum_stock')
    )[:5]
    
    # Chart data: Production by month (last 6 months)
    last_6_months = dates['last_6_months']
    completed_batches = ProductionBatch.objects.filter(
        completion_date__gte=last_6_months,
        status='completed'
    ).values('completion_date', 'quantity_produced', 'quantity_defective')
    
    monthly_production = defaultdict(lambda: {'count': 0, 'total_good': 0})
    for batch in completed_batches:
        if batch['completion_date']:
            month_key = batch['completion_date'].replace(day=1)
            quantity_good = batch['quantity_produced'] - batch['quantity_defective']
            monthly_production[month_key]['count'] += 1
            monthly_production[month_key]['total_good'] += quantity_good
    
    sorted_months = sorted(monthly_production.items())
    production_months = [month.strftime('%b %Y') for month, _ in sorted_months]
    production_quantities = [data['total_good'] for _, data in sorted_months]
    
    # Chart data: Batch status distribution
    batch_status_labels = ['Planned', 'In Progress', 'Curing', 'Completed']
    completed_count = ProductionBatch.objects.filter(status='completed').count()
    batch_status_data = [planned_batches, in_progress_batches, curing_batches, completed_count]
    
    context = {
        'total_products': total_products,
        'active_batches': active_batches,
        'completed_this_month': completed_this_month,
        'planned_batches': planned_batches,
        'in_progress_batches': in_progress_batches,
        'curing_batches': curing_batches,
        'recent_batches': recent_batches,
        'my_batches': my_batches,
        'low_stock_materials': low_stock_materials,
        # Chart data
        'production_months_json': json.dumps(production_months),
        'production_quantities_json': json.dumps(production_quantities),
        'batch_status_labels_json': json.dumps(batch_status_labels),
        'batch_status_data_json': json.dumps(batch_status_data),
    }
    
    return render(request, 'dashboards/production_dashboard.html', context)


@login_required
def sales_dashboard(request):
    """Dashboard for sales managers and staff"""
    
    dates = get_common_context()
    today = dates['today']
    this_month_start = dates['this_month_start']
    last_30_days = dates['last_30_days']
    
    # Sales statistics
    total_customers = Customer.objects.filter(is_active=True).count()
    sales_this_month = Sale.objects.filter(sale_date__gte=this_month_start).count()
    revenue_this_month = Sale.objects.filter(
        sale_date__gte=this_month_start
    ).aggregate(total=Sum('total_amount'))['total'] or 0
    
    # Sales today
    sales_today = Sale.objects.filter(sale_date=today).count()
    revenue_today = Sale.objects.filter(
        sale_date=today
    ).aggregate(total=Sum('total_amount'))['total'] or 0
    
    # Pending quotations
    from sales.models import Quotation
    pending_quotations = Quotation.objects.filter(status='pending').count()
    
    # Recent sales
    recent_sales = Sale.objects.select_related('customer').order_by('-created_at')[:10]
    
    # Top customers this month
    top_customers = Customer.objects.filter(
        sales__sale_date__gte=this_month_start
    ).annotate(
        total_sales=Sum('sales__total_amount')
    ).order_by('-total_sales')[:5]
    
    # Chart data: Daily sales trend (last 30 days)
    daily_sales = defaultdict(lambda: {'count': 0, 'revenue': 0})
    recent_sales_data = Sale.objects.filter(
        sale_date__gte=last_30_days
    ).values('sale_date', 'total_amount')
    
    for sale in recent_sales_data:
        date_key = sale['sale_date']
        daily_sales[date_key]['count'] += 1
        daily_sales[date_key]['revenue'] += float(sale['total_amount'])
    
    sorted_sales = sorted(daily_sales.items())
    sales_dates = [date.strftime('%d %b') for date, _ in sorted_sales]
    sales_counts = [data['count'] for _, data in sorted_sales]
    sales_revenues = [data['revenue'] for _, data in sorted_sales]
    
    # Chart data: Top customers pie chart
    top_customer_names = [c.name[:15] for c in top_customers]
    top_customer_values = [float(c.total_sales) if c.total_sales else 0 for c in top_customers]
    
    context = {
        'total_customers': total_customers,
        'sales_this_month': sales_this_month,
        'revenue_this_month': revenue_this_month,
        'sales_today': sales_today,
        'revenue_today': revenue_today,
        'pending_quotations': pending_quotations,
        'recent_sales': recent_sales,
        'top_customers': top_customers,
        # Chart data
        'sales_dates_json': json.dumps(sales_dates),
        'sales_counts_json': json.dumps(sales_counts),
        'sales_revenues_json': json.dumps(sales_revenues),
        'top_customer_names_json': json.dumps(top_customer_names),
        'top_customer_values_json': json.dumps(top_customer_values),
    }
    
    return render(request, 'dashboards/sales_dashboard.html', context)


@login_required
def accountant_dashboard(request):
    """Dashboard for accountants - focused on billing and payments"""
    
    dates = get_common_context()
    today = dates['today']
    this_month_start = dates['this_month_start']
    
    # Invoice statistics
    pending_invoices = Invoice.objects.filter(status__in=['draft', 'sent']).count()
    overdue_invoices = Invoice.objects.filter(status='overdue').count()
    paid_this_month = Invoice.objects.filter(
        status='paid',
        updated_at__gte=this_month_start
    ).count()
    
    # Payment statistics
    payments_this_month = Payment.objects.filter(
        payment_date__gte=this_month_start
    ).aggregate(total=Sum('amount'))['total'] or 0
    
    # Outstanding amount
    outstanding_amount = Invoice.objects.filter(
        status__in=['draft', 'sent', 'overdue', 'partially_paid']
    ).aggregate(total=Sum('total_amount'))['total'] or 0
    
    # Recent invoices
    recent_invoices = Invoice.objects.select_related('sale__customer').order_by('-created_at')[:10]
    
    # Recent payments
    recent_payments = Payment.objects.select_related('invoice__sale__customer').order_by('-created_at')[:10]
    
    # Overdue invoices list
    overdue_list = Invoice.objects.filter(status='overdue').select_related('sale__customer').order_by('due_date')[:5]
    
    # Chart data: Invoice status distribution
    draft_count = Invoice.objects.filter(status='draft').count()
    sent_count = Invoice.objects.filter(status='sent').count()
    paid_count = Invoice.objects.filter(status='paid').count()
    partially_paid_count = Invoice.objects.filter(status='partially_paid').count()
    
    invoice_status_labels = ['Draft', 'Sent', 'Paid', 'Partially Paid', 'Overdue']
    invoice_status_data = [draft_count, sent_count, paid_count, partially_paid_count, overdue_invoices]
    
    # Chart data: Payments by month (last 6 months)
    last_6_months = dates['last_6_months']
    monthly_payments = defaultdict(lambda: 0)
    payment_data = Payment.objects.filter(
        payment_date__gte=last_6_months
    ).values('payment_date', 'amount')
    
    for payment in payment_data:
        month_key = payment['payment_date'].replace(day=1)
        monthly_payments[month_key] += float(payment['amount'])
    
    sorted_payments = sorted(monthly_payments.items())
    payment_months = [month.strftime('%b %Y') for month, _ in sorted_payments]
    payment_amounts = [amount for _, amount in sorted_payments]
    
    context = {
        'pending_invoices': pending_invoices,
        'overdue_invoices': overdue_invoices,
        'paid_this_month': paid_this_month,
        'payments_this_month': payments_this_month,
        'outstanding_amount': outstanding_amount,
        'recent_invoices': recent_invoices,
        'recent_payments': recent_payments,
        'overdue_list': overdue_list,
        # Chart data
        'invoice_status_labels_json': json.dumps(invoice_status_labels),
        'invoice_status_data_json': json.dumps(invoice_status_data),
        'payment_months_json': json.dumps(payment_months),
        'payment_amounts_json': json.dumps(payment_amounts),
    }
    
    return render(request, 'dashboards/accountant_dashboard.html', context)


@login_required
def inventory_dashboard(request):
    """Dashboard for inventory clerks"""
    
    # Stock statistics
    total_stock_items = Stock.objects.count()
    low_stock_items = Stock.objects.filter(
        quantity__lte=models.F('minimum_level')
    ).count()
    out_of_stock = Stock.objects.filter(quantity=0).count()
    
    # Total stock value
    total_stock_value = 0
    for stock in Stock.objects.all():
        if hasattr(stock, 'product') and stock.product:
            total_stock_value += stock.quantity * (stock.product.unit_price or 0)
    
    # Recent stock movements
    recent_stock = Stock.objects.select_related('product').order_by('-last_updated')[:10]
    
    # Low stock items list
    low_stock_list = Stock.objects.filter(
        quantity__lte=models.F('minimum_level')
    ).select_related('product').order_by('quantity')[:10]
    
    # Out of stock list
    out_of_stock_list = Stock.objects.filter(quantity=0).select_related('product')[:10]
    
    # Chart data: Stock status distribution
    in_stock = Stock.objects.filter(quantity__gt=models.F('minimum_level')).count()
    stock_status_labels = ['In Stock', 'Low Stock', 'Out of Stock']
    stock_status_data = [in_stock, low_stock_items - out_of_stock, out_of_stock]
    
    # Chart data: Top products by stock value
    stock_values = []
    for stock in Stock.objects.select_related('product').all()[:10]:
        if stock.product:
            value = stock.quantity * float(stock.product.unit_price or 0)
            stock_values.append({'name': stock.product.name[:15], 'value': value})
    
    stock_values.sort(key=lambda x: x['value'], reverse=True)
    top_stock_names = [s['name'] for s in stock_values[:5]]
    top_stock_values = [s['value'] for s in stock_values[:5]]
    
    context = {
        'total_stock_items': total_stock_items,
        'low_stock_items': low_stock_items,
        'out_of_stock': out_of_stock,
        'total_stock_value': total_stock_value,
        'recent_stock': recent_stock,
        'low_stock_list': low_stock_list,
        'out_of_stock_list': out_of_stock_list,
        # Chart data
        'stock_status_labels_json': json.dumps(stock_status_labels),
        'stock_status_data_json': json.dumps(stock_status_data),
        'top_stock_names_json': json.dumps(top_stock_names),
        'top_stock_values_json': json.dumps(top_stock_values),
    }
    
    return render(request, 'dashboards/inventory_dashboard.html', context)


@login_required
def manager_dashboard(request):
    """Dashboard for general managers - overview of all departments"""
    
    dates = get_common_context()
    today = dates['today']
    this_month_start = dates['this_month_start']
    
    # Production overview
    active_batches = ProductionBatch.objects.filter(status__in=['planned', 'in_progress', 'curing']).count()
    completed_this_month = ProductionBatch.objects.filter(
        status='completed',
        completion_date__gte=this_month_start
    ).count()
    
    # Sales overview
    total_customers = Customer.objects.filter(is_active=True).count()
    revenue_this_month = Sale.objects.filter(
        sale_date__gte=this_month_start
    ).aggregate(total=Sum('total_amount'))['total'] or 0
    
    # Billing overview
    pending_invoices = Invoice.objects.filter(status__in=['draft', 'sent']).count()
    overdue_invoices = Invoice.objects.filter(status='overdue').count()
    
    # Inventory overview
    low_stock_items = Stock.objects.filter(
        quantity__lte=models.F('minimum_level')
    ).count()
    
    # Recent activities
    recent_sales = Sale.objects.select_related('customer').order_by('-created_at')[:5]
    recent_batches = ProductionBatch.objects.select_related('product').order_by('-created_at')[:5]
    
    # Chart data: Department overview
    dept_labels = ['Production', 'Sales', 'Billing', 'Inventory']
    dept_data = [active_batches, total_customers, pending_invoices + overdue_invoices, low_stock_items]
    
    # Chart data: Monthly revenue (last 6 months)
    last_6_months = dates['last_6_months']
    monthly_revenue = defaultdict(lambda: 0)
    revenue_data = Sale.objects.filter(
        sale_date__gte=last_6_months
    ).values('sale_date', 'total_amount')
    
    for sale in revenue_data:
        month_key = sale['sale_date'].replace(day=1)
        monthly_revenue[month_key] += float(sale['total_amount'])
    
    sorted_revenue = sorted(monthly_revenue.items())
    revenue_months = [month.strftime('%b %Y') for month, _ in sorted_revenue]
    revenue_amounts = [amount for _, amount in sorted_revenue]
    
    context = {
        'active_batches': active_batches,
        'completed_this_month': completed_this_month,
        'total_customers': total_customers,
        'revenue_this_month': revenue_this_month,
        'pending_invoices': pending_invoices,
        'overdue_invoices': overdue_invoices,
        'low_stock_items': low_stock_items,
        'recent_sales': recent_sales,
        'recent_batches': recent_batches,
        # Chart data
        'dept_labels_json': json.dumps(dept_labels),
        'dept_data_json': json.dumps(dept_data),
        'revenue_months_json': json.dumps(revenue_months),
        'revenue_amounts_json': json.dumps(revenue_amounts),
    }
    
    return render(request, 'dashboards/manager_dashboard.html', context)


@login_required
def basic_dashboard(request):
    """Basic dashboard for users without specific roles"""
    
    context = {
        'welcome_message': f'Welcome, {request.user.get_full_name() or request.user.username}!',
    }
    
    return render(request, 'dashboards/basic_dashboard.html', context)
