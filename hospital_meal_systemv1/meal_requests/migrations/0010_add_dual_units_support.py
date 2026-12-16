# Generated migration for dual unit support

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('meal_requests', '0009_add_staff_donor_other_quantities'),
    ]

    operations = [
        migrations.AddField(
            model_name='inventoryitem',
            name='unit2',
            field=models.CharField(blank=True, help_text='Alternative/Secondary unit (e.g., BAGS, BOXES)', max_length=20),
        ),
        migrations.AddField(
            model_name='inventoryitem',
            name='unit2_conversion_rate',
            field=models.DecimalField(decimal_places=2, default=1, help_text='How many primary units = 1 secondary unit (e.g., 50 for 1 bag = 50 kg)', max_digits=10),
        ),
        migrations.AlterField(
            model_name='inventoryitem',
            name='unit',
            field=models.CharField(help_text='Primary unit (e.g., KG, LITERS)', max_length=20),
        ),
        migrations.AddField(
            model_name='stockhistory',
            name='unit_used',
            field=models.CharField(blank=True, help_text='Unit in which the quantity was recorded', max_length=20),
        ),
    ]
