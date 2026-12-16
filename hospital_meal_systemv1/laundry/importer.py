"""Import the yearly laundry workbook (.xlsx) into the database.

Reads the same fixed layout the Excel export writes back out: machine blocks
of monthly cycles/kg per fabric, the three detergent product blocks, stock
anchors/arrivals/local purchases and the shoes row. Creates or reuses the
setup records (machine types, machines, fabric types, detergents) and
imports the activity data for the requested year.
"""
import calendar
from datetime import date, time
from decimal import Decimal

from django.db import transaction
from openpyxl import load_workbook

from .excel_export import (
    WASHING_BLOCK_HEADERS,
    HYDRO_BLOCK_HEADERS,
    DRYER_BLOCK_HEADERS,
    DETERGENT_MACHINE_ROWS,
    DETERGENT_CONSUMPTION_ROWS,
    DETERGENT_STOCK_ROWS,
    DETERGENT_ARRIVAL_ROWS,
    DETERGENT_PURCHASE_ROWS,
    DETERGENT_DOSING_ROWS,
    DETERGENT_COST_LOCAL_ROWS,
    DETERGENT_NAME_CELLS,
    _norm,
)
from .models import (
    Detergent,
    DetergentMonthlyConsumption,
    DetergentStockMovement,
    DetergentUsage,
    FabricType,
    LaundryFabricRecord,
    LaundryMachine,
    LaundryUsage,
    MachineDosingStandard,
    MachineType,
    ShoeWashLog,
    WashProgram,
)

# Fabric program grouping used by the workbook's theoretical-consumption formulas.
P2_FABRICS = {'BLANKET', 'NONMEDICAL', 'PLURITEX'}

REQUIRED_SHEETS = ['Washing Area', 'Hydroextractors', 'Dryers',
                   'Detergents', 'Shoes', 'Laundry Summary']

# Per-product slot: applied program, C30 dose, small-machine dose.
DETERGENT_DOSING = {
    0: ('P1', 260, 180),   # Sodium Hypochlorite
    1: ('ALL', 260, 180),  # Sgrassatex
    2: ('ALL', 220, 150),  # Neutralizer
}


class WorkbookFormatError(Exception):
    pass


def _cell(ws, row, col):
    value = ws.cell(row=row, column=col).value
    if value is None or isinstance(value, str):
        return Decimal('0')
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal('0')


def _months(ws, row, cols):
    return [_cell(ws, row, c) for c in cols]


def _scan_area_sheet(ws, block_headers):
    """Return [{name, fabrics: {label: {'cycles':[12], 'kg':[12]}}}] per block."""
    blocks = []
    for header_row in block_headers:
        machine_name = ws.cell(row=header_row, column=1).value or ''
        fabrics = {}
        row = header_row + 2
        while row <= ws.max_row:
            label = ws.cell(row=row, column=1).value
            if label is None or _norm(label).startswith('TOT'):
                break
            fabrics[str(label).strip().upper()] = {
                'cycles': _months(ws, row, range(2, 14)),    # B..M
                'kg': _months(ws, row, range(17, 29)),       # Q..AB
            }
            row += 1
        blocks.append({'name': str(machine_name).strip(), 'fabrics': fabrics})
    return blocks


def _get_or_create_machine(name, machine_type):
    machine = LaundryMachine.objects.filter(name__iexact=name).first()
    if machine:
        if machine.machine_type_id != machine_type.pk:
            machine.machine_type = machine_type
            machine.save(update_fields=['machine_type'])
        return machine, False
    return LaundryMachine.objects.create(
        name=name, machine_type=machine_type, capacity_kg=0,
        notes='Imported from workbook'), True


def _program(code):
    program, _ = WashProgram.objects.get_or_create(
        code=code, defaults={'name': f'Program {code[1:]}'})
    return program


