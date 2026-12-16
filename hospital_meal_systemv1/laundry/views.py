from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Sum, Count, Q, Max, Avg
from django.utils import timezone
from django.contrib import messages
from datetime import datetime, timedelta, date
from decimal import Decimal, InvalidOperation
import calendar
import json
from .models import (
    LaundryMachine, MachineType, FabricType, LaundryUsage, LaundryFabricRecord,
    Detergent, DetergentUsage, ShoeWashLog, DetergentStockMovement,
    DetergentMonthlyConsumption, MachineDosingStandard, WashProgram,
)
from .forms import (
    MachineTypeForm, LaundryMachineForm, FabricTypeForm, DetergentForm,
    ShoeWashLogForm, DetergentStockMovementForm, DetergentMonthlyConsumptionForm,
    MachineDosingStandardForm,
)
from . import workbook as workbook_calc


@login_required
def laundry_dashboard(request):
    """Main dashboard for laundry tracking"""
    today = timezone.now().date()
    
    # Get today's usage
    today_usage = LaundryUsage.objects.filter(date=today).select_related(
        'machine', 'machine__machine_type', 'operator'
    )
    
    # Keep machine inventory and today's active equipment separate.
    all_machines = LaundryMachine.objects.all()
    machines = all_machines.filter(is_active=True)
    
    # Get recent usage (last 7 days)
    seven_days_ago = today - timedelta(days=7)
    recent_usage = LaundryUsage.objects.filter(
        date__gte=seven_days_ago
    ).select_related('machine', 'machine__machine_type', 'operator').order_by('-date', '-start_time')
    
    # Statistics
    total_cycles_today = today_usage.aggregate(Sum('cycles'))['cycles__sum'] or 0
    total_machines = all_machines.count()
    active_machines_today = today_usage.values('machine').distinct().count()
    
    # Calculate total fabric weight today
    today_fabric_records = LaundryFabricRecord.objects.filter(
        usage__date=today
    ).select_related('usage__machine')
    total_weight_today = today_fabric_records.aggregate(Sum('weight_kg'))['weight_kg__sum'] or Decimal('0')
    
    # Calculate total detergent usage today
    today_detergent_records = DetergentUsage.objects.filter(
        usage__date=today
    )
    total_detergent_today = today_detergent_records.aggregate(Sum('quantity_ml'))['quantity_ml__sum'] or Decimal('0')

    machine_activity = []
    for machine in machines:
        machine_runs = today_usage.filter(machine=machine)
        machine_cycles = machine_runs.aggregate(Sum('cycles'))['cycles__sum'] or 0
        machine_weight = LaundryFabricRecord.objects.filter(
            usage__in=machine_runs
        ).aggregate(Sum('weight_kg'))['weight_kg__sum'] or Decimal('0')
        machine_activity.append({
            'machine': machine,
            'cycles': machine_cycles,
            'fabric_weight': machine_weight,
            'status': 'Running today' if machine_cycles else 'Idle today',
        })
    
    # Get fabric types count
    fabric_types_count = FabricType.objects.count()
    
    # Get detergents count
    detergents_count = Detergent.objects.count()
    programs = WashProgram.objects.filter(is_active=True)
    
    context = {
        'today': today,
        'today_usage': today_usage,
        'machines': machines,
        'recent_usage': recent_usage,
        'total_cycles_today': total_cycles_today,
        'total_machines': total_machines,
        'active_machines_today': active_machines_today,
        'total_weight_today': total_weight_today,
        'total_detergent_today': total_detergent_today,
        'fabric_types_count': fabric_types_count,
        'detergents_count': detergents_count,
        'programs': programs,
        'machine_activity': machine_activity,
    }
    return render(request, 'laundry/dashboard.html', context)


@login_required
def machine_list(request):
    """List all laundry machines"""
    month_start = timezone.localdate().replace(day=1)
    machines = LaundryMachine.objects.select_related('machine_type').annotate(
        total_cycles=Sum('usage_records__cycles'),
        days_used=Count('usage_records__date', distinct=True),
        last_used=Max('usage_records__date'),
        month_cycles=Sum('usage_records__cycles', filter=Q(usage_records__date__gte=month_start)),
    )

    # Calculate usage statistics for each machine
    machine_stats = []
    total_cycles_all = 0
    total_capacity_all = Decimal('0')

    for machine in machines:
        total_cycles = machine.total_cycles or 0
        total_cycles_all += total_cycles
        total_capacity_all += machine.capacity_kg
        machine_stats.append({
            'machine': machine,
            'total_cycles': total_cycles,
            'days_used': machine.days_used,
            'last_used': machine.last_used,
            'month_cycles': machine.month_cycles or 0,
        })

    active_machines = machines.filter(is_active=True).count()

    # Handle machine form submission
    machine_form = LaundryMachineForm()
    if request.method == 'POST':
        machine_form = LaundryMachineForm(request.POST)
        if machine_form.is_valid():
            machine_form.save()
            messages.success(request, 'Machine added successfully!')
            return redirect('laundry:machine_list')

    context = {
        'machine_stats': machine_stats,
        'total_machines': machines.count(),
        'active_machines': active_machines,
        'inactive_machines': machines.count() - active_machines,
        'total_cycles_all': total_cycles_all,
        'total_capacity_all': total_capacity_all,
        'machine_types': MachineType.objects.all(),
        'machine_form': machine_form,
        'open_form': request.method == 'POST',
    }
    return render(request, 'laundry/machine_list.html', context)


@login_required
def add_usage(request):
    """Add a machine operation using the dashboard's registered records."""
    machines = LaundryMachine.objects.filter(is_active=True)
    fabric_types = FabricType.objects.all()
    programs = WashProgram.objects.filter(is_active=True)

    if request.method == 'POST':
        try:
            _create_usage_from_post(request)
            messages.success(request, 'Laundry usage record added successfully!')
            return redirect('laundry:dashboard')
        except ValueError as exc:
            messages.error(request, str(exc))
        except Exception as e:
            messages.error(request, f'Error adding usage record: {str(e)}')

    context = {
        'machines': machines,
        'fabric_types': fabric_types,
        'detergents': Detergent.objects.all(),
        'programs': programs,
        'today': timezone.now().date().strftime('%Y-%m-%d'),
    }
    return render(request, 'laundry/add_usage.html', context)


