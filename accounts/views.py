from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.contrib.auth import get_user_model
from .models import Department, Role
from .decorators import admin_required, module_permission_required

User = get_user_model()


@login_required
def profile(request):
    """User profile view"""
    return render(request, 'accounts/profile.html')


@login_required
@module_permission_required(('users', 'production'), 'view')
def get_users_ajax(request):
    """Get all users for dropdowns"""
    users = User.objects.filter(is_active=True).values('id', 'first_name', 'last_name', 'role')
    return JsonResponse({'users': list(users)})


@admin_required
def user_list(request):
    """List all users - Admin only"""
    users = User.objects.select_related('department', 'user_role').all()
    departments = Department.objects.filter(is_active=True)
    roles = Role.objects.filter(is_active=True)
    
    context = {
        'users': users,
        'departments': departments,
        'roles': roles,
    }
    return render(request, 'accounts/user_list.html', context)


@admin_required
def user_create(request):
    """Create a new user - Admin only"""
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        password = request.POST.get('password')
        role = request.POST.get('role')
        department_id = request.POST.get('department')
        user_role_id = request.POST.get('user_role')
        
        if User.objects.filter(username=username).exists():
            messages.error(request, 'Username already exists.')
            return redirect('accounts:user_list')
        
        user = User.objects.create_user(
            username=username,
            email=email,
            first_name=first_name,
            last_name=last_name,
            password=password,
            role=role,
        )
        
        if department_id:
            user.department_id = department_id
        if user_role_id:
            user.user_role_id = user_role_id
        user.save()
        
        messages.success(request, f'User {username} created successfully.')
        return redirect('accounts:user_list')
    
    return redirect('accounts:user_list')


@admin_required
def user_edit(request, pk):
    """Edit a user - Admin only"""
    user = get_object_or_404(User, pk=pk)
    
    if request.method == 'POST':
        user.first_name = request.POST.get('first_name', user.first_name)
        user.last_name = request.POST.get('last_name', user.last_name)
        user.email = request.POST.get('email', user.email)
        user.role = request.POST.get('role', user.role)
        user.is_active = request.POST.get('is_active') == 'on'
        
        department_id = request.POST.get('department')
        user_role_id = request.POST.get('user_role')
        
        user.department_id = department_id if department_id else None
        user.user_role_id = user_role_id if user_role_id else None
        
        # Update password if provided
        new_password = request.POST.get('password')
        if new_password:
            user.set_password(new_password)
        
        user.save()
        messages.success(request, f'User {user.username} updated successfully.')
        return redirect('accounts:user_list')
    
    departments = Department.objects.filter(is_active=True)
    roles = Role.objects.filter(is_active=True)
    
    context = {
        'edit_user': user,
        'departments': departments,
        'roles': roles,
    }
    return render(request, 'accounts/user_edit.html', context)


@admin_required
def user_delete(request, pk):
    """Delete a user - Admin only"""
    user = get_object_or_404(User, pk=pk)
    
    if request.method == 'POST':
        username = user.username
        user.delete()
        messages.success(request, f'User {username} deleted successfully.')
    
    return redirect('accounts:user_list')


@admin_required
def data_management(request):
    """Data management page for import/export - Admin only"""
    from production.models import Product, ProductionBatch, RawMaterial
    from sales.models import Sale, Customer
    
    context = {
        'products_count': Product.objects.count(),
        'batches_count': ProductionBatch.objects.count(),
        'materials_count': RawMaterial.objects.count(),
        'sales_count': Sale.objects.count(),
        'customers_count': Customer.objects.count(),
        'users_count': User.objects.count(),
    }
    return render(request, 'accounts/data_management.html', context)


