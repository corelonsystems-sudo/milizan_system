"""Build the yearly laundry report as an .xlsx identical to the source workbook.

The original workbook (laundry/data/laundry_report_template.xlsx) is used as a
template: every layout detail, colour, merged range and formula is preserved.
This module only clears the data-entry cells and fills them with app data;
totals, shares, deltas, theoretical figures and the Laundry Summary then
recalculate in Excel exactly like in the hand-maintained file.
"""
from io import BytesIO
from pathlib import Path
import re

from openpyxl import load_workbook

from . import workbook as calc

TEMPLATE_PATH = Path(__file__).resolve().parent / 'data' / 'laundry_report_template.xlsx'

MONTH_COLS = range(2, 14)       # B..M on the left (cycles) side
MONTH_COLS_RIGHT = range(17, 29)  # Q..AB on the right (kg) side

# Machine blocks: header row on the sheet, scanned for fabric rows below it.
WASHING_BLOCK_HEADERS = [2, 15, 28, 41, 54]
HYDRO_BLOCK_HEADERS = [2, 14]
DRYER_BLOCK_HEADERS = [2, 15, 28]

# Detergent sheet: the three product slots in template order.
DETERGENT_MACHINE_ROWS = [[7, 8, 9, 10], [15, 16, 17, 18], [23, 24, 25, 26]]
DETERGENT_CONSUMPTION_ROWS = [33, 34, 35]     # B cell is the January anchor
DETERGENT_STOCK_ROWS = [39, 40, 41]           # C cell is the February anchor
DETERGENT_ARRIVAL_ROWS = [46, 47, 48]
DETERGENT_PURCHASE_ROWS = [52, 53, 54]
DETERGENT_DOSING_ROWS = [65, 66, 67]
DETERGENT_COST_LOCAL_ROWS = [80, 82, 83]      # B = UGX/container, E = EUR/L Italy
DETERGENT_COST_ITALY_EXTRA = [80, 81, 82]     # E cells for the sgrassatex slot
DETERGENT_NAME_CELLS = [(5, 'A'), (13, 'A'), (21, 'A')]
DETERGENT_PRODUCT_ROWS = [33, 34, 35]         # A labels of consumption rows

# Laundry Summary comparison columns.
SUMMARY_TOTAL_ROW_MAP = {  # summary row -> metric key in _year_months()
    2: 'kg_washed', 3: 'kg_extracted', 4: 'kg_dried', 5: 'shoes', 18: 'cycles',
}
SUMMARY_DETERGENT_ROWS = [8, 9, 10]
SUMMARY_GKG_ROWS = [13, 14, 15]


def _norm(name):
    """Normalise a fabric/detergent/machine label for template matching."""
    return re.sub(r'[^A-Z0-9]', '', str(name or '').upper())


def _num(value):
    if value is None:
        return 0
    return float(value)


def _fabric_rows(ws, header_row):
    """Map normalised fabric label -> row for one machine block."""
    rows = {}
    row = header_row + 2
    while row <= ws.max_row:
        label = ws.cell(row=row, column=1).value
        if label is None:
            break
        if _norm(label).startswith('TOT'):
            break
        rows[_norm(label)] = row
        row += 1
    return rows


def _write_months(ws, row, values, cols=MONTH_COLS, zero_blank=False):
    for i, col in enumerate(cols):
        value = values[i] if i < len(values) else 0
        ws.cell(row=row, column=col).value = _num(value)


def _fill_area_sheet(ws, matrix, block_headers):
    """Fill one area sheet: machine blocks, cycles (left) and kg (right).

    Blocks are assigned positionally; the header cells are renamed to the
    actual machine name so the sheet always describes real machines.
    Fabric rows keep the template's fixed layout (9 or 8 named categories).
    """
    machines = matrix['machines']
    for index, header_row in enumerate(block_headers):
        fabric_rows = _fabric_rows(ws, header_row)
        entry = machines[index] if index < len(machines) else None
        for col in (1, 16):
            ws.cell(row=header_row, column=col).value = (
                entry['machine'].name if entry else '(unused machine block)'
            )
        fabrics = {}
        if entry:
            for name, data in entry['fabrics'].items():
                key = _norm(name)
                bucket = fabrics.setdefault(key, {
                    'cycles': [0] * 12, 'kg': [0] * 12})
                bucket['cycles'] = [a + b for a, b in zip(
                    bucket['cycles'], data['cycles'])]
                bucket['kg'] = [a + b for a, b in zip(
                    bucket['kg'], data['kg'])]
        for key, row in fabric_rows.items():
            data = fabrics.get(key, {'cycles': [0] * 12, 'kg': [0] * 12})
            _write_months(ws, row, data['cycles'], MONTH_COLS)
            _write_months(ws, row, data['kg'], MONTH_COLS_RIGHT)