def _create_usage_from_post(request):
    """Validate and atomically save an operation and its fabric/detergent lines."""
    from django.db import transaction
    from decimal import InvalidOperation

    machine = LaundryMachine.objects.filter(
        id=request.POST.get('machine'),
        is_active=True,
    ).first()
    if machine is None:
        raise ValueError('Select an active machine.')

    try:
        usage_date = datetime.strptime(request.POST.get('date', ''), '%Y-%m-%d').date()
        start_time = datetime.strptime(request.POST.get('start_time', ''), '%H:%M').time()
        end_time = datetime.strptime(request.POST.get('end_time', ''), '%H:%M').time()
    except (TypeError, ValueError):
        raise ValueError('Enter a valid date, start time, and end time.')
    cycles = 1  # Every entry counts as one cycle

    def optional_decimal(field_name, label):
        raw_value = request.POST.get(field_name, '').strip()
        if not raw_value:
            return None
        try:
            return Decimal(raw_value)
        except (InvalidOperation, ValueError):
            raise ValueError(f'{label} must be a number.')

    temperature = optional_decimal('temperature_c', 'Temperature')
    fill_percentage = optional_decimal('fill_percentage', 'Load filling percentage')
    if fill_percentage is not None and not Decimal('0') <= fill_percentage <= Decimal('100'):
        raise ValueError('Load filling percentage must be between 0 and 100.')

    standard_cycle = request.POST.get('standard_cycle_minutes', '').strip()
    try:
        standard_cycle = int(standard_cycle) if standard_cycle else None
    except ValueError:
        raise ValueError('Standard cycle time must be entered in minutes.')
    if standard_cycle is not None and standard_cycle < 1:
        raise ValueError('Standard cycle time must be at least one minute.')

    shift = request.POST.get('shift', '').upper()
    if shift not in dict(LaundryUsage.SHIFT_CHOICES) and shift:
        raise ValueError('Choose either the day or night shift.')

    def posted_list(name, indexed_prefix=None):
        values = request.POST.getlist(name)
        if values or not indexed_prefix:
            return values
        values = []
        index = 0
        while f'{indexed_prefix}_{index}' in request.POST:
            values.append(request.POST.get(f'{indexed_prefix}_{index}', ''))
            index += 1
        return values

    fabric_ids = posted_list('fabric_type', 'fabric_type')
    fabric_weights = posted_list('fabric_weight', 'fabric_weight')
    fabric_notes = posted_list('fabric_notes', 'fabric_notes')
    fabric_lines = []
    for index in range(max(len(fabric_ids), len(fabric_weights))):
        fabric_id = fabric_ids[index] if index < len(fabric_ids) else ''
        weight_value = fabric_weights[index] if index < len(fabric_weights) else ''
        if not fabric_id and not weight_value:
            continue
        if not fabric_id or not weight_value:
            raise ValueError('Choose a fabric and enter its weight for every fabric row.')
        fabric_type = FabricType.objects.filter(id=fabric_id).first()
        if fabric_type is None:
            raise ValueError('A selected fabric type is no longer available.')
        try:
            weight = Decimal(weight_value)
        except (InvalidOperation, ValueError):
            raise ValueError('Fabric weights must be numbers.')
        if weight <= 0:
            raise ValueError('Fabric weights must be greater than zero.')
        fabric_lines.append((
            fabric_type,
            weight,
            fabric_notes[index] if index < len(fabric_notes) else '',
        ))

    if not fabric_lines:
        raise ValueError('Add at least one fabric type and its weight.')

    detergent_ids = posted_list('detergent', 'detergent')
    detergent_quantities = posted_list('detergent_quantity', 'detergent_quantity')
    detergent_notes = posted_list('detergent_notes', 'detergent_notes')
    detergent_lines = []
    for index in range(max(len(detergent_ids), len(detergent_quantities))):
        detergent_id = detergent_ids[index] if index < len(detergent_ids) else ''
        quantity_value = detergent_quantities[index] if index < len(detergent_quantities) else ''
        if not detergent_id and not quantity_value:
            continue
        if not detergent_id or not quantity_value:
            raise ValueError('Choose a registered detergent and enter its quantity.')
        detergent = Detergent.objects.filter(id=detergent_id).first()
        if detergent is None:
            raise ValueError('A selected detergent is no longer available.')
        try:
            quantity = Decimal(quantity_value)
        except (InvalidOperation, ValueError):
            raise ValueError('Detergent quantities must be numbers.')
        if quantity <= 0:
            raise ValueError('Detergent quantities must be greater than zero.')
        detergent_lines.append((
            detergent,
            quantity,
            detergent_notes[index] if index < len(detergent_notes) else '',
        ))

    with transaction.atomic():
        usage = LaundryUsage.objects.create(
            machine=machine,
            date=usage_date,
            start_time=start_time,
            end_time=end_time,
            cycles=cycles,
            program=request.POST.get('program', '').strip(),
            temperature_c=temperature,
            fill_percentage=fill_percentage,
            shift=shift,
            standard_cycle_minutes=standard_cycle,
            operator=request.user,
            notes=request.POST.get('notes', '').strip(),
        )
        LaundryFabricRecord.objects.bulk_create([
            LaundryFabricRecord(usage=usage, fabric_type=fabric, weight_kg=weight, notes=notes)
            for fabric, weight, notes in fabric_lines
        ])
        DetergentUsage.objects.bulk_create([
            DetergentUsage(
                usage=usage,
                detergent=detergent,
                quantity_ml=quantity,
                quantity_liters=quantity / Decimal('1000'),
                notes=notes,
            )
            for detergent, quantity, notes in detergent_lines
        ])

    return usage


@login_required
def usage_history(request):
    """View usage history with filters"""
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    machine_id = request.GET.get('machine')
    machine_type_id = request.GET.get('machine_type')
    
    usage_records = LaundryUsage.objects.select_related(
        'machine', 'machine__machine_type', 'operator'
    ).order_by('-date', '-start_time')
    
    if date_from:
        usage_records = usage_records.filter(date__gte=date_from)
    if date_to:
        usage_records = usage_records.filter(date__lte=date_to)
    if machine_id:
        usage_records = usage_records.filter(machine_id=machine_id)
    if machine_type_id:
        usage_records = usage_records.filter(machine__machine_type_id=machine_type_id)
    
    machines = LaundryMachine.objects.filter(is_active=True)
    
    # Calculate statistics
    total_cycles = usage_records.aggregate(Sum('cycles'))['cycles__sum'] or 0
    total_fabric_weight = LaundryFabricRecord.objects.filter(
        usage__in=usage_records
    ).aggregate(Sum('weight_kg'))['weight_kg__sum'] or Decimal('0')
    total_detergent = DetergentUsage.objects.filter(
        usage__in=usage_records
    ).aggregate(Sum('quantity_ml'))['quantity_ml__sum'] or Decimal('0')
    
    context = {
        'usage_records': usage_records,
        'machines': machines,
        'machine_types': MachineType.objects.filter(machines__is_active=True).distinct(),
        'date_from': date_from,
        'date_to': date_to,
        'selected_machine': machine_id,
        'selected_machine_type': machine_type_id,
        'total_cycles': total_cycles,
        'total_fabric_weight': total_fabric_weight,
        'total_detergent': total_detergent,
    }
    return render(request, 'laundry/usage_history.html', context)


@login_required
def api_usage_detail(request, usage_id):
    """Return the usage detail modal body fragment for a specific usage record"""
    usage = get_object_or_404(
        LaundryUsage.objects.select_related('machine__machine_type', 'operator'),
        id=usage_id
    )
    fabric_records = usage.fabric_records.select_related('fabric_type')
    detergent_records = usage.detergent_records.select_related('detergent')

    # Calculate totals
    total_weight = fabric_records.aggregate(Sum('weight_kg'))['weight_kg__sum'] or Decimal('0')
    total_detergent_ml = detergent_records.aggregate(Sum('quantity_ml'))['quantity_ml__sum'] or Decimal('0')
    total_detergent_liters = total_detergent_ml / Decimal('1000')

    if usage.standard_cycle_minutes is None:
        cycle_flag = 'none'
    elif usage.average_cycle_minutes > usage.standard_cycle_minutes:
        cycle_flag = 'above'
    else:
        cycle_flag = 'ok'

    context = {
        'usage': usage,
        'fabric_records': fabric_records,
        'detergent_records': detergent_records,
        'total_weight': total_weight,
        'total_detergent_ml': total_detergent_ml,
        'total_detergent_liters': total_detergent_liters,
        'cycle_flag': cycle_flag,
    }
    return render(request, 'laundry/partials/usage_detail_modal_body.html', context)


