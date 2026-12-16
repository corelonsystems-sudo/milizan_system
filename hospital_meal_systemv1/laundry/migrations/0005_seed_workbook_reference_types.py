from django.db import migrations


def seed_workbook_reference_types(apps, schema_editor):
    MachineType = apps.get_model('laundry', 'MachineType')
    FabricType = apps.get_model('laundry', 'FabricType')

    machine_types = {
        'Washing Machine': 'Washing cycles',
        'Hydroextractor': 'Water extraction cycles',
        'Dryers': 'Drying cycles',
    }
    for name, description in machine_types.items():
        MachineType.objects.get_or_create(name=name, defaults={'description': description})

    # These are the TYPE OF FABRIC categories recorded on the workbook's
    # washing, hydroextractor, and dryer sheets.
    fabric_categories = [
        'BLANKET',
        'CLOTHS',
        'DRESSES',
        'GREEN',
        'NON MEDICAL',
        'PIJAMAS',
        'PLURITEX',
        'WHITE',
        'YELLOW',
    ]
    for name in fabric_categories:
        FabricType.objects.get_or_create(
            name=name,
            defaults={'description': 'Fabric category from the 2026 laundry worksheet'},
        )


class Migration(migrations.Migration):
    dependencies = [
        ('laundry', '0004_laundryusage_fill_percentage_laundryusage_program_and_more'),
    ]

    operations = [
        migrations.RunPython(seed_workbook_reference_types, migrations.RunPython.noop),
    ]