def _fill_shoes(ws, shoes):
    """Monthly pieces washed into row 4 (B..M); fix the year-total formula."""
    _write_months(ws, 4, shoes['total'], MONTH_COLS)
    ws['N4'] = '=SUM(B4:M4)'


def _detergent_slot(name):
    n = _norm(name)
    if 'SGRASSA' in n or 'SILEX' in n:
        return 1
    if 'NEUTRAL' in n or 'SOUR' in n:
        return 2
    if 'HYPO' in n or 'IPOCLOR' in n or n.startswith('SODIUM'):
        return 0
    if n == 'DETERGENT' or 'LAUNDRYDETERGENT' in n:
        return 1
    return None


def _fill_detergents(ws, detergents, washing_machines, year):
    """Fill the Detergents sheet's input cells; all its maths stays formula."""
    slots = {}
    for entry in detergents:
        slot = _detergent_slot(entry['detergent'].name)
        if slot is not None and slot not in slots:
            slots[slot] = entry

    # Rename the product block headers and row labels to the real product names.
    for slot in range(3):
        entry = slots.get(slot)
        name = entry['detergent'].name if entry else None
        if name:
            ws.cell(row=DETERGENT_NAME_CELLS[slot][0], column=1).value = (
                f'{name} - [Liters] / Machine')
            ws.cell(row=DETERGENT_PRODUCT_ROWS[slot], column=1).value = name
            ws.cell(row=DETERGENT_STOCK_ROWS[slot], column=1).value = name
            ws.cell(row=DETERGENT_DOSING_ROWS[slot], column=1).value = name

    actual = calc._actual_consumption(year)

    for slot in range(3):
        entry = slots.get(slot)
        # Actual litres per machine (up to 4 washing machines, template order).
        for row_index, row in enumerate(DETERGENT_MACHINE_ROWS[slot]):
            months = [0] * 12
            if entry and row_index < len(washing_machines):
                machine = washing_machines[row_index]
                months = [
                    actual.get((entry['detergent'].pk, machine.pk, mo), 0)
                    for mo in range(12)
                ]
            _write_months(ws, row, months, MONTH_COLS)

        # Consumption-per-product block: only the January cell is an input.
        row = DETERGENT_CONSUMPTION_ROWS[slot]
        ws.cell(row=row, column=2).value = (
            _num(entry['actual_liters'][0]) if entry else 0)

        # Stock chain: anchor is the end-of-February balance in column C.
        stock_row = DETERGENT_STOCK_ROWS[slot]
        ws.cell(row=stock_row, column=3).value = (
            _num(entry['stock_end'][1]) if entry else 0)
        # Arrivals and local purchases rows.
        _write_months(
            ws, DETERGENT_ARRIVAL_ROWS[slot],
            entry['arrivals'] if entry else [0] * 12, MONTH_COLS)
        _write_months(
            ws, DETERGENT_PURCHASE_ROWS[slot],
            entry['local_purchases'] if entry else [0] * 12, MONTH_COLS)
        # Standard dosing g/kg.
        dose = (
            entry['detergent'].standard_dose_grams_per_kg
            if entry else 0)
        _write_months(ws, DETERGENT_DOSING_ROWS[slot], [dose] * 12, MONTH_COLS)
        # Local costs: B = UGX price per container, E = Italy EUR/L.
        cost_row = DETERGENT_COST_LOCAL_ROWS[slot]
        if entry:
            det = entry['detergent']
            ws.cell(row=cost_row, column=2).value = _num(
                det.local_price_per_container)
            if det.container_size_liters:
                ws.cell(row=cost_row, column=3).value = (
                    f'=B{cost_row}/4000/{_num(det.container_size_liters)}')
        else:
            ws.cell(row=cost_row, column=2).value = 0
        ws.cell(row=DETERGENT_COST_ITALY_EXTRA[slot], column=5).value = (
            _num(entry['detergent'].cost_per_liter_eur) if entry else 0)

    # Real month lengths for the "Month's days" row (Feb = 29 on leap years).
    _write_months(ws, 62, [calc.monthrange(year, m + 1)[1] for m in range(12)],
                  MONTH_COLS)
    # Stock run-out reference date = end of report year.
    from datetime import date
    ws['O38'] = date(year, 12, 31)