@login_required
def view_machine(request, machine_id):
    """View detailed information about a specific machine"""
    machine = get_object_or_404(LaundryMachine, id=machine_id)
    
    # Get date filters
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    
    # Default to current year if no filters
    current_year = timezone.now().date().year
    if not date_from:
        date_from = date(current_year, 1, 1).strftime('%Y-%m-%d')
    if not date_to:
        date_to = date(current_year, 12, 31).strftime('%Y-%m-%d')
    
    # Parse dates
    start_date = datetime.strptime(date_from, '%Y-%m-%d').date()
    end_date = datetime.strptime(date_to, '%Y-%m-%d').date()
    
    # Get usage statistics for this machine within date range
    usage_records = machine.usage_records.filter(
        date__gte=start_date,
        date__lte=end_date
    ).select_related('operator').order_by('-date', '-start_time')
    
    total_cycles = usage_records.aggregate(Sum('cycles'))['cycles__sum'] or 0
    days_used = usage_records.order_by().values('date').distinct().count()
    
    # Calculate total fabric weight
    fabric_records = LaundryFabricRecord.objects.filter(
        usage__machine=machine,
        usage__date__gte=start_date,
        usage__date__lte=end_date
    )
    total_fabric_weight = fabric_records.aggregate(Sum('weight_kg'))['weight_kg__sum'] or Decimal('0')
    
    # Duration handles overnight runs and accounts for grouped cycles.
    total_duration = sum(usage.duration_minutes for usage in usage_records)
    
    # Calculate derived metrics
    average_cycles_per_day = round(total_cycles / days_used, 2) if days_used > 0 else 0
    average_duration_per_use = round(total_duration / total_cycles, 1) if total_cycles > 0 else 0
    average_fabric_per_cycle = round(total_fabric_weight / total_cycles, 2) if total_cycles > 0 else 0
    capacity_theoretical = machine.capacity_kg * total_cycles if total_cycles > 0 else 0
    capacity_utilization = round(float(total_fabric_weight / capacity_theoretical) * 100, 1) if capacity_theoretical else 0
    avg_load_pct = usage_records.aggregate(Avg('fill_percentage'))['fill_percentage__avg']
    if avg_load_pct is not None:
        avg_load_pct = round(float(avg_load_pct), 1)
    avg_standard_minutes = usage_records.aggregate(Avg('standard_cycle_minutes'))['standard_cycle_minutes__avg']
    if avg_standard_minutes is not None:
        avg_standard_minutes = round(avg_standard_minutes, 1)
    avg_cycle_minutes = average_duration_per_use
    total_runs = usage_records.count()
    total_hours = round(total_duration / 60, 1)
    last_used = usage_records.aggregate(Max('date'))['date__max']

    runs_on_or_below_standard = 0
    runs_above_standard = 0
    runs_without_standard = 0
    for usage in usage_records:
        if usage.standard_cycle_minutes is None:
            runs_without_standard += 1
        elif usage.average_cycle_minutes <= usage.standard_cycle_minutes:
            runs_on_or_below_standard += 1
        else:
            runs_above_standard += 1
    
    # Build fabric usage matrix by month
    fabrics = FabricType.objects.all()
    fabric_matrix = []
    
    # Initialize monthly grand totals
    monthly_grand_totals = {
        'cycles': [0] * 12,
        'weight': [Decimal('0')] * 12,
        'duration': [0] * 12
    }
    
    for fabric in fabrics:
        monthly_data = []
        total_fabric_cycles = 0
        fabric_weight_total = Decimal('0')
        total_fabric_duration = 0
        
        for month_num in range(1, 13):
            first_of_month = date(start_date.year, month_num, 1)
            last_of_month = date(start_date.year, month_num, calendar.monthrange(start_date.year, month_num)[1])
            
            # Get fabric records for this machine and fabric type for this month
            month_fabric_records = fabric_records.filter(
                fabric_type=fabric,
                usage__date__gte=first_of_month,
                usage__date__lte=last_of_month
            )
            
            # Calculate metrics for this month
            month_weight = month_fabric_records.aggregate(Sum('weight_kg'))['weight_kg__sum'] or Decimal('0')
            
            # Get unique usage records for this month
            month_usage_ids = month_fabric_records.values_list('usage_id', flat=True).distinct()
            month_usages = usage_records.filter(id__in=month_usage_ids)
            
            month_cycles = month_usages.aggregate(Sum('cycles'))['cycles__sum'] or 0
            month_duration = sum(usage.duration_minutes for usage in month_usages)
            
            total_fabric_cycles += month_cycles
            fabric_weight_total += month_weight
            total_fabric_duration += month_duration
            
            # Add to grand totals
            monthly_grand_totals['cycles'][month_num - 1] += month_cycles
            monthly_grand_totals['weight'][month_num - 1] += month_weight
            monthly_grand_totals['duration'][month_num - 1] += month_duration
            
            monthly_data.append({
                'cycles': month_cycles,
                'weight': float(month_weight),
                'duration': month_duration,
            })
        
        fabric_matrix.append({
            'fabric': fabric,
            'fabric_name': fabric.name,  # Add fabric name for JavaScript
            'months': monthly_data,
            'total_cycles': total_fabric_cycles,
            'total_weight': float(fabric_weight_total),
            'total_duration': total_fabric_duration,
        })
    
    # Serialize fabric matrix for JavaScript
    fabric_matrix_json = json.dumps(fabric_matrix, default=str)
    month_names_json = json.dumps([calendar.month_name[m] for m in range(1, 13)])
    
    # Calculate grand totals
    grand_total_cycles = sum(monthly_grand_totals['cycles'])
    grand_total_weight = sum(monthly_grand_totals['weight'])
    grand_total_duration = sum(monthly_grand_totals['duration'])
    
    # Prepare monthly totals list for template
    monthly_totals_list = []
    for i in range(12):
        monthly_totals_list.append({
            'cycles': monthly_grand_totals['cycles'][i],
            'weight': float(monthly_grand_totals['weight'][i]),
            'duration': monthly_grand_totals['duration'][i],
        })
    
    # Monthly usage report: metric rows x 12 month columns
    rep_runs = [0] * 12
    rep_days = [set() for _ in range(12)]
    rep_load_sum = [0.0] * 12
    rep_load_n = [0] * 12
    for u in usage_records:
        i = u.date.month - 1
        rep_runs[i] += 1
        rep_days[i].add(u.date)
        if u.fill_percentage is not None:
            rep_load_sum[i] += float(u.fill_percentage)
            rep_load_n[i] += 1
    rep_cycles = monthly_grand_totals['cycles']
    rep_duration = monthly_grand_totals['duration']
    usage_report = [
        {'label': 'Runs', 'months': rep_runs, 'total': sum(rep_runs)},
        {'label': 'Cycles', 'months': rep_cycles, 'total': grand_total_cycles},
        {'label': 'Kg processed', 'months': monthly_grand_totals['weight'],
         'total': grand_total_weight},
        {'label': 'Run time (min)', 'months': rep_duration,
         'total': grand_total_duration},
        {'label': 'Days used', 'months': [len(d) for d in rep_days],
         'total': days_used},
        {'label': 'Avg load %',
         'months': [round(rep_load_sum[i] / rep_load_n[i], 1) if rep_load_n[i] else None
                    for i in range(12)],
         'total': avg_load_pct},
        {'label': 'Avg min / cycle',
         'months': [round(rep_duration[i] / rep_cycles[i], 1) if rep_cycles[i] else None
                    for i in range(12)],
         'total': avg_cycle_minutes},
    ]

    # Fabrics with data, in workbook row order, for the usage report tables.
    report_fabrics = [
        row for row in fabric_matrix if row['total_cycles'] or row['total_weight']
    ]
    by_name = {r['fabric_name']: r for r in report_fabrics}
    report_fabrics = [
        {**by_name[n],
         'share': (round(by_name[n]['total_weight'] / float(grand_total_weight) * 100, 1)
                   if grand_total_weight else 0)}
        for n in workbook_calc.workbook_fabric_order(by_name.keys())
    ]

    # Detergent litres per month for this machine: monthly entries first,
    # per-run records fill months without a monthly entry.
    monthly_override = {}
    for mc in DetergentMonthlyConsumption.objects.filter(
            machine=machine, year=start_date.year):
        monthly_override[(mc.detergent_id, mc.month - 1)] = mc.liters
    machine_det_months = {}
    for (det_id, mo), liters in monthly_override.items():
        machine_det_months.setdefault(det_id, [Decimal('0')] * 12)[mo] += liters
    for row in (DetergentUsage.objects
            .filter(usage__machine=machine,
                    usage__date__gte=start_date, usage__date__lte=end_date)
            .values('detergent_id', 'usage__date__month')
            .annotate(ml=Sum('quantity_ml'))):
        mo = row['usage__date__month'] - 1
        if (row['detergent_id'], mo) in monthly_override:
            continue
        machine_det_months.setdefault(row['detergent_id'], [Decimal('0')] * 12)[mo] += (
            row['ml'] or Decimal('0')) / Decimal('1000')
    det_names = dict(Detergent.objects.values_list('id', 'name'))
    machine_detergents = [
        {'name': det_names.get(det_id, 'Unknown'),
         'months': months, 'total': sum(months)}
        for det_id, months in machine_det_months.items()
    ]
    machine_detergents.sort(key=lambda r: r['name'])
    machine_det_total = [sum(d['months'][i] for d in machine_detergents)
                         for i in range(12)]

    # Recent usage (last 10)
    recent_usage = usage_records.prefetch_related('fabric_records__fabric_type')[:10]
    
    # Prepare form for edit modal
    machine_form = LaundryMachineForm()
    
    context = {
        'machine': machine,
        'date_from': date_from,
        'date_to': date_to,
        'total_cycles': total_cycles,
        'days_used': days_used,
        'total_fabric_weight': total_fabric_weight,
        'total_duration': total_duration,
        'average_cycles_per_day': average_cycles_per_day,
        'average_duration_per_use': average_duration_per_use,
        'average_fabric_per_cycle': average_fabric_per_cycle,
        'capacity_theoretical': capacity_theoretical,
        'capacity_utilization': capacity_utilization,
        'avg_load_pct': avg_load_pct,
        'avg_cycle_minutes': avg_cycle_minutes,
        'avg_standard_minutes': avg_standard_minutes,
        'runs_on_or_below_standard': runs_on_or_below_standard,
        'runs_above_standard': runs_above_standard,
        'runs_without_standard': runs_without_standard,
        'total_runs': total_runs,
        'total_hours': total_hours,
        'last_used': last_used,
        'fabric_matrix': fabric_matrix,
        'fabric_matrix_json': fabric_matrix_json,
        'month_names': [calendar.month_name[m] for m in range(1, 13)],
        'month_names_json': month_names_json,
        'recent_usage': recent_usage,
        'machine_form': machine_form,
        'monthly_totals_list': monthly_totals_list,
        'usage_report': usage_report,
        'report_fabrics': report_fabrics,
        'machine_detergents': machine_detergents,
        'machine_det_total': machine_det_total,
        'machine_det_grand': sum(machine_det_total),
        'grand_total_cycles': grand_total_cycles,
        'grand_total_weight': float(grand_total_weight),
        'grand_total_duration': grand_total_duration,
    }
    return render(request, 'laundry/view_machine.html', context)


