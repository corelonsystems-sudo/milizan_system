#!/usr/bin/env python
import os
import sys
import django
from decimal import Decimal
from datetime import timedelta, date
import random

# Add the project directory to the Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Set up Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'milizan_system.settings')
django.setup()

from accounts.models import User
from django.utils import timezone
from production.models import Product, ProductionBatch, RawMaterial, MaterialUsage
from sales.models import Customer, Sale, SaleItem, Quotation, QuotationItem
from inventory.models import Stock, StockMovement, StockAdjustment
from billing.models import Invoice, Payment
from budget.models import Budget, Expense, BudgetCategory

def create_products():
    print("Creating products...")
    products_data = [
        {
            'name': 'Standard Red Brick 9x4x3',
            'product_type': 'brick',
            'dimensions': '9x4x3 inches',
            'unit_price': Decimal('450.00'),
            'production_cost': Decimal('320.00'),
            'weight_kg': Decimal('3.2'),
            'description': 'Standard quality red brick for general construction',
            'is_active': True
        },
        {
            'name': 'Interlocking Paver Grey',
            'product_type': 'paver',
            'dimensions': '200x100x60 mm',
            'unit_price': Decimal('850.00'),
            'production_cost': Decimal('650.00'),
            'weight_kg': Decimal('4.5'),
            'description': 'Interlocking concrete paver in grey color',
            'is_active': True
        },
        {
            'name': 'Hollow Concrete Block 6x8x16',
            'product_type': 'block',
            'dimensions': '6x8x16 inches',
            'unit_price': Decimal('1200.00'),
            'production_cost': Decimal('950.00'),
            'weight_kg': Decimal('8.5'),
            'description': 'Lightweight hollow concrete block for walls',
            'is_active': True
        },
        {
            'name': 'Decorative Brick Brown',
            'product_type': 'brick',
            'dimensions': '9x4x2.5 inches',
            'unit_price': Decimal('550.00'),
            'production_cost': Decimal('400.00'),
            'weight_kg': Decimal('2.8'),
            'description': 'Decorative brown brick for facades',
            'is_active': True
        },
        {
            'name': 'Heavy Duty Paver Charcoal',
            'product_type': 'paver',
            'dimensions': '300x300x50 mm',
            'unit_price': Decimal('1500.00'),
            'production_cost': Decimal('1200.00'),
            'weight_kg': Decimal('12.0'),
            'description': 'Heavy duty interlocking paver for driveways',
            'is_active': True
        }
    ]
    
    for product_data in products_data:
        product, created = Product.objects.get_or_create(
            name=product_data['name'],
            defaults=product_data
        )
        if created:
            print(f"  Created product: {product.name}")

def create_materials():
    print("Creating materials...")
    materials_data = [
        {
            'name': 'Portland Cement',
            'unit': 'bags',
            'unit_cost': Decimal('45000.00'),
            'current_stock': Decimal('150.0'),
            'minimum_stock': Decimal('50.0'),
            'supplier_name': 'Hima Cement Ltd',
            'supplier_contact': '+256 777 123456',
            'is_active': True
        },
        {
            'name': 'River Sand',
            'unit': 'tons',
            'unit_cost': Decimal('85000.00'),
            'current_stock': Decimal('25.5'),
            'minimum_stock': Decimal('10.0'),
            'supplier_name': 'Kampala Sand Suppliers',
            'supplier_contact': '+256 777 234567',
            'is_active': True
        },
        {
            'name': 'Coarse Aggregate',
            'unit': 'tons',
            'unit_cost': Decimal('75000.00'),
            'current_stock': Decimal('30.0'),
            'minimum_stock': Decimal('15.0'),
            'supplier_name': 'Quarry Masters Ltd',
            'supplier_contact': '+256 777 345678',
            'is_active': True
        },
        {
            'name': 'Steel Reinforcement',
            'unit': 'pieces',
            'unit_cost': Decimal('25000.00'),
            'current_stock': Decimal('200.0'),
            'minimum_stock': Decimal('50.0'),
            'supplier_name': 'Steel Africa Ltd',
            'supplier_contact': '+256 777 456789',
            'is_active': True
        },
        {
            'name': 'Water',
            'unit': 'liters',
            'unit_cost': Decimal('500.00'),
            'current_stock': Decimal('5000.0'),
            'minimum_stock': Decimal('1000.0'),
            'supplier_name': 'National Water',
            'supplier_contact': '+256 777 567890',
            'is_active': True
        }
    ]
    
    for material_data in materials_data:
        material, created = RawMaterial.objects.get_or_create(
            name=material_data['name'],
            defaults=material_data
        )
        if created:
            print(f"  Created material: {material.name}")

