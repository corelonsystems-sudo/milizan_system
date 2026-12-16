from django.db import migrations


# Workbook "Washing Area" program grouping.
PROGRAM_1_FABRICS = ['WHITE', 'GREEN', 'CLOTHS', 'DRESSES', 'PIJAMAS', 'YELLOW']
PROGRAM_2_FABRICS = ['BLANKET', 'NON MEDICAL', 'PLURITEX']

# Workbook "Detergents" sheet standard dosing.
DETERGENT_DEFAULTS = {
    'Sodium Hypochlorite': {'applied_program': 'P1', 'dose': '10'},
    'Sgrassatex': {'applied_program': 'ALL', 'dose': '15'},
    'Neutralizer': {'applied_program': 'ALL', 'dose': '10'},
}

# Standard grams per cycle for machines WM1-WM3 (workbook theoretical section).
DOSING_DEFAULTS = [
    ('Sodium Hypochlorite', 'P1', '260'),
    ('Sgrassatex', 'ALL', '260'),
    ('Neutralizer', 'ALL', '220'),
]

# WM4 has its own lower dosing in the workbook.
WM4_DOSING = [
    ('Sodium Hypochlorite', 'P1', '180'),
    ('Sgrassatex', 'ALL', '180'),
    ('Neutralizer', 'ALL', '150'),
]


def seed_workbook_reference_data(apps, schema_editor):
    MachineType = apps.get_model('laundry', 'MachineType')
    FabricType = apps.get_model('laundry', 'FabricType')
    Detergent = apps.get_model('laundry', 'Detergent')
    LaundryMachine = apps.get_model('laundry', 'LaundryMachine')
    MachineDosingStandard = apps.get_model('laundry', 'MachineDosingStandard')

    # Fabric wash programs
    for name in PROGRAM_1_FABRICS:
        FabricType.objects.filter(name__iexact=name).update(wash_program='P1')
    for name in PROGRAM_2_FABRICS:
        FabricType.objects.filter(name__iexact=name).update(wash_program='P2')

    # Machine type operation areas
    MachineType.objects.filter(name__iexact='washing machine').update(area='WASHING')
    MachineType.objects.filter(name__iexact='hydroextractor').update(area='HYDRO')
    MachineType.objects.filter(name__iexact='dryers').update(area='DRYING')

    # Detergent products and standards
    for name, defaults in DETERGENT_DEFAULTS.items():
        detergent, created = Detergent.objects.get_or_create(name=name)
        update = {}
        if created or not detergent.applied_program:
            update['applied_program'] = defaults['applied_program']
        if detergent.standard_dose_grams_per_kg is None:
            update['standard_dose_grams_per_kg'] = defaults['dose']
        if update:
            Detergent.objects.filter(pk=detergent.pk).update(**update)

    wm4 = LaundryMachine.objects.filter(name__iexact='WM4').first()
    for detergent_name, applies_to, grams in DOSING_DEFAULTS:
        try:
            detergent = Detergent.objects.get(name=detergent_name)
        except Detergent.DoesNotExist:
            continue
        MachineDosingStandard.objects.get_or_create(
            detergent=detergent, machine=None, applies_to=applies_to,
            defaults={'grams_per_cycle': grams},
        )
    if wm4:
        for detergent_name, applies_to, grams in WM4_DOSING:
            try:
                detergent = Detergent.objects.get(name=detergent_name)
            except Detergent.DoesNotExist:
                continue
            MachineDosingStandard.objects.get_or_create(
                detergent=detergent, machine=wm4, applies_to=applies_to,
                defaults={'grams_per_cycle': grams},
            )


class Migration(migrations.Migration):
    dependencies = [
        ('laundry', '0006_detergent_applied_program_and_more'),
    ]

    operations = [
        migrations.RunPython(seed_workbook_reference_data, migrations.RunPython.noop),
    ]
