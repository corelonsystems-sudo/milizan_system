from datetime import date, time
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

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
from .workbook import (
    allocate_cycles,
    detergent_report,
    machine_matrix,
    program_breakdown,
    shoes_monthly,
    summary,
)


class LaundryWorksheetWorkflowTests(TestCase):
    def setUp(self):
        self.operator = User.objects.create_user(username='laundry-test-operator', password='test-pass')
        self.machine_type, _ = MachineType.objects.get_or_create(name='Washing Machine')
        self.machine = LaundryMachine.objects.create(
            machine_type=self.machine_type,
            name='Washer 01',
            capacity_kg=Decimal('22.50'),
        )
        self.fabric, _ = FabricType.objects.get_or_create(name='WHITE')
        self.detergent = Detergent.objects.create(name='Test detergent')
        self.client.force_login(self.operator)

    def test_run_duration_handles_midnight_and_cycle_standard(self):
        usage = LaundryUsage.objects.create(
            machine=self.machine,
            date=date(2026, 1, 2),
            start_time=time(23, 30),
            end_time=time(0, 15),
            cycles=1,
            standard_cycle_minutes=60,
        )

        self.assertEqual(usage.duration_minutes, 45)
        self.assertEqual(usage.average_cycle_minutes, 45)
        self.assertEqual(usage.cycle_time_alert_minutes, 15)
        self.assertEqual(usage.cycle_time_status, '15 min below standard')

    def test_dashboard_usage_api_saves_worksheet_fields_and_lines(self):
        response = self.client.post(reverse('laundry:api_add_usage'), {
            'machine': self.machine.id,
            'date': '2026-01-02',
            'start_time': '06:17',
            'end_time': '07:59',
            'cycles': '1',
            'program': '2',
            'temperature_c': '60',
            'fill_percentage': '99.56',
            'shift': 'DAY',
            'standard_cycle_minutes': '135',
            'fabric_type': [self.fabric.id],
            'fabric_weight': ['22.40'],
            'fabric_notes': ['wash load'],
            'detergent': [self.detergent.id],
            'detergent_quantity': ['80'],
            'detergent_notes': [''],
        })

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        usage = LaundryUsage.objects.get(pk=payload['usage_id'])
        self.assertEqual(usage.program, '2')
        self.assertEqual(usage.temperature_c, Decimal('60.0'))
        self.assertEqual(usage.fill_percentage, Decimal('99.56'))
        self.assertEqual(usage.get_shift_display(), 'Day')
        self.assertEqual(usage.standard_cycle_minutes, 135)
        self.assertEqual(LaundryFabricRecord.objects.get(usage=usage).weight_kg, Decimal('22.40'))
        detergent_usage = DetergentUsage.objects.get(usage=usage)
        self.assertEqual(detergent_usage.quantity_ml, Decimal('80'))
        self.assertEqual(detergent_usage.quantity_liters, Decimal('0.080'))

    def test_api_rejects_invalid_fill_percent_without_creating_partial_usage(self):
        response = self.client.post(reverse('laundry:api_add_usage'), {
            'machine': self.machine.id,
            'date': '2026-01-02',
            'start_time': '06:17',
            'end_time': '07:59',
            'cycles': '1',
            'fill_percentage': '125',
            'fabric_type': [self.fabric.id],
            'fabric_weight': ['22.40'],
        })

        self.assertEqual(response.status_code, 400)
        self.assertFalse(LaundryUsage.objects.exists())