@login_required
def machine_types(request):
    """Manage machine types"""
    machine_types = MachineType.objects.prefetch_related('machines')
    month_start = timezone.localdate().replace(day=1)
    
    # Calculate statistics
    total_machines = LaundryMachine.objects.count()
    active_machines = LaundryMachine.objects.filter(is_active=True).count()
    unassigned_machines = LaundryMachine.objects.filter(machine_type__isnull=True).count()
    total_machines_by_type = []
    for mtype in machine_types:
        machines = list(mtype.machines.all())
        month_usage = LaundryUsage.objects.filter(machine__machine_type=mtype, date__gte=month_start)
        total_machines_by_type.append({
            'type': mtype,
            'count': len(machines),
            'active_count': sum(1 for m in machines if m.is_active),
            'capacity': sum((m.capacity_kg for m in machines), Decimal('0')),
            'machines': machines,
            'month_runs': month_usage.count(),
            'month_cycles': month_usage.aggregate(total=Sum('cycles'))['total'] or 0,
        })
    
    # Handle machine type form submission
    machine_type_form = MachineTypeForm()
    if request.method == 'POST':
        machine_type_form = MachineTypeForm(request.POST)
        if machine_type_form.is_valid():
            machine_type_form.save()
            messages.success(request, 'Machine type added successfully!')
            return redirect('laundry:machine_types')
    
    context = {
        'machine_types': machine_types,
        'total_machine_types': machine_types.count(),
        'total_machines': total_machines,
        'active_machines': active_machines,
        'unassigned_machines': unassigned_machines,
        'avg_per_type': total_machines / len(total_machines_by_type) if total_machines_by_type else 0,
        'total_machines_by_type': total_machines_by_type,
        'machine_type_form': machine_type_form,
        'open_form': request.method == 'POST',
    }
    return render(request, 'laundry/machine_types.html', context)


@login_required
def fabric_types(request):
    """Manage fabric types"""
    fabric_types = FabricType.objects.all()
    
    # Calculate statistics
    total_fabric_records = LaundryFabricRecord.objects.count()
    total_weight_all = LaundryFabricRecord.objects.aggregate(Sum('weight_kg'))['weight_kg__sum'] or Decimal('0')
    
    # Handle fabric type form submission
    fabric_type_form = FabricTypeForm()
    if request.method == 'POST':
        fabric_type_form = FabricTypeForm(request.POST)
        if fabric_type_form.is_valid():
            fabric_type_form.save()
            messages.success(request, 'Fabric type added successfully!')
            return redirect('laundry:fabric_types')
    
    context = {
        'fabric_types': fabric_types,
        'total_fabric_types': fabric_types.count(),
        'total_fabric_records': total_fabric_records,
        'total_weight_all': total_weight_all,
        'fabric_type_form': fabric_type_form,
    }
    return render(request, 'laundry/fabric_types.html', context)


@login_required
def detergent_list(request):
    """Manage detergents"""
    detergents = Detergent.objects.all()
    
    # Calculate statistics
    total_detergent_records = DetergentUsage.objects.count()
    total_detergent_all = DetergentUsage.objects.aggregate(Sum('quantity_ml'))['quantity_ml__sum'] or Decimal('0')
    
    # Handle detergent form submission
    detergent_form = DetergentForm()
    if request.method == 'POST':
        detergent_form = DetergentForm(request.POST)
        if detergent_form.is_valid():
            detergent_form.save()
            messages.success(request, 'Detergent added successfully!')
            return redirect('laundry:detergent_list')
    
    context = {
        'detergents': detergents,
        'total_detergents': detergents.count(),
        'total_detergent_records': total_detergent_records,
        'total_detergent_all': total_detergent_all,
        'detergent_form': detergent_form,
    }
    return render(request, 'laundry/detergent_list.html', context)


