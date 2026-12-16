from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import datetime, timedelta, date
from decimal import Decimal
from laundry.models import LaundryMachine, FabricType, LaundryUsage, LaundryFabricRecord, Detergent, DetergentUsage
from django.contrib.auth.models import User


class Command(BaseCommand):
    help = 'Populate dummy data for the laundry app'

    def handle(self, *args, **options):
        self.stdout.write('Populating dummy data for laundry app...\n')

        # Create fabric types
        fabric_types_data = [
            {'name': 'Cotton', 'wash_temperature': '30-40°C', 'description': 'Cotton fabrics'},
            {'name': 'Polyester', 'wash_temperature': '40-60°C', 'description': 'Synthetic polyester fabrics'},
            {'name': 'Wool', 'wash_temperature': 'Cold-30°C', 'description': 'Wool fabrics'},
            {'name': 'Linen', 'wash_temperature': '30-40°C', 'description': 'Linen fabrics'},
            {'name': 'Silk', 'wash_temperature': 'Cold', 'description': 'Silk fabrics'},
            {'name': 'Rayon', 'wash_temperature': 'Cold', 'description': 'Rayon fabrics'},
            {'name': 'Nylon', 'wash_temperature': '40-60°C', 'description': 'Nylon fabrics'},
        ]

        for fabric_data in fabric_types_data:
            FabricType.objects.get_or_create(
                name=fabric_data['name'],
                defaults={
                    'wash_temperature': fabric_data['wash_temperature'],
                    'description': fabric_data['description'],
                }
            )

        self.stdout.write(f'Created {len(fabric_types_data)} fabric types\n')

        # Create detergents
        detergents_data = [
            {'name': 'Tide', 'brand': 'Procter & Gamble', 'description': 'Liquid laundry detergent'},
            {'name': 'Ariel', 'brand': 'Procter & Gamble', 'description': 'Laundry powder detergent'},
            {'name': 'Persil', 'brand': 'Henkel', 'description': 'Liquid detergent'},
            {'name': 'Omo', 'brand': 'Unilever', 'description': 'Powder detergent'},
            {'name': 'Downy', 'brand': 'Procter & Gamble', 'description': 'Fabric softener'},
        ]

        for detergent_data in detergents_data:
            Detergent.objects.get_or_create(
                name=detergent_data['name'],
                defaults={
                    'brand': detergent_data['brand'],
                    'description': detergent_data['description'],
                }
            )

        self.stdout.write(f'Created {len(detergents_data)} detergents\n')

        # Create machines
        machines_data = [
            {'name': 'Washer 1', 'model': 'LG Direct Drive', 'capacity_kg': 8.0, 'location': 'Main Laundry Room'},
            {'name': 'Washer 2', 'model': 'Samsung AddWash', 'capacity_kg': 10.0, 'location': 'Main Laundry Room'},
            {'name': 'Washer 3', 'model': 'Whirlpool Top Load', 'capacity_kg': 7.0, 'location': 'Basement'},
            {'name': 'Washer 4', 'model': 'Bosch Front Load', 'capacity_kg': 9.0, 'location': 'Main Laundry Room'},
        ]

        for machine_data in machines_data:
            LaundryMachine.objects.get_or_create(
                name=machine_data['name'],
                defaults={
                    'model': machine_data['model'],
                    'capacity_kg': machine_data['capacity_kg'],
                    'location': machine_data['location'],
                }
            )

        self.stdout.write(f'Created {len(machines_data)} machines\n')

        # Get users for operator assignment
        users = User.objects.all()
        if not users.exists():
            self.stdout.write('No users found. Creating a test user...\n')
            test_user = User.objects.create_user(
                username='laundry_operator',
                email='laundry@hospital.com',
                password='testpass123'
            )
            users = [test_user]

        # Create usage records for the current year
        current_year = timezone.now().year
        machines = LaundryMachine.objects.all()
        fabrics = FabricType.objects.all()
        detergents = Detergent.objects.all()

        # Generate usage for the last 90 days
        today = timezone.now().date()
        for days_ago in range(90, 0, -1):
            usage_date = today - timedelta(days=days_ago)
            
            # Create 3-5 usage records per day
            num_records = 3 + (days_ago % 3)
            
            for i in range(num_records):
                # Pick a random machine
                machine = machines[i % machines.count()]
                
                # Random start and end times
                start_hour = 8 + (i % 10)
                start_minute = (i * 7) % 60
                end_hour = start_hour + 1 + (i % 2)
                end_minute = (i * 13) % 60
                
                start_time = datetime(usage_date.year, usage_date.month, usage_date.day, start_hour, start_minute).time()
                end_time = datetime(usage_date.year, usage_date.month, usage_date.day, end_hour, end_minute).time()
                
                # Random cycles (1-8)
                cycles = 1 + (i % 8)
                
                # Create usage record
                operator = users[i % users.count()]
                usage = LaundryUsage.objects.create(
                    machine=machine,
                    date=usage_date,
                    start_time=start_time,
                    end_time=end_time,
                    cycles=cycles,
                    operator=operator,
                    notes=f'Auto-generated dummy record {i+1}'
                )
                
                # Add fabric records (1-3 per usage)
                num_fabrics = 1 + (i % 3)
                for j in range(num_fabrics):
                    fabric = fabrics[(i + j) % fabrics.count()]
                    weight = Decimal(str(1.0 + (j * 0.5))) + Decimal(str((i % 5) * 0.2))
                    
                    LaundryFabricRecord.objects.create(
                        usage=usage,
                        fabric_type=fabric,
                        weight_kg=weight,
                        notes=f'{fabric.name} record {j+1}'
                    )
                
                # Add detergent records (1-2 per usage)
                num_detergents = 1 + (i % 2)
                for j in range(num_detergents):
                    detergent = detergents[(i + j) % detergents.count()]
                    quantity = Decimal(str(50 + (j * 30) + (i * 10)))
                    
                    DetergentUsage.objects.create(
                        usage=usage,
                        detergent=detergent,
                        quantity_ml=quantity,
                        notes=f'{detergent.name} record {j+1}'
                    )

        self.stdout.write(f'Created usage records for the last 90 days\n')
        self.stdout.write('Dummy data population complete!\n')
