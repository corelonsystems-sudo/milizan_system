"""Workbook-style calculations for the yearly laundry report.

Every helper returns plain data structures indexed by month (lists of 12 items,
index 0 = January) so views and the Excel export can share one implementation.
"""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Sum

from .models import (
    Detergent,
    DetergentMonthlyConsumption,
    DetergentStockMovement,
    DetergentUsage,
    FabricType,
    LaundryMachine,
    LaundryUsage,
    MachineDosingStandard,
    ShoeWashLog,
    WashProgram,
)

MONTH_LABELS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

UNSPECIFIED = 'Unspecified'

AREA_CHOICES = ['WASHING', 'HYDRO', 'DRYING']
AREA_LABELS = {
    'WASHING': 'Washing Area',
    'HYDRO': 'Hydroextractors',
    'DRYING': 'Dryers',
}

# Row order used by the workbook's fabric tables.
WORKBOOK_FABRIC_ORDER = [
    'BLANKET', 'NON MEDICAL', 'WHITE', 'GREEN', 'CLOTHS',
    'DRESSES', 'PIJAMAS', 'PLURITEX', 'YELLOW',
]


def workbook_fabric_order(names):
    """Sort fabric names into the workbook's row order; unknown names last."""
    order = {name: i for i, name in enumerate(WORKBOOK_FABRIC_ORDER)}
    return sorted(names, key=lambda n: (order.get(n.upper(), len(order)), n))


def _zero12():
    return [Decimal('0')] * 12


def allocate_cycles(usage):
    """Split a usage's cycle count across its fabric records by weight.

    Returns [(fabric_name, cycles_int, weight_kg), ...]. Uses largest-remainder
    rounding so allocated cycles always sum to usage.cycles exactly.
    """
    records = list(usage.fabric_records.all())
    total_weight = sum(r.weight_kg for r in records)
    if not records or total_weight <= 0:
        return [(UNSPECIFIED, usage.cycles, Decimal('0'))]

    rows = []
    fractions = []
    allocated = 0
    for i, record in enumerate(records):
        share = float(record.weight_kg) / float(total_weight) * usage.cycles
        cycles = int(share)
        allocated += cycles
        fractions.append((share - cycles, -float(record.weight_kg), i))
        rows.append([record.fabric_type.name, cycles, record.weight_kg])

    remainder = usage.cycles - allocated
    for _, _, i in sorted(fractions, reverse=True)[:remainder]:
        rows[i][1] += 1
    return [(name, cycles, weight) for name, cycles, weight in rows]


def _usages_for_area(area, year):
    qs = LaundryUsage.objects.filter(
        date__year=year,
    ).select_related('machine', 'machine__machine_type').prefetch_related(
        'fabric_records__fabric_type',
    )
    if area == 'OTHER':
        return qs.filter(
            machine__machine_type__isnull=True,
        ) | qs.filter(machine__machine_type__area='OTHER')
    return qs.filter(machine__machine_type__area=area)