def _year_months(year):
    """Monthly arrays for the summary comparison columns."""
    washing = calc.machine_matrix('WASHING', year)['totals']
    hydro = calc.machine_matrix('HYDRO', year)['totals']
    drying = calc.machine_matrix('DRYING', year)['totals']
    shoes = calc.shoes_monthly(year)
    det_months = {0: [0] * 12, 1: [0] * 12, 2: [0] * 12}
    for entry in calc.detergent_report(year):
        slot = _detergent_slot(entry['detergent'].name)
        if slot is not None:
            det_months[slot] = [a + b for a, b in zip(
                det_months[slot], entry['actual_liters'])]
    return {
        'kg_washed': washing['kg'],
        'kg_extracted': hydro['kg'],
        'kg_dried': drying['kg'],
        'shoes': shoes['total'],
        'cycles': washing['cycles'],
        'detergents': det_months,
    }


def _months_avg(months):
    non_zero = [v for v in months if v]
    return (sum(non_zero) / len(non_zero)) if non_zero else 0


def _fill_summary(ws, year):
    """Fill prior-year comparison constants; the rest of the sheet is formulas."""
    for header_row in (1, 7):
        ws.cell(row=header_row, column=17).value = f'totals {year - 1}'
        ws.cell(row=header_row, column=18).value = f'totals {year - 2}'
        ws.cell(row=header_row, column=20).value = f'Monthly {year} Avg'
        ws.cell(row=header_row, column=21).value = f'Monthly {year - 1} avg'
        ws.cell(row=header_row, column=22).value = f'Monthly {year - 2} avg'

    prev = _year_months(year - 1)
    prev2 = _year_months(year - 2)
    for row, key in SUMMARY_TOTAL_ROW_MAP.items():
        ws.cell(row=row, column=17).value = _num(sum(prev[key]))
        ws.cell(row=row, column=18).value = _num(sum(prev2[key]))
        ws.cell(row=row, column=21).value = _num(_months_avg(prev[key]))
        ws.cell(row=row, column=22).value = _num(_months_avg(prev2[key]))
    for slot, row in enumerate(SUMMARY_DETERGENT_ROWS):
        ws.cell(row=row, column=17).value = _num(sum(prev['detergents'][slot]))
        ws.cell(row=row, column=18).value = _num(sum(prev2['detergents'][slot]))
        ws.cell(row=row, column=21).value = _num(
            _months_avg(prev['detergents'][slot]))
        ws.cell(row=row, column=22).value = _num(
            _months_avg(prev2['detergents'][slot]))


def _relabel_years(wb, year):
    """Update stale year labels in the template."""
    ws = wb['Washing Area']
    ws['N95'] = f'{year} Total'
    ws['AC95'] = f'{year} Total'


def build_annual_workbook(year):
    """Return the annual workbook as bytes, identical in layout to the source."""
    wb = load_workbook(TEMPLATE_PATH)
    _relabel_years(wb, year)
    _fill_area_sheet(
        wb['Washing Area'], calc.machine_matrix('WASHING', year),
        WASHING_BLOCK_HEADERS)
    _fill_area_sheet(
        wb['Hydroextractors'], calc.machine_matrix('HYDRO', year),
        HYDRO_BLOCK_HEADERS)
    _fill_area_sheet(
        wb['Dryers'], calc.machine_matrix('DRYING', year),
        DRYER_BLOCK_HEADERS)
    _fill_shoes(wb['Shoes'], calc.shoes_monthly(year))
    washing_machines = [e['machine'] for e in
                        calc.machine_matrix('WASHING', year)['machines']]
    _fill_detergents(
        wb['Detergents'], calc.detergent_report(year), washing_machines, year)
    _fill_summary(wb['Laundry Summary'], year)

    wb.calculation.fullCalcOnLoad = True
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