def _fabric(name):
    norm = _norm(name)
    program = _program('P2' if norm in P2_FABRICS else 'P1')
    fabric, _ = FabricType.objects.get_or_create(
        name=name, defaults={'wash_program': program})
    return fabric


def _import_area(ws, block_headers, machine_type, year, stats):
    machines = []
    for block in _scan_area_sheet(ws, block_headers):
        name = block['name'] or f'{machine_type.name} {len(machines) + 1}'
        machine, created = _get_or_create_machine(name, machine_type)
        machines.append(machine)
        stats['machines'] += 1 if created else 0
        slot = 0
        for fabric_name, data in block['fabrics'].items():
            fabric = stats['fabrics'].setdefault(
                _norm(fabric_name), _fabric(fabric_name))
            slot += 1
            for month in range(12):
                cycles = int(data['cycles'][month])
                kg = data['kg'][month]
                if cycles <= 0 and kg <= 0:
                    continue
                usage = LaundryUsage.objects.create(
                    machine=machine,
                    date=date(year, month + 1, 15),
                    start_time=time(slot, 0),  # distinct per fabric row (unique together)
                    end_time=time(slot, 0),
                    cycles=max(cycles, 0),
                    program=fabric.wash_program.code if fabric.wash_program_id else '',
                    notes='Imported from workbook',
                )
                if kg > 0:
                    LaundryFabricRecord.objects.create(
                        usage=usage, fabric_type=fabric, weight_kg=kg)
                stats['usages'] += 1
    return machines


def _detergent_name(ws, row):
    label = ws.cell(row=row, column=1).value or ''
    return str(label).split(' - [')[0].strip()


def _import_detergents(ws, year, machines, stats):
    for slot in range(3):
        name = _detergent_name(ws, DETERGENT_CONSUMPTION_ROWS[slot])
        if not name:
            continue
        applies, dose_big, dose_small = DETERGENT_DOSING[slot]
        applied_program = _program(applies) if applies != 'ALL' else None
        defaults = {
            'applied_program': applied_program,
            'standard_dose_grams_per_kg': _cell(
                ws, DETERGENT_DOSING_ROWS[slot], 2),
            'container_size_liters': Decimal('25'),
            'local_price_per_container': _cell(
                ws, DETERGENT_COST_LOCAL_ROWS[slot], 2) or None,
            'cost_per_liter_eur': _cell(
                ws, DETERGENT_COST_LOCAL_ROWS[slot], 5) or None,
        }
        detergent, created = Detergent.objects.get_or_create(
            name=name, defaults=defaults)
        if not created:
            changed = False
            for key, value in defaults.items():
                if value is not None and getattr(detergent, key) is None:
                    setattr(detergent, key, value)
                    changed = True
            if changed:
                detergent.save()
        else:
            stats['detergents'] += 1

        # Actual litres per machine per month.
        for row_index, row in enumerate(DETERGENT_MACHINE_ROWS[slot]):
            if row_index >= len(machines):
                break
            for month in range(12):
                liters = _cell(ws, row, month + 2)
                if liters <= 0:
                    continue
                DetergentMonthlyConsumption.objects.create(
                    detergent=detergent, machine=machines[row_index],
                    year=year, month=month + 1, liters=liters,
                    notes='Imported from workbook')
                stats['consumption_rows'] += 1

        # Dosing standards: C30 machines get dose_big, machine 4 dose_small.
        for row_index, machine in enumerate(machines[:4]):
            grams = dose_small if row_index == 3 else dose_big
            MachineDosingStandard.objects.get_or_create(
                detergent=detergent, machine=machine, applies_to=applied_program,
                defaults={'grams_per_cycle': grams})
        stats['dosing_standards'] += 1

        # Stock: end-of-February count anchor + arrivals + local purchases.
        anchor = _cell(ws, DETERGENT_STOCK_ROWS[slot], 3)
        if anchor > 0:
            feb_end = calendar.monthrange(year, 2)[1]
            DetergentStockMovement.objects.create(
                detergent=detergent, movement_type='COUNT',
                date=date(year, 2, feb_end), liters=anchor,
                reference='Workbook stock (end of Feb)')
            stats['stock_movements'] += 1
        for month in range(12):
            arrivals = _cell(ws, DETERGENT_ARRIVAL_ROWS[slot], month + 2)
            if arrivals > 0:
                DetergentStockMovement.objects.create(
                    detergent=detergent, movement_type='ARRIVAL',
                    date=date(year, month + 1, 15), liters=arrivals,
                    reference='Workbook cargo/container')
                stats['stock_movements'] += 1
            purchases = _cell(ws, DETERGENT_PURCHASE_ROWS[slot], month + 2)
            if purchases > 0:
                DetergentStockMovement.objects.create(
                    detergent=detergent, movement_type='LOCAL_PURCHASE',
                    date=date(year, month + 1, 15), liters=purchases,
                    reference='Workbook local purchase')
                stats['stock_movements'] += 1