def _build_matrix(usages, machines):
    """Aggregate allocated cycles and kg into machine x fabric x month tables."""
    fabric_names = set()
    machine_data = {m.pk: {
        'machine': m,
        'fabrics': defaultdict(lambda: {'cycles': _zero12(), 'kg': _zero12()}),
        'cycles': _zero12(),
        'kg': _zero12(),
    } for m in machines}

    for usage in usages:
        if usage.machine_id not in machine_data:
            continue
        bucket = machine_data[usage.machine_id]
        month = usage.date.month - 1
        for fabric_name, cycles, weight in allocate_cycles(usage):
            fabric_names.add(fabric_name)
            bucket['fabrics'][fabric_name]['cycles'][month] += cycles
            bucket['fabrics'][fabric_name]['kg'][month] += weight
            bucket['cycles'][month] += cycles
            bucket['kg'][month] += weight

    ordered_fabrics = sorted(fabric_names)
    totals = {
        'fabrics': {name: {'cycles': _zero12(), 'kg': _zero12()} for name in ordered_fabrics},
        'cycles': _zero12(),
        'kg': _zero12(),
        'total_cycles': 0,
        'total_kg': Decimal('0'),
    }
    machines_out = []
    for m in machines:
        bucket = machine_data[m.pk]
        total_cycles = sum(bucket['cycles'])
        total_kg = sum(bucket['kg'])
        shares = {}
        for name in ordered_fabrics:
            fabric_kg = sum(bucket['fabrics'][name]['kg'])
            bucket['fabrics'][name]['cycles_total'] = sum(bucket['fabrics'][name]['cycles'])
            bucket['fabrics'][name]['kg_total'] = fabric_kg
            shares[name] = float(fabric_kg / total_kg * 100) if total_kg else 0.0
            totals['fabrics'][name]['cycles'] = [a + b for a, b in zip(
                totals['fabrics'][name]['cycles'], bucket['fabrics'][name]['cycles'])]
            totals['fabrics'][name]['kg'] = [a + b for a, b in zip(
                totals['fabrics'][name]['kg'], bucket['fabrics'][name]['kg'])]
            totals['fabrics'][name]['cycles_total'] = sum(totals['fabrics'][name]['cycles'])
            totals['fabrics'][name]['kg_total'] = sum(totals['fabrics'][name]['kg'])
        totals['cycles'] = [a + b for a, b in zip(totals['cycles'], bucket['cycles'])]
        totals['kg'] = [a + b for a, b in zip(totals['kg'], bucket['kg'])]
        totals['total_cycles'] += total_cycles
        totals['total_kg'] += total_kg
        machines_out.append({
            'machine': m,
            'fabrics': dict(bucket['fabrics']),
            'cycles': bucket['cycles'],
            'kg': bucket['kg'],
            'total_cycles': total_cycles,
            'total_kg': total_kg,
            'fabric_shares': shares,
        })

    totals['shares'] = {
        name: (float(sum(totals['fabrics'][name]['kg']) / totals['total_kg'] * 100)
               if totals['total_kg'] else 0.0)
        for name in ordered_fabrics
    }
    return {'machines': machines_out, 'fabric_names': ordered_fabrics, 'totals': totals}


def machine_matrix(area, year):
    """Monthly cycles and kg per machine and fabric for one operation area."""
    machines = list(LaundryMachine.objects.filter(
        machine_type__area=area,
    ).select_related('machine_type').order_by('name'))
    if area == 'OTHER':
        machines = list(LaundryMachine.objects.filter(
            machine_type__isnull=True,
        )) + list(LaundryMachine.objects.filter(machine_type__area='OTHER'))
    usages = _usages_for_area(area, year)
    return _build_matrix(usages, machines)


def _program_codes():
    """Wash-program codes from the database, ordered, plus the fallback."""
    codes = list(WashProgram.objects.filter(is_active=True)
                 .order_by('code').values_list('code', flat=True))
    return codes + [UNSPECIFIED]


def _fabric_program_map():
    """fabric name -> program code (UNSPECIFIED when no program is set)."""
    return {
        f.name: (f.wash_program.code if f.wash_program_id else UNSPECIFIED)
        for f in FabricType.objects.select_related('wash_program')
    }