class WorkbookCalculationTests(TestCase):
    def setUp(self):
        self.operator = User.objects.create_user(username='workbook-operator', password='test-pass')
        self.wash_type, _ = MachineType.objects.get_or_create(
            name='Washing Machine', defaults={'area': 'WASHING'})
        self.dry_type, _ = MachineType.objects.get_or_create(
            name='Dryers', defaults={'area': 'DRYING'})
        self.washer = LaundryMachine.objects.create(
            machine_type=self.wash_type, name='WM9', capacity_kg=Decimal('50'))
        self.dryer = LaundryMachine.objects.create(
            machine_type=self.dry_type, name='D9', capacity_kg=Decimal('50'))
        self.p1, _ = WashProgram.objects.get_or_create(
            code='P1', defaults={'name': 'Program 1'})
        self.p2, _ = WashProgram.objects.get_or_create(
            code='P2', defaults={'name': 'Program 2'})
        self.white, _ = FabricType.objects.get_or_create(
            name='WHITE', defaults={'wash_program': self.p1})
        self.blanket, _ = FabricType.objects.get_or_create(
            name='BLANKET', defaults={'wash_program': self.p2})
        self.detergent = Detergent.objects.create(
            name='Test Detergent', applied_program=None,
            standard_dose_grams_per_kg=Decimal('10'))

    def _usage(self, machine, month, cycles, fabrics):
        usage = LaundryUsage.objects.create(
            machine=machine, date=date(2026, month, 15),
            start_time=time(8, 0), end_time=time(9, 0), cycles=cycles)
        for fabric, kg in fabrics:
            LaundryFabricRecord.objects.create(
                usage=usage, fabric_type=fabric, weight_kg=kg)
        return usage

    def test_allocate_cycles_largest_remainder_sums_exactly(self):
        usage = self._usage(self.washer, 1, 5,
                            [(self.white, Decimal('30')), (self.blanket, Decimal('10'))])
        rows = allocate_cycles(usage)
        self.assertEqual(sum(c for _, c, _ in rows), 5)
        by_fabric = {name: cycles for name, cycles, _ in rows}
        self.assertEqual(by_fabric['WHITE'], 4)
        self.assertEqual(by_fabric['BLANKET'], 1)

    def test_allocate_cycles_without_fabrics_goes_to_unspecified(self):
        usage = self._usage(self.washer, 1, 3, [])
        rows = allocate_cycles(usage)
        self.assertEqual(rows, [('Unspecified', 3, Decimal('0'))])

    def test_machine_matrix_separates_areas(self):
        self._usage(self.washer, 2, 4, [(self.white, Decimal('20'))])
        self._usage(self.dryer, 2, 2, [(self.white, Decimal('20'))])
        washing = machine_matrix('WASHING', 2026)
        drying = machine_matrix('DRYING', 2026)
        self.assertEqual(washing['totals']['cycles'][1], 4)
        self.assertEqual(washing['totals']['kg'][1], Decimal('20'))
        self.assertEqual(drying['totals']['cycles'][1], 2)
        self.assertEqual(drying['totals']['kg'][1], Decimal('20'))

    def test_program_breakdown_groups_fabrics(self):
        self._usage(self.washer, 3, 6,
                    [(self.white, Decimal('30')), (self.blanket, Decimal('30'))])
        breakdown = program_breakdown(2026)
        machine_row = next(m for m in breakdown['machines'] if m['machine'] == self.washer)
        self.assertEqual(machine_row['programs']['P1']['cycles'][2], 3)
        self.assertEqual(machine_row['programs']['P2']['cycles'][2], 3)
        self.assertEqual(breakdown['grand']['P1']['kg'][2], Decimal('30'))

    def test_monthly_consumption_overrides_per_run(self):
        usage = self._usage(self.washer, 1, 1, [(self.white, Decimal('20'))])
        DetergentUsage.objects.create(
            usage=usage, detergent=self.detergent, quantity_ml=Decimal('500'))
        DetergentMonthlyConsumption.objects.create(
            detergent=self.detergent, machine=self.washer,
            year=2026, month=1, liters=Decimal('10'))
        report = next(d for d in detergent_report(2026) if d['detergent'] == self.detergent)
        self.assertEqual(report['actual_liters'][0], Decimal('10'))
        self.assertEqual(report['actual_by_machine']['WM9'][0], Decimal('10'))

    def test_per_run_used_when_no_monthly_entry(self):
        usage = self._usage(self.washer, 1, 1, [(self.white, Decimal('20'))])
        DetergentUsage.objects.create(
            usage=usage, detergent=self.detergent, quantity_ml=Decimal('500'))
        report = next(d for d in detergent_report(2026) if d['detergent'] == self.detergent)
        self.assertEqual(report['actual_liters'][0], Decimal('0.5'))

    def test_theoretical_consumption_uses_dosing_standard_and_program(self):
        MachineDosingStandard.objects.create(
            detergent=self.detergent, machine=None, applies_to=None,
            grams_per_cycle=Decimal('260'))
        # 4 cycles, all P1 fabric -> ALL applies: 4 * 260g = 1040g = 1.04 L
        self._usage(self.washer, 4, 4, [(self.white, Decimal('40'))])
        report = next(d for d in detergent_report(2026) if d['detergent'] == self.detergent)
        self.assertEqual(report['theoretical_liters'][3], Decimal('1.04'))
        self.assertEqual(report['theoretical_jerrycans'][3], Decimal('1.04') / 25)

    def test_program_limited_detergent_only_counts_matching_cycles(self):
        hypo = Detergent.objects.create(name='P1 Only', applied_program=self.p1)
        MachineDosingStandard.objects.create(
            detergent=hypo, machine=None, applies_to=self.p1,
            grams_per_cycle=Decimal('100'))
        # 6 cycles split evenly: 3 P1, 3 P2 -> theoretical 300g = 0.3 L
        self._usage(self.washer, 5, 6,
                    [(self.white, Decimal('30')), (self.blanket, Decimal('30'))])
        report = next(d for d in detergent_report(2026) if d['detergent'] == hypo)
        self.assertEqual(report['theoretical_liters'][4], Decimal('0.3'))

    def test_stock_walk_opening_arrival_and_consumption(self):
        DetergentStockMovement.objects.create(
            detergent=self.detergent, movement_type='OPENING',
            date=date(2026, 1, 1), liters=Decimal('100'))
        DetergentStockMovement.objects.create(
            detergent=self.detergent, movement_type='ARRIVAL',
            date=date(2026, 2, 10), liters=Decimal('50'))
        DetergentMonthlyConsumption.objects.create(
            detergent=self.detergent, machine=self.washer,
            year=2026, month=1, liters=Decimal('30'))
        DetergentMonthlyConsumption.objects.create(
            detergent=self.detergent, machine=self.washer,
            year=2026, month=2, liters=Decimal('30'))
        report = next(d for d in detergent_report(2026) if d['detergent'] == self.detergent)
        self.assertEqual(report['stock_end'][0], Decimal('70'))
        self.assertEqual(report['arrivals'][1], Decimal('50'))
        self.assertEqual(report['stock_end'][1], Decimal('90'))
        self.assertIsNotNone(report['days_of_stock'][1])
        self.assertIsNotNone(report['runout_estimate'][1])

    def test_shoes_monthly_totals(self):
        ShoeWashLog.objects.create(
            date=date(2026, 1, 5), medical_pairs=100, non_medical_pairs=40)
        ShoeWashLog.objects.create(
            date=date(2026, 1, 20), medical_pairs=50)
        shoes = shoes_monthly(2026)
        self.assertEqual(shoes['medical'][0], 150)
        self.assertEqual(shoes['non_medical'][0], 40)
        self.assertEqual(shoes['total'][0], 190)
        self.assertEqual(shoes['year_total'], 190)

    def test_summary_blocks_and_previous_year(self):
        self._usage(self.washer, 1, 2, [(self.white, Decimal('50'))])
        older = LaundryUsage.objects.create(
            machine=self.washer, date=date(2025, 6, 15),
            start_time=time(8, 0), end_time=time(9, 0), cycles=9)
        LaundryFabricRecord.objects.create(
            usage=older, fabric_type=self.white, weight_kg=Decimal('90'))
        result = summary(2026)
        self.assertEqual(result['kg_washed']['months'][0], Decimal('50'))
        self.assertEqual(result['cycles']['months'][0], 2)
        self.assertIsNotNone(result['previous_year'])
        self.assertEqual(result['previous_year']['cycles'], 9)