def _import_shoes(ws, year, stats):
    for month in range(12):
        pieces = _cell(ws, 4, month + 2)
        if pieces <= 0:
            continue
        ShoeWashLog.objects.create(
            date=date(year, month + 1, calendar.monthrange(year, month + 1)[1]),
            medical_pairs=int(pieces), non_medical_pairs=0,
            notes='Imported from workbook (combined medical + non-medical)')
        stats['shoe_logs'] += 1


@transaction.atomic
def import_workbook(file_obj, year, replace_year_data=False):
    """Parse a workbook file and create records for `year`.

    Returns a stats dict. With replace_year_data, existing activity records
    for the year (usages, shoe logs, monthly consumption, stock movements)
    are deleted first so re-importing doesn't duplicate them.
    """
    wb = load_workbook(file_obj, data_only=True)
    missing = [s for s in REQUIRED_SHEETS if s not in wb.sheetnames]
    if missing:
        raise WorkbookFormatError(
            f"Missing sheet(s): {', '.join(missing)}. "
            'Expected the laundry workbook layout.')

    stats = {
        'machines': 0, 'detergents': 0, 'usages': 0,
        'consumption_rows': 0, 'stock_movements': 0, 'shoe_logs': 0,
        'dosing_standards': 0, 'fabrics': {}, 'deleted': 0,
    }
    if replace_year_data:
        deleted = (
            LaundryUsage.objects.filter(date__year=year).delete()[0]
            + ShoeWashLog.objects.filter(date__year=year).delete()[0]
            + DetergentMonthlyConsumption.objects.filter(year=year).delete()[0]
            + DetergentStockMovement.objects.filter(date__year=year).delete()[0]
        )
        stats['deleted'] = deleted

    washing_type, _ = MachineType.objects.get_or_create(
        name='Washing Machine', defaults={'area': 'WASHING'})
    hydro_type, _ = MachineType.objects.get_or_create(
        name='Hydroextractor', defaults={'area': 'HYDRO'})
    dryer_type, _ = MachineType.objects.get_or_create(
        name='Dryer', defaults={'area': 'DRYING'})
    for mt, area in ((washing_type, 'WASHING'), (hydro_type, 'HYDRO'),
                     (dryer_type, 'DRYING')):
        if mt.area != area:
            mt.area = area
            mt.save(update_fields=['area'])

    washing_machines = _import_area(
        wb['Washing Area'], WASHING_BLOCK_HEADERS, washing_type, year, stats)
    _import_area(wb['Hydroextractors'], HYDRO_BLOCK_HEADERS, hydro_type,
                 year, stats)
    _import_area(wb['Dryers'], DRYER_BLOCK_HEADERS, dryer_type, year, stats)
    _import_detergents(wb['Detergents'], year, washing_machines, stats)
    _import_shoes(wb['Shoes'], year, stats)

    stats['fabrics'] = len(stats['fabrics'])
    return stats