def program_breakdown(year):
    """Washing-area cycles and kg split by fabric wash program per machine."""
    machines = list(LaundryMachine.objects.filter(
        machine_type__area='WASHING',
    ).select_related('machine_type').order_by('name'))
    usages = _usages_for_area('WASHING', year)
    fabric_program = _fabric_program_map()

    programs = _program_codes()
    machine_data = {m.pk: {p: {'cycles': _zero12(), 'kg': _zero12()} for p in programs}
                    for m in machines}

    for usage in usages:
        if usage.machine_id not in machine_data:
            continue
        month = usage.date.month - 1
        for fabric_name, cycles, weight in allocate_cycles(usage):
            program = fabric_program.get(fabric_name, UNSPECIFIED)
            machine_data[usage.machine_id][program]['cycles'][month] += cycles
            machine_data[usage.machine_id][program]['kg'][month] += weight

    machines_out = []
    grand = {p: {'cycles': _zero12(), 'kg': _zero12()} for p in programs}
    for m in machines:
        entry = {'machine': m, 'programs': machine_data[m.pk]}
        for p in programs:
            entry['programs'][p]['total_cycles'] = sum(machine_data[m.pk][p]['cycles'])
            entry['programs'][p]['total_kg'] = sum(machine_data[m.pk][p]['kg'])
            grand[p]['cycles'] = [a + b for a, b in zip(
                grand[p]['cycles'], machine_data[m.pk][p]['cycles'])]
            grand[p]['kg'] = [a + b for a, b in zip(
                grand[p]['kg'], machine_data[m.pk][p]['kg'])]
        machines_out.append(entry)

    for p in programs:
        grand[p]['total_cycles'] = sum(grand[p]['cycles'])
        grand[p]['total_kg'] = sum(grand[p]['kg'])

    # Display the DB programs; show Unspecified only when it holds data.
    shown = [p for p in programs if p != UNSPECIFIED]
    if grand[UNSPECIFIED]['total_cycles'] or grand[UNSPECIFIED]['total_kg']:
        shown.append(UNSPECIFIED)
    return {'machines': machines_out, 'grand': grand, 'programs': shown}


def _cycles_by_program(area, year):
    """{(machine_id, month_index): {program: cycles}} for an area."""
    result = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    fabric_program = _fabric_program_map()
    for usage in _usages_for_area(area, year):
        month = usage.date.month - 1
        for fabric_name, cycles, _ in allocate_cycles(usage):
            program = fabric_program.get(fabric_name, UNSPECIFIED)
            result[usage.machine_id][month][program] += cycles
            result[usage.machine_id][month]['ALL'] += cycles
    return result


def shoes_monthly(year):
    """Monthly pieces washed: medical, non-medical and total pairs."""
    medical = _zero12()
    non_medical = _zero12()
    for log in ShoeWashLog.objects.filter(date__year=year):
        month = log.date.month - 1
        medical[month] += log.medical_pairs
        non_medical[month] += log.non_medical_pairs
    total = [a + b for a, b in zip(medical, non_medical)]
    return {
        'medical': medical,
        'non_medical': non_medical,
        'total': total,
        'medical_total': sum(medical),
        'non_medical_total': sum(non_medical),
        'year_total': sum(total),
        'days': ShoeWashLog.objects.filter(date__year=year).count(),
    }


def _actual_consumption(year):
    """Actual litres used per (detergent, machine, month).

    A DetergentMonthlyConsumption row overrides per-run DetergentUsage for the
    same detergent/machine/month.
    """
    entries = {}
    for row in DetergentMonthlyConsumption.objects.filter(year=year):
        entries[(row.detergent_id, row.machine_id, row.month - 1)] = row.liters

    run_totals = defaultdict(Decimal)
    per_run = (
        DetergentUsage.objects.filter(usage__date__year=year)
        .values('detergent_id', 'usage__machine_id', 'usage__date__month')
        .annotate(ml=Sum('quantity_ml'))
    )
    for row in per_run:
        key = (row['detergent_id'], row['usage__machine_id'], row['usage__date__month'] - 1)
        if key not in entries:
            run_totals[key] += (row['ml'] or Decimal('0')) / Decimal('1000')

    combined = dict(entries)
    for key, liters in run_totals.items():
        combined[key] = combined.get(key, Decimal('0')) + liters
    return combined


def _dosing_grams(detergent, machine_id, standards):
    """grams_per_cycle for a detergent on a machine, machine row before default."""
    applies = detergent.applied_program_id  # None = all programs
    for key in ((machine_id, applies), (None, applies), (None, None)):
        if (detergent.pk, *key) in standards:
            return standards[(detergent.pk, *key)]
    return None