def create_customers():
    print("Creating customers...")
    customers_data = [
        {
            'name': 'Kampala Construction Ltd',
            'customer_type': 'company',
            'phone': '+256 414 123456',
            'email': 'info@kampalacorp.ug',
            'address': 'Plot 123, Industrial Area, Kampala, Uganda',
            'tin_number': '1001234567'
        },
        {
            'name': 'John Mukasa',
            'customer_type': 'individual',
            'phone': '+256 772 234567',
            'email': 'john.mukasa@gmail.com',
            'address': 'Ntinda, Kampala, Uganda',
            'tin_number': '1023456789'
        },
        {
            'name': 'BuildRight Contractors',
            'customer_type': 'contractor',
            'phone': '+256 312 345678',
            'email': 'projects@buildright.ug',
            'address': 'Jinja Road, Mbale, Uganda',
            'tin_number': '1034567890'
        },
        {
            'name': 'Sarah Nalwoga',
            'customer_type': 'individual',
            'phone': '+256 778 456789',
            'email': 'sarah.nalwoga@yahoo.com',
            'address': 'Mukono Town, Mukono District',
            'tin_number': '1045678901'
        },
        {
            'name': 'Mega Developers Uganda',
            'customer_type': 'company',
            'phone': '+256 393 567890',
            'email': 'admin@megadev.ug',
            'address': 'Entebbe Road, Kira Town',
            'tin_number': '1056789012'
        }
    ]
    
    for customer_data in customers_data:
        customer, created = Customer.objects.get_or_create(
            name=customer_data['name'],
            defaults=customer_data
        )
        if created:
            print(f"  Created customer: {customer.name}")

def create_batches():
    print("Creating batches...")
    products = list(Product.objects.all()[:3])
    materials = list(RawMaterial.objects.all()[:3])
    users = list(User.objects.all()[:3])
    
    # Get existing batch numbers to avoid conflicts
    existing_batches = ProductionBatch.objects.all()
    existing_numbers = set(batch.batch_number for batch in existing_batches)
    
    for i in range(5):
        product = products[i % len(products)]
        material = materials[i % len(materials)]
        user = users[i % len(users)] if users else User.objects.first()
        
        # Generate a unique batch number
        batch_number = f'BATCH-2024-{9000 + i}'
        while batch_number in existing_numbers:
            batch_number = f'BATCH-2024-{9000 + i + 100}'
        
        # Create batch without triggering save method that causes Unicode issues
        batch = ProductionBatch(
            batch_number=batch_number,
            product=product,
            quantity_planned=1000 + (i * 200),
            production_date=timezone.now().date() - timedelta(days=i*2),
            status='planned',  # Start with planned to avoid stock updates
            quantity_produced=0,
            quantity_defective=0,
            notes=f'Production batch {i+1} for {product.name}',
            supervisor=user
        )
        batch.save()
        
        # Add material usage
        MaterialUsage.objects.create(
            batch=batch,
            material=material,
            quantity_used=Decimal(str(random.uniform(50, 150))),
            recorded_by=user,
            notes=f'Material usage for batch {batch.batch_number}'
        )
        print(f"  Created batch: {batch.batch_number}")

def create_sales():
    print("Creating sales...")
    customers = list(Customer.objects.all()[:5])
    products = list(Product.objects.all()[:5])
    users = list(User.objects.all()[:3])
    
    for i in range(5):
        customer = customers[i]
        user = users[i % len(users)] if users else User.objects.first()
        
        sale, created = Sale.objects.get_or_create(
            sale_number=f'SALE-2024-{2000 + i}',
            defaults={
                'customer': customer,
                'sale_date': timezone.now().date() - timedelta(days=i),
                'delivery_address': customer.address,
                'total_amount': Decimal(str(random.uniform(500000, 2000000))),
                'status': random.choice(['pending', 'confirmed', 'delivered']),
                'notes': f'Sale {i+1} for {customer.name}',
                'created_by': user
            }
        )
        
        if created:
            # Add sale items
            for j in range(random.randint(1, 3)):
                product = products[j % len(products)]
                quantity = random.randint(50, 500)
                SaleItem.objects.create(
                    sale=sale,
                    product=product,
                    quantity=quantity,
                    unit_price=product.unit_price,
                    discount_percent=Decimal('0'),  # Explicitly set discount to 0%
                    total_price=product.unit_price * quantity
                )
            print(f"  Created sale: {sale.sale_number}")

def create_quotations():
    print("Creating quotations...")
    customers = list(Customer.objects.all()[:5])
    products = list(Product.objects.all()[:5])
    users = list(User.objects.all()[:3])
    
    for i in range(5):
        customer = customers[i]
        user = users[i % len(users)] if users else User.objects.first()
        
        quotation, created = Quotation.objects.get_or_create(
            quotation_number=f'QUOTE-2024-{3000 + i}',
            defaults={
                'customer': customer,
                'quotation_date': timezone.now().date() - timedelta(days=i),
                'valid_until': timezone.now().date() + timedelta(days=30),
                'status': random.choice(['draft', 'sent', 'accepted']),
                'total_amount': Decimal(str(random.uniform(400000, 1500000))),
                'notes': f'Quotation {i+1} for {customer.name}',
                'created_by': user
            }
        )
        
        if created:
            # Add quotation items
            for j in range(random.randint(1, 3)):
                product = products[j % len(products)]
                quantity = random.randint(30, 300)
                QuotationItem.objects.create(
                    quotation=quotation,
                    product=product,
                    quantity=quantity,
                    unit_price=product.unit_price,
                    discount_percentage=Decimal('0'),  # Explicitly set discount to 0%
                    total_price=product.unit_price * quantity
                )
            print(f"  Created quotation: {quotation.quotation_number}")

