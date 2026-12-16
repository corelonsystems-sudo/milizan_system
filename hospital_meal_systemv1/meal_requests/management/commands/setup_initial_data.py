from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from meal_requests.models import (
    UserProfile, Department, Ward, MealType, DietType, InventoryItem
)


class Command(BaseCommand):
    help = 'Setup initial data for the hospital meal request system'

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.SUCCESS('Setting up initial data...'))
        
        # Create Departments
        departments_data = [
            {'name': 'Pediatrics', 'code': 'PED', 'description': 'Children\'s department'},
            {'name': 'Maternity', 'code': 'MAT', 'description': 'Maternity ward'},
            {'name': 'General Medicine', 'code': 'GM', 'description': 'General medicine'},
            {'name': 'Surgery', 'code': 'SURG', 'description': 'Surgical department'},
        ]
        
        departments = []
        for dept_data in departments_data:
            dept, created = Department.objects.get_or_create(
                code=dept_data['code'],
                defaults=dept_data
            )
            departments.append(dept)
            if created:
                self.stdout.write(f'Created department: {dept.name}')
        
        # Create Wards
        wards_data = [
            {'name': 'NICU Ward A', 'ward_type': 'NICU', 'department': departments[0], 'capacity': 20},
            {'name': 'PICU Ward B', 'ward_type': 'PICU', 'department': departments[0], 'capacity': 15},
            {'name': 'Maternity Ward 1', 'ward_type': 'WARD', 'department': departments[1], 'capacity': 30},
            {'name': 'General Ward 1', 'ward_type': 'WARD', 'department': departments[2], 'capacity': 40},
            {'name': 'General Ward 2', 'ward_type': 'WARD', 'department': departments[2], 'capacity': 40},
            {'name': 'Surgical Ward', 'ward_type': 'WARD', 'department': departments[3], 'capacity': 25},
        ]
        
        for ward_data in wards_data:
            ward, created = Ward.objects.get_or_create(
                name=ward_data['name'],
                defaults=ward_data
            )
            if created:
                self.stdout.write(f'Created ward: {ward.name}')
        
        # Create Diet Types
        diet_types_data = [
            {'name': 'Normal Diet', 'code': 'NORMAL'},
            {'name': 'Low Fat Diet', 'code': 'LOW'},
            {'name': 'High Protein Diet', 'code': 'HIGH'},
            {'name': 'Liquid Diet', 'code': 'LIQUID'},
            {'name': 'Diabetic Diet', 'code': 'DIABETIC'},
            {'name': 'Gluten Free', 'code': 'GLUTEN_FREE'},
        ]
        
        for diet_data in diet_types_data:
            diet, created = DietType.objects.get_or_create(
                code=diet_data['code'],
                defaults=diet_data
            )
            if created:
                self.stdout.write(f'Created diet type: {diet.name}')
        
        # Create Meal Categories
        meal_categories_data = [
            {'name': 'Breakfast', 'code': 'BREAKFAST'},
            {'name': 'Lunch', 'code': 'LUNCH'},
            {'name': 'Dinner', 'code': 'DINNER'},
            {'name': 'Snack', 'code': 'SNACK'},
        ]

        categories_by_code = {}
        for cat_data in meal_categories_data:
            cat, created = MealCategory.objects.get_or_create(code=cat_data['code'], defaults=cat_data)
            categories_by_code[cat.code] = cat
            if created:
                self.stdout.write(f"Created meal category: {cat.name}")

        # Create Meal Types
        meal_types_data = [
            {'name': 'Standard Breakfast', 'category_code': 'BREAKFAST'},
            {'name': 'Continental Breakfast', 'category_code': 'BREAKFAST'},
            {'name': 'Standard Lunch', 'category_code': 'LUNCH'},
            {'name': 'Vegetarian Lunch', 'category_code': 'LUNCH'},
            {'name': 'Standard Dinner', 'category_code': 'DINNER'},
            {'name': 'Light Dinner', 'category_code': 'DINNER'},
            {'name': 'Afternoon Snack', 'category_code': 'SNACK'},
            {'name': 'Evening Snack', 'category_code': 'SNACK'},
        ]
        
        for meal_data in meal_types_data:
            category = categories_by_code.get(meal_data['category_code'])
            meal, created = MealType.objects.get_or_create(
                name=meal_data['name'],
                defaults={'category': category}
            )
            if created:
                self.stdout.write(f'Created meal type: {meal.name}')
        
        # Create Demo Users
        users_data = [
            {
                'username': 'nurse1',
                'password': 'nurse123',
                'first_name': 'Sarah',
                'last_name': 'Johnson',
                'email': 'nurse1@hospital.com',
                'role': 'NURSE',
                'department': 'Pediatrics'
            },
            {
                'username': 'nurse2',
                'password': 'nurse123',
                'first_name': 'Mary',
                'last_name': 'Williams',
                'email': 'nurse2@hospital.com',
                'role': 'NURSE',
                'department': 'Maternity'
            },
            {
                'username': 'kitchen1',
                'password': 'kitchen123',
                'first_name': 'John',
                'last_name': 'Smith',
                'email': 'kitchen1@hospital.com',
                'role': 'KITCHEN',
                'department': 'Kitchen'
            },
            {
                'username': 'kitchen2',
                'password': 'kitchen123',
                'first_name': 'Robert',
                'last_name': 'Brown',
                'email': 'kitchen2@hospital.com',
                'role': 'KITCHEN',
                'department': 'Kitchen'
            },
            {
                'username': 'logistics1',
                'password': 'logistics123',
                'first_name': 'Emily',
                'last_name': 'Davis',
                'email': 'logistics1@hospital.com',
                'role': 'LOGISTICS',
                'department': 'Logistics'
            },
            {
                'username': 'print1',
                'password': 'print123',
                'first_name': 'Alice',
                'last_name': 'Miller',
                'email': 'print1@hospital.com',
                'role': 'PRINT',
                'department': 'Print Services'
            },
        ]
        
        for user_data in users_data:
            user, created = User.objects.get_or_create(
                username=user_data['username'],
                defaults={
                    'first_name': user_data['first_name'],
                    'last_name': user_data['last_name'],
                    'email': user_data['email'],
                }
            )
            
            if created:
                user.set_password(user_data['password'])
                user.save()
                self.stdout.write(f'Created user: {user.username}')
            
            # Create user profile
            profile, profile_created = UserProfile.objects.get_or_create(
                user=user,
                defaults={
                    'role': user_data['role'],
                    'department': user_data['department'],
                }
            )
            if profile_created:
                self.stdout.write(f'Created profile for: {user.username}')
        
        # Create Inventory Items
        inventory_data = [
            {'name': 'Rice', 'category': 'Grains', 'unit': 'kg', 'current_stock': 500, 'minimum_stock': 100},
            {'name': 'Wheat Flour', 'category': 'Grains', 'unit': 'kg', 'current_stock': 300, 'minimum_stock': 80},
            {'name': 'Cooking Oil', 'category': 'Oils', 'unit': 'liters', 'current_stock': 50, 'minimum_stock': 20},
            {'name': 'Milk', 'category': 'Dairy', 'unit': 'liters', 'current_stock': 100, 'minimum_stock': 50},
            {'name': 'Eggs', 'category': 'Protein', 'unit': 'pieces', 'current_stock': 200, 'minimum_stock': 100},
            {'name': 'Chicken', 'category': 'Protein', 'unit': 'kg', 'current_stock': 80, 'minimum_stock': 40},
            {'name': 'Vegetables Mix', 'category': 'Vegetables', 'unit': 'kg', 'current_stock': 150, 'minimum_stock': 60},
            {'name': 'Fruits Mix', 'category': 'Fruits', 'unit': 'kg', 'current_stock': 40, 'minimum_stock': 30},
            {'name': 'Sugar', 'category': 'Condiments', 'unit': 'kg', 'current_stock': 100, 'minimum_stock': 40},
            {'name': 'Salt', 'category': 'Condiments', 'unit': 'kg', 'current_stock': 50, 'minimum_stock': 20},
            {'name': 'Yogurt', 'category': 'Dairy', 'unit': 'pieces', 'current_stock': 80, 'minimum_stock': 50},
            {'name': 'Bananas', 'category': 'Fruits', 'unit': 'kg', 'current_stock': 25, 'minimum_stock': 40},  # Low stock
            {'name': 'Juice', 'category': 'Beverages', 'unit': 'liters', 'current_stock': 30, 'minimum_stock': 50},  # Low stock
        ]
        
        for item_data in inventory_data:
            item, created = InventoryItem.objects.get_or_create(
                name=item_data['name'],
                defaults=item_data
            )
            if created:
                self.stdout.write(f'Created inventory item: {item.name}')
        
        self.stdout.write(self.style.SUCCESS('Successfully setup initial data!'))
        self.stdout.write(self.style.WARNING('\nDemo Login Credentials:'))
        self.stdout.write('Ward Nurse: nurse1 / nurse123')
        self.stdout.write('Kitchen Staff: kitchen1 / kitchen123')
        self.stdout.write('Logistics: logistics1 / logistics123')
        self.stdout.write('Print Requests: print1 / print123')