def _stock_walk(detergent, year, actual_liters):
    """Monthly stock position, inflows, days of stock and run-out estimate.

    Movements are applied in date order: OPENING/COUNT reset the balance,
    ARRIVAL/LOCAL_PURCHASE/ADJUSTMENT add to it, and each month's actual
    consumption is subtracted at month end.
    """
    movements = list(DetergentStockMovement.objects.filter(
        detergent=detergent,
    ).order_by('date', 'id'))

    arrivals = _zero12()
    purchases = _zero12()
    stock_end = _zero12()

    balance = Decimal('0')
    idx = 0
    while idx < len(movements) and movements[idx].date <= date(year, 1, 1):
        m = movements[idx]
        balance = m.liters if m.movement_type in ('OPENING', 'COUNT') else balance + m.liters
        idx += 1

    for month in range(12):
        while (idx < len(movements) and movements[idx].date.year == year
               and movements[idx].date.month == month + 1):
            m = movements[idx]
            if m.movement_type in ('OPENING', 'COUNT'):
                balance = m.liters
            elif m.movement_type == 'ADJUSTMENT':
                balance += m.liters
            else:
                balance += m.liters
                if m.movement_type == 'ARRIVAL':
                    arrivals[month] += m.liters
                elif m.movement_type == 'LOCAL_PURCHASE':
                    purchases[month] += m.liters
            idx += 1
        balance -= actual_liters[month]
        stock_end[month] = balance

    days_of_stock = [None] * 12
    runout = [None] * 12
    recent_uses = []
    for month in range(12):
        if actual_liters[month] > 0:
            recent_uses.append(actual_liters[month])
            recent_uses = recent_uses[-3:]
        if recent_uses:
            avg_daily = (sum(recent_uses) / len(recent_uses)) / Decimal('30')
            if avg_daily > 0 and stock_end[month] > 0:
                days = stock_end[month] / avg_daily
                days_of_stock[month] = float(days)
                end = date(year, month + 1, monthrange(year, month + 1)[1])
                runout[month] = end + timedelta(days=int(days))

    return {
        'arrivals': arrivals,
        'local_purchases': purchases,
        'stock_end': stock_end,
        'days_of_stock': days_of_stock,
        'runout_estimate': runout,
    }


def detergent_report(year):
    """Full per-detergent annual report: consumption, dosing, stock and cost."""
    actual = _actual_consumption(year)
    cycles_by_program = _cycles_by_program('WASHING', year)
    washing_machines = list(LaundryMachine.objects.filter(
        machine_type__area='WASHING').order_by('name'))
    standards = {
        (s.detergent_id, s.machine_id, s.applies_to_id): s.grams_per_cycle
        for s in MachineDosingStandard.objects.all()
    }
    kg_washed = machine_matrix('WASHING', year)['totals']['kg']

    washing_ids = {m.pk for m in washing_machines}
    detergents = []
    for detergent in Detergent.objects.select_related('applied_program'):
        actual_liters = _zero12()
        actual_by_machine = {}
        product_level = _zero12()
        other_machines = _zero12()
        for (det_id, machine_id, mo), liters in actual.items():
            if det_id != detergent.pk:
                continue
            actual_liters[mo] += liters
            if machine_id is None:
                product_level[mo] += liters
            elif machine_id not in washing_ids:
                other_machines[mo] += liters
        for machine in washing_machines:
            per_month = [
                actual.get((detergent.pk, machine.pk, mo), Decimal('0'))
                for mo in range(12)
            ]
            if any(per_month):
                actual_by_machine[machine.name] = per_month
        if any(product_level):
            actual_by_machine['Product level'] = product_level
        if any(other_machines):
            actual_by_machine['Other machines'] = other_machines

        grams = {
            m.pk: _dosing_grams(detergent, m.pk, standards) for m in washing_machines
        }
        theoretical = _zero12()
        theoretical_known = False
        for machine in washing_machines:
            g = grams[machine.pk]
            if g is None:
                continue
            theoretical_known = True
            for mo in range(12):
                cycles = cycles_by_program.get(machine.pk, {}).get(
                    mo, {}).get(
                    detergent.applied_program.code
                    if detergent.applied_program_id else 'ALL', 0)
                theoretical[mo] += Decimal(cycles) * g / Decimal('1000')

        delta = [None] * 12
        g_per_kg = [None] * 12
        for mo in range(12):
            if actual_liters[mo] > 0:
                delta[mo] = float(
                    (actual_liters[mo] - theoretical[mo]) / actual_liters[mo] * 100)
            if kg_washed[mo] > 0 and actual_liters[mo] > 0:
                g_per_kg[mo] = float(actual_liters[mo] * 1000 / kg_washed[mo])

        stock = _stock_walk(detergent, year, actual_liters)

        local_cost_per_liter = None
        if detergent.local_price_per_container and detergent.container_size_liters:
            local_cost_per_liter = (
                detergent.local_price_per_container / detergent.container_size_liters)
        cost_per_kg_ugx = None
        if local_cost_per_liter and detergent.standard_dose_grams_per_kg:
            cost_per_kg_ugx = float(
                local_cost_per_liter * detergent.standard_dose_grams_per_kg / 1000)

        detergents.append({
            'detergent': detergent,
            'actual_liters': actual_liters,
            'actual_by_machine': actual_by_machine,
            'theoretical_liters': theoretical if theoretical_known else None,
            'theoretical_jerrycans': (
                [t / Decimal('25') for t in theoretical] if theoretical_known else None),
            'delta_pct': delta,
            'grams_per_kg': g_per_kg,
            'total_actual': sum(actual_liters),
            'local_cost_per_liter_ugx': (
                float(local_cost_per_liter) if local_cost_per_liter else None),
            'cost_per_kg_ugx': cost_per_kg_ugx,
            **stock,
        })
    return detergents


