"""Move wash programs into the database.

Creates WashProgram rows (P1/P2) and converts the old code CharFields on
FabricType, Detergent and MachineDosingStandard into foreign keys.
'ALL' becomes NULL (= applies to all programs).
"""
import django.db.models.deletion
from django.db import migrations, models


def seed_programs(apps, schema_editor):
    WashProgram = apps.get_model('laundry', 'WashProgram')
    WashProgram.objects.get_or_create(code='P1', defaults={'name': 'Program 1'})
    WashProgram.objects.get_or_create(code='P2', defaults={'name': 'Program 2'})


def convert_to_fk(apps, schema_editor):
    WashProgram = apps.get_model('laundry', 'WashProgram')
    FabricType = apps.get_model('laundry', 'FabricType')
    Detergent = apps.get_model('laundry', 'Detergent')
    MachineDosingStandard = apps.get_model('laundry', 'MachineDosingStandard')
    program_ids = {p.code: p.pk for p in WashProgram.objects.all()}

    for fabric in FabricType.objects.all():
        fabric.wash_program_fk_id = program_ids.get(fabric.wash_program)
        fabric.save(update_fields=['wash_program_fk'])
    for det in Detergent.objects.all():
        det.applied_program_fk_id = program_ids.get(det.applied_program)
        det.save(update_fields=['applied_program_fk'])
    for std in MachineDosingStandard.objects.all():
        std.applies_to_fk_id = program_ids.get(std.applies_to)
        std.save(update_fields=['applies_to_fk'])


def program_model():
    return ('laundry', 'washprogram')


class Migration(migrations.Migration):

    dependencies = [
        ('laundry', '0007_seed_workbook_programs_and_dosing'),
    ]

    operations = [
        migrations.CreateModel(
            name='WashProgram',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(help_text='Short code used in reports, e.g. P1', max_length=10, unique=True)),
                ('name', models.CharField(max_length=100)),
                ('description', models.TextField(blank=True)),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={'ordering': ['code']},
        ),
        migrations.RunPython(seed_programs, migrations.RunPython.noop),

        # Temporary FK columns filled from the old code columns.
        migrations.AddField(
            model_name='fabrictype', name='wash_program_fk',
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='fabric_types', to='laundry.washprogram'),
        ),
        migrations.AddField(
            model_name='detergent', name='applied_program_fk',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='detergents', to='laundry.washprogram'),
        ),
        migrations.AddField(
            model_name='machinedosingstandard', name='applies_to_fk',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='dosing_standards', to='laundry.washprogram'),
        ),
        migrations.RunPython(convert_to_fk, migrations.RunPython.noop),

        # SQLite cannot drop a column that a unique index still references.
        migrations.AlterUniqueTogether(
            name='machinedosingstandard', unique_together=set()),

        migrations.RemoveField(model_name='fabrictype', name='wash_program'),
        migrations.RemoveField(model_name='detergent', name='applied_program'),
        migrations.RemoveField(model_name='machinedosingstandard', name='applies_to'),

        migrations.RenameField(model_name='fabrictype', old_name='wash_program_fk', new_name='wash_program'),
        migrations.RenameField(model_name='detergent', old_name='applied_program_fk', new_name='applied_program'),
        migrations.RenameField(model_name='machinedosingstandard', old_name='applies_to_fk', new_name='applies_to'),

        migrations.AlterField(
            model_name='fabrictype', name='wash_program',
            field=models.ForeignKey(
                help_text='Washing program group this fabric is washed with',
                on_delete=django.db.models.deletion.PROTECT,
                related_name='fabric_types', to='laundry.washprogram'),
        ),
        migrations.AlterField(
            model_name='detergent', name='applied_program',
            field=models.ForeignKey(
                blank=True,
                help_text='Program cycles this product is dosed on (empty = all programs)',
                null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='detergents', to='laundry.washprogram'),
        ),
        migrations.AlterField(
            model_name='machinedosingstandard', name='applies_to',
            field=models.ForeignKey(
                blank=True,
                help_text='Leave empty when the dose applies to all programs',
                null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='dosing_standards', to='laundry.washprogram'),
        ),
        migrations.AlterUniqueTogether(
            name='machinedosingstandard',
            unique_together={('detergent', 'machine', 'applies_to')}),
    ]
