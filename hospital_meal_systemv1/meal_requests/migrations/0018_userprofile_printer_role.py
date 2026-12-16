from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('meal_requests', '0017_userprofile_assigned_department'),
    ]

    operations = [
        migrations.AlterField(
            model_name='userprofile',
            name='role',
            field=models.CharField(
                choices=[
                    ('NURSE', 'Ward Nurse'),
                    ('KITCHEN', 'Kitchen Staff'),
                    ('LOGISTICS', 'Logistics Department'),
                    ('PRINT', 'Print Request Clerk'),
                    ('PRINTER', 'Printer Operator'),
                    ('HOD', 'Head of Department'),
                    ('ADMIN', 'Administrator'),
                ],
                max_length=20,
            ),
        ),
    ]