def detergent_sheet(year):
    """Detergents-sheet view: actual/theoretical/delta per machine plus the
    stock, dosing and cost blocks, computed the way the workbook does it."""
    base = detergent_report(year)
    washing = machine_matrix('WASHING', year)
    machines = [e['machine'] for e in washing['machines']][:4]
    kg_washed = washing['totals']['kg']
    days = [Decimal(monthrange(year, m + 1)[1]) for m in range(12)]
    # The workbook falls back to 700 kg/day for months without data.
    kg_day = [kg_washed[m] / days[m] if kg_washed[m] else Decimal('700')
              for m in range(12)]
    kg_washed_est = [kg_washed[m] if kg_washed[m] else kg_day[m] * days[m]
                     for m in range(12)]
    cycles_by_program = _cycles_by_program('WASHING', year)
    standards = {
        (s.detergent_id, s.machine_id, s.applies_to_id): s.grams_per_cycle
        for s in MachineDosingStandard.objects.all()
    }
    actual = _actual_consumption(year)

    products = []
    for entry in base:
        det = entry['detergent']
        program_key = det.applied_program.code if det.applied_program_id else 'ALL'

        machine_rows = []
        grams_seen = []
        for machine in machines:
            grams = _dosing_grams(det, machine.pk, standards)
            if grams is not None and grams not in grams_seen:
                grams_seen.append(grams)
            actual_m = [actual.get((det.pk, machine.pk, mo), Decimal('0'))
                        for mo in range(12)]
            theoretical_m = None
            if grams is not None:
                theoretical_m = [
                    Decimal(cycles_by_program.get(machine.pk, {}).get(
                        mo, {}).get(program_key, 0)) * grams / Decimal('1000')
                    for mo in range(12)
                ]
            delta_m = [
                (float((actual_m[mo] - theoretical_m[mo]) / actual_m[mo] * 100)
                 if theoretical_m and actual_m[mo] > 0 else 0.0)
                for mo in range(12)
            ]
            machine_rows.append({
                'machine': machine, 'actual': actual_m,
                'theoretical': theoretical_m, 'delta_pct': delta_m,
            })

        dose_label = None
        if grams_seen:
            cycles_label = program_key.replace('P', '') if program_key != 'ALL' else '1+2'
            grams_sorted = sorted(grams_seen, reverse=True)
            doses = ' g/cycle] and ['.join(str(g) for g in grams_sorted)
            dose_label = (f"{det.name}- CYCLE {cycles_label} - ["
                          f"{det.standard_dose_grams_per_kg or 0}g/kg - "
                          f"{doses} g/cycle]")

        # Consumption estimate chain (workbook rows 33-35).
        est = [entry['actual_liters'][0]]
        for mo in range(1, 12):
            if entry['actual_liters'][mo] > 0:
                est.append(entry['actual_liters'][mo])
            elif kg_day[mo - 1] > 0:
                est.append(est[-1] / kg_day[mo - 1] * kg_day[mo])
            else:
                est.append(Decimal('0'))

        dose = det.standard_dose_grams_per_kg or Decimal('0')
        theoretical_qty = [kg_washed_est[mo] * dose / 1000 for mo in range(12)]

        # Running effective g/kg then previous-month projection (rows 75/86).
        eff = []
        for mo in range(12):
            g = entry['grams_per_kg'][mo]
            eff.append(Decimal(str(g)) if g is not None
                       else (eff[-1] if eff else dose))
        cons_prev = [est[0]]
        for mo in range(1, 12):
            cons_prev.append(eff[mo - 1] * kg_washed_est[mo] / 1000)
        cons_prev_delta = [cons_prev[mo] - est[mo] for mo in range(12)]

        runout_last = next(
            (r for r in reversed(entry['runout_estimate']) if r), None)

        products.append({
            **entry,
            'machine_rows': machine_rows,
            'dose_label': dose_label or f'{det.name} - [Liters] / Machine',
            'consumption_est': est,
            'consumption_est_total': sum(est),
            'theoretical_qty': theoretical_qty,
            'theoretical_qty_total': sum(theoretical_qty),
            'jerrycans': sum(theoretical_qty) / 25,
            'cons_prev': cons_prev,
            'cons_prev_total': sum(cons_prev),
            'cons_prev_delta': cons_prev_delta,
            'cons_prev_delta_total': sum(cons_prev_delta),
            'runout_last': runout_last,
            'eur_per_liter': (
                det.local_price_per_container / det.container_size_liters
                if det.local_price_per_container and det.container_size_liters
                else None),
        })

    return {
        'kg_day': kg_day,
        'kg_washed': kg_washed_est,
        'kg_washed_total': sum(kg_washed_est),
        'days': days,
        'machines': machines,
        'products': products,
    }


