import json
import tempfile
import os
from datetime import datetime, timedelta
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from django.http import HttpResponse
from django.db.models import Sum, Count, Q
from meal_requests.models import (
    MealRequest, MealRequestItem, Department, Ward, MealType, MealCategory,
    get_meal_count_adjustments,
)
from django.contrib.auth.decorators import login_required

def _ensure_temp_directory():
    """Ensure temp directory exists and is accessible for openpyxl operations"""
    # Try multiple temp directory locations
    temp_dirs = [
        tempfile.gettempdir(),
        os.path.expandvars('%TEMP%'),
        'C:\\Windows\\Temp',
        os.path.join(os.path.dirname(__file__), 'temp')
    ]
    
    for temp_dir in temp_dirs:
        try:
            if not os.path.exists(temp_dir):
                os.makedirs(temp_dir, exist_ok=True)
            # Test if directory is writable
            test_file = os.path.join(temp_dir, 'test_write.tmp')
            with open(test_file, 'w') as f:
                f.write('test')
            os.remove(test_file)
            
            # Set environment variables for this session
            os.environ['TMP'] = temp_dir
            os.environ['TEMP'] = temp_dir
            return temp_dir
        except (OSError, IOError, PermissionError):
            continue
    
    # If all else fails, raise an error
    raise RuntimeError("Could not find or create a writable temp directory")

# Initialize temp directory on module load
_ensure_temp_directory()


def _add_count_adjustments(buckets, meal_keys, start_date, end_date, date_filter=None):
    """Fold logistics-recorded daily meal counts into aggregation buckets.

    ``buckets`` maps a meal key to a dict with 'patient', 'copatient', 'staff',
    'donor', 'other' and optionally 'total' entries. ``meal_keys`` is the list
    of valid meal keys used by the caller, matched case-insensitively against
    the adjustment category code. ``date_filter`` optionally restricts which
    adjustment dates apply.
    """
    key_lookup = {str(key).upper(): key for key in meal_keys}

    for (adjustment_date, category_code), extra in get_meal_count_adjustments(start_date, end_date).items():
        if date_filter is not None and not date_filter(adjustment_date):
            continue

        bucket_key = key_lookup.get(category_code)
        if bucket_key is None or bucket_key not in buckets:
            continue

        bucket = buckets[bucket_key]
        bucket['patient'] += extra['patient']
        bucket['copatient'] += extra['copatient']
        bucket['staff'] += extra['staff']
        bucket['donor'] += extra['donor']
        bucket['other'] += extra['other']
        if 'total' in bucket:
            bucket['total'] += (
                extra['patient'] + extra['copatient']
                + extra['staff'] + extra['donor'] + extra['other']
            )