@login_required
def reports(request):
    """Laundry reports and analytics"""
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    machine_id = request.GET.get('machine')
    machine_type_id = request.GET.get('machine_type')
    
    # Default to last 30 days
    if not date_from:
        date_from = (timezone.now().date() - timedelta(days=30)).strftime('%Y-%m-%d')
    if not date_to:
        date_to = timezone.now().date().strftime('%Y-%m-%d')
    
    # Parse dates
    start_date = datetime.strptime(date_from, '%Y-%m-%d').date()
    end_date = datetime.strptime(date_to, '%Y-%m-%d').date()
    
    # Get usage records with detailed information
    usage_records = LaundryUsage.objects.filter(
        date__gte=start_date,
        date__lte=end_date
    ).select_related('machine', 'machine__machine_type', 'operator').prefetch_related(
        'fabric_records__fabric_type', 'detergent_records__detergent'
    ).order_by('-date', '-start_time')

    if machine_id:
        usage_records = usage_records.filter(machine_id=machine_id)
    if machine_type_id:
        usage_records = usage_records.filter(machine__machine_type_id=machine_type_id)

    # The supplied operation worksheet has no detergent columns, so report the
    # separately registered detergent log against the same date/machine filters.
    detergent_usage_records = DetergentUsage.objects.filter(
        usage__in=usage_records
    ).select_related(
        'usage__machine', 'usage__machine__machine_type', 'usage__operator', 'detergent'
    ).order_by('-usage__date', '-usage__start_time')
    detergent_total_ml = detergent_usage_records.aggregate(
        Sum('quantity_ml')
    )['quantity_ml__sum'] or Decimal('0')
    detergent_record_count = detergent_usage_records.count()
    detergent_product_count = detergent_usage_records.exclude(
        detergent__isnull=True
    ).values('detergent_id').distinct().count()
    
    # Prepare detailed breakdown for each usage record
    detailed_usage = []
    for usage in usage_records:
        fabric_breakdown = []
        total_weight_kg = Decimal('0')
        for fr in usage.fabric_records.all():
            fabric_breakdown.append({
                'fabric_name': fr.fabric_type.name,
                'weight_kg': fr.weight_kg,
            })
            total_weight_kg += fr.weight_kg

        detergent_breakdown = []
        for dr in usage.detergent_records.all():
            detergent_breakdown.append({
                'detergent_name': dr.detergent.name if dr.detergent else '-',
                'quantity_ml': dr.quantity_ml,
            })

        duration_minutes = usage.duration_minutes

        if usage.standard_cycle_minutes is None:
            cycle_flag = 'none'
        elif usage.average_cycle_minutes > usage.standard_cycle_minutes:
            cycle_flag = 'above'
        else:
            cycle_flag = 'ok'

        detailed_usage.append({
            'usage': usage,
            'machine_id': usage.machine_id,
            'machine_name': usage.machine.name,
            'machine_type': usage.machine.machine_type.name if usage.machine.machine_type else '-',
            'date': usage.date,
            'start_time': usage.start_time,
            'end_time': usage.end_time,
            'cycles': usage.cycles,
            'duration_minutes': duration_minutes,
            'average_cycle_minutes': usage.average_cycle_minutes,
            'program': usage.program,
            'temperature_c': usage.temperature_c,
            'fill_percentage': usage.fill_percentage,
            'shift': usage.get_shift_display() if usage.shift else '',
            'standard_cycle_minutes': usage.standard_cycle_minutes,
            'cycle_time_alert_minutes': usage.cycle_time_alert_minutes,
            'cycle_time_status': usage.cycle_time_status,
            'cycle_flag': cycle_flag,
            'total_weight_kg': total_weight_kg,
            'operator': usage.operator.username if usage.operator else '-',
            'fabric_breakdown': fabric_breakdown,
            'detergent_breakdown': detergent_breakdown,
        })
    
    # Machine-specific statistics follow the selected equipment filters.
    machine_options = LaundryMachine.objects.filter(is_active=True).select_related('machine_type')
    machines = machine_options
    if machine_id:
        machines = machines.filter(id=machine_id)
    if machine_type_id:
        machines = machines.filter(machine_type_id=machine_type_id)
    machine_stats = []
    for machine in machines:
        machine_usage = usage_records.filter(machine=machine)
        total_cycles = machine_usage.aggregate(Sum('cycles'))['cycles__sum'] or 0
        
        # Calculate total duration for this machine
        total_duration = sum(usage.duration_minutes for usage in machine_usage)
        
        # Calculate total fabric weight for this machine
        machine_fabric_records = LaundryFabricRecord.objects.filter(
            usage__machine=machine,
            usage__date__gte=start_date,
            usage__date__lte=end_date
        )
        total_fabric_weight = machine_fabric_records.aggregate(Sum('weight_kg'))['weight_kg__sum'] or Decimal('0')
        
        # Days used
        days_used = machine_usage.order_by().values('date').distinct().count()
        
        machine_stats.append({
            'machine': machine,
            'total_cycles': total_cycles,
            'total_duration': total_duration,
            'total_fabric_weight': total_fabric_weight,
            'days_used': days_used,
            'average_cycles_per_day': round(total_cycles / days_used, 2) if days_used > 0 else 0,
            'runs': machine_usage.count(),
        })

    # Overall machine usage statistics
    total_all_cycles = sum(stat['total_cycles'] for stat in machine_stats)
    total_all_duration = sum(stat['total_duration'] for stat in machine_stats)
    total_all_fabric_weight = sum(stat['total_fabric_weight'] for stat in machine_stats)
    total_all_days_used = sum(stat['days_used'] for stat in machine_stats)
    active_days = usage_records.order_by().values('date').distinct().count()
    total_runs = usage_records.count()
    total_all_hours = round(total_all_duration / 60, 1)

    for stat in machine_stats:
        stat['cycle_share'] = round(stat['total_cycles'] / total_all_cycles * 100, 1) if total_all_cycles else 0
    machine_stats.sort(key=lambda x: x['total_cycles'], reverse=True)
    
    # Highly performing machines by type
    machine_types = MachineType.objects.all()
    top_machines_by_type = []
    for mtype in machine_types:
        type_machines = [stat for stat in machine_stats if stat['machine'].machine_type == mtype]
        if type_machines:
            # Sort by total cycles
            sorted_machines = sorted(type_machines, key=lambda x: x['total_cycles'], reverse=True)
            top_machines_by_type.append({
                'type': mtype,
                'top_machine': sorted_machines[0] if sorted_machines else None,
                'total_machines': len(type_machines),
            })
    
    # Fabric matrix data (monthly)
    fabrics = FabricType.objects.all()
    fabric_matrix = []
    fabric_month_totals = [Decimal('0')] * 12
    fabric_grand_total = Decimal('0')
    for fabric in fabrics:
        monthly_data = []
        total_weight = Decimal('0')
        for month_num in range(1, 13):
            first_of_month = date(start_date.year, month_num, 1)
            last_of_month = date(start_date.year, month_num, calendar.monthrange(start_date.year, month_num)[1])
            month_start = max(first_of_month, start_date)
            month_end = min(last_of_month, end_date)
            
            # Get fabric records for this month
            month_fabric = LaundryFabricRecord.objects.none()
            if month_start <= month_end:
                month_fabric = LaundryFabricRecord.objects.filter(
                    fabric_type=fabric,
                    usage__machine__in=machines,
                    usage__date__gte=month_start,
                    usage__date__lte=month_end
                )
            weight = month_fabric.aggregate(Sum('weight_kg'))['weight_kg__sum'] or Decimal('0')
            total_weight += weight
            fabric_month_totals[month_num - 1] += weight

            monthly_data.append({
                'weight': weight,
            })

        fabric_grand_total += total_weight
        fabric_matrix.append({
            'fabric': fabric,
            'months': monthly_data,
            'total_weight': total_weight,
            'has_data': total_weight > 0,
        })

    for row in fabric_matrix:
        row['share'] = round(float(row['total_weight'] / fabric_grand_total) * 100, 1) if fabric_grand_total else 0
    
    # Detergent matrix data (monthly)
    detergents = Detergent.objects.all()
    detergent_matrix = []
    detergent_month_totals = [Decimal('0')] * 12
    detergent_grand_total = Decimal('0')
    for detergent in detergents:
        monthly_data = []
        total_ml = Decimal('0')
        for month_num in range(1, 13):
            first_of_month = date(start_date.year, month_num, 1)
            last_of_month = date(start_date.year, month_num, calendar.monthrange(start_date.year, month_num)[1])
            month_start = max(first_of_month, start_date)
            month_end = min(last_of_month, end_date)
            
            # Get detergent usage for this month
            month_detergent = DetergentUsage.objects.none()
            if month_start <= month_end:
                month_detergent = DetergentUsage.objects.filter(
                    detergent=detergent,
                    usage__machine__in=machines,
                    usage__date__gte=month_start,
                    usage__date__lte=month_end
                )
            ml = month_detergent.aggregate(Sum('quantity_ml'))['quantity_ml__sum'] or Decimal('0')
            total_ml += ml
            detergent_month_totals[month_num - 1] += ml

            monthly_data.append({
                'ml': ml,
            })

        detergent_grand_total += total_ml
        detergent_matrix.append({
            'detergent': detergent,
            'months': monthly_data,
            'total_ml': total_ml,
            'has_data': total_ml > 0,
        })

    for row in detergent_matrix:
        row['share'] = round(float(row['total_ml'] / detergent_grand_total) * 100, 1) if detergent_grand_total else 0
    
    context = {
        'date_from': date_from,
        'date_to': date_to,
        'machine_id': machine_id,
        'machine_type_id': machine_type_id,
        'machines': machine_options,
        'machine_types': MachineType.objects.filter(machines__is_active=True).distinct(),
        'detailed_usage': detailed_usage,
        'detergent_usage_records': detergent_usage_records,
        'detergent_total_ml': detergent_total_ml,
        'detergent_total_liters': detergent_total_ml / Decimal('1000'),
        'detergent_record_count': detergent_record_count,
        'detergent_product_count': detergent_product_count,
        'machine_stats': machine_stats,
        'total_all_cycles': total_all_cycles,
        'total_all_duration': total_all_duration,
        'total_all_fabric_weight': total_all_fabric_weight,
        'total_all_days_used': total_all_days_used,
        'active_days': active_days,
        'total_runs': total_runs,
        'total_all_hours': total_all_hours,
        'top_machines_by_type': top_machines_by_type,
        'month_names': [calendar.month_name[m] for m in range(1, 13)],
        'fabric_matrix': fabric_matrix,
        'fabric_month_totals': fabric_month_totals,
        'fabric_grand_total': fabric_grand_total,
        'detergent_matrix': detergent_matrix,
        'detergent_month_totals': detergent_month_totals,
        'detergent_grand_total': detergent_grand_total,
        'report_year': start_date.year,
        'spans_years': start_date.year != end_date.year,
    }
    return render(request, 'laundry/reports.html', context)