def create_stock_adjustments():
    print("Creating stock adjustments...")
    products = list(Product.objects.all()[:5])
    users = list(User.objects.all()[:3])
    
    reasons = ['damage', 'theft', 'return', 'correction', 'transfer']
    
    for i in range(5):
        product = products[i]
        user = users[i % len(users)] if users else User.objects.first()
        
        adjustment, created = StockAdjustment.objects.get_or_create(
            product=product,
            quantity_before=1000 + i * 100,
            quantity_after=950 + i * 100,
            reason=reasons[i],
            notes=f'Stock adjustment {i+1} for {product.name}',
            adjusted_by=user,
            adjusted_at=timezone.now() - timedelta(hours=i*2)
        )
        
        if created:
            print(f"  Created stock adjustment for: {product.name}")

def create_invoices():
    print("Creating invoices...")
    sales = list(Sale.objects.all()[:5])
    users = list(User.objects.all()[:3])
    
    for i in range(5):
        if i >= len(sales):
            break
            
        sale = sales[i]
        user = users[i % len(users)] if users else User.objects.first()
        
        invoice, created = Invoice.objects.get_or_create(
            sale=sale,
            defaults={
                'invoice_date': timezone.now().date() - timedelta(days=i*3),
                'due_date': timezone.now().date() + timedelta(days=30-i*3),
                'subtotal': sale.total_amount * Decimal('0.8'),  # 80% of total as subtotal
                'tax_amount': sale.total_amount * Decimal('0.2'),  # 20% as tax
                'total_amount': sale.total_amount,
                'status': random.choice(['draft', 'sent', 'paid']),
                'notes': f'Invoice for sale {sale.sale_number}',
                'created_by': user
            }
        )
        
        if created:
            print(f"  Created invoice: {invoice.invoice_number}")

def create_expenses():
    print("Creating expenses...")
    users = list(User.objects.all()[:3])
    
    categories_data = [
        ('materials', 'Raw Materials Purchase'),
        ('labor', 'Labor Costs'),
        ('utilities', 'Utility Bills'),
        ('maintenance', 'Equipment Maintenance'),
        ('transport', 'Transportation')
    ]
    
    for i in range(5):
        user = users[i % len(users)] if users else User.objects.first()
        category_key, description = categories_data[i]
        
        expense, created = Expense.objects.get_or_create(
            category=category_key,
            amount=Decimal(str(random.uniform(100000, 800000))),
            expense_date=timezone.now().date() - timedelta(days=i),
            description=description,
            payment_method=random.choice(['cash', 'bank', 'mobile']),
            receipt_number=f'RCP-{1000 + i}',
            notes=f'Expense {i+1}: {description}',
            created_by=user
        )
        
        if created:
            print(f"  Created expense: {description}")

def create_budgets():
    print("Creating budgets...")
    users = list(User.objects.all()[:3])
    
    categories = list(BudgetCategory.objects.all()[:5])
    if not categories:
        # Create categories if they don't exist
        category_names = ['Materials', 'Labor', 'Utilities', 'Maintenance', 'Operations']
        for name in category_names:
            category, _ = BudgetCategory.objects.get_or_create(name=name)
            categories.append(category)
        
    for i in range(5):
        user = users[i % len(users)] if users else User.objects.first()
        category = categories[i % len(categories)]
        
        budget, created = Budget.objects.get_or_create(
            name=f'{category.name} Budget {i+1}',
            category=category,
            defaults={
                'period_type': random.choice(['monthly', 'quarterly']),
                'start_date': timezone.now().date().replace(day=1),
                'end_date': timezone.now().date().replace(day=28),
                'allocated_amount': Decimal(str(random.uniform(2000000, 10000000))),
                'spent_amount': Decimal(str(random.uniform(500000, 3000000))),
                'notes': f'Budget for {category.name} operations',
                'created_by': user
            }
        )
        
        if created:
            print(f"  Created budget: {budget.name}")

def main():
    print("Adding sample data to the system...")
    
    # Create sample products
    create_products()
    
    # Create sample materials
    create_materials()
    
    # Create sample customers
    create_customers()
    
    # Create sample batches
    create_batches()
    
    # Create sample sales
    create_sales()
    
    # Create sample quotations
    create_quotations()
    
    # Create sample stock adjustments
    create_stock_adjustments()
    
    # Create sample invoices
    create_invoices()
    
    # Create sample expenses
    create_expenses()
    
    # Create sample budgets
    create_budgets()
    
    print("Sample data added successfully!")

if __name__ == '__main__':
    main()