def _avg(values):
    non_zero = [v for v in values if v]
    return (sum(non_zero) / len(non_zero)) if non_zero else Decimal('0')


def summary(year):
    """One-page summary: area output, shoes, detergent litres and g/kg, cycles."""
    washing = machine_matrix('WASHING', year)['totals']
    hydro = machine_matrix('HYDRO', year)['totals']
    drying = machine_matrix('DRYING', year)['totals']
    shoes = shoes_monthly(year)
    detergents = detergent_report(year)

    detergent_rows = []
    for entry in detergents:
        g_per_kg = entry['grams_per_kg']
        total_liters = entry['total_actual']
        total_kg = washing['total_kg']
        avg_g_per_kg = float(total_liters * 1000 / total_kg) if total_kg else None
        detergent_rows.append({
            'detergent': entry['detergent'],
            'liters': entry['actual_liters'],
            'grams_per_kg': g_per_kg,
            'total_liters': total_liters,
            'avg_grams_per_kg': avg_g_per_kg,
        })

    def block(months):
        return {'months': months, 'total': sum(months), 'avg': _avg(months)}

    previous = summary_totals_only(year - 1) if LaundryUsage.objects.filter(
        date__year=year - 1).exists() or ShoeWashLog.objects.filter(
        date__year=year - 1).exists() else None

    return {
        'year': year,
        'kg_washed': block(washing['kg']),
        'kg_extracted': block(hydro['kg']),
        'kg_dried': block(drying['kg']),
        'shoes': block(shoes['total']),
        'cycles': block(washing['cycles']),
        'detergents': detergent_rows,
        'previous_year': previous,
    }


def summary_totals_only(year):
    washing = machine_matrix('WASHING', year)['totals']
    hydro = machine_matrix('HYDRO', year)['totals']
    drying = machine_matrix('DRYING', year)['totals']
    shoes = shoes_monthly(year)
    return {
        'year': year,
        'kg_washed': washing['total_kg'],
        'kg_extracted': hydro['total_kg'],
        'kg_dried': drying['total_kg'],
        'shoes': shoes['year_total'],
        'cycles': washing['total_cycles'],
        'avg_kg_washed': _avg(washing['kg']),
    }