# ==================== API ENDPOINTS ====================

@csrf_exempt
def api_machine_types(request):
    """API endpoint to get all machine types"""
    # Check if user is authenticated
    if not request.user.is_authenticated:
        return JsonResponse({'success': False, 'error': 'Authentication required'}, status=401)
        
    machine_types = MachineType.objects.all()
    data = []
    for mtype in machine_types:
        data.append({
            'id': mtype.id,
            'name': mtype.name,
            'description': mtype.description,
        })
    return JsonResponse(data, safe=False)


@csrf_exempt
@login_required
def api_machines(request):
    """API endpoint to get all machines"""
    machines = LaundryMachine.objects.select_related('machine_type').all()
    data = []
    for machine in machines:
        data.append({
            'id': machine.id,
            'name': machine.name,
            'model': machine.model,
            'capacity_kg': str(machine.capacity_kg),
            'location': machine.location,
            'is_active': machine.is_active,
            'machine_type': machine.machine_type.name if machine.machine_type else None,
        })
    return JsonResponse(data, safe=False)


@csrf_exempt
@login_required
def api_fabric_types(request):
    """API endpoint to get all fabric types"""
    fabrics = FabricType.objects.all()
    data = []
    for fabric in fabrics:
        data.append({
            'id': fabric.id,
            'name': fabric.name,
            'wash_temperature': fabric.wash_temperature,
        })
    return JsonResponse(data, safe=False)


@csrf_exempt
@login_required
def api_detergents(request):
    """API endpoint to get all detergents"""
    detergents = Detergent.objects.all()
    data = []
    for detergent in detergents:
        data.append({
            'id': detergent.id,
            'name': detergent.name,
            'brand': detergent.brand,
        })
    return JsonResponse(data, safe=False)


@csrf_exempt
@login_required
def api_daily_usage(request, machine_id):
    """API endpoint to get daily usage data for a specific machine and date range"""
    try:
        machine = get_object_or_404(LaundryMachine, id=machine_id)
        date_from = request.GET.get('date_from')
        date_to = request.GET.get('date_to')
        
        if not date_from or not date_to:
            return JsonResponse({'success': False, 'error': 'Date range required'}, status=400)
        
        start_date = datetime.strptime(date_from, '%Y-%m-%d').date()
        end_date = datetime.strptime(date_to, '%Y-%m-%d').date()
        
        # Get usage records for the date range
        usage_records = machine.usage_records.filter(
            date__gte=start_date,
            date__lte=end_date
        ).select_related('operator').prefetch_related('fabric_records__fabric_type')
        
        daily_data = []
        for usage in usage_records:
            fabric_records = usage.fabric_records.all()
            for fr in fabric_records:
                daily_data.append({
                    'date': usage.date.strftime('%Y-%m-%d'),
                    'fabric_type': fr.fabric_type.name,
                    'cycles': usage.cycles,
                    'weight': float(fr.weight_kg),
                    'duration': usage.duration_minutes,
                    'average_cycle_minutes': usage.average_cycle_minutes,
                    'program': usage.program,
                    'temperature_c': float(usage.temperature_c) if usage.temperature_c is not None else None,
                    'fill_percentage': float(usage.fill_percentage) if usage.fill_percentage is not None else None,
                    'shift': usage.get_shift_display() if usage.shift else None,
                    'standard_cycle_minutes': usage.standard_cycle_minutes,
                    'cycle_time_alert_minutes': usage.cycle_time_alert_minutes,
                    'start_time': usage.start_time.strftime('%H:%M') if usage.start_time else None,
                    'end_time': usage.end_time.strftime('%H:%M') if usage.end_time else None,
                    'operator': usage.operator.username if usage.operator else None
                })
        
        return JsonResponse({'success': True, 'data': daily_data})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@csrf_exempt
@login_required
@require_POST
def api_edit_machine(request):
    """API endpoint to edit an existing machine"""
    try:
        machine_id = request.POST.get('machine_id')
        machine_type_id = request.POST.get('machine_type')
        name = request.POST.get('name')
        model = request.POST.get('model', '')
        capacity_kg = request.POST.get('capacity_kg')
        location = request.POST.get('location', '')
        is_active = str(request.POST.get('is_active', '')).lower() in ('true', 'on', '1')
        notes = request.POST.get('notes', '')

        if not machine_id or not name or not capacity_kg:
            return JsonResponse({'success': False, 'error': 'Machine ID, name, and capacity are required.'}, status=400)

        machine = get_object_or_404(LaundryMachine, id=machine_id)
        
        machine.name = name
        machine.model = model
        machine.capacity_kg = capacity_kg
        machine.location = location
        machine.is_active = is_active
        machine.notes = notes
        
        if machine_type_id:
            machine_type = get_object_or_404(MachineType, id=machine_type_id)
            machine.machine_type = machine_type
        
        machine.save()
        return JsonResponse({'success': True, 'machine_id': machine.id})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@csrf_exempt
@login_required
@require_POST
def api_add_machine(request):
    """API endpoint to add a new machine"""
    try:
        machine_type_id = request.POST.get('machine_type')
        name = request.POST.get('name')
        model = request.POST.get('model', '')
        capacity_kg = request.POST.get('capacity_kg')
        location = request.POST.get('location', '')
        notes = request.POST.get('notes', '')

        if not name or not capacity_kg:
            return JsonResponse({'success': False, 'error': 'Name and capacity are required.'}, status=400)

        machine_data = {
            'name': name,
            'model': model,
            'capacity_kg': capacity_kg,
            'location': location,
            'notes': notes
        }
        
        if machine_type_id:
            machine_type = get_object_or_404(MachineType, id=machine_type_id)
            machine_data['machine_type'] = machine_type

        machine = LaundryMachine.objects.create(**machine_data)
        return JsonResponse({'success': True, 'machine_id': machine.id})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@csrf_exempt
@require_POST
def api_add_machine_type(request):
    """API endpoint to add a new machine type"""
    try:
        # Check if user is authenticated
        if not request.user.is_authenticated:
            return JsonResponse({'success': False, 'error': 'Authentication required'}, status=401)
            
        name = request.POST.get('name')
        description = request.POST.get('description', '')
        notes = request.POST.get('notes', '')

        if not name:
            return JsonResponse({'success': False, 'error': 'Machine type name is required.'}, status=400)

        area = request.POST.get('area', 'WASHING')
        valid_areas = {choice[0] for choice in MachineType.AREA_CHOICES}
        machine_type = MachineType.objects.create(
            name=name,
            area=area if area in valid_areas else 'WASHING',
            description=description,
            notes=notes
        )
        return JsonResponse({'success': True, 'machine_type_id': machine_type.id})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


def _resolve_program(value):
    """Find a WashProgram by pk or code; None when not found/empty."""
    if not value:
        return None
    value = str(value).strip()
    if value.isdigit():
        program = WashProgram.objects.filter(pk=int(value)).first()
        if program:
            return program
    return WashProgram.objects.filter(code__iexact=value).first()


@csrf_exempt
@login_required
@require_POST
def api_add_fabric(request):
    """API endpoint to add a new fabric type"""
    try:
        name = request.POST.get('name')
        wash_temperature = request.POST.get('wash_temperature', '')
        description = request.POST.get('description', '')
        notes = request.POST.get('notes', '')

        if not name:
            return JsonResponse({'success': False, 'error': 'Fabric name is required.'}, status=400)

        fabric = FabricType.objects.create(
            name=name,
            wash_temperature=wash_temperature,
            wash_program=_resolve_program(request.POST.get('wash_program'))
                or WashProgram.objects.order_by('code').first(),
            description=description,
            notes=notes
        )
        return JsonResponse({'success': True, 'fabric_id': fabric.id})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@csrf_exempt
