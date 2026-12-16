# Milizan Investments - Quick Setup Guide

## Step-by-Step Installation

### 1. Initial Setup

Open PowerShell/Command Prompt and navigate to the project:

```powershell
cd C:\Users\it.sm\Videos\milizan_system
```

### 2. Install Dependencies

```powershell
pip install -r requirements.txt
```

### 3. Create Database Tables

```powershell
python manage.py makemigrations accounts
python manage.py makemigrations production
python manage.py makemigrations sales
python manage.py makemigrations inventory
python manage.py makemigrations billing
python manage.py migrate
```

### 4. Create Admin User

```powershell
python manage.py createsuperuser
```

Follow the prompts to create your admin account:
- Username: admin
- Email: admin@milizan.com
- Password: (choose a secure password)

### 5. Run the Server

```powershell
python manage.py runserver
```

### 6. Access the System

Open your browser and go to:
- **Main Dashboard**: http://127.0.0.1:8000/
- **Admin Panel**: http://127.0.0.1:8000/admin/

## Initial Configuration

### 1. Login to Admin Panel

Use the superuser credentials you created.

### 2. Add Products

Navigate to **Production > Products** and add your products:
- Standard Brick (9x4x3 inches)
- Paving Block (200x100x60mm)
- Hollow Block (400x200x200mm)

Example Product:
- Name: Standard Red Brick
- Type: Brick
- Dimensions: 9x4x3 inches
- Unit Price: 500 UGX
- Production Cost: 300 UGX

### 3. Add Raw Materials

Navigate to **Production > Raw Materials**:
- Cement (bags)
- Sand (tons)
- Water (liters)
- Pigment (kg)

### 4. Add Customers

Navigate to **Sales > Customers**:
- Add individual customers
- Add company customers
- Add contractor customers

### 5. Create Users

Navigate to **Accounts > Users** and create staff accounts:
- Production Manager
- Sales Staff
- Accountant
- Inventory Clerk

## Sample Data Entry

### Creating a Production Batch

1. Go to **Production > Production Batches**
2. Click "Add Production Batch"
3. Fill in:
   - Batch Number: BATCH-001
   - Product: Standard Red Brick
   - Quantity Planned: 10,000
   - Production Date: Today
   - Status: Planned
   - Supervisor: Select user
4. Save

### Recording a Sale

1. Go to **Sales > Sales**
2. Click "Add Sale"
3. Fill in:
   - Sale Number: SALE-001
   - Customer: Select customer
   - Sale Date: Today
   - Delivery Address: Customer address
   - Status: Pending
4. Add Sale Items:
   - Product: Standard Red Brick
   - Quantity: 5,000
   - Unit Price: 500 UGX
5. Save (totals calculate automatically)

### Creating an Invoice

1. Go to **Billing > Invoices**
2. Click "Add Invoice"
3. Fill in:
   - Invoice Number: INV-001
   - Sale: Select the sale
   - Invoice Date: Today
   - Due Date: 30 days from today
   - Status: Sent
4. Save (amounts copy from sale)

### Recording a Payment

1. Go to **Billing > Payments**
2. Click "Add Payment"
3. Fill in:
   - Payment Number: PAY-001
   - Invoice: Select invoice
   - Payment Date: Today
   - Amount: Payment amount
   - Payment Method: Cash/Bank Transfer/Mobile Money
   - Reference Number: Transaction ID
4. Save (invoice status updates automatically)

## Common Tasks

### Checking Stock Levels

1. Go to **Inventory > Stock**
2. View current quantities
3. Check low stock alerts (red indicators)

### Generating Tax Reports

1. Go to **Billing > Tax Reports**
2. Click "Generate Tax Report"
3. Select period (start and end dates)
4. System calculates:
   - Total sales
   - Taxable amount
   - Tax collected (18% VAT)

### Adjusting Stock

1. Go to **Inventory > Stock Adjustments**
2. Click "Add Stock Adjustment"
3. Select product
4. Enter quantities before and after
5. Select reason
6. Add notes
7. Save

## Dashboard Overview

The main dashboard shows:
- **Active Products**: Total products in catalog
- **Active Batches**: Production batches in progress
- **Total Customers**: Customer database size
- **Revenue This Month**: Current month sales

Additional metrics:
- Completed batches this month
- Low stock items (alerts)
- Pending invoices
- Recent sales, production, and payments

## Troubleshooting

### Server Won't Start

```powershell
# Check if port 8000 is in use
netstat -ano | findstr :8000

# Use a different port
python manage.py runserver 8080
```

### Database Errors

```powershell
# Reset database (WARNING: Deletes all data)
del db.sqlite3
python manage.py migrate
python manage.py createsuperuser
```

### Static Files Not Loading

```powershell
python manage.py collectstatic
```

## Production Deployment

For production deployment:

1. Update `settings.py`:
   - Set `DEBUG = False`
   - Add your domain to `ALLOWED_HOSTS`
   - Use PostgreSQL database
   - Configure static files serving

2. Use a production server:
   - Gunicorn
   - uWSGI
   - Apache/Nginx

3. Enable HTTPS

4. Set up regular backups

## Support

For technical support:
- Check the README.md file
- Review Django documentation
- Contact system administrator

## Next Steps

1. ✅ Complete initial setup
2. ✅ Add products and materials
3. ✅ Create user accounts
4. ✅ Add customers
5. ✅ Start recording production
6. ✅ Process sales
7. ✅ Generate invoices
8. ✅ Track payments
9. ✅ Monitor inventory
10. ✅ Generate reports

---

**Milizan Investments Management System v1.0**
© 2024 All Rights Reserved
