from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import datetime, timedelta


class MachineType(models.Model):
    """Represents types of laundry machines (e.g., washing machine, hydroextractor, dryer)"""
    AREA_CHOICES = [
        ('WASHING', 'Washing'),
        ('HYDRO', 'Hydroextracting'),
        ('DRYING', 'Drying'),
        ('OTHER', 'Other'),
    ]

    name = models.CharField(max_length=100, unique=True)
    area = models.CharField(max_length=12, choices=AREA_CHOICES, default='WASHING',
                            help_text="Operation area this machine type belongs to")
    description = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


class LaundryMachine(models.Model):
    """Represents a laundry machine"""
    machine_type = models.ForeignKey(MachineType, on_delete=models.PROTECT, related_name='machines', null=True, blank=True)
    name = models.CharField(max_length=100, unique=True)
    model = models.CharField(max_length=100, blank=True)
    capacity_kg = models.DecimalField(max_digits=6, decimal_places=2, help_text="Maximum capacity in kg")
    location = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} ({self.capacity_kg}kg)"

    class Meta:
        ordering = ['name']


class WashProgram(models.Model):
    """A washing program group (e.g. Program 1 / Program 2)."""
    code = models.CharField(max_length=10, unique=True,
                            help_text="Short code used in reports, e.g. P1")
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['code']


class FabricType(models.Model):
    """Represents types of fabric that can be washed"""
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    wash_program = models.ForeignKey(WashProgram, on_delete=models.PROTECT,
                                     related_name='fabric_types',
                                     help_text="Washing program group this fabric is washed with")
    wash_temperature = models.CharField(max_length=50, blank=True, help_text="Recommended wash temperature")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


class LaundryUsage(models.Model):
    """One machine operation, with values matching the yearly tracking worksheet."""
    SHIFT_CHOICES = [
        ('DAY', 'Day'),
        ('NIGHT', 'Night'),
    ]

    machine = models.ForeignKey(LaundryMachine, on_delete=models.CASCADE, related_name='usage_records')
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    cycles = models.PositiveIntegerField(default=1, help_text="Number of cycles represented by this record")
    program = models.CharField(max_length=40, blank=True, help_text="Program or program code from the operation log")
    temperature_c = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True, help_text="Wash temperature in Celsius")
    fill_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, help_text="Load filling percentage")
    shift = models.CharField(max_length=10, choices=SHIFT_CHOICES, blank=True)
    standard_cycle_minutes = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Expected duration for one cycle")
    operator = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='laundry_operations')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.machine.name} - {self.date} ({self.cycles} cycles)"

    @property
    def duration_minutes(self):
        """Elapsed run time, supporting cycles that finish after midnight."""
        start = datetime.combine(self.date, self.start_time)
        end = datetime.combine(self.date, self.end_time)
        if end <= start:
            end += timedelta(days=1)
        return max(0, int((end - start).total_seconds() / 60))

    @property
    def average_cycle_minutes(self):
        return self.duration_minutes / self.cycles if self.cycles else 0

    @property
    def cycle_time_alert_minutes(self):
        if self.standard_cycle_minutes is None:
            return None
        difference = self.standard_cycle_minutes - self.average_cycle_minutes
        return round(difference, 1) if difference > 0 else 0

    @property
    def cycle_time_status(self):
        if self.standard_cycle_minutes is None:
            return "Standard not set"
        difference = self.average_cycle_minutes - self.standard_cycle_minutes
        if difference < 0:
            return f"{abs(difference):g} min below standard"
        if difference > 0:
            return f"{difference:g} min above standard"
        return "On standard"

    class Meta:
        ordering = ['-date', '-start_time']
        unique_together = ['machine', 'date', 'start_time']


class LaundryFabricRecord(models.Model):
    """Records fabric types and their weights for a laundry usage session"""
    usage = models.ForeignKey(LaundryUsage, on_delete=models.CASCADE, related_name='fabric_records')
    fabric_type = models.ForeignKey(FabricType, on_delete=models.PROTECT)
    weight_kg = models.DecimalField(max_digits=8, decimal_places=2, help_text="Weight of fabric in kg")
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"{self.usage} - {self.fabric_type.name} ({self.weight_kg}kg)"

    class Meta:
        ordering = ['usage', 'fabric_type']


class Detergent(models.Model):
    """Represents types of detergents used in laundry"""
    name = models.CharField(max_length=100, unique=True)
    brand = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    applied_program = models.ForeignKey(WashProgram, on_delete=models.PROTECT,
                                        related_name='detergents', null=True, blank=True,
                                        help_text="Program cycles this product is dosed on (empty = all programs)")
    standard_dose_grams_per_kg = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True,
                                                     help_text="Standard dosing in grams per kg of fabric")
    container_size_liters = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True,
                                                help_text="Local container size in litres (e.g. 20 or 25)")
    local_price_per_container = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                                    help_text="Local purchase price in UGX per container")
    cost_per_liter_eur = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True,
                                             help_text="Reference Italian cost in EUR per litre")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