@login_required
def download_meal_count_report(request):
    """Generate the exact Meal Count report with months horizontally across columns"""
    
    # Get year from request or default to current year
    year = request.GET.get('year', datetime.now().year)
    
    try:
        year = int(year)
    except ValueError:
        year = datetime.now().year
    
    # Create workbook - SINGLE SHEET ONLY
    wb = Workbook()
    ws = wb.active
    ws.title = "MEAL COUNT"
    
    # Remove any additional sheets (if they exist)
    for sheet_name in wb.sheetnames[1:]:  # Keep only the first sheet
        wb.remove(wb[sheet_name])
    
    # =========== DEFINE STYLES ===========
    title_font = Font(name='Calibri', size=16, bold=True)
    month_font = Font(name='Calibri', size=14, bold=True)
    header_font = Font(name='Calibri', size=11, bold=True, color="FFFFFF")
    bold_font = Font(name='Calibri', size=11, bold=True)
    
    center_alignment = Alignment(horizontal='center', vertical='center')
    left_alignment = Alignment(horizontal='left', vertical='center')
    int_alignment = Alignment(horizontal='right', vertical='center')  # Right align for integers
    
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    
    header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")  # Dark blue
    subheader_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")  # Light blue
    total_fill = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")  # Light green
    month_header_fill = PatternFill(start_color="B4C6E7", end_color="B4C6E7", fill_type="solid")  # Medium blue
    meal_type_fill = PatternFill(start_color="C6E0B4", end_color="C6E0B4", fill_type="solid")  # Green for meal types
    meal_data_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")  # Yellow for meal data
    
    # =========== DEFINE MONTHS AND COLUMN MAPPING ===========
    months = [
        ('JANUARY', 1), ('FEBRUARY', 2), ('MARCH', 3), ('APRIL', 4),
        ('MAY', 5), ('JUNE', 6), ('JULY', 7), ('AUGUST', 8),
        ('SEPTEMBER', 9), ('OCTOBER', 10), ('NOVEMBER', 11), ('DECEMBER', 12)
    ]
    
    # Define column groups for each month (9 columns per month: A-I for January, K-S for February, etc.)
    month_columns = {}
    current_col = 1  # Start with column A
    
    for month_name, month_num in months:
        # Each month takes 9 columns: A-I, then skip J, then K-S, skip T, etc.
        month_columns[month_num] = {
            'start_col': current_col,
            'day_col': current_col,           # A - Day/Date
            'user_col': current_col + 1,       # B - User (empty)
            'meal_num_col': current_col + 2,   # C - Meal Number
            'patient_col': current_col + 3,    # D - Patient
            'copatient_col': current_col + 4,   # E - Copatient  
            'staff_col': current_col + 5,      # F - Staff
            'donor_col': current_col + 6,      # G - Donor
            'other_col': current_col + 7,      # H - Other
            'tot_ponderato_col': current_col + 8, # I - Tot Ponderato
            'end_col': current_col + 8
        }
        current_col += 10  # Skip 1 column between months (J, T, etc.)
    
    # Fetch meal types from database grouped by category
    meal_categories = MealCategory.objects.filter(is_active=True).order_by('code')
    db_meal_types = []
    for category in meal_categories:
        types_in_category = MealType.objects.filter(category=category, is_active=True).order_by('name')
        for meal_type in types_in_category:
            # Determine weight based on category
            if category.code in ['BREAKFAST', 'SNACK']:
                weight = 0.5
            else:
                weight = 1.0
            db_meal_types.append((meal_type.name.upper(), category.code, weight))
    
    # Sort meal types in logical order: BREAKFAST, LUNCH, SNACK, DINNER, SPECIAL
    # Define the desired order
    desired_order = ['BREAKFAST', 'LUNCH', 'SNACK', 'DINNER', 'SPECIAL']
    
    # Sort db_meal_types according to desired order
    sorted_meal_types = []
    for category_code in desired_order:
        # Find meal types with this category code
        matching_meal_types = [mt for mt in db_meal_types if mt[1] == category_code]
        sorted_meal_types.extend(matching_meal_types)
    
    # Add any remaining meal types not in the desired order
    for meal_type in db_meal_types:
        if meal_type not in sorted_meal_types:
            sorted_meal_types.append(meal_type)
    
    db_meal_types = sorted_meal_types
    
    # Create a mapping from original database keys to category codes for data aggregation
    # This ensures that item.meal_period (which might be '001', '002', etc.) maps to the correct category code
    key_mapping = {}
    for category in meal_categories:
        # Map category name to category code (meal_period returns category.name)
        key_mapping[category.name.upper()] = category.code
        key_mapping[category.code.upper()] = category.code
        types_in_category = MealType.objects.filter(category=category, is_active=True).order_by('name')
        for meal_type in types_in_category:
            # Map the meal type's ID to the category code
            key_mapping[str(meal_type.id)] = category.code
            # Also map by name if needed
            key_mapping[meal_type.name.upper()] = category.code
    
    # Fallback to hardcoded if no meal types in database
    if not db_meal_types:
        db_meal_types = [
            ("BREAKFAST", "BREAKFAST", 0.5),
            ("LUNCH+DINNER", "LUNCH", 1.0),
            ("SNACK", "SNACK", 0.5),
            ("SPECIAL DIET", "SPECIAL", 1.0),
        ]
        key_mapping = {
            'BREAKFAST': 'BREAKFAST',
            'LUNCH': 'LUNCH', 
            'DINNER': 'DINNER',
            'SNACK': 'SNACK',
            'SPECIAL': 'SPECIAL'
        }
    
    # Get data from database for the entire year
    monthly_data = {}
    
    for month_num in range(1, 13):
        # Get all meal requests for this month (excluding rejected)
        month_requests = MealRequest.objects.filter(
            date__year=year,
            date__month=month_num,
        ).exclude(status='REJECTED').prefetch_related(
            'items', 'items__meal_type', 'items__meal_type__category'
        )
        
        # Initialize data structure based on database meal types
        monthly_data[month_num] = {}
        for meal_display, meal_key, weight in db_meal_types:
            monthly_data[month_num][meal_key] = {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0}
        
        # Fallback to hardcoded if no meal types in database
        if not monthly_data[month_num]:
            monthly_data[month_num] = {
                'BREAKFAST': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0},
                'LUNCH': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0},
                'SNACK': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0},
                'DINNER': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0},
                'SPECIAL': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0},
            }
        
        # Aggregate data
        for request in month_requests:
            seen_categories = set()
            for item in request.items.all():
                # Use meal_type instead of meal_period (correct field name)
                meal_type_obj = item.meal_type
                if not meal_type_obj:
                    continue
                
                # Get the category code from the meal type
                category_code = meal_type_obj.category.code if meal_type_obj.category else None
                if not category_code:
                    continue
                
                # Check if category_code exists in our database meal types
                valid_periods = [meal_key for meal_display, meal_key, weight in db_meal_types]
                if category_code not in valid_periods:
                    continue
                
                # Get quantities (cross-tab aware with legacy fallback)
                patient_qty = (
                    (item.normal_diet_qty or 0)
                    + (item.low_diet_qty or 0)
                    + (item.high_diet_qty or 0)
                    + (item.liquid_diet_qty or 0)
                    + item.child4_total()
                    + item.child24_total()
                )
                copatient_qty = item.relatives_total()  # Relatives are copatients
                
                # Check if these fields exist in the model
                staff_qty = getattr(item, 'staff_qty', 0) if hasattr(item, 'staff_qty') else 0
                donor_qty = getattr(item, 'donor_qty', 0) if hasattr(item, 'donor_qty') else 0
                other_qty = getattr(item, 'other_qty', 0) if hasattr(item, 'other_qty') else 0

                # Only count staff/donor/other once per meal category per request
                category_seen = category_code in seen_categories
                sdo_total = 0 if category_seen else (staff_qty + donor_qty + other_qty)
                seen_categories.add(category_code)

                monthly_data[month_num][category_code]['patient'] += patient_qty
                monthly_data[month_num][category_code]['copatient'] += copatient_qty
                if not category_seen:
                    monthly_data[month_num][category_code]['staff'] += staff_qty
                    monthly_data[month_num][category_code]['donor'] += donor_qty
                    monthly_data[month_num][category_code]['other'] += other_qty
                monthly_data[month_num][category_code]['total'] += patient_qty + copatient_qty + sdo_total
        
        # Add logistics-recorded staff / donor / other counts for this month
        month_start = datetime(year, month_num, 1).date()
        if month_num == 12:
            month_end = datetime(year, 12, 31).date()
        else:
            month_end = (datetime(year, month_num + 1, 1) - timedelta(days=1)).date()
        _add_count_adjustments(
            monthly_data[month_num], list(monthly_data[month_num].keys()), month_start, month_end
        )
    
    # =========== BUILD THE HORIZONTAL REPORT ===========
    current_row = 1
    
    # Row 1: MEAL COUNT title with year (spans all columns)
    last_col_letter = get_column_letter(month_columns[12]["end_col"])
    # Set value before merging
    ws.cell(row=current_row, column=1, value=f"MEAL COUNT {year}")
    ws.cell(row=current_row, column=1).font = title_font
    ws.cell(row=current_row, column=1).alignment = center_alignment
    ws.cell(row=current_row, column=1).fill = month_header_fill
    ws.merge_cells(f'A{current_row}:{last_col_letter}{current_row}')
    current_row += 1
    
    # Row 5: MONTH HEADERS - ALL MONTHS HORIZONTALLY
    for month_num, cols in month_columns.items():
        month_name = next(m for m, num in months if num == month_num)
        start_letter = get_column_letter(cols['start_col'])
        end_letter = get_column_letter(cols['end_col'])
        # Set value before merging
        ws.cell(row=current_row, column=cols['start_col'], value=month_name)
        ws.cell(row=current_row, column=cols['start_col']).font = header_font
        ws.cell(row=current_row, column=cols['start_col']).alignment = center_alignment
        ws.cell(row=current_row, column=cols['start_col']).fill = header_fill
        ws.merge_cells(f'{start_letter}{current_row}:{end_letter}{current_row}')
    
    current_row += 1
    
    # Row 6: Column headers for each month
    for month_num, cols in month_columns.items():
        # Empty first column for each month (Day column)
        ws.cell(row=current_row, column=cols['day_col'], value="")
        ws.cell(row=current_row, column=cols['user_col'], value="MEAL TYPE")
        
        # Column headers
        headers = ["MEAL NUM", "PATIENT", "COPATIENT", "STAFF", "DONOR", "OTHER", "TOT PONDERATO"]
        for i, header in enumerate(headers):
            col = cols['meal_num_col'] + i
            ws.cell(row=current_row, column=col, value=header)
            cell = ws.cell(row=current_row, column=col)
            cell.font = header_font
            cell.alignment = center_alignment
            cell.fill = header_fill
            cell.border = thin_border
    
    current_row += 1
    
    # Skip the separate TOTAL rows - totals will be calculated in meal type rows
    
    # =========== MEAL TYPE ROWS ===========
    current_row = 4  # Start at row 4 to fill the gap and eliminate empty cells
    
    meal_types = db_meal_types  # Already fetched above
    
    # Store the starting row for data writing
    meal_type_start_row = current_row
    
    # =========== WRITE MEAL TYPE DATA DIRECTLY ===========
    # Write the actual data instead of using formulas
    for meal_type_display, meal_type_key, weight in meal_types:
        for month_num, cols in month_columns.items():
            # Get data for this meal type from monthly_data
            if meal_type_key in monthly_data[month_num]:
                data = monthly_data[month_num][meal_type_key]
            else:
                # Fallback to zero data if meal type not found
                data = {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0}
            
            # MEAL TYPE column (show meal type name) - GREEN
            meal_type_cell = ws.cell(row=current_row, column=cols['user_col'], value=meal_type_display.upper())
            meal_type_cell.fill = meal_type_fill
            
            # MEAL NUM (total meals) - YELLOW
            total_meals = data['total']
            meal_num_cell = ws.cell(row=current_row, column=cols['meal_num_col'], value=total_meals)
            meal_num_cell.fill = meal_data_fill
            meal_num_cell.alignment = int_alignment
            
            # PATIENT - YELLOW
            patient_cell = ws.cell(row=current_row, column=cols['patient_col'], value=data['patient'])
            patient_cell.fill = meal_data_fill
            patient_cell.alignment = int_alignment
            
            # COPATIENT - YELLOW
            copatient_cell = ws.cell(row=current_row, column=cols['copatient_col'], value=data['copatient'])
            copatient_cell.fill = meal_data_fill
            copatient_cell.alignment = int_alignment
            
            # STAFF - YELLOW
            staff_cell = ws.cell(row=current_row, column=cols['staff_col'], value=data['staff'])
            staff_cell.fill = meal_data_fill
            staff_cell.alignment = int_alignment
            
            # DONOR - YELLOW
            donor_cell = ws.cell(row=current_row, column=cols['donor_col'], value=data['donor'])
            donor_cell.fill = meal_data_fill
            donor_cell.alignment = int_alignment
            
            # OTHER - YELLOW
            other_cell = ws.cell(row=current_row, column=cols['other_col'], value=data['other'])
            other_cell.fill = meal_data_fill
            other_cell.alignment = int_alignment
            
            # TOT PONDERATO - YELLOW (calculate as total / 2)
            ponderato = total_meals / 2
            ponderato_cell = ws.cell(row=current_row, column=cols['tot_ponderato_col'], value=ponderato)
            ponderato_cell.fill = meal_data_fill
            ponderato_cell.alignment = int_alignment
            
            # Apply borders
            for col in range(cols['start_col'], cols['end_col'] + 1):
                cell = ws.cell(row=current_row, column=col)
                cell.border = thin_border
        
        current_row += 1
    
    # =========== TOTAL ROW FOR EACH MONTH ===========
    total_fill = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")  # Light green for totals
    
    for month_num, cols in month_columns.items():
        # TOTAL label - GREEN
        total_label_cell = ws.cell(row=current_row, column=cols['user_col'], value="TOTAL")
        total_label_cell.fill = total_fill
        total_label_cell.font = bold_font
        total_label_cell.border = thin_border
        total_label_cell.alignment = int_alignment
        
        # Calculate totals for this month using database meal types
        total_meal_num = 0
        total_patient = 0
        total_copatient = 0
        total_staff = 0
        total_donor = 0
        total_other = 0
        
        for meal_display, meal_key, weight in db_meal_types:
            if meal_key in monthly_data[month_num]:
                meal_data = monthly_data[month_num][meal_key]
            else:
                # Fallback to zero data if meal type not found
                meal_data = {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0}
            
            total_meal_num += meal_data['total']
            total_patient += meal_data['patient']
            total_copatient += meal_data['copatient']
            total_staff += meal_data['staff']
            total_donor += meal_data['donor']
            total_other += meal_data['other']
        
        # Make totals even numbers
        total_meal_num = total_meal_num + (total_meal_num % 2)
        total_patient = total_patient + (total_patient % 2)
        total_copatient = total_copatient + (total_copatient % 2)
        total_staff = total_staff + (total_staff % 2)
        total_donor = total_donor + (total_donor % 2)
        total_other = total_other + (total_other % 2)
        
        # MEAL NUM total
        ws.cell(row=current_row, column=cols['meal_num_col'], value=total_meal_num)
        ws.cell(row=current_row, column=cols['meal_num_col']).fill = total_fill
        ws.cell(row=current_row, column=cols['meal_num_col']).font = bold_font
        ws.cell(row=current_row, column=cols['meal_num_col']).border = thin_border
        ws.cell(row=current_row, column=cols['meal_num_col']).alignment = int_alignment
        
        # PATIENT total
        ws.cell(row=current_row, column=cols['patient_col'], value=total_patient)
        ws.cell(row=current_row, column=cols['patient_col']).fill = total_fill
        ws.cell(row=current_row, column=cols['patient_col']).font = bold_font
        ws.cell(row=current_row, column=cols['patient_col']).border = thin_border
        ws.cell(row=current_row, column=cols['patient_col']).alignment = int_alignment
        
        # COPATIENT total
        ws.cell(row=current_row, column=cols['copatient_col'], value=total_copatient)
        ws.cell(row=current_row, column=cols['copatient_col']).fill = total_fill
        ws.cell(row=current_row, column=cols['copatient_col']).font = bold_font
        ws.cell(row=current_row, column=cols['copatient_col']).border = thin_border
        ws.cell(row=current_row, column=cols['copatient_col']).alignment = int_alignment
        
        # STAFF total
        ws.cell(row=current_row, column=cols['staff_col'], value=total_staff)
        ws.cell(row=current_row, column=cols['staff_col']).fill = total_fill
        ws.cell(row=current_row, column=cols['staff_col']).font = bold_font
        ws.cell(row=current_row, column=cols['staff_col']).border = thin_border
        ws.cell(row=current_row, column=cols['staff_col']).alignment = int_alignment
        
        # DONOR total
        ws.cell(row=current_row, column=cols['donor_col'], value=total_donor)
        ws.cell(row=current_row, column=cols['donor_col']).fill = total_fill
        ws.cell(row=current_row, column=cols['donor_col']).font = bold_font
        ws.cell(row=current_row, column=cols['donor_col']).border = thin_border
        ws.cell(row=current_row, column=cols['donor_col']).alignment = int_alignment
        
        # OTHER total
        ws.cell(row=current_row, column=cols['other_col'], value=total_other)
        ws.cell(row=current_row, column=cols['other_col']).fill = total_fill
        ws.cell(row=current_row, column=cols['other_col']).font = bold_font
        ws.cell(row=current_row, column=cols['other_col']).border = thin_border
        ws.cell(row=current_row, column=cols['other_col']).alignment = int_alignment
        
        # TOT PONDERATO total (sum formula using total / 2)
        ponderato_total = 0
        for meal_display, meal_key, weight in db_meal_types:
            if meal_key in monthly_data[month_num]:
                meal_data = monthly_data[month_num][meal_key]
                ponderato_total += meal_data['total'] / 2
        ws.cell(row=current_row, column=cols['tot_ponderato_col'], value=ponderato_total)
        ws.cell(row=current_row, column=cols['tot_ponderato_col']).fill = total_fill
        ws.cell(row=current_row, column=cols['tot_ponderato_col']).font = bold_font
        ws.cell(row=current_row, column=cols['tot_ponderato_col']).border = thin_border
        ws.cell(row=current_row, column=cols['tot_ponderato_col']).alignment = int_alignment
        
        # Empty first column (day column)
        ws.cell(row=current_row, column=cols['day_col'], value="")
        ws.cell(row=current_row, column=cols['day_col']).border = thin_border
    
    current_row += 1
    
    # =========== DAILY BREAKDOWN SECTION ===========
    # Get the last column letter for the full width
    last_col_letter = get_column_letter(month_columns[12]["end_col"])
    
    # Set value before merging
    ws.cell(row=current_row, column=1, value="ENTER MEAL NUMBER IN YELLOW CELLS")
    ws.cell(row=current_row, column=1).font = Font(bold=True, italic=True)
    ws.cell(row=current_row, column=1).alignment = center_alignment
    ws.cell(row=current_row, column=1).fill = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")
    ws.merge_cells(f'A{current_row}:{last_col_letter}{current_row}')
    current_row += 2
    
    # Daily breakdown for each month (HORIZONTAL)
    # Store the starting row for daily breakdown to reset for each month
    daily_breakdown_start_row = current_row + 2
    
    for month_name, month_num in months:
        start_col = month_columns[month_num]['start_col']
        end_col = month_columns[month_num]['end_col']
        start_letter = get_column_letter(start_col)
        end_letter = get_column_letter(end_col)
        
        # Reset row position for each month to use same rows
        current_row = daily_breakdown_start_row
        
        # Month header for daily section
        # Set value before merging
        ws.cell(row=current_row, column=start_col, value=f"DAY {month_name}")
        ws.cell(row=current_row, column=start_col).font = bold_font
        ws.cell(row=current_row, column=start_col).alignment = center_alignment
        ws.cell(row=current_row, column=start_col).fill = subheader_fill
        ws.merge_cells(f'{start_letter}{current_row}:{end_letter}{current_row}')
        
        current_row += 1
        
        # Daily headers
        ws.cell(row=current_row, column=start_col, value="DAY")
        ws.cell(row=current_row, column=start_col + 1, value="MEAL TYPE")
        
        headers = ["MEAL NUM", "PATIENT", "COPATIENT", "STAFF", "DONOR", "OTHER", "TOT PONDERATO"]
        for i, header in enumerate(headers):
            col = start_col + 2 + i
            ws.cell(row=current_row, column=col, value=header)
            cell = ws.cell(row=current_row, column=col)
            cell.font = bold_font
            cell.alignment = center_alignment
            cell.fill = subheader_fill
            cell.border = thin_border
            
            # Apply yellow fill to data columns (MEAL NUM, PATIENT, COPATIENT, STAFF, DONOR, OTHER, TOT PONDERATO)
            # Note: Column 0=DAY, 1=MEAL TYPE, 2=MEAL NUM, 3=PATIENT, 4=COPATIENT, 5=STAFF, 6=DONOR, 7=OTHER, 8=TOT PONDERATO
            if i >= 0:  # All data columns get yellow fill
                cell.fill = meal_data_fill
        
        current_row += 1
        
        # Get number of days in this month
        if month_num == 12:
            next_month = 1
            next_year = year + 1
        else:
            next_month = month_num + 1
            next_year = year
        
        days_in_month = (datetime(next_year, next_month, 1) - datetime(year, month_num, 1)).days
        
        # Create rows for each day (DATES GO DOWNWARDS)
        for day in range(1, days_in_month + 1):
            # Date cell (format: DD/MM/YYYY) - this will span multiple rows for meal types
            date_str = f"{day:02d}/{month_num:02d}/{year}"
            start_date_row = current_row
            
            # Get actual data for this day (excluding rejected)
            day_requests = MealRequest.objects.filter(
                date=datetime(year, month_num, day).date(),
            ).exclude(status='REJECTED')
            
            # Calculate meal type breakdown for this day - initialize based on database meal types
            meal_type_totals = {}
            for meal_display, meal_key, weight in db_meal_types:
                meal_type_totals[meal_key] = {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0}
            
            # Fallback to hardcoded if no meal types in database
            if not meal_type_totals:
                meal_type_totals = {
                    'BREAKFAST': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0},
                    'LUNCH': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0},
                    'SNACK': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0},
                    'DINNER': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0},
                    'SPECIAL': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0}
                }
            
            for request in day_requests:
                seen_categories = set()
                for item in request.items.all():
                    # Use meal_type instead of meal_period (correct field name)
                    meal_type_obj = item.meal_type
                    if not meal_type_obj or not meal_type_obj.category:
                        continue

                    category_code = meal_type_obj.category.code
                    if category_code in meal_type_totals:
                        # Patient counts include standard diet counts plus children
                        # (cross-tab aware with legacy fallback)
                        patient_qty = (
                            (item.normal_diet_qty or 0)
                            + (item.low_diet_qty or 0)
                            + (item.high_diet_qty or 0)
                            + (item.liquid_diet_qty or 0)
                            + item.child4_total()
                            + item.child24_total()
                        )
                        # Relatives are considered copatients
                        copatient_qty = item.relatives_total()

                        staff_qty = getattr(item, 'staff_qty', 0) or 0
                        donor_qty = getattr(item, 'donor_qty', 0) or 0
                        other_qty = getattr(item, 'other_qty', 0) or 0

                        # Only count staff/donor/other once per meal category per request
                        category_seen = category_code in seen_categories
                        seen_categories.add(category_code)

                        meal_type_totals[category_code]['patient'] += patient_qty
                        meal_type_totals[category_code]['copatient'] += copatient_qty
                        if not category_seen:
                            meal_type_totals[category_code]['staff'] += staff_qty
                            meal_type_totals[category_code]['donor'] += donor_qty
                            meal_type_totals[category_code]['other'] += other_qty

            # Add logistics-recorded daily meal counts for this day ONLY
            day_date = datetime(year, month_num, day).date()
            adjustments = get_meal_count_adjustments(day_date, day_date)
            for (adjustment_date, category_code), extra in adjustments.items():
                # Only add adjustment if this category exists in our totals AND the date matches
                if category_code in meal_type_totals and adjustment_date == day_date:
                    meal_type_totals[category_code]['patient'] += extra['patient']
                    meal_type_totals[category_code]['copatient'] += extra['copatient']
                    meal_type_totals[category_code]['staff'] += extra['staff']
                    meal_type_totals[category_code]['donor'] += extra['donor']
                    meal_type_totals[category_code]['other'] += extra['other']

            # Build meal_types list from db_meal_types (already fetched above)
            daily_meal_types = []
            for meal_display, meal_key, meal_weight in db_meal_types:
                daily_meal_types.append((meal_key, meal_display, meal_weight))
            
            # Fallback if empty
            if not daily_meal_types:
                daily_meal_types = [
                    ('BREAKFAST', 'BREAKFAST'),
                    ('LUNCH', 'LUNCH'),
                    ('SNACK', 'SNACK'),
                    ('DINNER', 'DINNER'),
                    ('SPECIAL', 'SPECIAL DIET')
                ]
            
            # Write date cell for the first meal type of this day
            if daily_meal_types:
                first_meal_key, first_meal_display, first_weight = daily_meal_types[0]
                ws.cell(row=current_row, column=start_col, value=date_str)
                ws.cell(row=current_row, column=start_col).font = bold_font
                ws.cell(row=current_row, column=start_col).fill = subheader_fill
                ws.cell(row=current_row, column=start_col).border = thin_border
                # Merge date cell for all meal types
                if len(daily_meal_types) > 1:
                    end_row_for_date = current_row + len(daily_meal_types) - 1
                    ws.merge_cells(f'{get_column_letter(start_col)}{current_row}:{get_column_letter(start_col)}{end_row_for_date}')
            
            for meal_key, meal_display, meal_weight in daily_meal_types:
                
                # MEAL TYPE column (show meal type name) - GREEN
                meal_type_daily_cell = ws.cell(row=current_row, column=start_col + 1, value=meal_display)
                meal_type_daily_cell.fill = meal_type_fill
                
                # Get data for this meal type with fallback
                meal_data = meal_type_totals.get(meal_key, {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0})
                
                # Calculate total meals
                total_meals = meal_data['patient'] + meal_data['copatient'] + meal_data['staff'] + meal_data['donor'] + meal_data['other']
                
                # MEAL NUM column (total count) - YELLOW
                meal_num_daily_cell = ws.cell(row=current_row, column=start_col + 2, value=total_meals)
                meal_num_daily_cell.fill = meal_data_fill
                meal_num_daily_cell.alignment = int_alignment
                meal_num_daily_cell.border = thin_border
                
                # PATIENT count for this meal type - YELLOW
                patient_daily_cell = ws.cell(row=current_row, column=start_col + 3, value=meal_data['patient'])
                patient_daily_cell.fill = meal_data_fill
                patient_daily_cell.alignment = int_alignment
                
                # COPATIENT count - YELLOW
                copatient_daily_cell = ws.cell(row=current_row, column=start_col + 4, value=meal_data['copatient'])
                copatient_daily_cell.fill = meal_data_fill
                copatient_daily_cell.alignment = int_alignment
                
                # STAFF count - YELLOW (only if exists in system)
                staff_daily_cell = ws.cell(row=current_row, column=start_col + 5, value=meal_data['staff'])
                staff_daily_cell.fill = meal_data_fill
                staff_daily_cell.alignment = int_alignment
                
                # DONOR count - YELLOW (only if exists in system)
                donor_daily_cell = ws.cell(row=current_row, column=start_col + 6, value=meal_data['donor'])
                donor_daily_cell.fill = meal_data_fill
                donor_daily_cell.alignment = int_alignment
                
                # OTHER count - YELLOW (only if exists in system)
                other_daily_cell = ws.cell(row=current_row, column=start_col + 7, value=meal_data['other'])
                other_daily_cell.fill = meal_data_fill
                other_daily_cell.alignment = int_alignment
                
                # TOT PONDERATO (calculate as total / 2) - YELLOW
                ponderato = total_meals / 2
                ponderato_daily_cell = ws.cell(row=current_row, column=start_col + 8, value=ponderato)
                ponderato_daily_cell.fill = meal_data_fill
                ponderato_daily_cell.alignment = int_alignment
                ponderato_daily_cell.font = bold_font
                ponderato_daily_cell.border = thin_border
                
                # Apply borders to all cells in the row
                for col_offset in range(0, 9):  # 9 columns: DAY, MEAL TYPE, MEAL NUM, PATIENT, COPATIENT, STAFF, DONOR, OTHER, TOT PONDERATO
                    col = start_col + col_offset
                    cell = ws.cell(row=current_row, column=col)
                    cell.border = thin_border
                
                current_row += 1
    
    # =========== FORMAT COLUMN WIDTHS ===========
    column_widths = [12, 15, 12, 12, 12, 12, 12, 12, 15]  # Optimized widths for full word visibility
    for month_num in range(1, 13):
        base_col = 10 * (month_num - 1) + 1  # 10 columns per month including spacing
        for offset, width in enumerate(column_widths):
            col_letter = get_column_letter(base_col + offset)
            ws.column_dimensions[col_letter].width = width
    
    # =========== SAVE AND RETURN ===========
    # Create response
    excel_buffer = BytesIO()
    wb.save(excel_buffer)
    excel_buffer.seek(0)
    
    response = HttpResponse(
        excel_buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    filename = f'MEAL_COUNT_REPORT_{year}.xlsx'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    return response


@login_required
def download_single_month_report(request):
    """
    Generate Excel report for a date range that looks like one month of the yearly report.
    This is used by the 'Export Excel' button on the generate report page.
    """
    from datetime import datetime, timedelta
    
    # Get date parameters from request
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    
    if start_date_str and end_date_str:
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
    else:
        # Default to current month
        today = datetime.now().date()
        start_date = today.replace(day=1)
        end_date = today
    
    # Determine month name for title
    month_name = start_date.strftime('%B %Y')
    
    # Create workbook - SINGLE SHEET
    wb = Workbook()
    ws = wb.active
    ws.title = "MEAL COUNT"
    
    # =========== DEFINE STYLES ===========
    title_font = Font(name='Calibri', size=16, bold=True)
    month_font = Font(name='Calibri', size=14, bold=True)
    header_font = Font(name='Calibri', size=11, bold=True, color="FFFFFF")
    bold_font = Font(name='Calibri', size=11, bold=True)
    
    center_alignment = Alignment(horizontal='center', vertical='center')
    left_alignment = Alignment(horizontal='left', vertical='center')
    int_alignment = Alignment(horizontal='right', vertical='center')  # Right align for integers
    
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    
    header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")  # Dark blue
    subheader_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")  # Light blue
    total_fill = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")  # Light green
    month_header_fill = PatternFill(start_color="B4C6E7", end_color="B4C6E7", fill_type="solid")  # Medium blue
    meal_type_fill = PatternFill(start_color="C6E0B4", end_color="C6E0B4", fill_type="solid")  # Green for meal types
    meal_data_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")  # Yellow for meal data
    
    # =========== GET MEAL TYPES FROM DATABASE ===========
    from .models import MealCategory, MealType
    meal_categories = MealCategory.objects.filter(is_active=True).order_by('code')
    db_meal_types = []
    for category in meal_categories:
        types_in_category = MealType.objects.filter(category=category, is_active=True).order_by('name')
        for meal_type in types_in_category:
            # Determine weight based on category code
            if category.code in ['BREAKFAST', 'SNACK']:
                weight = 0.5
            else:
                weight = 1.0
            db_meal_types.append((meal_type.name.upper(), category.code, weight))
    
    # Sort meal types in logical order: BREAKFAST, LUNCH, SNACK, DINNER, SPECIAL
    desired_order = ['BREAKFAST', 'LUNCH', 'SNACK', 'DINNER', 'SPECIAL']
    sorted_meal_types = []
    for category_code in desired_order:
        matching_meal_types = [mt for mt in db_meal_types if mt[1] == category_code]
        sorted_meal_types.extend(matching_meal_types)
    # Add any remaining meal types not in the desired order
    for meal_type in db_meal_types:
        if meal_type not in sorted_meal_types:
            sorted_meal_types.append(meal_type)
    db_meal_types = sorted_meal_types
    
    # Fallback to hardcoded if no meal types in database
    if not db_meal_types:
        db_meal_types = [
            ("BREAKFAST", "BREAKFAST", 0.5),
            ("LUNCH", "LUNCH", 1.0),
            ("SNACK", "SNACK", 0.5),
            ("DINNER", "DINNER", 1.0),
            ("SPECIAL", "SPECIAL", 1.0),
        ]
    
    # =========== GET DATA FROM DATABASE ===========
    # Include SUBMITTED to match the on-screen meal report sheet
    status_filters = ['CONFIRMED', 'FINALIZED', 'COMPLETED', 'DELIVERED', 'SUBMITTED']

    requests = MealRequest.objects.filter(
        date__gte=start_date,
        date__lte=end_date,
        status__in=status_filters
    ).select_related('ward', 'department').prefetch_related('items', 'items__meal_type', 'items__meal_type__category')
    
    # Create mapping from category name to category code
    name_to_code = {}
    for cat in MealCategory.objects.filter(is_active=True):
        name_to_code[cat.name.upper()] = cat.code.upper()
        name_to_code[cat.code.upper()] = cat.code.upper()  # Also map code to itself
    
    # Initialize monthly totals based on database meal types
    monthly_data = {}
    for meal_display, meal_key, weight in db_meal_types:
        monthly_data[meal_key.upper()] = {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0}
    
    # Fallback to hardcoded if no meal types in database
    if not monthly_data:
        monthly_data = {
            'BREAKFAST': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0},
            'LUNCH': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0},
            'SNACK': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0},
            'DINNER': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0},
            'SPECIAL': {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0},
        }
    
    # Aggregate data
    for request in requests:
        seen_categories = set()
        for item in request.items.all():
            # Get meal period and normalize to category code
            raw_period = item.meal_period
            if not raw_period:
                continue
            meal_period = name_to_code.get(raw_period.upper(), raw_period.upper())
            if meal_period not in monthly_data:
                continue
            
            # Get quantities - match kitchen calculation
            # Patient counts include all adult and child patient meal quantities
            # (cross-tab aware with legacy fallback)
            patient_qty = (
                (item.normal_diet_qty or 0)
                + (item.low_diet_qty or 0)
                + (item.high_diet_qty or 0)
                + (item.liquid_diet_qty or 0)
                + item.child4_total()
                + item.child24_total()
            )
            copatient_qty = item.relatives_total()  # Relatives are copatients
            staff_qty = item.staff_qty or 0
            donor_qty = item.donor_qty or 0
            other_qty = item.other_qty or 0

            # Only count staff/donor/other once per meal category per request
            category_seen = meal_period in seen_categories
            sdo_total = 0 if category_seen else (staff_qty + donor_qty + other_qty)
            seen_categories.add(meal_period)

            monthly_data[meal_period]['patient'] += patient_qty
            monthly_data[meal_period]['copatient'] += copatient_qty
            if not category_seen:
                monthly_data[meal_period]['staff'] += staff_qty
                monthly_data[meal_period]['donor'] += donor_qty
                monthly_data[meal_period]['other'] += other_qty
            monthly_data[meal_period]['total'] += patient_qty + copatient_qty + sdo_total
    
    # Add logistics-recorded staff / donor / other counts for the period
    _add_count_adjustments(monthly_data, list(monthly_data.keys()), start_date, end_date)
    
    # =========== BUILD THE REPORT ===========
    current_row = 1
    
    # Row 1: MEAL COUNT title with month
    ws.cell(row=current_row, column=1, value=f"MEAL COUNT - {month_name.upper()}")
    ws.cell(row=current_row, column=1).font = title_font
    ws.cell(row=current_row, column=1).alignment = center_alignment
    ws.cell(row=current_row, column=1).fill = month_header_fill
    ws.merge_cells(f'A{current_row}:I{current_row}')
    current_row += 1
    
    # Row 2: Month header
    ws.cell(row=current_row, column=1, value=month_name.upper())
    ws.cell(row=current_row, column=1).font = header_font
    ws.cell(row=current_row, column=1).alignment = center_alignment
    ws.cell(row=current_row, column=1).fill = header_fill
    ws.merge_cells(f'A{current_row}:I{current_row}')
    current_row += 1
    
    # Row 3: Column headers
    headers = ["", "MEAL TYPE", "MEAL NUM", "PATIENT", "COPATIENT", "STAFF", "DONOR", "OTHER", "TOT PONDERATO"]
    for col, header in enumerate(headers, 1):
        ws.cell(row=current_row, column=col, value=header)
        cell = ws.cell(row=current_row, column=col)
        cell.font = header_font
        cell.alignment = center_alignment
        cell.fill = header_fill
        cell.border = thin_border
    current_row += 1
    
    # =========== MEAL TYPE ROWS ===========
    # Fetch meal types from database grouped by category
    meal_categories = MealCategory.objects.filter(is_active=True).order_by('code')
    db_meal_types = []
    for category in meal_categories:
        types_in_category = MealType.objects.filter(category=category, is_active=True).order_by('name')
        for meal_type in types_in_category:
            # Determine weight based on category
            if category.code in ['BREAKFAST', 'SNACK']:
                weight = 0.5
            else:
                weight = 1.0
            db_meal_types.append((meal_type.name.upper(), category.code, weight))
    
    # Sort meal types in logical order: BREAKFAST, LUNCH, SNACK, DINNER, SPECIAL
    # Define the desired order
    desired_order = ['BREAKFAST', 'LUNCH', 'SNACK', 'DINNER', 'SPECIAL']
    
    # Sort db_meal_types according to desired order
    sorted_meal_types = []
    for category_code in desired_order:
        # Find meal types with this category code
        matching_meal_types = [mt for mt in db_meal_types if mt[1] == category_code]
        sorted_meal_types.extend(matching_meal_types)
    
    # Add any remaining meal types not in the desired order
    for meal_type in db_meal_types:
        if meal_type not in sorted_meal_types:
            sorted_meal_types.append(meal_type)
    
    db_meal_types = sorted_meal_types
    
    # Fallback to hardcoded if no meal types in database
    if not db_meal_types:
        db_meal_types = [
            ("BREAKFAST", "BREAKFAST", 0.5),
            ("LUNCH+DINNER", "LUNCH", 1.0),
            ("SNACK", "SNACK", 0.5),
            ("SPECIAL DIET", "SPECIAL", 1.0),
        ]
    
    meal_types = db_meal_types
    
    grand_totals = {'meal_num': 0, 'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'ponderato': 0}
    
    for meal_type_display, meal_type_key, weight in meal_types:
        # Get data for this meal type from monthly_data
        if meal_type_key in monthly_data:
            data = monthly_data[meal_type_key]
        else:
            # Fallback to zero data if meal type not found
            data = {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0, 'total': 0}
        
        total_meals = data['total']
        ponderato = total_meals / 2
        
        # Empty first column
        ws.cell(row=current_row, column=1, value="")
        
        # MEAL TYPE column - GREEN
        meal_type_cell = ws.cell(row=current_row, column=2, value=meal_type_display)
        meal_type_cell.fill = meal_type_fill
        meal_type_cell.border = thin_border
        meal_type_cell.alignment = center_alignment
        
        # MEAL NUM - YELLOW with left alignment for integers
        ws.cell(row=current_row, column=3, value=total_meals)
        ws.cell(row=current_row, column=3).fill = meal_data_fill
        ws.cell(row=current_row, column=3).border = thin_border
        ws.cell(row=current_row, column=3).alignment = int_alignment
        
        # PATIENT - YELLOW with left alignment for integers
        ws.cell(row=current_row, column=4, value=data['patient'])
        ws.cell(row=current_row, column=4).fill = meal_data_fill
        ws.cell(row=current_row, column=4).border = thin_border
        ws.cell(row=current_row, column=4).alignment = int_alignment
        
        # COPATIENT - YELLOW with left alignment for integers
        ws.cell(row=current_row, column=5, value=data['copatient'])
        ws.cell(row=current_row, column=5).fill = meal_data_fill
        ws.cell(row=current_row, column=5).border = thin_border
        ws.cell(row=current_row, column=5).alignment = int_alignment
        
        # STAFF - YELLOW with left alignment for integers
        ws.cell(row=current_row, column=6, value=data['staff'])
        ws.cell(row=current_row, column=6).fill = meal_data_fill
        ws.cell(row=current_row, column=6).border = thin_border
        ws.cell(row=current_row, column=6).alignment = int_alignment
        
        # DONOR - YELLOW with left alignment for integers
        ws.cell(row=current_row, column=7, value=data['donor'])
        ws.cell(row=current_row, column=7).fill = meal_data_fill
        ws.cell(row=current_row, column=7).border = thin_border
        ws.cell(row=current_row, column=7).alignment = int_alignment
        
        # OTHER - YELLOW with left alignment for integers
        ws.cell(row=current_row, column=8, value=data['other'])
        ws.cell(row=current_row, column=8).fill = meal_data_fill
        ws.cell(row=current_row, column=8).border = thin_border
        ws.cell(row=current_row, column=8).alignment = int_alignment
        
        # TOT PONDERATO - YELLOW with left alignment for integers
        ws.cell(row=current_row, column=9, value=ponderato)
        ws.cell(row=current_row, column=9).fill = meal_data_fill
        ws.cell(row=current_row, column=9).border = thin_border
        ws.cell(row=current_row, column=9).alignment = int_alignment
        
        # Add to grand totals
        grand_totals['meal_num'] += total_meals
        grand_totals['patient'] += data['patient']
        grand_totals['copatient'] += data['copatient']
        grand_totals['staff'] += data['staff']
        grand_totals['donor'] += data['donor']
        grand_totals['other'] += data['other']
        grand_totals['ponderato'] += ponderato
        
        current_row += 1
    
    # =========== TOTAL ROW ===========
    ws.cell(row=current_row, column=1, value="")
    ws.cell(row=current_row, column=2, value="TOTAL")
    ws.cell(row=current_row, column=2).font = bold_font
    ws.cell(row=current_row, column=2).fill = total_fill
    ws.cell(row=current_row, column=2).border = thin_border
    ws.cell(row=current_row, column=2).alignment = center_alignment
    
    for col, key in enumerate(['meal_num', 'patient', 'copatient', 'staff', 'donor', 'other', 'ponderato'], 3):
        ws.cell(row=current_row, column=col, value=grand_totals[key])
        ws.cell(row=current_row, column=col).font = bold_font
        ws.cell(row=current_row, column=col).fill = total_fill
        ws.cell(row=current_row, column=col).border = thin_border
        ws.cell(row=current_row, column=col).alignment = int_alignment
    
    current_row += 2
    
    # =========== DAILY BREAKDOWN SECTION ===========
    ws.cell(row=current_row, column=1, value=f"DAILY BREAKDOWN - {month_name.upper()}")
    ws.cell(row=current_row, column=1).font = bold_font
    ws.cell(row=current_row, column=1).alignment = center_alignment
    ws.cell(row=current_row, column=1).fill = subheader_fill
    ws.merge_cells(f'A{current_row}:I{current_row}')
    current_row += 1
    
    # Daily headers
    daily_headers = ["DAY", "MEAL TYPE", "MEAL NUM", "PATIENT", "COPATIENT", "STAFF", "DONOR", "OTHER", "TOT PONDERATO"]
    for col, header in enumerate(daily_headers, 1):
        ws.cell(row=current_row, column=col, value=header)
        cell = ws.cell(row=current_row, column=col)
        cell.font = bold_font
        cell.alignment = center_alignment
        cell.fill = subheader_fill
        cell.border = thin_border
    current_row += 1
    
    # Pre-aggregate all data by date for efficient daily breakdown
    # Build category name to code mapping for aggregation
    name_to_code_daily = {}
    for cat in MealCategory.objects.filter(is_active=True):
        name_to_code_daily[cat.name.upper()] = cat.code.upper()
    
    daily_data = {}
    for request in requests:
        req_date = request.date
        # Ensure req_date is a date object (not datetime)
        if hasattr(req_date, 'date'):
            req_date = req_date.date()
        if req_date not in daily_data:
            daily_data[req_date] = {}
            for meal_display, meal_key, weight in db_meal_types:
                daily_data[req_date][meal_key] = {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0}
            # Fallback if no meal types
            if not daily_data[req_date]:
                for code in ['BREAKFAST', 'LUNCH', 'SNACK', 'DINNER', 'SPECIAL']:
                    daily_data[req_date][code] = {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0}
        for item in request.items.all():
            raw_period = item.meal_period
            if not raw_period:
                continue
            # Map the period name to category code for lookup
            meal_period = name_to_code_daily.get(raw_period.upper(), raw_period.upper())
            if meal_period in daily_data[req_date]:
                # Match kitchen calculation:
                # - patient totals include all diet quantities plus children
                # - relatives = copatients (shown in COPATIENT column)
                # (cross-tab aware with legacy fallback)
                patient_qty = (
                    (item.normal_diet_qty or 0)
                    + (item.low_diet_qty or 0)
                    + (item.high_diet_qty or 0)
                    + (item.liquid_diet_qty or 0)
                    + item.child4_total()
                    + item.child24_total()
                )
                copatient_qty = item.relatives_total()
                daily_data[req_date][meal_period]['patient'] += patient_qty
                daily_data[req_date][meal_period]['copatient'] += copatient_qty
                daily_data[req_date][meal_period]['staff'] += item.staff_qty or 0
                daily_data[req_date][meal_period]['donor'] += item.donor_qty or 0
                daily_data[req_date][meal_period]['other'] += item.other_qty or 0

    # Add logistics-recorded daily meal counts for each day in range
    all_meal_keys = [meal_key for _, meal_key, _ in db_meal_types]
    for (adjustment_date, category_code), extra in get_meal_count_adjustments(start_date, end_date).items():
        if adjustment_date not in daily_data:
            daily_data[adjustment_date] = {
                meal_key: {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0}
                for meal_key in all_meal_keys
            }
        # Directly add the adjustment values instead of calling _add_count_adjustments again
        # to avoid tripling
        if category_code in daily_data[adjustment_date]:
            daily_data[adjustment_date][category_code]['patient'] += extra['patient']
            daily_data[adjustment_date][category_code]['copatient'] += extra['copatient']
            daily_data[adjustment_date][category_code]['staff'] += extra['staff']
            daily_data[adjustment_date][category_code]['donor'] += extra['donor']
            daily_data[adjustment_date][category_code]['other'] += extra['other']

    # Generate daily breakdown
    current_date = start_date
    while current_date <= end_date:
        date_str = current_date.strftime('%d/%m/%Y')
        
        # Ensure current_date is a date object for dictionary lookup
        lookup_date = current_date
        if hasattr(lookup_date, 'date'):
            lookup_date = lookup_date.date()
        
        # Get pre-calculated meal type breakdown for this day
        # Build fallback with category codes as keys (matching daily_data and db_meal_types)
        meal_type_totals = daily_data.get(lookup_date, {})
        if not meal_type_totals:
            meal_type_totals = {}
            for meal_display, meal_key, weight in db_meal_types:
                meal_type_totals[meal_key] = {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0}
            # Fallback if no meal types
            if not meal_type_totals:
                for code in ['BREAKFAST', 'LUNCH', 'SNACK', 'DINNER', 'SPECIAL']:
                    meal_type_totals[code] = {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0}
        
        # Create rows for each meal type - use meal types from database
        # Build from db_meal_types (already fetched above)
        daily_meal_types = db_meal_types if db_meal_types else [
            ('BREAKFAST', 'BREAKFAST', 0.5),
            ('LUNCH', 'LUNCH', 1.0),
            ('SNACK', 'SNACK', 0.5),
            ('DINNER', 'DINNER', 1.0),
            ('SPECIAL', 'SPECIAL DIET', 1.0)
        ]
        
        first_meal = True
        start_row_for_date = current_row
        
        for meal_display, meal_key, weight in daily_meal_types:
            data = meal_type_totals.get(meal_key, {'patient': 0, 'copatient': 0, 'staff': 0, 'donor': 0, 'other': 0})
            total_meals = data['patient'] + data['copatient'] + data['staff'] + data['donor'] + data['other']
            ponderato = total_meals / 2
            
            # Date cell (only for first meal type)
            if first_meal:
                ws.cell(row=current_row, column=1, value=date_str)
                ws.cell(row=current_row, column=1).font = bold_font
                ws.cell(row=current_row, column=1).fill = subheader_fill
                ws.cell(row=current_row, column=1).border = thin_border
                ws.cell(row=current_row, column=1).alignment = center_alignment
                first_meal = False
            
            # MEAL TYPE - GREEN
            ws.cell(row=current_row, column=2, value=meal_display)
            ws.cell(row=current_row, column=2).fill = meal_type_fill
            ws.cell(row=current_row, column=2).border = thin_border
            ws.cell(row=current_row, column=2).alignment = center_alignment
            
            # Data columns - YELLOW with left alignment for integers
            ws.cell(row=current_row, column=3, value=total_meals)
            ws.cell(row=current_row, column=3).fill = meal_data_fill
            ws.cell(row=current_row, column=3).border = thin_border
            ws.cell(row=current_row, column=3).alignment = int_alignment
            
            ws.cell(row=current_row, column=4, value=data['patient'])
            ws.cell(row=current_row, column=4).fill = meal_data_fill
            ws.cell(row=current_row, column=4).border = thin_border
            ws.cell(row=current_row, column=4).alignment = int_alignment
            
            ws.cell(row=current_row, column=5, value=data['copatient'])
            ws.cell(row=current_row, column=5).fill = meal_data_fill
            ws.cell(row=current_row, column=5).border = thin_border
            ws.cell(row=current_row, column=5).alignment = int_alignment
            
            ws.cell(row=current_row, column=6, value=data['staff'])
            ws.cell(row=current_row, column=6).fill = meal_data_fill
            ws.cell(row=current_row, column=6).border = thin_border
            ws.cell(row=current_row, column=6).alignment = int_alignment
            
            ws.cell(row=current_row, column=7, value=data['donor'])
            ws.cell(row=current_row, column=7).fill = meal_data_fill
            ws.cell(row=current_row, column=7).border = thin_border
            ws.cell(row=current_row, column=7).alignment = int_alignment
            
            ws.cell(row=current_row, column=8, value=data['other'])
            ws.cell(row=current_row, column=8).fill = meal_data_fill
            ws.cell(row=current_row, column=8).border = thin_border
            ws.cell(row=current_row, column=8).alignment = int_alignment
            
            ws.cell(row=current_row, column=9, value=ponderato)
            ws.cell(row=current_row, column=9).fill = meal_data_fill
            ws.cell(row=current_row, column=9).border = thin_border
            ws.cell(row=current_row, column=9).alignment = int_alignment
            
            current_row += 1
        
        # Merge date cell for all meal types
        if current_row > start_row_for_date + 1:
            ws.merge_cells(f'A{start_row_for_date}:A{current_row - 1}')
        
        current_date += timedelta(days=1)
    
    # =========== FORMAT COLUMN WIDTHS ===========
    column_widths = [12, 15, 12, 12, 12, 12, 12, 12, 15]
    for i, width in enumerate(column_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    
    # =========== SAVE AND RETURN ===========
    excel_buffer = BytesIO()
    wb.save(excel_buffer)
    excel_buffer.seek(0)
    
    response = HttpResponse(
        excel_buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    filename = f'MEAL_COUNT_{month_name.replace(" ", "_")}.xlsx'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    return response


@login_required
def download_monthly_meal_report(request, year, month):
    """Generate detailed monthly report with daily breakdown"""
    
    try:
        year = int(year)
        month = int(month)
    except ValueError:
        return HttpResponse("Invalid year or month", status=400)
    
    # Create workbook
    wb = Workbook()
    ws = wb.active
    ws.title = f"{datetime(year, month, 1).strftime('%B')} {year}"
    
    # =========== DEFINE STYLES ===========
    title_font = Font(name='Calibri', size=16, bold=True)
    header_font = Font(name='Calibri', size=11, bold=True, color="FFFFFF")
    normal_font = Font(name='Calibri', size=11)
    bold_font = Font(name='Calibri', size=11, bold=True)
    
    center_alignment = Alignment(horizontal='center', vertical='center')
    left_alignment = Alignment(horizontal='left', vertical='center')
    int_alignment = Alignment(horizontal='right', vertical='center')  # Right align for integers
    
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    
    header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
    subheader_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    total_fill = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
    
    # =========== BUILD REPORT ===========
    current_row = 1
    
    # Title
    month_name = datetime(year, month, 1).strftime('%B %Y')
    # Set value before merging
    ws.cell(row=current_row, column=1, value=f"MEAL COUNT - {month_name.upper()}")
    ws.cell(row=current_row, column=1).font = title_font
    ws.cell(row=current_row, column=1).alignment = center_alignment
    ws.merge_cells(f'A{current_row}:H{current_row}')
    current_row += 2
    
    # Headers
    headers = ["DATE", "BREAKFAST", "LUNCH", "SNACK DAY", "SNACK NIGHT", 
               "SNACK PATIENT", "DINNER", "SPECIAL DIET", "TOTAL"]
    
    for col, header in enumerate(headers, 1):
        ws.cell(row=current_row, column=col, value=header)
        cell = ws.cell(row=current_row, column=col)
        cell.font = header_font
        cell.alignment = center_alignment
        cell.fill = header_fill
        cell.border = thin_border
    
    current_row += 1
    
    # Get number of days in month
    if month == 12:
        next_month = 1
        next_year = year + 1
    else:
        next_month = month + 1
        next_year = year
    
    days_in_month = (datetime(next_year, next_month, 1) - datetime(year, month, 1)).days
    
    # Fetch meal types from database for this function
    meal_categories = MealCategory.objects.filter(is_active=True).order_by('code')
    db_meal_types_monthly = []
    name_to_code_monthly = {}  # Map category name to code
    for category in meal_categories:
        name_to_code_monthly[category.name.upper()] = category.code
        name_to_code_monthly[category.code.upper()] = category.code
        types_in_category = MealType.objects.filter(category=category, is_active=True).order_by('name')
        for meal_type in types_in_category:
            db_meal_types_monthly.append((meal_type.name.upper(), category.code))
    
    # Sort meal types in logical order: BREAKFAST, LUNCH, SNACK, DINNER, SPECIAL
    # Define the desired order
    desired_order = ['BREAKFAST', 'LUNCH', 'SNACK', 'DINNER', 'SPECIAL']
    
    # Sort db_meal_types_monthly according to desired order
    sorted_meal_types = []
    for category_code in desired_order:
        # Find meal types with this category code
        matching_meal_types = [mt for mt in db_meal_types_monthly if mt[1] == category_code]
        sorted_meal_types.extend(matching_meal_types)
    
    # Add any remaining meal types not in the desired order
    for meal_type in db_meal_types_monthly:
        if meal_type not in sorted_meal_types:
            sorted_meal_types.append(meal_type)
    
    db_meal_types_monthly = sorted_meal_types
    
    # Daily data - initialize based on database meal types
    monthly_total = {}
    for meal_display, meal_key in db_meal_types_monthly:
        monthly_total[meal_key] = 0
    monthly_total['TOTAL'] = 0
    
    # Fallback to hardcoded if no meal types in database
    if len(monthly_total) <= 1:  # Only TOTAL exists
        monthly_total = {
            'BREAKFAST': 0,
            'LUNCH': 0,
            'SNACK': 0,
            'DINNER': 0,
            'SPECIAL': 0,
            'TOTAL': 0
        }
    
    for day in range(1, days_in_month + 1):
        current_date = datetime(year, month, day).date()
        
        # Get requests for this day
        day_requests = MealRequest.objects.filter(
            date=current_date,
            status__in=['CONFIRMED', 'FINALIZED', 'COMPLETED', 'DELIVERED', 'SUBMITTED']
        ).prefetch_related('items', 'items__meal_type', 'items__meal_type__category')
        
        # Initialize daily totals based on database meal types
        daily_totals = {}
        for meal_display, meal_key in db_meal_types_monthly:
            daily_totals[meal_key] = 0
        
        # Fallback to hardcoded if no meal types in database
        if not daily_totals:
            daily_totals = {
                'BREAKFAST': 0,
                'LUNCH': 0,
                'SNACK': 0,
                'DINNER': 0,
                'SPECIAL': 0
            }
        
        # Calculate totals - all diet quantities are patients
        for request in day_requests:
            for item in request.items.all():
                raw_period = item.meal_period
                if not raw_period:
                    continue
                meal_period = name_to_code_monthly.get(raw_period.upper(), raw_period.upper())
                if meal_period in daily_totals:
                    # All diet quantities count as patients, relatives as copatients
                    # Match kitchen calculation: patient totals include all diet quantities plus children
                    # (cross-tab aware with legacy fallback)
                    patient_qty = (
                        (item.normal_diet_qty or 0)
                        + (item.low_diet_qty or 0)
                        + (item.high_diet_qty or 0)
                        + (item.liquid_diet_qty or 0)
                        + item.child4_total()
                        + item.child24_total()
                    )
                    copatient_qty = item.relatives_total()
                    daily_totals[meal_period] += patient_qty + copatient_qty
        
        # Add logistics-recorded daily meal counts for this day
        key_lookup_monthly = {str(k).upper(): k for k in daily_totals}
        for (adjustment_date, category_code), extra in get_meal_count_adjustments(current_date, current_date).items():
            bucket_key = key_lookup_monthly.get(category_code)
            if bucket_key is not None:
                daily_totals[bucket_key] += (
                    extra['patient'] + extra['copatient']
                    + extra['staff'] + extra['donor'] + extra['other']
                )
        
        # Calculate daily total
        daily_total = sum(daily_totals.values())
        
        # Write row with left alignment for integers
        ws.cell(row=current_row, column=1, value=current_date.strftime('%Y-%m-%d'))
        ws.cell(row=current_row, column=1).alignment = center_alignment
        
        # Write meal type columns based on database meal types
        col = 2
        for meal_display, meal_key in db_meal_types_monthly:
            if meal_key in daily_totals:
                ws.cell(row=current_row, column=col, value=daily_totals[meal_key])
                ws.cell(row=current_row, column=col).alignment = int_alignment
            col += 1
        
        # Fill remaining columns with zeros if needed (for SNACK DAY, SNACK NIGHT, etc.)
        while col <= 8:
            ws.cell(row=current_row, column=col, value=0)
            ws.cell(row=current_row, column=col).alignment = int_alignment
            col += 1
        
        ws.cell(row=current_row, column=9, value=daily_total)
        ws.cell(row=current_row, column=9).alignment = int_alignment
        
        # Add to monthly totals using database meal types
        for meal_display, meal_key in db_meal_types_monthly:
            if meal_key in daily_totals and meal_key in monthly_total:
                monthly_total[meal_key] += daily_totals[meal_key]
        monthly_total['TOTAL'] += daily_total
        
        # Apply borders
        for col in range(1, 10):
            cell = ws.cell(row=current_row, column=col)
            cell.border = thin_border
        
        current_row += 1
    
    # Monthly totals row
    ws.cell(row=current_row, column=1, value="MONTHLY TOTAL")
    ws.cell(row=current_row, column=1).font = bold_font
    ws.cell(row=current_row, column=1).fill = total_fill
    
    # Write monthly totals using database meal types
    col = 2
    for meal_display, meal_key in db_meal_types_monthly:
        if meal_key in monthly_total:
            value = monthly_total[meal_key]
        else:
            value = 0
        
        ws.cell(row=current_row, column=col, value=value)
        cell = ws.cell(row=current_row, column=col)
        cell.font = bold_font
        cell.fill = total_fill
        cell.border = thin_border
        cell.alignment = int_alignment
        col += 1
    
    # Fill remaining columns with zeros if needed
    while col <= 8:
        ws.cell(row=current_row, column=col, value=0)
        cell = ws.cell(row=current_row, column=col)
        cell.font = bold_font
        cell.fill = total_fill
        cell.border = thin_border
        cell.alignment = int_alignment
        col += 1
    
    # TOTAL column
    if 'TOTAL' in monthly_total:
        ws.cell(row=current_row, column=9, value=monthly_total['TOTAL'])
    else:
        ws.cell(row=current_row, column=9, value=0)
    cell = ws.cell(row=current_row, column=9)
    cell.font = bold_font
    cell.fill = total_fill
    cell.border = thin_border
    cell.alignment = int_alignment
    
    # Set column widths
    column_widths = [15, 12, 12, 12, 12, 12, 15, 15, 12]
    for i, width in enumerate(column_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    
    # =========== SAVE AND RETURN ===========
    excel_buffer = BytesIO()
    wb.save(excel_buffer)
    excel_buffer.seek(0)
    
    response = HttpResponse(
        excel_buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    filename = f'MONTHLY_MEAL_REPORT_{month_name.replace(" ", "_")}.xlsx'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    return response
