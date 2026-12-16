# Milizan Investments - Bricks & Pavers Production Management System

A comprehensive Django-based management system for Milizan Investments, specializing in bricks and pavers production, sales, inventory management, billing, and tax calculations.

## Features

### 1. **Production Management**
- Product catalog (bricks, pavers, blocks)
- Production batch tracking with status management
- Raw materials inventory management
- Material usage tracking per batch
- Defect rate monitoring
- Production cost analysis

### 2. **Sales Management**
- Customer database (individuals, companies, contractors)
- Sales order processing
- Quotation generation
- Delivery scheduling
- Sales history and analytics

### 3. **Inventory Management**
- Real-time stock tracking
- Low stock alerts
- Stock movements logging
- Stock adjustments with reasons
- Inventory valuation

### 4. **Billing & Finance**
- Automated invoice generation
- Multiple payment methods (cash, bank transfer, mobile money, cheque, card)
- Payment tracking and receipts
- 18% VAT calculation
- Tax report generation
- Overdue invoice tracking

### 5. **User Management**
- Role-based access control
- 8 user roles:
  - Administrator
  - Manager
  - Production Manager
  - Sales Manager
  - Accountant
  - Production Staff
  - Sales Staff
  - Inventory Clerk

## Technology Stack

- **Framework**: Django 4.2.7
- **Database**: SQLite (development) / PostgreSQL (production ready)
- **Frontend**: Bootstrap 5, Bootstrap Icons
- **Styling**: Custom CSS with gradient themes
- **Currency**: Ugandan Shillings (UGX)

## Installation

### Prerequisites
- Python 3.8 or higher
- pip (Python package manager)

### Setup Instructions

1. **Navigate to the project directory**
```bash
cd milizan_system
```

2. **Create a virtual environment**
```bash
python -m venv venv
```

3. **Activate the virtual environment**
- Windows:
```bash
venv\Scripts\activate
```
- Linux/Mac:
```bash
source venv/bin/activate
```

4. **Install dependencies**
```bash
pip install django==4.2.7
```

5. **Run migrations**
```bash
python manage.py makemigrations
python manage.py migrate
```

6. **Create a superuser**
```bash
python manage.py createsuperuser
```

7. **Run the development server**
```bash
python manage.py runserver
```

8. **Access the application**
- Main application: http://127.0.0.1:8000/
- Admin panel: http://127.0.0.1:8000/admin/

## Project Structure

```
milizan_system/
├── accounts/           # User authentication and management
├── production/         # Production management
│   ├── models.py      # Product, ProductionBatch, RawMaterial, MaterialUsage
│   ├── views.py       # Production views
│   └── urls.py        # Production URLs
├── sales/             # Sales management
│   ├── models.py      # Customer, Sale, SaleItem, Quotation, QuotationItem
│   ├── views.py       # Sales views
│   └── urls.py        # Sales URLs
├── inventory/         # Inventory management
│   ├── models.py      # Stock, StockMovement, StockAdjustment
│   ├── views.py       # Inventory views
│   └── urls.py        # Inventory URLs
├── billing/           # Billing and finance
│   ├── models.py      # Invoice, Payment, Receipt, TaxReport
│   ├── views.py       # Billing views
│   └── urls.py        # Billing URLs
├── templates/         # HTML templates
│   ├── base.html      # Base template with navigation
│   ├── dashboard.html # Main dashboard
│   └── accounts/      # Account templates
├── static/            # Static files
│   ├── css/          # Custom stylesheets
│   ├── js/           # JavaScript files
│   └── images/       # Images and logos
└── milizan_system/   # Project settings
    ├── settings.py   # Django settings
    ├── urls.py       # Main URL configuration
    └── views.py      # Dashboard view
```

## Key Models

### Production
- **Product**: Bricks, pavers, and blocks with pricing
- **ProductionBatch**: Production tracking with quantities and status
- **RawMaterial**: Materials inventory (cement, sand, etc.)
- **MaterialUsage**: Track materials used per batch

### Sales
- **Customer**: Customer information and TIN numbers
- **Sale**: Sales orders with items and delivery
- **Quotation**: Price quotations for customers

### Inventory
- **Stock**: Current stock levels per product
- **StockMovement**: All stock in/out movements
- **StockAdjustment**: Stock corrections and adjustments

### Billing
- **Invoice**: Generated from sales with VAT
- **Payment**: Payment records with multiple methods
- **Receipt**: Payment receipts
- **TaxReport**: VAT reports for tax authority

## Tax Calculations

The system automatically calculates 18% VAT on all sales:
- **Subtotal**: Sum of all items
- **Tax Amount**: Subtotal × 18%
- **Total Amount**: Subtotal + Tax Amount

## Default Settings

- **Currency**: UGX (Ugandan Shillings)
- **VAT Rate**: 18%
- **Timezone**: Africa/Kampala
- **Date Format**: DD/MM/YYYY

## User Roles & Permissions

### Administrator
- Full system access
- User management
- System configuration

### Manager
- Access to all modules
- Reports and analytics
- Cannot modify system settings

### Production Manager
- Production module
- Raw materials
- Production reports

### Sales Manager
- Sales module
- Customer management
- Sales reports

### Accountant
- Billing module
- Payment processing
- Tax reports
- Financial reports

### Production Staff
- View production batches
- Record material usage
- Update batch status

### Sales Staff
- Create sales orders
- Process quotations
- Customer interactions

### Inventory Clerk
- Stock management
- Stock adjustments
- Inventory reports

## Admin Panel

Access the Django admin panel at `/admin/` to:
- Manage users and permissions
- View and edit all records
- Generate reports
- Configure system settings

## Color Scheme

The system uses a professional color scheme:
- **Primary**: #1B5E96 (Blue)
- **Secondary**: #2E8B57 (Green)
- **Accent**: #00A86B (Jade)
- **Warning**: #FF8C00 (Orange)
- **Danger**: #dc2626 (Red)

## Security Features

- User authentication required for all pages
- Role-based access control
- CSRF protection
- Password hashing
- Session management

## Future Enhancements

- [ ] PDF invoice generation
- [ ] Email notifications
- [ ] SMS integration for delivery updates
- [ ] Advanced analytics dashboard
- [ ] Mobile app
- [ ] Barcode scanning
- [ ] Multi-warehouse support
- [ ] Integration with accounting software

## Support

For support and inquiries, contact Milizan Investments.

## License

Proprietary - © 2024 Milizan Investments. All rights reserved.

## Version

1.0.0 - Initial Release