class DetergentUsage(models.Model):
    """Records detergent usage for laundry operations"""
    usage = models.ForeignKey(LaundryUsage, on_delete=models.CASCADE, related_name='detergent_records')
    detergent = models.ForeignKey(Detergent, on_delete=models.PROTECT, related_name='usage_records', null=True, blank=True)
    quantity_ml = models.DecimalField(max_digits=8, decimal_places=2, help_text="Quantity used in ml")
    quantity_liters = models.DecimalField(max_digits=6, decimal_places=3, blank=True, null=True, help_text="Quantity used in liters")
    notes = models.TextField(blank=True)

    def save(self, *args, **kwargs):
        # Auto-calculate liters from ml if not provided
        if self.quantity_ml and not self.quantity_liters:
            self.quantity_liters = self.quantity_ml / 1000
        super().save(*args, **kwargs)

    def __str__(self):
        if self.detergent:
            return f"{self.usage} - {self.detergent.name} ({self.quantity_ml}ml)"
        return f"{self.usage} - ({self.quantity_ml}ml)"

    class Meta:
        ordering = ['usage', 'detergent']


class MachineDosingStandard(models.Model):
    """Standard grams of detergent dosed per cycle, globally or per machine."""
    detergent = models.ForeignKey(Detergent, on_delete=models.CASCADE, related_name='dosing_standards')
    machine = models.ForeignKey(LaundryMachine, on_delete=models.CASCADE, null=True, blank=True,
                                related_name='dosing_standards',
                                help_text="Leave empty for the standard that applies to every machine")
    applies_to = models.ForeignKey(WashProgram, on_delete=models.PROTECT,
                                   related_name='dosing_standards', null=True, blank=True,
                                   help_text="Leave empty when the dose applies to all programs")
    grams_per_cycle = models.DecimalField(max_digits=8, decimal_places=2)

    def __str__(self):
        machine = self.machine.name if self.machine else 'All machines'
        return f"{self.detergent.name} - {machine} ({self.grams_per_cycle}g/cycle)"

    class Meta:
        ordering = ['detergent__name', 'machine__name']
        unique_together = ['detergent', 'machine', 'applies_to']


class DetergentMonthlyConsumption(models.Model):
    """Actual litres of a detergent used on a washing machine in a month (workbook entry)."""
    detergent = models.ForeignKey(Detergent, on_delete=models.CASCADE, related_name='monthly_consumption')
    machine = models.ForeignKey(LaundryMachine, on_delete=models.CASCADE, null=True, blank=True,
                                related_name='detergent_consumption',
                                help_text="Leave empty for product-level usage (can emptied / whole stock)")
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    liters = models.DecimalField(max_digits=8, decimal_places=3)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"{self.detergent.name} - {self.machine.name} {self.year}-{self.month:02d} ({self.liters}L)"

    class Meta:
        ordering = ['detergent__name', 'machine__name', '-year', '-month']
        unique_together = ['detergent', 'machine', 'year', 'month']


class DetergentStockMovement(models.Model):
    """Stock ledger: opening/counts set the level, arrivals and purchases add to it."""
    MOVEMENT_CHOICES = [
        ('OPENING', 'Opening stock'),
        ('ARRIVAL', 'Arrival (cargo/container)'),
        ('LOCAL_PURCHASE', 'Local purchase'),
        ('ADJUSTMENT', 'Adjustment'),
        ('COUNT', 'Stock count'),
        ('CLOSING', 'Month-end closing'),
    ]

    detergent = models.ForeignKey(Detergent, on_delete=models.CASCADE, related_name='stock_movements')
    movement_type = models.CharField(max_length=15, choices=MOVEMENT_CHOICES)
    date = models.DateField()
    liters = models.DecimalField(max_digits=10, decimal_places=3,
                                 help_text="Level for opening/count; amount added for arrivals/purchases; signed for adjustments")
    reference = models.CharField(max_length=100, blank=True, help_text="Container, cargo or purchase reference")
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                    help_text="Cost in UGX per litre for this movement")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.detergent.name} - {self.get_movement_type_display()} {self.date} ({self.liters}L)"

    class Meta:
        ordering = ['detergent__name', '-date', '-id']


class ShoeWashLog(models.Model):
    """Daily record of shoes washed, in pieces."""
    date = models.DateField(unique=True)
    medical_pairs = models.PositiveIntegerField(default=0)
    non_medical_pairs = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='shoe_wash_logs')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.date} - {self.total} pcs"

    @property
    def total(self):
        return self.medical_pairs + self.non_medical_pairs

    class Meta:
        ordering = ['-date']
