from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('meal_requests', '0036_itemsupplier_one_active_preferred_supplier_per_item'),
    ]

    operations = [
        migrations.AddField(
            model_name='dailymealcountadjustment',
            name='patient_qty',
            field=models.IntegerField(default=0, verbose_name='Patient'),
        ),
        migrations.AddField(
            model_name='dailymealcountadjustment',
            name='copatient_qty',
            field=models.IntegerField(default=0, verbose_name='Relative'),
        ),
    ]