@login_required
@require_POST
def api_add_detergent(request):
    """API endpoint to add a new detergent"""
    try:
        name = request.POST.get('name')
        brand = request.POST.get('brand', '')
        description = request.POST.get('description', '')
        notes = request.POST.get('notes', '')

        if not name:
            return JsonResponse({'success': False, 'error': 'Detergent name is required.'}, status=400)

        def _decimal(key):
            raw = request.POST.get(key)
            try:
                return Decimal(raw) if raw not in (None, '') else None
            except Exception:
                return None

        applied_raw = request.POST.get('applied_program', '')
        detergent = Detergent.objects.create(
            name=name,
            brand=brand,
            applied_program=None if applied_raw.upper() in ('', 'ALL')
                else _resolve_program(applied_raw),
            standard_dose_grams_per_kg=_decimal('standard_dose_grams_per_kg'),
            container_size_liters=_decimal('container_size_liters'),
            local_price_per_container=_decimal('local_price_per_container'),
            cost_per_liter_eur=_decimal('cost_per_liter_eur'),
            description=description,
            notes=notes
        )
        return JsonResponse({'success': True, 'detergent_id': detergent.id})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@csrf_exempt
@login_required
@require_POST
def api_add_usage(request):
    """API endpoint used by the dashboard usage modal."""
    try:
        usage = _create_usage_from_post(request)
        return JsonResponse({'success': True, 'usage_id': usage.id})
    except ValueError as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


def _requested_year(request, default=None):
    try:
        return int(request.GET.get('year') or default or timezone.localdate().year)
    except (TypeError, ValueError):
        return default or timezone.localdate().year


@login_required
def shoes(request):
    """Shoes washed log with monthly totals, mirroring the workbook Shoes sheet."""
    year = _requested_year(request)

    shoe_form = ShoeWashLogForm(initial={'date': timezone.localdate()})
    open_form = False
    if request.method == 'POST':
        shoe_form = ShoeWashLogForm(request.POST)
        if shoe_form.is_valid():
            data = shoe_form.cleaned_data
            log, created = ShoeWashLog.objects.update_or_create(
                date=data['date'],
                defaults={
                    'medical_pairs': data['medical_pairs'],
                    'non_medical_pairs': data['non_medical_pairs'],
                    'notes': data['notes'],
                    'recorded_by': request.user,
                },
            )
            messages.success(
                request,
                f"Shoes record for {log.date:%b %d, %Y} {'saved' if created else 'updated'}!"
            )
            return redirect(f"{request.path}?year={log.date.year}")
        open_form = True

    monthly = workbook_calc.shoes_monthly(year)
    logs = ShoeWashLog.objects.filter(
        date__year=year).select_related('recorded_by')
    context = {
        'year': year,
        'shoe_form': shoe_form,
        'open_form': open_form,
        'monthly': monthly,
        'month_labels': workbook_calc.MONTH_LABELS,
        'logs': logs,
        'total_pairs': monthly['year_total'],
        'medical_total': sum(monthly['medical']),
        'non_medical_total': sum(monthly['non_medical']),
        'days_recorded': monthly['days'],
    }
    return render(request, 'laundry/shoes.html', context)


@login_required
def detergent_detail(request, detergent_id):
    """Detail page for one detergent: info, monthly usage, stock, standards."""
    detergent = get_object_or_404(Detergent, id=detergent_id)
    year = _requested_year(request)
    report = next(
        (d for d in workbook_calc.detergent_report(year)
         if d['detergent'].pk == detergent.pk), None)
    machine_rows = [
        {'name': name, 'months': months, 'total': sum(months)}
        for name, months in (report['actual_by_machine'].items() if report else [])
    ]
    context = {
        'year': year,
        'detergent': detergent,
        'report': report,
        'machine_rows': machine_rows,
        'month_labels': workbook_calc.MONTH_LABELS,
        'movements': DetergentStockMovement.objects.filter(
            detergent=detergent, date__year=year).order_by('-date')[:15],
        'consumption_entries': DetergentMonthlyConsumption.objects.filter(
            detergent=detergent, year=year).select_related('machine').order_by('month'),
        'standards': MachineDosingStandard.objects.filter(
            detergent=detergent).select_related('machine', 'applies_to'),
    }
    return render(request, 'laundry/detergent_detail.html', context)


@login_required
def detergent_stock(request):
    """Detergent stock ledger, monthly consumption and dosing standards."""
    year = _requested_year(request)

    movement_form = DetergentStockMovementForm(initial={'date': timezone.localdate()})
    consumption_form = DetergentMonthlyConsumptionForm(initial={'year': year})
    dosing_form = MachineDosingStandardForm()
    open_modal = None

    if request.method == 'POST':
        kind = request.POST.get('form_kind')
        if kind == 'movement':
            movement_form = DetergentStockMovementForm(request.POST)
            if movement_form.is_valid():
                movement_form.save()
                messages.success(request, 'Stock movement recorded!')
                return redirect(f"{request.path}?year={year}")
            open_modal = 'movement'
        elif kind == 'consumption':
            if request.POST.get('entry_mode') == 'refill':
                try:
                    detergent = Detergent.objects.get(pk=request.POST.get('refill_detergent'))
                    refill_date = datetime.strptime(
                        request.POST.get('refill_date', ''), '%Y-%m-%d').date()
                    liters = Decimal(request.POST.get('refill_liters') or '0')
                    movement_type = request.POST.get('refill_type')
                    if movement_type not in ('ARRIVAL', 'LOCAL_PURCHASE'):
                        movement_type = 'LOCAL_PURCHASE'
                    DetergentStockMovement.objects.create(
                        detergent=detergent, movement_type=movement_type,
                        date=refill_date, liters=liters,
                        reference=request.POST.get('reference', ''),
                        unit_cost=Decimal(request.POST['unit_cost'])
                            if request.POST.get('unit_cost') else None,
                        notes=request.POST.get('notes', ''))
                    messages.success(
                        request,
                        f'Refill recorded: {liters} L of {detergent.name} on {refill_date}.')
                    return redirect(f"{request.path}?year={year}")
                except (Detergent.DoesNotExist, ValueError, InvalidOperation) as exc:
                    messages.error(request, f'Check the refill values: {exc}')
                    open_modal = 'consumption'
            else:
                consumption_form = DetergentMonthlyConsumptionForm(request.POST)
                if consumption_form.is_valid():
                    obj, created = DetergentMonthlyConsumption.objects.update_or_create(
                        detergent=consumption_form.cleaned_data['detergent'],
                        machine=consumption_form.cleaned_data['machine'],
                        year=consumption_form.cleaned_data['year'],
                        month=consumption_form.cleaned_data['month'],
                        defaults={
                            'liters': consumption_form.cleaned_data['liters'],
                            'notes': consumption_form.cleaned_data['notes'],
                        },
                    )
                    machine_label = obj.machine.name if obj.machine else 'product level'
                    messages.success(
                        request,
                        f"Monthly consumption {'recorded' if created else 'updated'} for "
                        f"{obj.detergent.name} ({machine_label}, {obj.month}/{obj.year})!"
                    )
                    return redirect(f"{request.path}?year={year}")
                open_modal = 'consumption'
        elif kind == 'dosing':
            dosing_form = MachineDosingStandardForm(request.POST)
            if dosing_form.is_valid():
                obj, created = MachineDosingStandard.objects.update_or_create(
                    detergent=dosing_form.cleaned_data['detergent'],
                    machine=dosing_form.cleaned_data['machine'],
                    applies_to=dosing_form.cleaned_data['applies_to'],
                    defaults={'grams_per_cycle': dosing_form.cleaned_data['grams_per_cycle']},
                )
                messages.success(
                    request,
                    f"Dosing standard {'saved' if created else 'updated'} for "
                    f"{obj.detergent.name}!"
                )
                return redirect(f"{request.path}?year={year}")
            open_modal = 'dosing'

    report = workbook_calc.detergent_report(year)
    current_month = timezone.localdate().month if year == timezone.localdate().year else None
    status = []
    for entry in report:
        idx = current_month - 1 if current_month else None
        status.append({
            'detergent': entry['detergent'],
            'stock_now': entry['stock_end'][idx] if idx is not None else None,
            'days_left': entry['days_of_stock'][idx] if idx is not None else None,
            'runout': entry['runout_estimate'][idx] if idx is not None else None,
            'used_this_year': entry['total_actual'],
        })

    context = {
        'year': year,
        'status': status,
        'movements': DetergentStockMovement.objects.filter(
            date__year=year).select_related('detergent'),
        'consumption_entries': DetergentMonthlyConsumption.objects.filter(
            year=year).select_related('detergent', 'machine'),
        'standards': MachineDosingStandard.objects.select_related(
            'detergent', 'machine').all(),
        'movement_form': movement_form,
        'consumption_form': consumption_form,
        'dosing_form': dosing_form,
        'open_modal': open_modal,
        'today': timezone.localdate(),
    }
    return render(request, 'laundry/detergent_stock.html', context)