@admin_required
def export_all_data_excel(request):
    """Export all system data to Excel with formulas, data entry forms, and validation - Admin only"""
    from production.models import Product, ProductionBatch, RawMaterial, MaterialUsage
    from sales.models import Sale, SaleItem, Customer
    from inventory.models import StockMovement
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, Border, Side, PatternFill, NamedStyle, Protection
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.formatting.rule import FormulaRule, ColorScaleRule
    from openpyxl.comments import Comment
    from openpyxl.worksheet.table import Table, TableStyleInfo
    from io import BytesIO
    from django.utils import timezone
    from django.http import HttpResponse
    from django.db.models import Sum, Count, F
    
    wb = Workbook()
    
    # Styles
    title_font = Font(bold=True, size=16, color="FFFFFF")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    subheader_font = Font(bold=True, size=10)
    form_label_font = Font(bold=True, size=10, color="1A5276")
    input_font = Font(size=10)
    title_fill = PatternFill(start_color="1A5276", end_color="1A5276", fill_type="solid")
    header_fill = PatternFill(start_color="2C3E50", end_color="2C3E50", fill_type="solid")
    summary_fill = PatternFill(start_color="D5F5E3", end_color="D5F5E3", fill_type="solid")
    total_fill = PatternFill(start_color="F9E79F", end_color="F9E79F", fill_type="solid")
    form_fill = PatternFill(start_color="E8F6F3", end_color="E8F6F3", fill_type="solid")
    input_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    new_row_fill = PatternFill(start_color="FEF9E7", end_color="FEF9E7", fill_type="solid")
    center_align = Alignment(horizontal="center", vertical="center")
    left_align = Alignment(horizontal="left", vertical="center")
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    input_border = Border(
        left=Side(style='medium', color="1A5276"),
        right=Side(style='medium', color="1A5276"),
        top=Side(style='medium', color="1A5276"),
        bottom=Side(style='medium', color="1A5276")
    )
    
    def add_title(ws, title, num_cols, row=1):
        """Add merged title row"""
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=num_cols)
        cell = ws.cell(row=row, column=1, value=title)
        cell.font = title_font
        cell.fill = title_fill
        cell.alignment = center_align
        ws.row_dimensions[row].height = 30
    
    def add_subtitle(ws, subtitle, num_cols, row=2):
        """Add merged subtitle row"""
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=num_cols)
        cell = ws.cell(row=row, column=1, value=subtitle)
        cell.font = subheader_font
        cell.alignment = center_align
        ws.row_dimensions[row].height = 20
    
    def style_header(ws, headers, row=3):
        """Style header row"""
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=row, column=col, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center_align
            cell.border = thin_border
        ws.row_dimensions[row].height = 25
        return row
    
    def add_total_row(ws, row, label_col, formula_cols, num_cols):
        """Add total row with formulas"""
        ws.cell(row=row, column=label_col, value="TOTAL").font = Font(bold=True)
        ws.cell(row=row, column=label_col).fill = total_fill
        for col in range(1, num_cols + 1):
            ws.cell(row=row, column=col).border = thin_border
            ws.cell(row=row, column=col).fill = total_fill
        for col, start_row in formula_cols:
            col_letter = get_column_letter(col)
            ws.cell(row=row, column=col, value=f"=SUM({col_letter}{start_row}:{col_letter}{row-1})")
            ws.cell(row=row, column=col).font = Font(bold=True)
    
    # ===== SUMMARY DASHBOARD SHEET =====
    ws_summary = wb.active
    ws_summary.title = "Dashboard"
    add_title(ws_summary, "MILIZAN INVESTMENTS - DATA MANAGEMENT DASHBOARD", 6)
    add_subtitle(ws_summary, f"Generated: {timezone.now().strftime('%d %B %Y at %H:%M')}", 6)
    
    # Summary metrics
    products = Product.objects.all()
    batches = ProductionBatch.objects.all()
    customers = Customer.objects.all()
    sales = Sale.objects.all()
    materials = RawMaterial.objects.all()
    
    summary_data = [
        ("", ""),
        ("INVENTORY SUMMARY", ""),
        ("Total Products", products.count()),
        ("Total Stock Value", f"=SUMPRODUCT(Products!F4:F{3+products.count()},Products!H4:H{3+products.count()})"),
        ("Low Stock Products", Product.objects.filter(current_stock__lte=F('minimum_stock_level')).count()),
        ("", ""),
        ("PRODUCTION SUMMARY", ""),
        ("Total Batches", batches.count()),
        ("Total Planned", f"='Production Batches'!E{3+batches.count()+1}"),
        ("Total Produced", f"='Production Batches'!F{3+batches.count()+1}"),
        ("Total Sold from Batches", f"='Production Batches'!H{3+batches.count()+1}"),
        ("", ""),
        ("SALES SUMMARY", ""),
        ("Total Customers", customers.count()),
        ("Total Sales", sales.count()),
        ("Delivered Sales", sales.filter(status='delivered').count()),
        ("Pending Sales", sales.filter(status='pending').count()),
        ("Total Revenue", f"=Sales!I{3+sales.count()+1}"),
        ("", ""),
        ("MATERIALS SUMMARY", ""),
        ("Total Materials", materials.count()),
        ("Total Material Value", f"=SUMPRODUCT('Raw Materials'!D4:D{3+materials.count()},'Raw Materials'!F4:F{3+materials.count()})"),
    ]
    
    row = 4
    for label, value in summary_data:
        if label == "":
            row += 1
            continue
        if "SUMMARY" in label:
            ws_summary.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
            cell = ws_summary.cell(row=row, column=1, value=label)
            cell.font = Font(bold=True, size=12, color="1A5276")
            cell.fill = summary_fill
            ws_summary.cell(row=row, column=2).fill = summary_fill
        else:
            ws_summary.cell(row=row, column=1, value=label).border = thin_border
            ws_summary.cell(row=row, column=2, value=value).border = thin_border
            ws_summary.cell(row=row, column=2).alignment = Alignment(horizontal="right")
        row += 1
    
    ws_summary.column_dimensions['A'].width = 25
    ws_summary.column_dimensions['B'].width = 20
    
    # ===== PRODUCTS SHEET =====
    ws_products = wb.create_sheet("Products")
    num_cols = 14
    add_title(ws_products, "PRODUCTS INVENTORY", num_cols)
    add_subtitle(ws_products, "Manage product catalog and stock levels", num_cols)
    
    headers = ['ID', 'Name', 'Type', 'Description', 'Dimensions', 'Unit Price', 'Production Cost', 
               'Current Stock', 'Reserved Stock', 'Available Stock', 'Stock Value', 'Min Stock', 'Reorder Level', 'Active']
    header_row = style_header(ws_products, headers)
    
    data_start = header_row + 1
    for row, p in enumerate(products, data_start):
        ws_products.cell(row=row, column=1, value=p.id).border = thin_border
        ws_products.cell(row=row, column=2, value=p.name).border = thin_border
        ws_products.cell(row=row, column=3, value=p.product_type).border = thin_border
        ws_products.cell(row=row, column=4, value=p.description).border = thin_border
        ws_products.cell(row=row, column=5, value=p.dimensions).border = thin_border
        ws_products.cell(row=row, column=6, value=float(p.unit_price)).border = thin_border
        ws_products.cell(row=row, column=7, value=float(p.production_cost)).border = thin_border
        ws_products.cell(row=row, column=8, value=p.current_stock).border = thin_border
        ws_products.cell(row=row, column=9, value=p.reserved_stock).border = thin_border
        # Formula: Available Stock = Current Stock - Reserved Stock
        ws_products.cell(row=row, column=10, value=f"=H{row}-I{row}").border = thin_border
        # Formula: Stock Value = Unit Price * Current Stock
        ws_products.cell(row=row, column=11, value=f"=F{row}*H{row}").border = thin_border
        ws_products.cell(row=row, column=12, value=p.minimum_stock_level).border = thin_border
        ws_products.cell(row=row, column=13, value=p.reorder_level).border = thin_border
        ws_products.cell(row=row, column=14, value='Yes' if p.is_active else 'No').border = thin_border
    
    # Add empty rows for new data entry (20 rows)
    products_count = products.count()
    for new_row in range(data_start + products_count, data_start + products_count + 20):
        # ID will be auto-generated (leave formula to get max+1)
        ws_products.cell(row=new_row, column=1, value=f"=IF(B{new_row}<>\"\",MAX($A$4:$A${new_row-1})+1,\"\")").border = thin_border
        for col in range(2, 15):
            cell = ws_products.cell(row=new_row, column=col)
            cell.border = thin_border
            cell.fill = new_row_fill
        # Formulas for calculated columns
        ws_products.cell(row=new_row, column=10, value=f"=IF(H{new_row}<>\"\",H{new_row}-I{new_row},\"\")").border = thin_border
        ws_products.cell(row=new_row, column=11, value=f"=IF(H{new_row}<>\"\",F{new_row}*H{new_row},\"\")").border = thin_border
    
    # Data validation for Products
    # Product Type dropdown
    product_type_dv = DataValidation(type="list", formula1='"hollow_block,solid_block,paver,curbstone,other"', allow_blank=True)
    product_type_dv.error = "Please select a valid product type"
    product_type_dv.errorTitle = "Invalid Type"
    product_type_dv.prompt = "Select product type"
    product_type_dv.promptTitle = "Product Type"
    ws_products.add_data_validation(product_type_dv)
    product_type_dv.add(f"C4:C{data_start + products_count + 20}")
    
    # Active dropdown
    active_dv = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
    active_dv.error = "Please select Yes or No"
    ws_products.add_data_validation(active_dv)
    active_dv.add(f"N4:N{data_start + products_count + 20}")
    
    # Number validation for prices and stock
    number_dv = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True)
    number_dv.error = "Please enter a valid positive number"
    ws_products.add_data_validation(number_dv)
    number_dv.add(f"F4:I{data_start + products_count + 20}")
    number_dv.add(f"L4:M{data_start + products_count + 20}")
    
    # Add totals row after data entry rows
    total_row = data_start + products_count + 20
    add_total_row(ws_products, total_row, 1, [(8, data_start), (9, data_start), (10, data_start), (11, data_start)], num_cols)
    products_end_row = total_row - 1
    
    # Create Excel Table for Data Form compatibility
    products_table_end = data_start + products_count + 19  # Last data row before totals
    products_table = Table(displayName="ProductsTable", ref=f"A3:{get_column_letter(num_cols)}{products_table_end}")
    products_table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showFirstColumn=False, showLastColumn=False, showRowStripes=True, showColumnStripes=False)
    ws_products.add_table(products_table)
    
    # ===== PRODUCTION BATCHES SHEET =====
    ws_batches = wb.create_sheet("Production Batches")
    num_cols = 15
    add_title(ws_batches, "PRODUCTION BATCHES", num_cols)
    add_subtitle(ws_batches, "Track production runs and batch performance", num_cols)
    
    headers = ['ID', 'Batch Number', 'Product ID', 'Product Name', 'Qty Planned', 'Qty Produced', 
               'Qty Defective', 'Qty Sold', 'Qty Available', 'Defect Rate %', 'Status', 'Production Date', 'Completion Date', 'Supervisor', 'Notes']
    header_row = style_header(ws_batches, headers)
    
    # Get sale items data range for formulas (will be created later, row 4 is data start)
    sale_items_list = list(SaleItem.objects.select_related('sale', 'product', 'batch').all())
    sale_items_data_start = 4
    sale_items_data_end = sale_items_data_start + len(sale_items_list) - 1
    
    data_start = header_row + 1
    batch_row_map = {}  # Map batch ID to row number for later reference
    for row, b in enumerate(batches.select_related('product', 'supervisor'), data_start):
        batch_row_map[b.id] = row
        ws_batches.cell(row=row, column=1, value=b.id).border = thin_border
        ws_batches.cell(row=row, column=2, value=b.batch_number).border = thin_border
        ws_batches.cell(row=row, column=3, value=b.product_id).border = thin_border
        ws_batches.cell(row=row, column=4, value=b.product.name).border = thin_border
        ws_batches.cell(row=row, column=5, value=b.quantity_planned).border = thin_border
        ws_batches.cell(row=row, column=6, value=b.quantity_produced).border = thin_border
        ws_batches.cell(row=row, column=7, value=b.quantity_defective).border = thin_border
        # Formula: Qty Sold = Sum of quantities from Sale Items where Batch ID matches
        ws_batches.cell(row=row, column=8, value=f"=SUMIF('Sale Items'!$F${sale_items_data_start}:$F${sale_items_data_end},A{row},'Sale Items'!$H${sale_items_data_start}:$H${sale_items_data_end})").border = thin_border
        # Formula: Available = Produced - Defective - Sold
        ws_batches.cell(row=row, column=9, value=f"=F{row}-G{row}-H{row}").border = thin_border
        # Formula: Defect Rate = Defective / Produced * 100
        ws_batches.cell(row=row, column=10, value=f"=IF(F{row}>0,G{row}/F{row}*100,0)").border = thin_border
        ws_batches.cell(row=row, column=11, value=b.status).border = thin_border
        ws_batches.cell(row=row, column=12, value=b.production_date.strftime('%Y-%m-%d') if b.production_date else '').border = thin_border
        ws_batches.cell(row=row, column=13, value=b.completion_date.strftime('%Y-%m-%d') if b.completion_date else '').border = thin_border
        ws_batches.cell(row=row, column=14, value=b.supervisor.get_full_name() if b.supervisor else '').border = thin_border
        ws_batches.cell(row=row, column=15, value=b.notes).border = thin_border
    
    # Add empty rows for new batch entry (20 rows)
    batches_count = batches.count()
    for new_row in range(data_start + batches_count, data_start + batches_count + 20):
        ws_batches.cell(row=new_row, column=1, value=f"=IF(B{new_row}<>\"\",MAX($A$4:$A${new_row-1})+1,\"\")").border = thin_border
        for col in range(2, 16):
            cell = ws_batches.cell(row=new_row, column=col)
            cell.border = thin_border
            cell.fill = new_row_fill
        # Product Name lookup
        ws_batches.cell(row=new_row, column=4, value=f"=IF(C{new_row}<>\"\",IFERROR(VLOOKUP(C{new_row},Products!$A$4:$B${products_end_row},2,FALSE),\"\"),\"\")").border = thin_border
        # Formulas for calculated columns
        ws_batches.cell(row=new_row, column=8, value=f"=IF(A{new_row}<>\"\",SUMIF('Sale Items'!$F$4:$F$500,A{new_row},'Sale Items'!$H$4:$H$500),\"\")").border = thin_border
        ws_batches.cell(row=new_row, column=9, value=f"=IF(F{new_row}<>\"\",F{new_row}-G{new_row}-H{new_row},\"\")").border = thin_border
        ws_batches.cell(row=new_row, column=10, value=f"=IF(F{new_row}>0,G{new_row}/F{new_row}*100,\"\")").border = thin_border
    
    # Data validation for Batches
    # Product ID dropdown from Products sheet
    product_id_dv = DataValidation(type="list", formula1=f"Products!$A$4:$A${products_end_row}", allow_blank=True)
    product_id_dv.error = "Please select a valid Product ID"
    product_id_dv.prompt = "Select Product ID"
    ws_batches.add_data_validation(product_id_dv)
    product_id_dv.add(f"C4:C{data_start + batches_count + 20}")
    
    # Status dropdown
    status_dv = DataValidation(type="list", formula1='"planned,in_progress,completed,cancelled"', allow_blank=True)
    status_dv.error = "Please select a valid status"
    ws_batches.add_data_validation(status_dv)
    status_dv.add(f"K4:K{data_start + batches_count + 20}")
    
    # Date validation
    date_dv = DataValidation(type="date", allow_blank=True)
    date_dv.error = "Please enter a valid date (YYYY-MM-DD)"
    ws_batches.add_data_validation(date_dv)
    date_dv.add(f"L4:M{data_start + batches_count + 20}")
    
    # Add totals row after data entry rows
    total_row = data_start + batches_count + 20
    add_total_row(ws_batches, total_row, 1, [(5, data_start), (6, data_start), (7, data_start), (8, data_start), (9, data_start)], num_cols)
    ws_batches.cell(row=total_row, column=10, value=f"=AVERAGE(J{data_start}:J{total_row-1})")
    ws_batches.cell(row=total_row, column=10).font = Font(bold=True)
    batches_end_row = total_row - 1
    
    # Create Excel Table for Data Form compatibility
    batches_table_end = data_start + batches_count + 19
    batches_table = Table(displayName="BatchesTable", ref=f"A3:{get_column_letter(num_cols)}{batches_table_end}")
    batches_table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showFirstColumn=False, showLastColumn=False, showRowStripes=True, showColumnStripes=False)
    ws_batches.add_table(batches_table)
    
    # ===== CUSTOMERS SHEET =====
    ws_customers = wb.create_sheet("Customers")
    num_cols = 10
    add_title(ws_customers, "CUSTOMERS", num_cols)
    add_subtitle(ws_customers, "Customer database and contact information", num_cols)
    
    headers = ['ID', 'Name', 'Phone', 'Email', 'Address', 'Customer Type', 'TIN Number', 'Total Orders', 'Total Spent', 'Active']
    header_row = style_header(ws_customers, headers)
    
    # Get sales data range for formulas
    sales_data_start = 4  # Row 4 is where sales data starts
    sales_data_end = sales_data_start + sales.count() - 1
    
    data_start = header_row + 1
    for row, c in enumerate(customers, data_start):
        ws_customers.cell(row=row, column=1, value=c.id).border = thin_border
        ws_customers.cell(row=row, column=2, value=c.name).border = thin_border
        ws_customers.cell(row=row, column=3, value=c.phone).border = thin_border
        ws_customers.cell(row=row, column=4, value=c.email or '').border = thin_border
        ws_customers.cell(row=row, column=5, value=c.address or '').border = thin_border
        ws_customers.cell(row=row, column=6, value=c.customer_type).border = thin_border
        ws_customers.cell(row=row, column=7, value=c.tin_number or '').border = thin_border
        # Formula: Count orders from Sales sheet where Customer ID matches
        ws_customers.cell(row=row, column=8, value=f"=COUNTIF(Sales!$C${sales_data_start}:$C${sales_data_end},A{row})").border = thin_border
        # Formula: Sum total from Sales sheet where Customer ID matches
        ws_customers.cell(row=row, column=9, value=f"=SUMIF(Sales!$C${sales_data_start}:$C${sales_data_end},A{row},Sales!$I${sales_data_start}:$I${sales_data_end})").border = thin_border
        ws_customers.cell(row=row, column=10, value='Yes' if c.is_active else 'No').border = thin_border
    
    # Add empty rows for new customer entry (20 rows)
    customers_count = customers.count()
    for new_row in range(data_start + customers_count, data_start + customers_count + 20):
        ws_customers.cell(row=new_row, column=1, value=f"=IF(B{new_row}<>\"\",MAX($A$4:$A${new_row-1})+1,\"\")").border = thin_border
        for col in range(2, 11):
            cell = ws_customers.cell(row=new_row, column=col)
            cell.border = thin_border
            cell.fill = new_row_fill
        # Formulas for calculated columns (orders and spent from Sales)
        ws_customers.cell(row=new_row, column=8, value=f"=IF(A{new_row}<>\"\",COUNTIF(Sales!$C$4:$C$500,A{new_row}),\"\")").border = thin_border
        ws_customers.cell(row=new_row, column=9, value=f"=IF(A{new_row}<>\"\",SUMIF(Sales!$C$4:$C$500,A{new_row},Sales!$I$4:$I$500),\"\")").border = thin_border
    
    # Data validation for Customers
    # Customer Type dropdown
    cust_type_dv = DataValidation(type="list", formula1='"individual,company,government,other"', allow_blank=True)
    cust_type_dv.error = "Please select a valid customer type"
    ws_customers.add_data_validation(cust_type_dv)
    cust_type_dv.add(f"F4:F{data_start + customers_count + 20}")
    
    # Active dropdown
    cust_active_dv = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
    ws_customers.add_data_validation(cust_active_dv)
    cust_active_dv.add(f"J4:J{data_start + customers_count + 20}")
    
    # Email validation
    email_dv = DataValidation(type="custom", formula1='OR(D4="",ISNUMBER(FIND("@",D4)))', allow_blank=True)
    email_dv.error = "Please enter a valid email address"
    ws_customers.add_data_validation(email_dv)
    email_dv.add(f"D4:D{data_start + customers_count + 20}")
    
    # Add totals row after data entry rows
    total_row = data_start + customers_count + 20
    add_total_row(ws_customers, total_row, 1, [(8, data_start), (9, data_start)], num_cols)
    customers_end_row = total_row - 1
    
    # Create Excel Table for Data Form compatibility
    customers_table_end = data_start + customers_count + 19
    customers_table = Table(displayName="CustomersTable", ref=f"A3:{get_column_letter(num_cols)}{customers_table_end}")
    customers_table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showFirstColumn=False, showLastColumn=False, showRowStripes=True, showColumnStripes=False)
    ws_customers.add_table(customers_table)
    
    # ===== SALES SHEET =====
    ws_sales = wb.create_sheet("Sales")
    num_cols = 11
    add_title(ws_sales, "SALES TRANSACTIONS", num_cols)
    add_subtitle(ws_sales, "All sales records and revenue tracking", num_cols)
    
    headers = ['ID', 'Sale Number', 'Customer ID', 'Customer Name', 'Sale Date', 'Status', 
               'Subtotal', 'Tax', 'Total', 'Delivery Address', 'Notes']
    header_row = style_header(ws_sales, headers)
    
    data_start = header_row + 1
    sales_row_map = {}  # Map sale ID to row for cross-reference
    for row, s in enumerate(sales.select_related('customer'), data_start):
        sales_row_map[s.id] = row
        ws_sales.cell(row=row, column=1, value=s.id).border = thin_border
        ws_sales.cell(row=row, column=2, value=s.sale_number).border = thin_border
        ws_sales.cell(row=row, column=3, value=s.customer_id).border = thin_border
        # Formula: Customer Name from Customers sheet using VLOOKUP
        ws_sales.cell(row=row, column=4, value=f"=IFERROR(VLOOKUP(C{row},Customers!$A$4:$B${4+customers.count()},2,FALSE),\"\")").border = thin_border
        ws_sales.cell(row=row, column=5, value=s.sale_date.strftime('%Y-%m-%d') if s.sale_date else '').border = thin_border
        ws_sales.cell(row=row, column=6, value=s.status).border = thin_border
        # Formula: Subtotal = Sum of Total Price from Sale Items where Sale ID matches
        ws_sales.cell(row=row, column=7, value=f"=SUMIF('Sale Items'!$B${sale_items_data_start}:$B${sale_items_data_end},A{row},'Sale Items'!$L${sale_items_data_start}:$L${sale_items_data_end})").border = thin_border
        ws_sales.cell(row=row, column=8, value=float(s.tax_amount)).border = thin_border
        # Formula: Total = Subtotal + Tax
        ws_sales.cell(row=row, column=9, value=f"=G{row}+H{row}").border = thin_border
        ws_sales.cell(row=row, column=10, value=s.delivery_address or '').border = thin_border
        ws_sales.cell(row=row, column=11, value=s.notes or '').border = thin_border
    
    # Add empty rows for new sales entry (30 rows)
    sales_count = sales.count()
    for new_row in range(data_start + sales_count, data_start + sales_count + 30):
        ws_sales.cell(row=new_row, column=1, value=f"=IF(B{new_row}<>\"\",MAX($A$4:$A${new_row-1})+1,\"\")").border = thin_border
        for col in range(2, 12):
            cell = ws_sales.cell(row=new_row, column=col)
            cell.border = thin_border
            cell.fill = new_row_fill
        # Customer Name lookup
        ws_sales.cell(row=new_row, column=4, value=f"=IF(C{new_row}<>\"\",IFERROR(VLOOKUP(C{new_row},Customers!$A$4:$B${customers_end_row},2,FALSE),\"\"),\"\")").border = thin_border
        # Subtotal from Sale Items
        ws_sales.cell(row=new_row, column=7, value=f"=IF(A{new_row}<>\"\",SUMIF('Sale Items'!$B$4:$B$500,A{new_row},'Sale Items'!$L$4:$L$500),\"\")").border = thin_border
        # Total = Subtotal + Tax
        ws_sales.cell(row=new_row, column=9, value=f"=IF(G{new_row}<>\"\",G{new_row}+H{new_row},\"\")").border = thin_border
    
    # Data validation for Sales
    # Customer ID dropdown
    cust_id_dv = DataValidation(type="list", formula1=f"Customers!$A$4:$A${customers_end_row}", allow_blank=True)
    cust_id_dv.error = "Please select a valid Customer ID"
    cust_id_dv.prompt = "Select Customer"
    ws_sales.add_data_validation(cust_id_dv)
    cust_id_dv.add(f"C4:C{data_start + sales_count + 30}")
    
    # Status dropdown
    sale_status_dv = DataValidation(type="list", formula1='"pending,confirmed,delivered,cancelled"', allow_blank=True)
    sale_status_dv.error = "Please select a valid status"
    ws_sales.add_data_validation(sale_status_dv)
    sale_status_dv.add(f"F4:F{data_start + sales_count + 30}")
    
    # Date validation for Sale Date
    sale_date_dv = DataValidation(type="date", allow_blank=True)
    sale_date_dv.error = "Please enter a valid date (YYYY-MM-DD)"
    ws_sales.add_data_validation(sale_date_dv)
    sale_date_dv.add(f"E4:E{data_start + sales_count + 30}")
    
    # Add totals row after data entry rows
    total_row = data_start + sales_count + 30
    add_total_row(ws_sales, total_row, 1, [(7, data_start), (8, data_start), (9, data_start)], num_cols)
    sales_end_row = total_row - 1
    
    # Create Excel Table for Data Form compatibility
    sales_table_end = data_start + sales_count + 29
    sales_table = Table(displayName="SalesTable", ref=f"A3:{get_column_letter(num_cols)}{sales_table_end}")
    sales_table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showFirstColumn=False, showLastColumn=False, showRowStripes=True, showColumnStripes=False)
    ws_sales.add_table(sales_table)
    
    # ===== SALE ITEMS SHEET =====
    ws_sale_items = wb.create_sheet("Sale Items")
    num_cols = 12
    add_title(ws_sale_items, "SALE LINE ITEMS", num_cols)
    add_subtitle(ws_sale_items, "Detailed breakdown of items in each sale", num_cols)
    
    headers = ['ID', 'Sale ID', 'Sale Number', 'Product ID', 'Product Name', 'Batch ID', 
               'Batch Number', 'Quantity', 'Unit Price', 'Discount %', 'Discount Amt', 'Total Price']
    header_row = style_header(ws_sale_items, headers)
    
    # Products data range for VLOOKUP
    products_data_start = 4
    products_data_end = products_data_start + products.count() - 1
    
    data_start = header_row + 1
    for row, item in enumerate(sale_items_list, data_start):
        ws_sale_items.cell(row=row, column=1, value=item.id).border = thin_border
        ws_sale_items.cell(row=row, column=2, value=item.sale_id).border = thin_border
        ws_sale_items.cell(row=row, column=3, value=item.sale.sale_number).border = thin_border
        ws_sale_items.cell(row=row, column=4, value=item.product_id).border = thin_border
        # Formula: Product Name from Products sheet using VLOOKUP
        ws_sale_items.cell(row=row, column=5, value=f"=IFERROR(VLOOKUP(D{row},Products!$A${products_data_start}:$B${products_data_end},2,FALSE),\"\")").border = thin_border
        ws_sale_items.cell(row=row, column=6, value=item.batch_id or '').border = thin_border
        ws_sale_items.cell(row=row, column=7, value=item.batch.batch_number if item.batch else '').border = thin_border
        ws_sale_items.cell(row=row, column=8, value=item.quantity).border = thin_border
        # Formula: Unit Price from Products sheet if not set
        ws_sale_items.cell(row=row, column=9, value=float(item.unit_price)).border = thin_border
        ws_sale_items.cell(row=row, column=10, value=float(item.discount_percent)).border = thin_border
        # Formula: Discount Amount = Qty * Unit Price * Discount% / 100
        ws_sale_items.cell(row=row, column=11, value=f"=H{row}*I{row}*J{row}/100").border = thin_border
        # Formula: Total Price = Qty * Unit Price - Discount Amount
        ws_sale_items.cell(row=row, column=12, value=f"=H{row}*I{row}-K{row}").border = thin_border
    
    # Add empty rows for new sale items entry (50 rows)
    sale_items_count = len(sale_items_list)
    for new_row in range(data_start + sale_items_count, data_start + sale_items_count + 50):
        ws_sale_items.cell(row=new_row, column=1, value=f"=IF(B{new_row}<>\"\",MAX($A$4:$A${new_row-1})+1,\"\")").border = thin_border
        for col in range(2, 13):
            cell = ws_sale_items.cell(row=new_row, column=col)
            cell.border = thin_border
            cell.fill = new_row_fill
        # Sale Number lookup
        ws_sale_items.cell(row=new_row, column=3, value=f"=IF(B{new_row}<>\"\",IFERROR(VLOOKUP(B{new_row},Sales!$A$4:$B${sales_end_row},2,FALSE),\"\"),\"\")").border = thin_border
        # Product Name lookup
        ws_sale_items.cell(row=new_row, column=5, value=f"=IF(D{new_row}<>\"\",IFERROR(VLOOKUP(D{new_row},Products!$A$4:$B${products_end_row},2,FALSE),\"\"),\"\")").border = thin_border
        # Batch Number lookup
        ws_sale_items.cell(row=new_row, column=7, value=f"=IF(F{new_row}<>\"\",IFERROR(VLOOKUP(F{new_row},'Production Batches'!$A$4:$B${batches_end_row},2,FALSE),\"\"),\"\")").border = thin_border
        # Unit Price default from Products
        ws_sale_items.cell(row=new_row, column=9, value=f"=IF(AND(D{new_row}<>\"\",I{new_row}=\"\"),IFERROR(VLOOKUP(D{new_row},Products!$A$4:$F${products_end_row},6,FALSE),0),I{new_row})").border = thin_border
        # Discount Amount formula
        ws_sale_items.cell(row=new_row, column=11, value=f"=IF(H{new_row}<>\"\",H{new_row}*I{new_row}*J{new_row}/100,\"\")").border = thin_border
        # Total Price formula
        ws_sale_items.cell(row=new_row, column=12, value=f"=IF(H{new_row}<>\"\",H{new_row}*I{new_row}-K{new_row},\"\")").border = thin_border
    
    # Data validation for Sale Items
    # Sale ID dropdown
    sale_id_dv = DataValidation(type="list", formula1=f"Sales!$A$4:$A${sales_end_row}", allow_blank=True)
    sale_id_dv.error = "Please select a valid Sale ID"
    sale_id_dv.prompt = "Select Sale"
    ws_sale_items.add_data_validation(sale_id_dv)
    sale_id_dv.add(f"B4:B{data_start + sale_items_count + 50}")
    
    # Product ID dropdown
    prod_id_dv = DataValidation(type="list", formula1=f"Products!$A$4:$A${products_end_row}", allow_blank=True)
    prod_id_dv.error = "Please select a valid Product ID"
    prod_id_dv.prompt = "Select Product"
    ws_sale_items.add_data_validation(prod_id_dv)
    prod_id_dv.add(f"D4:D{data_start + sale_items_count + 50}")
    
    # Batch ID dropdown
    batch_id_dv = DataValidation(type="list", formula1=f"'Production Batches'!$A$4:$A${batches_end_row}", allow_blank=True)
    batch_id_dv.error = "Please select a valid Batch ID"
    batch_id_dv.prompt = "Select Batch (optional)"
    ws_sale_items.add_data_validation(batch_id_dv)
    batch_id_dv.add(f"F4:F{data_start + sale_items_count + 50}")
    
    # Quantity validation (positive integer)
    qty_dv = DataValidation(type="whole", operator="greaterThan", formula1="0", allow_blank=True)
    qty_dv.error = "Please enter a positive quantity"
    ws_sale_items.add_data_validation(qty_dv)
    qty_dv.add(f"H4:H{data_start + sale_items_count + 50}")
    
    # Discount validation (0-100)
    discount_dv = DataValidation(type="decimal", operator="between", formula1="0", formula2="100", allow_blank=True)
    discount_dv.error = "Discount must be between 0 and 100"
    ws_sale_items.add_data_validation(discount_dv)
    discount_dv.add(f"J4:J{data_start + sale_items_count + 50}")
    
    # Add totals row after data entry rows
    total_row = data_start + sale_items_count + 50
    add_total_row(ws_sale_items, total_row, 1, [(8, data_start), (11, data_start), (12, data_start)], num_cols)
    
    # Create Excel Table for Data Form compatibility
    sale_items_table_end = data_start + sale_items_count + 49
    sale_items_table = Table(displayName="SaleItemsTable", ref=f"A3:{get_column_letter(num_cols)}{sale_items_table_end}")
    sale_items_table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showFirstColumn=False, showLastColumn=False, showRowStripes=True, showColumnStripes=False)
    ws_sale_items.add_table(sale_items_table)
    
    # ===== RAW MATERIALS SHEET =====
    ws_materials = wb.create_sheet("Raw Materials")
    num_cols = 10
    add_title(ws_materials, "RAW MATERIALS INVENTORY", num_cols)
    add_subtitle(ws_materials, "Track materials for production", num_cols)
    
    headers = ['ID', 'Name', 'Unit', 'Current Stock', 'Minimum Stock', 'Unit Cost', 'Stock Value', 'Supplier Name', 'Supplier Contact', 'Active']
    header_row = style_header(ws_materials, headers)
    
    data_start = header_row + 1
    for row, m in enumerate(materials, data_start):
        ws_materials.cell(row=row, column=1, value=m.id).border = thin_border
        ws_materials.cell(row=row, column=2, value=m.name).border = thin_border
        ws_materials.cell(row=row, column=3, value=m.unit).border = thin_border
        ws_materials.cell(row=row, column=4, value=float(m.current_stock)).border = thin_border
        ws_materials.cell(row=row, column=5, value=float(m.minimum_stock)).border = thin_border
        ws_materials.cell(row=row, column=6, value=float(m.unit_cost)).border = thin_border
        # Formula: Stock Value = Current Stock * Unit Cost
        ws_materials.cell(row=row, column=7, value=f"=D{row}*F{row}").border = thin_border
        ws_materials.cell(row=row, column=8, value=m.supplier_name or '').border = thin_border
        ws_materials.cell(row=row, column=9, value=m.supplier_contact or '').border = thin_border
        ws_materials.cell(row=row, column=10, value='Yes' if m.is_active else 'No').border = thin_border
    
    # Add empty rows for new materials entry (20 rows)
    materials_count = materials.count()
    for new_row in range(data_start + materials_count, data_start + materials_count + 20):
        ws_materials.cell(row=new_row, column=1, value=f"=IF(B{new_row}<>\"\",MAX($A$4:$A${new_row-1})+1,\"\")").border = thin_border
        for col in range(2, 11):
            cell = ws_materials.cell(row=new_row, column=col)
            cell.border = thin_border
            cell.fill = new_row_fill
        # Stock Value formula
        ws_materials.cell(row=new_row, column=7, value=f"=IF(D{new_row}<>\"\",D{new_row}*F{new_row},\"\")").border = thin_border
    
    # Data validation for Materials
    # Unit dropdown
    unit_dv = DataValidation(type="list", formula1='"kg,g,liters,ml,pieces,bags,tons,cubic_meters"', allow_blank=True)
    unit_dv.error = "Please select a valid unit"
    ws_materials.add_data_validation(unit_dv)
    unit_dv.add(f"C4:C{data_start + materials_count + 20}")
    
    # Active dropdown
    mat_active_dv = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
    ws_materials.add_data_validation(mat_active_dv)
    mat_active_dv.add(f"J4:J{data_start + materials_count + 20}")
    
    # Number validation for stock and cost
    mat_num_dv = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True)
    mat_num_dv.error = "Please enter a valid positive number"
    ws_materials.add_data_validation(mat_num_dv)
    mat_num_dv.add(f"D4:F{data_start + materials_count + 20}")
    
    # Add totals row after data entry rows
    total_row = data_start + materials_count + 20
    add_total_row(ws_materials, total_row, 1, [(4, data_start), (7, data_start)], num_cols)
    
    # Create Excel Table for Data Form compatibility
    materials_table_end = data_start + materials_count + 19
    materials_table = Table(displayName="MaterialsTable", ref=f"A3:{get_column_letter(num_cols)}{materials_table_end}")
    materials_table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showFirstColumn=False, showLastColumn=False, showRowStripes=True, showColumnStripes=False)
    ws_materials.add_table(materials_table)
    
    # ===== STOCK MOVEMENTS SHEET =====
    ws_movements = wb.create_sheet("Stock Movements")
    movements = StockMovement.objects.select_related('product').all()[:500]
    num_cols = 8
    add_title(ws_movements, "STOCK MOVEMENTS HISTORY", num_cols)
    add_subtitle(ws_movements, "Audit trail of all inventory changes (last 500)", num_cols)
    
    headers = ['ID', 'Product ID', 'Product Name', 'Movement Type', 'Quantity', 'Reference', 'Notes', 'Date']
    header_row = style_header(ws_movements, headers)
    
    data_start = header_row + 1
    for row, mv in enumerate(movements, data_start):
        ws_movements.cell(row=row, column=1, value=mv.id).border = thin_border
        ws_movements.cell(row=row, column=2, value=mv.product_id).border = thin_border
        ws_movements.cell(row=row, column=3, value=mv.product.name).border = thin_border
        ws_movements.cell(row=row, column=4, value=mv.movement_type).border = thin_border
        ws_movements.cell(row=row, column=5, value=mv.quantity).border = thin_border
        ws_movements.cell(row=row, column=6, value=mv.reference_number or '').border = thin_border
        ws_movements.cell(row=row, column=7, value=mv.notes or '').border = thin_border
        ws_movements.cell(row=row, column=8, value=mv.recorded_at.strftime('%Y-%m-%d %H:%M') if mv.recorded_at else '').border = thin_border
    
    # Add totals row
    total_row = data_start + len(movements)
    add_total_row(ws_movements, total_row, 1, [(5, data_start)], num_cols)
    
    # Create Excel Table for Data Form compatibility (view-only for movements)
    movements_count = len(movements)
    if movements_count > 0:
        movements_table = Table(displayName="MovementsTable", ref=f"A3:{get_column_letter(num_cols)}{data_start + movements_count - 1}")
        movements_table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showFirstColumn=False, showLastColumn=False, showRowStripes=True, showColumnStripes=False)
        ws_movements.add_table(movements_table)
    
    # ===== INSTRUCTIONS SHEET =====
    ws_instructions = wb.create_sheet("Instructions", 0)  # Insert at beginning
    num_cols = 3
    add_title(ws_instructions, "MILIZAN DATA MANAGEMENT SYSTEM - USER GUIDE", num_cols)
    add_subtitle(ws_instructions, "How to use this Excel database for data entry and management", num_cols)
    
    instructions = [
        ("", "", ""),
        ("OVERVIEW", "", ""),
        ("This Excel workbook serves as a standalone database system for Milizan Investments.", "", ""),
        ("All sheets are interconnected with formulas - changes in one sheet automatically update related sheets.", "", ""),
        ("", "", ""),
        ("USING EXCEL'S DATA FORM (POPUP FORM)", "", ""),
        ("Excel has a built-in popup form for easy data entry. To enable and use it:", "", ""),
        ("", "", ""),
        ("STEP 1: Add Form Button to Quick Access Toolbar (One-time setup)", "", ""),
        ("1. Click File > Options > Quick Access Toolbar", "", ""),
        ("2. In 'Choose commands from', select 'All Commands'", "", ""),
        ("3. Scroll down and find 'Form...' (or 'Form')", "", ""),
        ("4. Click 'Add >>' to add it to your toolbar", "", ""),
        ("5. Click OK to save", "", ""),
        ("", "", ""),
        ("STEP 2: Using the Data Form", "", ""),
        ("1. Go to any data sheet (Products, Customers, Sales, etc.)", "", ""),
        ("2. Click any cell in the data area (row 4 or below)", "", ""),
        ("3. Click the Form button in your Quick Access Toolbar", "", ""),
        ("4. A popup form will appear with all fields!", "", ""),
        ("5. Use 'New' to add records, arrows to navigate, 'Delete' to remove", "", ""),
        ("", "", ""),
        ("KEYBOARD SHORTCUT (Alternative)", "", ""),
        ("Press Alt + D, then O, then O to open the Data Form", "", ""),
        ("", "", ""),
        ("DATA ENTRY INSTRUCTIONS", "", ""),
        ("1. Yellow highlighted rows are for NEW data entry", "", ""),
        ("2. Use dropdown menus where available (click cell to see arrow)", "", ""),
        ("3. IDs are auto-generated when you enter data in required fields", "", ""),
        ("4. Calculated fields update automatically - DO NOT edit them", "", ""),
        ("", "", ""),
        ("SHEET DESCRIPTIONS", "", ""),
        ("Dashboard", "Summary metrics that update from all other sheets", "View Only"),
        ("Products", "Product catalog with prices and stock levels", "Editable"),
        ("Production Batches", "Track production runs linked to Products", "Editable"),
        ("Customers", "Customer database with order history", "Editable"),
        ("Sales", "Sales transactions linked to Customers", "Editable"),
        ("Sale Items", "Line items linked to Sales, Products, and Batches", "Editable"),
        ("Raw Materials", "Materials inventory for production", "Editable"),
        ("Stock Movements", "Audit trail of inventory changes", "View Only"),
        ("", "", ""),
        ("HOW SHEETS UPDATE EACH OTHER", "", ""),
        ("When you add a Sale Item:", "", ""),
        ("  - Sales sheet: Subtotal and Total update automatically", "", ""),
        ("  - Production Batches: Qty Sold updates if Batch ID is specified", "", ""),
        ("  - Customers: Total Orders and Total Spent update", "", ""),
        ("  - Dashboard: All summary metrics update", "", ""),
        ("", "", ""),
        ("When you add a Production Batch:", "", ""),
        ("  - Product Name auto-fills from Product ID", "", ""),
        ("  - Qty Available = Produced - Defective - Sold", "", ""),
        ("  - Defect Rate calculates automatically", "", ""),
        ("", "", ""),
        ("DROPDOWN FIELDS", "", ""),
        ("Products: Type (hollow_block, solid_block, etc.), Active (Yes/No)", "", ""),
        ("Batches: Product ID, Status (planned, in_progress, completed, cancelled)", "", ""),
        ("Customers: Type (individual, company, government), Active (Yes/No)", "", ""),
        ("Sales: Customer ID, Status (pending, confirmed, delivered, cancelled)", "", ""),
        ("Sale Items: Sale ID, Product ID, Batch ID (optional)", "", ""),
        ("Materials: Unit (kg, liters, pieces, etc.), Active (Yes/No)", "", ""),
        ("", "", ""),
        ("TIPS", "", ""),
        ("- Use the Data Form for quick entry - it shows all fields in a popup!", "", ""),
        ("- Save your work frequently (Ctrl+S)", "", ""),
        ("- To import back to the system, use the Import function in the web app", "", ""),
        ("- Backup this file before making major changes", "", ""),
        ("- Do not delete or rename sheets", "", ""),
    ]
    
    row = 4
    section_headers = ["OVERVIEW", "USING EXCEL'S DATA FORM (POPUP FORM)", "STEP 1: Add Form Button to Quick Access Toolbar (One-time setup)", 
                       "STEP 2: Using the Data Form", "KEYBOARD SHORTCUT (Alternative)", "DATA ENTRY INSTRUCTIONS", 
                       "SHEET DESCRIPTIONS", "HOW SHEETS UPDATE EACH OTHER", "DROPDOWN FIELDS", "TIPS"]
    for item in instructions:
        if item[0] in section_headers:
            ws_instructions.merge_cells(start_row=row, start_column=1, end_row=row, end_column=3)
            cell = ws_instructions.cell(row=row, column=1, value=item[0])
            cell.font = Font(bold=True, size=12, color="1A5276")
            cell.fill = summary_fill
        elif item[0] == "":
            pass
        else:
            ws_instructions.cell(row=row, column=1, value=item[0]).border = thin_border
            ws_instructions.cell(row=row, column=2, value=item[1]).border = thin_border
            ws_instructions.cell(row=row, column=3, value=item[2]).border = thin_border
        row += 1
    
    ws_instructions.column_dimensions['A'].width = 40
    ws_instructions.column_dimensions['B'].width = 50
    ws_instructions.column_dimensions['C'].width = 15
    
    # Adjust column widths for all sheets
    for ws in wb.worksheets:
        if ws.title == "Instructions":
            continue
        for col_idx in range(1, ws.max_column + 1):
            max_length = 12
            col_letter = get_column_letter(col_idx)
            for row_idx in range(1, ws.max_row + 1):
                cell = ws.cell(row=row_idx, column=col_idx)
                try:
                    if cell.value and not isinstance(cell, type(ws.merged_cells)):
                        cell_len = len(str(cell.value))
                        if cell_len > max_length:
                            max_length = cell_len
                except:
                    pass
            adjusted_width = min(max(max_length + 2, 12), 50)
            ws.column_dimensions[col_letter].width = adjusted_width
    
    # Generate response
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    
    filename = f"milizan_full_data_{timezone.now().strftime('%Y%m%d_%H%M')}.xlsx"
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@admin_required
def import_data_excel(request):
    """Import data from Excel - Admin only"""
    from production.models import Product, ProductionBatch, RawMaterial
    from sales.models import Customer
    from openpyxl import load_workbook
    from django.db import transaction
    from django.http import HttpResponse
    import traceback
    
    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': 'POST method required'}, status=400)
    
    if 'file' not in request.FILES:
        return JsonResponse({'success': False, 'message': 'No file uploaded'}, status=400)
    
    file = request.FILES['file']
    
    if not file.name.endswith('.xlsx'):
        return JsonResponse({'success': False, 'message': 'Please upload an Excel file (.xlsx)'}, status=400)
    
    try:
        wb = load_workbook(file)
        results = {
            'products_updated': 0,
            'products_created': 0,
            'batches_updated': 0,
            'customers_updated': 0,
            'customers_created': 0,
            'materials_updated': 0,
            'materials_created': 0,
            'errors': []
        }
        
        with transaction.atomic():
            # ===== IMPORT PRODUCTS =====
            if 'Products' in wb.sheetnames:
                ws = wb['Products']
                for row in ws.iter_rows(min_row=2, values_only=True):
                    if not row[0] and not row[1]:  # Skip empty rows
                        continue
                    try:
                        product_id = row[0]
                        if product_id:
                            # Update existing
                            product = Product.objects.filter(id=product_id).first()
                            if product:
                                product.name = row[1] or product.name
                                product.product_type = row[2] or product.product_type
                                product.description = row[3] or ''
                                product.dimensions = row[4] or ''
                                product.unit_price = row[5] if row[5] else product.unit_price
                                product.production_cost = row[6] if row[6] else product.production_cost
                                product.current_stock = row[7] if row[7] is not None else product.current_stock
                                product.reserved_stock = row[8] if row[8] is not None else product.reserved_stock
                                product.minimum_stock_level = row[9] if row[9] is not None else product.minimum_stock_level
                                product.reorder_level = row[10] if row[10] is not None else product.reorder_level
                                product.is_active = str(row[11]).lower() == 'yes' if row[11] else product.is_active
                                product.save()
                                results['products_updated'] += 1
                        else:
                            # Create new
                            if row[1]:  # Name is required
                                Product.objects.create(
                                    name=row[1],
                                    product_type=row[2] or 'brick',
                                    description=row[3] or '',
                                    dimensions=row[4] or '',
                                    unit_price=row[5] or 0,
                                    production_cost=row[6] or 0,
                                    current_stock=row[7] or 0,
                                    reserved_stock=row[8] or 0,
                                    minimum_stock_level=row[9] or 100,
                                    reorder_level=row[10] or 200,
                                    is_active=str(row[11]).lower() == 'yes' if row[11] else True
                                )
                                results['products_created'] += 1
                    except Exception as e:
                        results['errors'].append(f"Products row {row[0]}: {str(e)}")
            
            # ===== IMPORT CUSTOMERS =====
            if 'Customers' in wb.sheetnames:
                ws = wb['Customers']
                for row in ws.iter_rows(min_row=2, values_only=True):
                    if not row[0] and not row[1]:
                        continue
                    try:
                        customer_id = row[0]
                        if customer_id:
                            customer = Customer.objects.filter(id=customer_id).first()
                            if customer:
                                customer.name = row[1] or customer.name
                                customer.phone = row[2] or customer.phone
                                customer.email = row[3] or ''
                                customer.address = row[4] or ''
                                customer.customer_type = row[5] or customer.customer_type
                                customer.tin_number = row[6] or ''
                                customer.is_active = str(row[7]).lower() == 'yes' if row[7] else customer.is_active
                                customer.save()
                                results['customers_updated'] += 1
                        else:
                            if row[1]:
                                Customer.objects.create(
                                    name=row[1],
                                    phone=row[2] or '',
                                    email=row[3] or '',
                                    address=row[4] or '',
                                    customer_type=row[5] or 'individual',
                                    tin_number=row[6] or '',
                                    is_active=str(row[7]).lower() == 'yes' if row[7] else True
                                )
                                results['customers_created'] += 1
                    except Exception as e:
                        results['errors'].append(f"Customers row {row[0]}: {str(e)}")
            
            # ===== IMPORT RAW MATERIALS =====
            if 'Raw Materials' in wb.sheetnames:
                ws = wb['Raw Materials']
                for row in ws.iter_rows(min_row=2, values_only=True):
                    if not row[0] and not row[1]:
                        continue
                    try:
                        material_id = row[0]
                        if material_id:
                            material = RawMaterial.objects.filter(id=material_id).first()
                            if material:
                                material.name = row[1] or material.name
                                material.unit = row[2] or material.unit
                                material.current_stock = row[3] if row[3] is not None else material.current_stock
                                material.minimum_stock = row[4] if row[4] is not None else material.minimum_stock
                                material.unit_cost = row[5] if row[5] is not None else material.unit_cost
                                material.supplier_name = row[6] or ''
                                material.supplier_contact = row[7] or ''
                                material.is_active = str(row[8]).lower() == 'yes' if row[8] else material.is_active
                                material.save()
                                results['materials_updated'] += 1
                        else:
                            if row[1]:
                                RawMaterial.objects.create(
                                    name=row[1],
                                    unit=row[2] or 'pieces',
                                    current_stock=row[3] or 0,
                                    minimum_stock=row[4] or 0,
                                    unit_cost=row[5] or 0,
                                    supplier_name=row[6] or '',
                                    supplier_contact=row[7] or '',
                                    is_active=str(row[8]).lower() == 'yes' if row[8] else True
                                )
                                results['materials_created'] += 1
                    except Exception as e:
                        results['errors'].append(f"Materials row {row[0]}: {str(e)}")
            
            # ===== UPDATE PRODUCTION BATCHES (stock only) =====
            if 'Production Batches' in wb.sheetnames:
                ws = wb['Production Batches']
                for row in ws.iter_rows(min_row=2, values_only=True):
                    if not row[0]:
                        continue
                    try:
                        batch = ProductionBatch.objects.filter(id=row[0]).first()
                        if batch:
                            # Only update quantities, not status (to avoid triggering stock changes)
                            if row[5] is not None:
                                batch.quantity_produced = row[5]
                            if row[6] is not None:
                                batch.quantity_defective = row[6]
                            if row[7] is not None:
                                batch.quantity_sold = row[7]
                            if row[12]:
                                batch.notes = row[12]
                            batch.save(update_fields=['quantity_produced', 'quantity_defective', 'quantity_sold', 'notes'])
                            results['batches_updated'] += 1
                    except Exception as e:
                        results['errors'].append(f"Batches row {row[0]}: {str(e)}")
        
        return JsonResponse({
            'success': True,
            'message': 'Data imported successfully',
            'results': results
        })
        
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': f'Error importing data: {str(e)}',
            'traceback': traceback.format_exc()
        }, status=400)
