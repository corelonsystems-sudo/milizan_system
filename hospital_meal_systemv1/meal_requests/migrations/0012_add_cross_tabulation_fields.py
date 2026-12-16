# Generated migration for adding cross-tabulation fields to MealRequestItem

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('meal_requests', '0011_itemsupplierpricehistory_inventoryitempricehistory'),
    ]

    operations = [
        # Child 4+ by diet type
        migrations.AddField(
            model_name='mealrequestitem',
            name='child4_normal_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Child 4+ Normal'),
        ),
        migrations.AddField(
            model_name='mealrequestitem',
            name='child4_smatched_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Child 4+ Smatched'),
        ),
        migrations.AddField(
            model_name='mealrequestitem',
            name='child4_light_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Child 4+ Light'),
        ),
        migrations.AddField(
            model_name='mealrequestitem',
            name='child4_liquid_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Child 4+ Liquid'),
        ),
        # Child 2-4 by diet type
        migrations.AddField(
            model_name='mealrequestitem',
            name='child24_normal_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Child 2-4 Normal'),
        ),
        migrations.AddField(
            model_name='mealrequestitem',
            name='child24_smatched_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Child 2-4 Smatched'),
        ),
        migrations.AddField(
            model_name='mealrequestitem',
            name='child24_light_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Child 2-4 Light'),
        ),
        migrations.AddField(
            model_name='mealrequestitem',
            name='child24_liquid_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Child 2-4 Liquid'),
        ),
        # Relatives by diet type
        migrations.AddField(
            model_name='mealrequestitem',
            name='relatives_normal_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Relatives Normal'),
        ),
        migrations.AddField(
            model_name='mealrequestitem',
            name='relatives_smatched_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Relatives Smatched'),
        ),
        migrations.AddField(
            model_name='mealrequestitem',
            name='relatives_light_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Relatives Light'),
        ),
        migrations.AddField(
            model_name='mealrequestitem',
            name='relatives_liquid_qty',
            field=models.IntegerField(blank=True, default=0, null=True, verbose_name='Relatives Liquid'),
        ),
    ]