@login_required
def monthly_closing(request):
    """Monthly closing wizard: enter consumption per detergent, auto-calc closing stock and carry forward."""
    from calendar import monthrange
    today = timezone.localdate()
    year = int(request.GET.get('year', today.year))
    month = int(request.GET.get('month', today.month))

    # Validate month
    if month < 1 or month > 12:
        messages.error(request, 'Invalid month.')
        return redirect('laundry:detergent_stock')

    # Calculate month boundaries
    first_of_month = date(year, month, 1)
    last_of_month = date(year, month, monthrange(year, month)[1])

    # Get all detergents
    detergents = Detergent.objects.all()

    if request.method == 'POST':
        from django.db import transaction
        with transaction.atomic():
            for det in detergents:
                # Get values from POST
                opening_str = request.POST.get(f'opening_{det.id}', '0')
                arrivals_str = request.POST.get(f'arrivals_{det.id}', '0')
                purchases_str = request.POST.get(f'purchases_{det.id}', '0')
                consumption_str = request.POST.get(f'consumption_{det.id}', '0')
                notes = request.POST.get(f'notes_{det.id}', '')

                try:
                    opening = Decimal(opening_str or '0')
                    arrivals = Decimal(arrivals_str or '0')
                    purchases = Decimal(purchases_str or '0')
                    consumption = Decimal(consumption_str or '0')
                except:
                    messages.error(request, f'Invalid values for {det.name}')
                    continue

                # Calculate closing stock
                closing = opening + arrivals + purchases - consumption

                # Delete any existing CLOSING movement for this month
                DetergentStockMovement.objects.filter(
                    detergent=det, movement_type='CLOSING',
                    date__year=year, date__month=month
                ).delete()

                # Create CLOSING movement for this month
                DetergentStockMovement.objects.create(
                    detergent=det,
                    movement_type='CLOSING',
                    date=last_of_month,
                    liters=closing,
                    reference=f'Month closing {year}-{month:02d}',
                    notes=notes
                )

                # Delete any existing OPENING movement for next month
                next_year, next_month = (year, month + 1) if month < 12 else (year + 1, 1)
                DetergentStockMovement.objects.filter(
                    detergent=det, movement_type='OPENING',
                    date__year=next_year, date__month=next_month
                ).delete()

                # Create OPENING movement for next month (carrying forward)
                DetergentStockMovement.objects.create(
                    detergent=det,
                    movement_type='OPENING',
                    date=date(next_year, next_month, 1),
                    liters=closing,
                    reference=f'Carried forward from {year}-{month:02d}',
                    notes=notes
                )

        messages.success(request, f'Month {year}-{month:02d} closed successfully. Opening stock carried forward to {next_year}-{next_month:02d}.')
        return redirect('laundry:detergent_stock')

    # GET: calculate current opening stock for each detergent
    # Opening = last stock-set movement before this month (OPENING/COUNT/ADJUSTMENT/CLOSING)
    opening_balances = {}
    for det in detergents:
        last_set = DetergentStockMovement.objects.filter(
            detergent=det,
            movement_type__in=['OPENING', 'COUNT', 'ADJUSTMENT', 'CLOSING'],
            date__lt=first_of_month
        ).order_by('-date').first()
        opening_balances[det.id] = last_set.liters if last_set else Decimal('0')

    # Calculate arrivals and purchases for this month
    arrivals_this_month = {}
    purchases_this_month = {}
    for det in detergents:
        arrivals = DetergentStockMovement.objects.filter(
            detergent=det, movement_type='ARRIVAL',
            date__gte=first_of_month, date__lte=last_of_month
        ).aggregate(Sum('liters'))['liters__sum'] or Decimal('0')
        purchases = DetergentStockMovement.objects.filter(
            detergent=det, movement_type='LOCAL_PURCHASE',
            date__gte=first_of_month, date__lte=last_of_month
        ).aggregate(Sum('liters'))['liters__sum'] or Decimal('0')
        arrivals_this_month[det.id] = arrivals
        purchases_this_month[det.id] = purchases

    # Prepare detergent rows
    detergent_rows = []
    for det in detergents:
        opening = opening_balances[det.id]
        arrivals = arrivals_this_month[det.id]
        purchases = purchases_this_month[det.id]
        detergent_rows.append({
            'detergent': det,
            'opening': opening,
            'arrivals': arrivals,
            'purchases': purchases,
        })

    context = {
        'year': year,
        'month': month,
        'month_name': calendar.month_name[month],
        'detergent_rows': detergent_rows,
    }
    return render(request, 'laundry/monthly_closing.html', context)



@login_required
def annual_report(request):
    """Yearly report mirroring the 2026 workbook sheets."""
    year = _requested_year(request)
    first_year = LaundryUsage.objects.order_by('date').values_list(
        'date__year', flat=True).first()
    current_year = timezone.localdate().year
    years = list(range(first_year or current_year, current_year + 1))
    if year not in years:
        years.append(year)
        years.sort()

    washing = workbook_calc.machine_matrix('WASHING', year)
    hydro = workbook_calc.machine_matrix('HYDRO', year)
    drying = workbook_calc.machine_matrix('DRYING', year)
    for matrix in (washing, hydro, drying):
        matrix['fabric_names'] = workbook_calc.workbook_fabric_order(
            matrix['fabric_names'])

    context = {
        'year': year,
        'years': years,
        'month_labels': workbook_calc.MONTH_LABELS,
        'summary': workbook_calc.summary(year),
        'washing': washing,
        'hydro': hydro,
        'drying': drying,
        'programs': workbook_calc.program_breakdown(year),
        'shoes': workbook_calc.shoes_monthly(year),
        'detergents': workbook_calc.detergent_report(year),
        'detergent_sheet': workbook_calc.detergent_sheet(year),
    }
    return render(request, 'laundry/annual_report.html', context)


@login_required
def import_workbook(request):
    """Upload the yearly workbook .xlsx and import its data into the system."""
    from .importer import WorkbookFormatError, import_workbook as run_import

    year = int(request.POST.get('year') or _requested_year(request))
    context = {'year': year}
    if request.method == 'POST':
        file_obj = request.FILES.get('workbook')
        if not file_obj:
            messages.error(request, 'Choose a workbook file to import.')
        else:
            try:
                stats = run_import(
                    file_obj, year,
                    replace_year_data=bool(request.POST.get('replace')))
                context['stats'] = stats
                messages.success(
                    request,
                    f"Imported {year} workbook: {stats['usages']} operations, "
                    f"{stats['consumption_rows']} consumption rows, "
                    f"{stats['stock_movements']} stock movements, "
                    f"{stats['shoe_logs']} shoe entries.")
            except WorkbookFormatError as exc:
                messages.error(request, str(exc))
            except Exception as exc:
                messages.error(request, f'Import failed: {exc}')
    return render(request, 'laundry/import_workbook.html', context)


@login_required
def export_annual_workbook(request):
    """Download an .xlsx laid out like the yearly laundry workbook."""
    from .excel_export import build_annual_workbook

    year = _requested_year(request)
    output = build_annual_workbook(year)
    filename = f"UGK_H_Laundry_Report_{year}.xlsx"
    response = HttpResponse(
        output,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response
