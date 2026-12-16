"""
Script to create Installation Guide and User Guide documents for Hospital Meal System
"""

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE

def create_installation_guide():
    """Create the Installation Guide document"""
    doc = Document()
    
    # Title
    title = doc.add_heading('Hospital Meal Management System', 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    subtitle = doc.add_heading('Installation Guide', level=1)
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    doc.add_paragraph()
    
    # Table of Contents
    doc.add_heading('Table of Contents', level=1)
    toc_items = [
        '1. Introduction',
        '2. System Requirements',
        '3. Prerequisites Installation',
        '4. Project Setup',
        '5. Database Configuration',
        '6. Environment Configuration',
        '7. Running the Application',
        '8. Troubleshooting',
        '9. Support'
    ]
    for item in toc_items:
        doc.add_paragraph(item)
    
    doc.add_page_break()
    
    # Section 1: Introduction
    doc.add_heading('1. Introduction', level=1)
    doc.add_paragraph(
        'The Hospital Meal Management System is a Django-based web application designed to '
        'streamline meal ordering, food stock management, and meal distribution in hospital settings. '
        'This document provides step-by-step instructions for installing and configuring the system on Windows.'
    )
    
    # Section 2: System Requirements
    doc.add_heading('2. System Requirements', level=1)
    
    doc.add_heading('2.1 Hardware Requirements', level=2)
    hardware_reqs = [
        ('RAM', 'Minimum 4GB, Recommended 8GB'),
        ('Storage', 'Minimum 20GB free space'),
        ('Processor', 'Modern multi-core processor'),
        ('Network', 'Network connection for accessing the system')
    ]
    table = doc.add_table(rows=1, cols=2)
    table.style = 'Table Grid'
    hdr_cells = table.rows[0].cells
    hdr_cells[0].text = 'Component'
    hdr_cells[1].text = 'Requirement'
    for component, requirement in hardware_reqs:
        row_cells = table.add_row().cells
        row_cells[0].text = component
        row_cells[1].text = requirement
    
    doc.add_paragraph()
    
    doc.add_heading('2.2 Software Requirements', level=2)
    software_reqs = [
        ('Operating System', 'Windows 10 or Windows 11'),
        ('Python', 'Version 3.9 or higher'),
        ('Database', 'SQLite3 (included with Python)'),
        ('Browser', 'Google Chrome, Microsoft Edge, or Firefox (latest version)'),
        ('Additional', 'Git (optional), Pip (included with Python)')
    ]
    table = doc.add_table(rows=1, cols=2)
    table.style = 'Table Grid'
    hdr_cells = table.rows[0].cells
    hdr_cells[0].text = 'Component'
    hdr_cells[1].text = 'Requirement'
    for component, requirement in software_reqs:
        row_cells = table.add_row().cells
        row_cells[0].text = component
        row_cells[1].text = requirement
    
    doc.add_paragraph()
    
    # Section 3: Prerequisites Installation
    doc.add_heading('3. Prerequisites Installation', level=1)
    
    doc.add_heading('3.1 Install Python', level=2)
    doc.add_paragraph('1. Download Python 3.9 or higher from https://www.python.org/downloads/')
    doc.add_paragraph('2. Run the installer')
    doc.add_paragraph('3. IMPORTANT: Check the box "Add Python to PATH" during installation')
    doc.add_paragraph('4. Click "Install Now"')
    doc.add_paragraph('5. Wait for installation to complete')
    doc.add_paragraph()
    doc.add_paragraph('Verify installation by opening Command Prompt and running:')
    doc.add_paragraph('    python --version', style='No Spacing')
    
    doc.add_heading('3.2 Install Git (Optional)', level=2)
    doc.add_paragraph('If you need to clone the repository from a Git server:')
    doc.add_paragraph('1. Download Git from https://git-scm.com/download/win')
    doc.add_paragraph('2. Run the installer with default settings')
    doc.add_paragraph('3. Verify by running: git --version')
    
    # Section 4: Project Setup
    doc.add_heading('4. Project Setup', level=1)
    
    doc.add_heading('4.1 Get the Project Files', level=2)
    doc.add_paragraph('Option A - Copy from provided folder:')
    doc.add_paragraph('    Copy the hospital_meal_system folder to your desired location (e.g., C:\\hospital_meal_system)', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('Option B - Clone from repository (if using Git):')
    doc.add_paragraph('    git clone <repository-url>', style='No Spacing')
    doc.add_paragraph('    cd hospital_meal_system', style='No Spacing')
    
    doc.add_heading('4.2 Create Virtual Environment', level=2)
    doc.add_paragraph('Open Command Prompt and navigate to the project folder:')
    doc.add_paragraph('    cd C:\\hospital_meal_system', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('Create the virtual environment:')
    doc.add_paragraph('    python -m venv venv', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('Activate the virtual environment:')
    doc.add_paragraph('    venv\\Scripts\\activate', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('You should see (venv) at the beginning of your command prompt.')
    
    doc.add_heading('4.3 Install Dependencies', level=2)
    doc.add_paragraph('With the virtual environment activated, run:')
    doc.add_paragraph('    pip install -r requirements.txt', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('Wait for all packages to install. This may take a few minutes.')
    
    # Section 5: Database Configuration
    doc.add_heading('5. Database Configuration', level=1)
    
    doc.add_heading('5.1 SQLite3 Database', level=2)
    doc.add_paragraph(
        'This system uses SQLite3 as the database. SQLite3 is included with Python and requires '
        'no additional installation or configuration. The database file (db.sqlite3) will be '
        'created automatically in the project folder.'
    )
    
    doc.add_heading('5.2 Apply Database Migrations', level=2)
    doc.add_paragraph('Run the following commands to set up the database:')
    doc.add_paragraph('    python manage.py makemigrations', style='No Spacing')
    doc.add_paragraph('    python manage.py migrate', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('This will create all necessary database tables.')
    
    doc.add_heading('5.3 Create Administrator Account', level=2)
    doc.add_paragraph('Create a superuser account to access the admin panel:')
    doc.add_paragraph('    python manage.py createsuperuser', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('You will be prompted to enter:')
    doc.add_paragraph('• Username (e.g., admin)')
    doc.add_paragraph('• Email address')
    doc.add_paragraph('• Password (enter twice to confirm)')
    
    # Section 6: Environment Configuration
    doc.add_heading('6. Environment Configuration', level=1)
    
    doc.add_heading('6.1 Environment File (Optional)', level=2)
    doc.add_paragraph('For additional security, you can create a .env file in the project root:')
    doc.add_paragraph()
    doc.add_paragraph('    SECRET_KEY=your-secret-key-here', style='No Spacing')
    doc.add_paragraph('    DEBUG=True', style='No Spacing')
    doc.add_paragraph('    ALLOWED_HOSTS=localhost,127.0.0.1', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('Note: For development/testing, the default settings will work without a .env file.')
    
    doc.add_heading('6.2 Collect Static Files', level=2)
    doc.add_paragraph('Run this command to collect static files:')
    doc.add_paragraph('    python manage.py collectstatic', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('Type "yes" when prompted.')
    
    # Section 7: Running the Application
    doc.add_heading('7. Running the Application', level=1)
    
    doc.add_heading('7.1 Start the Server', level=2)
    doc.add_paragraph('Make sure your virtual environment is activated, then run:')
    doc.add_paragraph('    python manage.py runserver', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('You should see output similar to:')
    doc.add_paragraph('    Starting development server at http://127.0.0.1:8000/', style='No Spacing')
    
    doc.add_heading('7.2 Access the Application', level=2)
    doc.add_paragraph('Open your web browser and go to:')
    doc.add_paragraph('    http://localhost:8000', style='No Spacing')
    doc.add_paragraph()
    doc.add_paragraph('To access the admin panel:')
    doc.add_paragraph('    http://localhost:8000/admin', style='No Spacing')
    
    doc.add_heading('7.3 Creating User Accounts', level=2)
    doc.add_paragraph('Log into the admin panel and create user accounts with appropriate roles:')
    doc.add_paragraph('• Nurse - For ward nurses to create meal requests')
    doc.add_paragraph('• Kitchen - For kitchen staff to confirm and prepare meals')
    doc.add_paragraph('• Logistics - For logistics staff to manage distribution')
    doc.add_paragraph('• HOD - For department heads to approve requisitions')
    doc.add_paragraph('• Admin - For system administrators')
    
    doc.add_heading('7.4 Stopping the Server', level=2)
    doc.add_paragraph('To stop the server, press Ctrl+C in the Command Prompt window.')
    
    doc.add_heading('7.5 Running the Server Again', level=2)
    doc.add_paragraph('Each time you want to run the server:')
    doc.add_paragraph('1. Open Command Prompt')
    doc.add_paragraph('2. Navigate to project folder: cd C:\\hospital_meal_system')
    doc.add_paragraph('3. Activate virtual environment: venv\\Scripts\\activate')
    doc.add_paragraph('4. Start server: python manage.py runserver')
    
    # Section 8: Troubleshooting
    doc.add_heading('8. Troubleshooting', level=1)
    
    issues = [
        ('Python not recognized', 'Reinstall Python and ensure "Add Python to PATH" is checked during installation.'),
        ('pip not found', 'Run: python -m ensurepip --upgrade'),
        ('Module not found errors', 'Ensure virtual environment is activated. Run: pip install -r requirements.txt'),
        ('Database errors', 'Delete db.sqlite3 file and run migrations again: python manage.py migrate'),
        ('Port already in use', 'Use a different port: python manage.py runserver 8080'),
        ('Static files not loading', 'Run: python manage.py collectstatic'),
        ('Permission denied', 'Run Command Prompt as Administrator')
    ]
    
    table = doc.add_table(rows=1, cols=2)
    table.style = 'Table Grid'
    hdr_cells = table.rows[0].cells
    hdr_cells[0].text = 'Issue'
    hdr_cells[1].text = 'Solution'
    for issue, solution in issues:
        row_cells = table.add_row().cells
        row_cells[0].text = issue
        row_cells[1].text = solution
    
    # Section 9: Support
    doc.add_heading('9. Support', level=1)
    doc.add_paragraph('For technical support and assistance:')
    doc.add_paragraph('• Contact your IT department')
    doc.add_paragraph('• Email: support@hospital-meal-system.com')
    doc.add_paragraph('• Refer to the included documentation files')
    
    doc.add_paragraph()
    doc.add_paragraph()
    p = doc.add_paragraph('Version: 1.0.0')
    p = doc.add_paragraph('Last Updated: January 2026')
    p = doc.add_paragraph('Platform: Windows 10/11 with SQLite3')
    
    # Save document
    doc.save('c:/Users/it.sm/Desktop/hospital_meal_system/docs/HMS_Installation_Guide.docx')
    print("Installation Guide created successfully!")


def create_user_guide():
    """Create the User Guide document"""
    doc = Document()
    
    # Title
    title = doc.add_heading('Hospital Meal Management System', 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    subtitle = doc.add_heading('User Guide', level=1)
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    doc.add_paragraph()
    
    # Table of Contents
    doc.add_heading('Table of Contents', level=1)
    toc_items = [
        '1. Introduction and System Aims',
        '2. Problem Statement',
        '3. System Benefits',
        '4. User Roles and Permissions',
        '5. Getting Started',
        '6. Main Features',
        '7. Meal Request Management',
        '8. Food Stock Management',
        '9. Reports and Analytics',
        '10. Best Practices',
        '11. Troubleshooting',
        '12. Support'
    ]
    for item in toc_items:
        doc.add_paragraph(item)
    
    doc.add_page_break()
    
    # Section 1: Introduction and System Aims
    doc.add_heading('1. Introduction and System Aims', level=1)
    
    doc.add_heading('1.1 About the System', level=2)
    doc.add_paragraph(
        'The Hospital Meal Management System is a comprehensive digital solution designed to '
        'revolutionize how hospitals manage meal ordering, food stock requisitions, and meal '
        'distribution. This web-based application replaces traditional paper-based processes '
        'with an efficient, streamlined digital workflow.'
    )
    
    doc.add_heading('1.2 System Aims', level=2)
    doc.add_paragraph('The primary aims of this system are:')
    doc.add_paragraph('• Eliminate paper-based meal request processes')
    doc.add_paragraph('• Reduce time spent on administrative tasks')
    doc.add_paragraph('• Improve communication between wards and kitchen')
    doc.add_paragraph('• Ensure accurate meal delivery to patients')
    doc.add_paragraph('• Provide real-time tracking of meal requests')
    doc.add_paragraph('• Enable efficient food stock management')
    doc.add_paragraph('• Generate comprehensive reports for planning and analysis')
    
    # Section 2: Problem Statement
    doc.add_heading('2. Problem Statement', level=1)
    
    doc.add_heading('2.1 Challenges with Paper-Based Systems', level=2)
    doc.add_paragraph(
        'Traditional hospital meal management relies heavily on paper forms and manual processes, '
        'which creates several significant challenges:'
    )
    
    problems = [
        ('Excessive Paper Usage', 'Hospitals generate thousands of paper meal request forms daily, leading to high costs and environmental impact.'),
        ('Time-Consuming Processes', 'Physical papers must be transported from wards to kitchen, causing delays of 30-60 minutes per request cycle.'),
        ('Risk of Lost Documents', 'Paper forms can be misplaced, damaged, or lost during transit, resulting in missed meals for patients.'),
        ('Communication Delays', 'Changes to meal requests require new paper forms and additional transit time.'),
        ('Difficult Tracking', 'Tracking the status of meal requests is nearly impossible with paper systems.'),
        ('Inefficient Reporting', 'Generating reports requires manual data compilation from stacks of paper forms.'),
        ('Storage Issues', 'Archived paper records require significant physical storage space.')
    ]
    
    table = doc.add_table(rows=1, cols=2)
    table.style = 'Table Grid'
    hdr_cells = table.rows[0].cells
    hdr_cells[0].text = 'Problem'
    hdr_cells[1].text = 'Impact'
    for problem, impact in problems:
        row_cells = table.add_row().cells
        row_cells[0].text = problem
        row_cells[1].text = impact
    
    doc.add_paragraph()
    
    doc.add_heading('2.2 The Need for Digital Transformation', level=2)
    doc.add_paragraph(
        'The Hospital Meal Management System addresses these challenges by providing a fully '
        'digital platform that eliminates paper usage and dramatically reduces the time required '
        'to process meal requests from wards to kitchen and back.'
    )
    
    # Section 3: System Benefits
    doc.add_heading('3. System Benefits', level=1)
    
    doc.add_heading('3.1 Reduced Paper Usage', level=2)
    doc.add_paragraph('• Eliminates 100% of paper meal request forms')
    doc.add_paragraph('• Digital storage replaces physical filing cabinets')
    doc.add_paragraph('• Environmental sustainability through paperless operations')
    doc.add_paragraph('• Cost savings on paper, printing, and storage')
    
    doc.add_heading('3.2 Time Savings', level=2)
    doc.add_paragraph('• Instant transmission of meal requests from ward to kitchen')
    doc.add_paragraph('• Real-time status updates eliminate follow-up calls')
    doc.add_paragraph('• Automated notifications reduce manual communication')
    doc.add_paragraph('• Reports generated in seconds instead of hours')
    doc.add_paragraph('• Estimated time savings: 2-3 hours per ward per day')
    
    doc.add_heading('3.3 Improved Accuracy', level=2)
    doc.add_paragraph('• Digital forms prevent illegible handwriting issues')
    doc.add_paragraph('• Validation ensures complete and accurate data')
    doc.add_paragraph('• Audit trail tracks all changes and approvals')
    doc.add_paragraph('• Reduced errors in meal preparation and delivery')
    
    doc.add_heading('3.4 Enhanced Communication', level=2)
    doc.add_paragraph('• Real-time notifications for all stakeholders')
    doc.add_paragraph('• Instant updates when request status changes')
    doc.add_paragraph('• Clear visibility of pending and completed requests')
    doc.add_paragraph('• Direct communication channel between departments')
    
    doc.add_heading('3.5 Better Resource Management', level=2)
    doc.add_paragraph('• Accurate tracking of food stock levels')
    doc.add_paragraph('• Predictive planning based on historical data')
    doc.add_paragraph('• Reduced food waste through better forecasting')
    doc.add_paragraph('• Efficient staff allocation based on workload')
    
    # Section 4: User Roles and Permissions
    doc.add_heading('4. User Roles and Permissions', level=1)
    
    doc.add_heading('4.1 Ward Nurse (NURSE)', level=2)
    doc.add_paragraph('Primary users who create and manage meal requests for patients.')
    doc.add_paragraph('Permissions:')
    doc.add_paragraph('• Create, view, edit, and delete meal requests')
    doc.add_paragraph('• Submit meal requests for confirmation')
    doc.add_paragraph('• Create food requisitions')
    doc.add_paragraph('• View request status and history')
    
    doc.add_heading('4.2 Kitchen Staff (KITCHEN)', level=2)
    doc.add_paragraph('Staff responsible for meal preparation and kitchen operations.')
    doc.add_paragraph('Permissions:')
    doc.add_paragraph('• View all incoming meal requests')
    doc.add_paragraph('• Confirm and finalize meal requests')
    doc.add_paragraph('• Manage kitchen inventory')
    doc.add_paragraph('• Update meal preparation status')
    
    doc.add_heading('4.3 Logistics (LOGISTICS)', level=2)
    doc.add_paragraph('Staff managing meal distribution and inventory planning.')
    doc.add_paragraph('Permissions:')
    doc.add_paragraph('• View all meal requests across wards')
    doc.add_paragraph('• Generate distribution reports')
    doc.add_paragraph('• Plan inventory requirements')
    doc.add_paragraph('• Coordinate meal delivery')
    
    doc.add_heading('4.4 Head of Department (HOD)', level=2)
    doc.add_paragraph('Department managers with approval authority.')
    doc.add_paragraph('Permissions:')
    doc.add_paragraph('• Approve food requisitions')
    doc.add_paragraph('• View department meal requests')
    doc.add_paragraph('• Access department reports')
    doc.add_paragraph('• Manage department staff')
    
    doc.add_heading('4.5 Administrator (ADMIN)', level=2)
    doc.add_paragraph('System administrators with full access.')
    doc.add_paragraph('Permissions:')
    doc.add_paragraph('• Manage all users and roles')
    doc.add_paragraph('• Configure departments and wards')
    doc.add_paragraph('• Access all system reports')
    doc.add_paragraph('• System configuration and maintenance')
    
    # Section 5: Getting Started
    doc.add_heading('5. Getting Started', level=1)
    
    doc.add_heading('5.1 Logging In', level=2)
    doc.add_paragraph('1. Open your web browser and navigate to the system URL')
    doc.add_paragraph('2. Enter your username and password')
    doc.add_paragraph('3. Click the "Login" button')
    doc.add_paragraph('4. You will be directed to your role-specific dashboard')
    
    doc.add_heading('5.2 First-Time Setup', level=2)
    doc.add_paragraph('1. Change your default password immediately')
    doc.add_paragraph('2. Update your personal profile information')
    doc.add_paragraph('3. Set your notification preferences')
    doc.add_paragraph('4. Familiarize yourself with the dashboard layout')
    
    doc.add_heading('5.3 Navigation', level=2)
    doc.add_paragraph('• Top Menu: Access main system sections')
    doc.add_paragraph('• Sidebar: Quick navigation and user profile')
    doc.add_paragraph('• Dashboard: Overview of pending tasks and notifications')
    doc.add_paragraph('• Notification Bell: View real-time alerts')
    
    # Section 6: Main Features
    doc.add_heading('6. Main Features', level=1)
    
    doc.add_heading('6.1 Dashboard', level=2)
    doc.add_paragraph('The dashboard provides a quick overview of:')
    doc.add_paragraph('• Recent meal requests and their status')
    doc.add_paragraph('• Pending approvals requiring action')
    doc.add_paragraph('• Stock level alerts')
    doc.add_paragraph('• System notifications')
    doc.add_paragraph('• Quick access buttons for common tasks')
    
    doc.add_heading('6.2 Real-Time Notifications', level=2)
    doc.add_paragraph('The system provides instant notifications for:')
    doc.add_paragraph('• New meal request submissions')
    doc.add_paragraph('• Request status changes (confirmed, finalized, completed)')
    doc.add_paragraph('• Low stock alerts')
    doc.add_paragraph('• Approval requests')
    doc.add_paragraph('• System announcements')
    
    # Section 7: Meal Request Management
    doc.add_heading('7. Meal Request Management', level=1)
    
    doc.add_heading('7.1 Creating a New Meal Request', level=2)
    doc.add_paragraph('1. Navigate to "Meal Requests" → "New Request"')
    doc.add_paragraph('2. Select the ward and patient information')
    doc.add_paragraph('3. Choose meal type: Breakfast, Lunch, Dinner, or Snack')
    doc.add_paragraph('4. Specify dietary requirements:')
    doc.add_paragraph('   • Normal diet')
    doc.add_paragraph('   • Low salt diet')
    doc.add_paragraph('   • High protein diet')
    doc.add_paragraph('   • Liquid diet')
    doc.add_paragraph('   • Children\'s meals')
    doc.add_paragraph('   • Special diet requirements')
    doc.add_paragraph('5. Enter quantities for each category')
    doc.add_paragraph('6. Add any special instructions')
    doc.add_paragraph('7. Review and submit the request')
    
    doc.add_heading('7.2 Meal Request Status Flow', level=2)
    doc.add_paragraph('Requests progress through the following statuses:')
    doc.add_paragraph('• SUBMITTED: Request created by nurse, awaiting kitchen confirmation')
    doc.add_paragraph('• CONFIRMED: Kitchen has acknowledged the request')
    doc.add_paragraph('• FINALIZED: Meal preparation is complete')
    doc.add_paragraph('• COMPLETED: Meal has been delivered and served')
    doc.add_paragraph('• CANCELLED: Request was cancelled')
    
    doc.add_heading('7.3 Viewing and Tracking Requests', level=2)
    doc.add_paragraph('• My Requests: View your personal meal request history')
    doc.add_paragraph('• Ward Requests: View all requests from your ward')
    doc.add_paragraph('• All Requests: System-wide view (based on permissions)')
    doc.add_paragraph('• Use filters to search by date, status, or meal type')
    
    # Section 8: Food Stock Management
    doc.add_heading('8. Food Stock Management', level=1)
    
    doc.add_heading('8.1 Creating Stock Requisitions', level=2)
    doc.add_paragraph('1. Navigate to "Food Stock" → "New Requisition"')
    doc.add_paragraph('2. Select food items from the inventory list')
    doc.add_paragraph('3. Enter required quantities')
    doc.add_paragraph('4. Specify urgency level')
    doc.add_paragraph('5. Add delivery instructions if needed')
    doc.add_paragraph('6. Submit for HOD approval')
    
    doc.add_heading('8.2 Stock Monitoring', level=2)
    doc.add_paragraph('• Current Stock: View real-time inventory levels')
    doc.add_paragraph('• Low Stock Alerts: Automatic notifications when items are low')
    doc.add_paragraph('• Expiry Tracking: Monitor items approaching expiry')
    doc.add_paragraph('• Usage History: Track consumption patterns')
    
    # Section 9: Reports and Analytics
    doc.add_heading('9. Reports and Analytics', level=1)
    
    doc.add_heading('9.1 Available Reports', level=2)
    doc.add_paragraph('• Meal Count Reports: Daily, weekly, and monthly meal statistics')
    doc.add_paragraph('• Stock Reports: Inventory usage and cost analysis')
    doc.add_paragraph('• Patient Reports: Dietary compliance tracking')
    doc.add_paragraph('• Performance Reports: Kitchen efficiency metrics')
    
    doc.add_heading('9.2 Generating Reports', level=2)
    doc.add_paragraph('1. Navigate to the "Reports" section')
    doc.add_paragraph('2. Select the desired report type')
    doc.add_paragraph('3. Choose date range and filters')
    doc.add_paragraph('4. Click "Generate Report"')
    doc.add_paragraph('5. Export to PDF, Excel, or CSV format')
    
    # Section 10: Best Practices
    doc.add_heading('10. Best Practices', level=1)
    
    doc.add_heading('10.1 For Nurses', level=2)
    doc.add_paragraph('• Submit meal requests at least 2 hours before meal time')
    doc.add_paragraph('• Provide accurate patient dietary information')
    doc.add_paragraph('• Update requests immediately if patient needs change')
    doc.add_paragraph('• Check request status regularly')
    
    doc.add_heading('10.2 For Kitchen Staff', level=2)
    doc.add_paragraph('• Confirm requests promptly upon receipt')
    doc.add_paragraph('• Update status as meals are prepared')
    doc.add_paragraph('• Report stock shortages immediately')
    doc.add_paragraph('• Maintain accurate inventory records')
    
    doc.add_heading('10.3 For All Users', level=2)
    doc.add_paragraph('• Log out when finished using the system')
    doc.add_paragraph('• Keep passwords secure and change regularly')
    doc.add_paragraph('• Report any system issues to IT support')
    doc.add_paragraph('• Attend training sessions when offered')
    
    # Section 11: Troubleshooting
    doc.add_heading('11. Troubleshooting', level=1)
    
    issues = [
        ('Cannot log in', 'Check username/password. Use "Forgot Password" if needed. Contact admin if account is locked.'),
        ('Request not submitting', 'Check all required fields are filled. Verify internet connection. Try refreshing the page.'),
        ('Notifications not appearing', 'Check notification settings. Ensure browser allows notifications. Clear browser cache.'),
        ('Report not generating', 'Check date range is valid. Reduce filter scope. Try during off-peak hours.'),
        ('Page loading slowly', 'Clear browser cache. Check internet connection. Try a different browser.')
    ]
    
    table = doc.add_table(rows=1, cols=2)
    table.style = 'Table Grid'
    hdr_cells = table.rows[0].cells
    hdr_cells[0].text = 'Issue'
    hdr_cells[1].text = 'Solution'
    for issue, solution in issues:
        row_cells = table.add_row().cells
        row_cells[0].text = issue
        row_cells[1].text = solution
    
    # Section 12: Support
    doc.add_heading('12. Support', level=1)
    
    doc.add_heading('12.1 Getting Help', level=2)
    doc.add_paragraph('• Help Desk: Contact your IT department')
    doc.add_paragraph('• Email: support@hospital-meal-system.com')
    doc.add_paragraph('• In-App Help: Click the help icon for contextual guidance')
    
    doc.add_heading('12.2 Training Resources', level=2)
    doc.add_paragraph('• Video tutorials available in the system')
    doc.add_paragraph('• User manuals for each role')
    doc.add_paragraph('• FAQ section for common questions')
    doc.add_paragraph('• Regular training sessions for new features')
    
    doc.add_paragraph()
    doc.add_paragraph()
    p = doc.add_paragraph('Version: 1.0.0')
    p = doc.add_paragraph('Last Updated: January 2026')
    
    # Save document
    doc.save('c:/Users/it.sm/Desktop/hospital_meal_system/docs/HMS_User_Guide.docx')
    print("User Guide created successfully!")


if __name__ == '__main__':
    create_installation_guide()
    create_user_guide()
    print("\nBoth documents have been created in the 'docs' folder!")
