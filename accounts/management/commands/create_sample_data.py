"""
Django management command to create comprehensive sample data for Milizan Investments
Usage: python manage.py create_sample_data
"""
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.utils import timezone
from decimal import Decimal
from datetime import timedelta
import random

User = get_user_model()


class Command(BaseCommand):
    help = 'Creates comprehensive sample data for all apps in Milizan Investments system'

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.SUCCESS('Starting sample data creation...'))
        
        # Create users
        users = self.create_users()
        
        # Create production data
        products, materials = self.create_production_data(users)
        
        # Create sales data
        customers = self.create_sales_data(users, products)
        
        # Create inventory data
        self.create_inventory_data(products, users)
        
        # Create billing data
        self.create_billing_data(users)
        
        # Create budget data
        self.create_budget_data(users)
        
        self.stdout.write(self.style.SUCCESS('✅ Sample data created successfully!'))
        self.stdout.write(self.style.SUCCESS('You can now login with:'))
        self.stdout.write(self.style.SUCCESS('  Username: admin | Password: admin123'))
        self.stdout.write(self.style.SUCCESS('  Username: manager | Password: manager123'))

    def create_users(self):
        """Create sample users"""
        self.stdout.write('Creating users...')
        
        users = {}
        
        # Create superuser
        if not User.objects.filter(username='admin').exists():
            users['admin'] = User.objects.create_superuser(
                username='admin',
                email='admin@milizan.com',
                password='admin123',
                first_name='Admin',
                last_name='User',
                role='admin'
            )
            self.stdout.write(self.style.SUCCESS('  ✓ Admin user created'))
        
        # Create manager
        if not User.objects.filter(username='manager').exists():
            users['manager'] = User.objects.create_user(
                username='manager',
                email='manager@milizan.com',
                password='manager123',
                first_name='John',
                last_name='Manager',
                role='manager'
            )
            self.stdout.write(self.style.SUCCESS('  ✓ Manager created'))
        
        # Create production supervisor
        if not User.objects.filter(username='supervisor').exists():
            users['supervisor'] = User.objects.create_user(
                username='supervisor',
                email='supervisor@milizan.com',
                password='super123',
                first_name='James',
                last_name='Supervisor',
                role='production_supervisor'
            )
            self.stdout.write(self.style.SUCCESS('  ✓ Supervisor created'))
        
        # Create sales rep
        if not User.objects.filter(username='sales').exists():
            users['sales'] = User.objects.create_user(
                username='sales',
                email='sales@milizan.com',
                password='sales123',
                first_name='Sarah',
                last_name='Sales',
                role='sales_rep'
            )
            self.stdout.write(self.style.SUCCESS('  ✓ Sales rep created'))
        
        return users

    def create_production_data(self, users):
        """Create products, materials, and batches"""
        self.stdout.write('Creating production data...')
        
        from production.models import Product, RawMaterial, ProductionBatch
        
        # Create products
        products = []
        product_data = [
            {'name': 'Standard Brick', 'type': 'brick', 'dimensions': '9x4.5x3 inches', 'price': 500, 'cost': 300},
            {'name': 'Interlocking Brick', 'type': 'brick', 'dimensions': '10x5x3 inches', 'price': 600, 'cost': 350},
            {'name': 'Paving Block', 'type': 'paver', 'dimensions': '8x4x2 inches', 'price': 450, 'cost': 280},
            {'name': 'Decorative Paver', 'type': 'paver', 'dimensions': '12x6x2 inches', 'price': 800, 'cost': 500},
            {'name': 'Hollow Block', 'type': 'block', 'dimensions': '16x8x6 inches', 'price': 1200, 'cost': 750},
            {'name': 'Solid Block', 'type': 'block', 'dimensions': '16x8x8 inches', 'price': 1500, 'cost': 950},
        ]
        
        for data in product_data:
            product, created = Product.objects.get_or_create(
                name=data['name'],
                defaults={
                    'product_type': data['type'],
                    'dimensions': data['dimensions'],
                    'unit_price': Decimal(data['price']),
                    'production_cost': Decimal(data['cost']),
                    'weight_kg': Decimal('2.5'),
                    'is_active': True
                }
            )
            products.append(product)
            if created:
                self.stdout.write(f'  ✓ Product: {product.name}')
        
        # Create raw materials
        materials = []
        material_data = [
            {'name': 'Cement', 'stock': 500, 'min': 100, 'cost': 35000, 'unit': 'bags'},
            {'name': 'Sand', 'stock': 50, 'min': 10, 'cost': 80000, 'unit': 'tons'},
            {'name': 'Aggregate', 'stock': 30, 'min': 5, 'cost': 120000, 'unit': 'tons'},
            {'name': 'Water', 'stock': 5000, 'min': 1000, 'cost': 50, 'unit': 'liters'},
            {'name': 'Colorant (Red)', 'stock': 20, 'min': 5, 'cost': 15000, 'unit': 'kg'},
            {'name': 'Colorant (Yellow)', 'stock': 15, 'min': 5, 'cost': 15000, 'unit': 'kg'},
        ]
        
        for data in material_data:
            material, created = RawMaterial.objects.get_or_create(
                name=data['name'],
                defaults={
                    'current_stock': Decimal(data['stock']),
                    'minimum_stock': Decimal(data['min']),
                    'unit_cost': Decimal(data['cost']),
                    'unit': data['unit'],
                    'supplier_name': 'Uganda Cement Suppliers Ltd',
                    'supplier_contact': '0700123456'
                }
            )
            materials.append(material)
            if created:
                self.stdout.write(f'  ✓ Material: {material.name}')
        
        # Create production batches
        supervisor = users.get('supervisor') or users.get('admin')
        for i in range(10):
            product = random.choice(products)
            status = random.choice(['completed', 'in_progress', 'curing'])
            batch, created = ProductionBatch.objects.get_or_create(
                batch_number=f'BATCH-2024-{str(i+1).zfill(3)}',
                defaults={
                    'product': product,
                    'quantity_planned': random.randint(500, 2000),
                    'quantity_produced': random.randint(450, 1900) if status == 'completed' else 0,
                    'quantity_defective': random.randint(0, 50) if status == 'completed' else 0,
                    'production_date': timezone.now().date() - timedelta(days=random.randint(1, 30)),
                    'completion_date': timezone.now().date() if status == 'completed' else None,
                    'status': status,
                    'supervisor': supervisor,
                    'notes': f'Sample batch for {product.name}'
                }
            )
            if created:
                self.stdout.write(f'  ✓ Batch: {batch.batch_number}')
        
        return products, materials

    def create_sales_data(self, users, products):
        """Create customers, quotations, and sales"""
        self.stdout.write('Creating sales data...')
        
        from sales.models import Customer, Quotation, QuotationItem, Sale, SaleItem
        
        # Create customers
        customers = []
        customer_data = [
            {'name': 'ABC Construction Ltd', 'type': 'company', 'phone': '0700123456', 'email': 'abc@construction.ug'},
            {'name': 'XYZ Builders', 'type': 'contractor', 'phone': '0750234567', 'email': 'xyz@builders.ug'},
            {'name': 'John Doe', 'type': 'individual', 'phone': '0780345678', 'email': 'john@email.com'},
            {'name': 'Kampala Housing Project', 'type': 'company', 'phone': '0770456789', 'email': 'info@kla-housing.ug'},
            {'name': 'Sarah Nakato', 'type': 'individual', 'phone': '0760567890', 'email': 'sarah@email.com'},
            {'name': 'Prime Contractors', 'type': 'contractor', 'phone': '0740678901', 'email': 'prime@contractors.ug'},
        ]
        
        for data in customer_data:
            customer, created = Customer.objects.get_or_create(
                name=data['name'],
                defaults={
                    'customer_type': data['type'],
                    'phone': data['phone'],
                    'email': data['email'],
                    'address': 'Kampala, Uganda',
                    'tin_number': f'1000{random.randint(100000, 999999)}',
                    'is_active': True
                }
            )
            customers.append(customer)
            if created:
                self.stdout.write(f'  ✓ Customer: {customer.name}')
        
        # Create quotations
        sales_user = users.get('sales') or users.get('admin')
        for i in range(5):
            customer = random.choice(customers)
            quotation, created = Quotation.objects.get_or_create(
                quotation_number=f'QUO-2024-{str(i+1).zfill(3)}',
                defaults={
                    'customer': customer,
                    'quotation_date': timezone.now().date() - timedelta(days=random.randint(5, 20)),
                    'valid_until': timezone.now().date() + timedelta(days=30),
                    'status': random.choice(['sent', 'accepted', 'draft']),
                    'created_by': sales_user,
                    'subtotal': Decimal('0'),
                    'tax_amount': Decimal('0'),
                    'total_amount': Decimal('0'),
                    'notes': f'Quotation for {customer.name}'
                }
            )
            
            if created:
                # Add quotation items
                subtotal = Decimal('0')
                for _ in range(random.randint(1, 3)):
                    product = random.choice(products)
                    quantity = random.randint(100, 1000)
                    unit_price = product.unit_price
                    total = quantity * unit_price
                    
                    QuotationItem.objects.create(
                        quotation=quotation,
                        product=product,
                        quantity=quantity,
                        unit_price=unit_price,
                        total_price=total
                    )
                    subtotal += total
                
                tax = subtotal * Decimal('0.18')
                quotation.subtotal = subtotal
                quotation.tax_amount = tax
                quotation.total_amount = subtotal + tax
                quotation.save()
                self.stdout.write(f'  ✓ Quotation: {quotation.quotation_number}')
        
        # Create sales
        for i in range(8):
            customer = random.choice(customers)
            sale, created = Sale.objects.get_or_create(
                sale_number=f'SALE-2024-{str(i+1).zfill(3)}',
                defaults={
                    'customer': customer,
                    'sale_date': timezone.now().date() - timedelta(days=random.randint(1, 15)),
                    'delivery_date': timezone.now().date() + timedelta(days=random.randint(1, 7)),
                    'delivery_address': customer.address or 'Kampala, Uganda',
                    'status': random.choice(['confirmed', 'delivered', 'pending']),
                    'created_by': sales_user,
                    'subtotal': Decimal('0'),
                    'tax_amount': Decimal('0'),
                    'total_amount': Decimal('0'),
                    'notes': f'Sale to {customer.name}'
                }
            )
            
            if created:
                # Add sale items
                subtotal = Decimal('0')
                for _ in range(random.randint(1, 4)):
                    product = random.choice(products)
                    quantity = random.randint(50, 500)
                    unit_price = product.unit_price
                    total = quantity * unit_price
                    
                    SaleItem.objects.create(
                        sale=sale,
                        product=product,
                        quantity=quantity,
                        unit_price=unit_price,
                        discount_percent=Decimal('0'),
                        total_price=total
                    )
                    subtotal += total
                
                tax = subtotal * Decimal('0.18')
                sale.subtotal = subtotal
                sale.tax_amount = tax
                sale.total_amount = subtotal + tax
                sale.save()
                self.stdout.write(f'  ✓ Sale: {sale.sale_number}')
        
        return customers

    def create_inventory_data(self, products, users):
        """Create stock and movement records"""
        self.stdout.write('Creating inventory data...')
        
        from inventory.models import Stock, StockMovement
        
        # Create stock records
        for product in products:
            stock, created = Stock.objects.get_or_create(
                product=product,
                defaults={
                    'quantity': random.randint(500, 5000),
                    'minimum_level': 100,
                    'location': 'Main Warehouse'
                }
            )
            if created:
                self.stdout.write(f'  ✓ Stock: {product.name}')
        
        # Create stock movements
        user = users.get('admin')
        for product in products[:3]:
            for i in range(3):
                StockMovement.objects.create(
                    product=product,
                    movement_type=random.choice(['production', 'sale', 'adjustment']),
                    quantity=random.randint(50, 200),
                    reference_number=f'MOV-{random.randint(1000, 9999)}',
                    notes=f'Sample movement for {product.name}',
                    recorded_by=user
                )
        self.stdout.write('  ✓ Stock movements created')

    def create_billing_data(self, users):
        """Create invoices and payments"""
        self.stdout.write('Creating billing data...')
        
        from billing.models import Invoice, Payment, TaxReport
        from sales.models import Sale
        
        # Create invoices for sales
        sales = Sale.objects.all()[:5]
        for i, sale in enumerate(sales):
            invoice, created = Invoice.objects.get_or_create(
                invoice_number=f'INV-2024-{str(i+1).zfill(3)}',
                defaults={
                    'sale': sale,
                    'invoice_date': sale.sale_date,
                    'due_date': sale.sale_date + timedelta(days=30),
                    'subtotal': sale.subtotal,
                    'tax_amount': sale.tax_amount,
                    'total_amount': sale.total_amount,
                    'amount_paid': Decimal('0'),
                    'status': 'sent'
                }
            )
            
            if created:
                # Create payment for some invoices
                if random.choice([True, False]):
                    payment_amount = invoice.total_amount if random.choice([True, False]) else invoice.total_amount / 2
                    Payment.objects.create(
                        invoice=invoice,
                        payment_number=f'PAY-2024-{str(i+1).zfill(3)}',
                        payment_date=invoice.invoice_date + timedelta(days=random.randint(1, 15)),
                        amount=payment_amount,
                        payment_method=random.choice(['cash', 'bank_transfer', 'mobile_money']),
                        received_by=users.get('admin')
                    )
                    invoice.amount_paid = payment_amount
                    invoice.status = 'paid' if payment_amount >= invoice.total_amount else 'partially_paid'
                    invoice.save()
                
                self.stdout.write(f'  ✓ Invoice: {invoice.invoice_number}')
        
        # Create tax report
        TaxReport.objects.get_or_create(
            report_number='TAX-2024-001',
            defaults={
                'period_start': timezone.now().date().replace(day=1),
                'period_end': timezone.now().date(),
                'total_sales': Decimal('5000000'),
                'taxable_amount': Decimal('5000000'),
                'tax_collected': Decimal('900000'),
                'generated_by': users.get('admin'),
                'notes': 'Monthly tax report for November 2024'
            }
        )
        self.stdout.write('  ✓ Tax report created')

    def create_budget_data(self, users):
        """Create budgets and expenses"""
        self.stdout.write('Creating budget data...')
        
        from budget.models import BudgetCategory, Budget, Expense
        
        # Create budget categories
        categories = []
        category_names = ['Raw Materials', 'Utilities', 'Salaries', 'Transport', 'Maintenance', 'Marketing']
        
        for name in category_names:
            category, created = BudgetCategory.objects.get_or_create(
                name=name,
                defaults={'description': f'{name} expenses'}
            )
            categories.append(category)
            if created:
                self.stdout.write(f'  ✓ Category: {category.name}')
        
        # Create budgets
        for i, category in enumerate(categories):
            budget, created = Budget.objects.get_or_create(
                name=f'{category.name} Budget 2024',
                defaults={
                    'category': category,
                    'period_type': 'monthly',
                    'start_date': timezone.now().date().replace(day=1),
                    'end_date': (timezone.now().date().replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1),
                    'allocated_amount': Decimal(random.randint(1000000, 5000000)),
                    'spent_amount': Decimal('0'),
                    'created_by': users.get('admin')
                }
            )
            if created:
                self.stdout.write(f'  ✓ Budget: {budget.name}')
        
        # Create expenses
        for i in range(15):
            category = random.choice(categories)
            budget = Budget.objects.filter(category=category).first()
            status = random.choice(['paid', 'approved', 'pending'])
            
            expense, created = Expense.objects.get_or_create(
                expense_number=f'EXP-2024-{str(i+1).zfill(3)}',
                defaults={
                    'category': category,
                    'budget': budget,
                    'expense_date': timezone.now().date() - timedelta(days=random.randint(1, 20)),
                    'expense_type': random.choice(['raw_materials', 'utilities', 'salaries', 'transport']),
                    'amount': Decimal(random.randint(50000, 500000)),
                    'description': f'Sample expense for {category.name}',
                    'vendor': 'Sample Vendor Ltd',
                    'payment_method': random.choice(['cash', 'bank_transfer', 'mobile_money']) if status == 'paid' else '',
                    'payment_reference': f'REF-{random.randint(1000, 9999)}' if status == 'paid' else '',
                    'status': status,
                    'requested_by': users.get('admin'),
                    'approved_by': users.get('manager') if status in ['approved', 'paid'] else None,
                    'paid_by': users.get('admin') if status == 'paid' else None,
                    'notes': f'Sample expense for testing'
                }
            )
            if created:
                # Note: Budget spent_amount is updated automatically in the Expense model's save method
                self.stdout.write(f'  ✓ Expense: {expense.expense_number}')
