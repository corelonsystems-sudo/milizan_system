from datetime import timedelta
from decimal import Decimal
import random

from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone

from meal_requests.models import (
    UserProfile,
    Department,
    Ward,
    MealType,
    DietType,
    MealRequest,
    MealRequestItem,
    SnackRequest,
    InventoryItem,
    Supplier,
    FoodStockRequisition,
    FoodStockRequisitionItem,
)
from meal_requests.inventory_services import post_opening_balance


class Command(BaseCommand):
    help = "Seed demo data (~70+ records) across key entities with realistic relationships"

    def handle(self, *args, **options):
        today = timezone.localdate()
        self.stdout.write(self.style.WARNING("Seeding demo data..."))

        # Departments
        departments_data = [
            {"name": "Pediatrics", "code": "PED", "description": "Children's department"},
            {"name": "Maternity", "code": "MAT", "description": "Maternity ward"},
            {"name": "General Medicine", "code": "GM", "description": "General medicine"},
            {"name": "Surgery", "code": "SURG", "description": "Surgical department"},
        ]
        departments = []
        for data in departments_data:
            dept, _ = Department.objects.get_or_create(code=data["code"], defaults=data)
            departments.append(dept)
        self.stdout.write(f"Departments ready: {len(departments)}")

        # Wards
        wards_data = [
            {"name": "NICU Ward A", "ward_type": "NICU", "department": departments[0], "capacity": 20},
            {"name": "PICU Ward B", "ward_type": "PICU", "department": departments[0], "capacity": 15},
            {"name": "Maternity Ward 1", "ward_type": "WARD", "department": departments[1], "capacity": 30},
            {"name": "General Ward 1", "ward_type": "WARD", "department": departments[2], "capacity": 40},
            {"name": "General Ward 2", "ward_type": "WARD", "department": departments[2], "capacity": 40},
            {"name": "Surgical Ward", "ward_type": "WARD", "department": departments[3], "capacity": 25},
        ]
        wards = []
        for data in wards_data:
            ward, _ = Ward.objects.get_or_create(name=data["name"], defaults=data)
            wards.append(ward)
        self.stdout.write(f"Wards ready: {len(wards)}")

        # Diet Types
        diet_types_data = [
            {"name": "Normal Diet", "code": "NORMAL"},
            {"name": "Low Fat Diet", "code": "LOW"},
            {"name": "High Protein Diet", "code": "HIGH"},
            {"name": "Liquid Diet", "code": "LIQUID"},
            {"name": "Diabetic Diet", "code": "DIABETIC"},
            {"name": "Gluten Free", "code": "GLUTEN_FREE"},
        ]
        diet_types = []
        for data in diet_types_data:
            diet, _ = DietType.objects.get_or_create(code=data["code"], defaults=data)
            diet_types.append(diet)
        self.stdout.write(f"Diet types ready: {len(diet_types)}")

        # Meal Categories
        meal_categories_data = [
            {"name": "Breakfast", "code": "BREAKFAST"},
            {"name": "Lunch", "code": "LUNCH"},
            {"name": "Dinner", "code": "DINNER"},
            {"name": "Snack", "code": "SNACK"},
        ]
        categories_by_code = {}
        for data in meal_categories_data:
            cat, _ = MealCategory.objects.get_or_create(code=data["code"], defaults=data)
            categories_by_code[cat.code] = cat
        self.stdout.write("Meal categories ready")

        # Meal Types
        meal_types_data = [
            {"name": "Standard Breakfast", "category_code": "BREAKFAST"},
            {"name": "Continental Breakfast", "category_code": "BREAKFAST"},
            {"name": "Standard Lunch", "category_code": "LUNCH"},
            {"name": "Vegetarian Lunch", "category_code": "LUNCH"},
            {"name": "Standard Dinner", "category_code": "DINNER"},
            {"name": "Light Dinner", "category_code": "DINNER"},
            {"name": "Afternoon Snack", "category_code": "SNACK"},
            {"name": "Evening Snack", "category_code": "SNACK"},
        ]
        for data in meal_types_data:
            MealType.objects.get_or_create(name=data["name"], defaults={"category": categories_by_code[data["category_code"]]})
        self.stdout.write("Meal types ready")

        # Users + profiles
        users_data = [
            {"username": "demo_nurse1", "password": "pass1234", "first_name": "Nora", "last_name": "Lee", "role": "NURSE", "department": "Pediatrics"},
            {"username": "demo_nurse2", "password": "pass1234", "first_name": "Alice", "last_name": "Kim", "role": "NURSE", "department": "Maternity"},
            {"username": "demo_nurse3", "password": "pass1234", "first_name": "Liam", "last_name": "Wong", "role": "NURSE", "department": "General Medicine"},
            {"username": "demo_kitchen1", "password": "pass1234", "first_name": "Karl", "last_name": "Stone", "role": "KITCHEN", "department": "Kitchen"},
            {"username": "demo_kitchen2", "password": "pass1234", "first_name": "Joy", "last_name": "May", "role": "KITCHEN", "department": "Kitchen"},
            {"username": "demo_logistics1", "password": "pass1234", "first_name": "Mia", "last_name": "Brown", "role": "LOGISTICS", "department": "Logistics"},
        ]
        nurses = []
        kitchens = []
        for data in users_data:
            user, created = User.objects.get_or_create(
                username=data["username"],
                defaults={
                    "first_name": data["first_name"],
                    "last_name": data["last_name"],
                    "email": f"{data['username']}@example.com",
                },
            )
            if created:
                user.set_password(data["password"])
                user.save()
            profile, _ = UserProfile.objects.get_or_create(
                user=user,
                defaults={"role": data["role"], "department": data["department"]},
            )
            if profile.role == "NURSE":
                nurses.append(user)
            if profile.role == "KITCHEN":
                kitchens.append(user)
        self.stdout.write(f"Users ready: {len(users_data)} (nurses={len(nurses)}, kitchen={len(kitchens)})")

        # Suppliers
        suppliers_data = [
            {"name": f"Demo Supplier {i}", "phone": f"+1234567{i:03d}", "contact_person": f"Contact {i}"}
            for i in range(1, 11)
        ]
        suppliers = []
        for data in suppliers_data:
            supplier, _ = Supplier.objects.get_or_create(name=data["name"], defaults=data)
            suppliers.append(supplier)
        self.stdout.write(f"Suppliers ready: {len(suppliers)}")

        # Inventory Items (~25)
        categories = ["Grains", "Dairy", "Protein", "Vegetables", "Fruits", "Condiments", "Beverages"]
        units = {"Grains": "kg", "Dairy": "liters", "Protein": "kg", "Vegetables": "kg", "Fruits": "kg", "Condiments": "kg", "Beverages": "liters"}
        inventory_items = []
        for idx in range(1, 26):
            category = random.choice(categories)
            name = f"Demo Inventory {idx:02d}"
            supplier = random.choice(suppliers)
            current_stock = Decimal(random.randint(20, 200))
            minimum_stock = Decimal(random.randint(5, 60))
            price = Decimal(random.randint(50, 900)) / Decimal(10)
            expiry_date = today + timedelta(days=random.randint(-10, 45))
            item, created = InventoryItem.objects.get_or_create(
                name=name,
                defaults={
                    "category": category,
                    "unit": units.get(category, "unit"),
                    "current_stock": Decimal('0'),
                    "minimum_stock": minimum_stock,
                    "price": price,
                    "expiry_date": expiry_date,
                    "supplier": supplier,
                },
            )
            if created and current_stock > 0:
                post_opening_balance(
                    item=item, quantity=current_stock,
                    user=User.objects.filter(is_superuser=True).first(),
                    notes='Opening balance from demo data seeding')
            inventory_items.append(item)
        self.stdout.write(f"Inventory items ready: {len(inventory_items)}")

        # Meal Requests (8) with items
        meal_requests = []
        for idx in range(1, 9):
            ward = random.choice(wards)
            requester = random.choice(nurses) if nurses else random.choice(kitchens)
            nurse_name = f"{requester.first_name} {requester.last_name}".strip() or requester.username
            meal_request = MealRequest.objects.create(
                ward=ward,
                department=ward.department,
                requested_by=requester,
                nurse_name=nurse_name,
                status="SUBMITTED",
                date=today - timedelta(days=random.randint(0, 5)),
            )
            meal_requests.append(meal_request)

            for _ in range(2):
                diet = random.choice(diet_types)
                MealRequestItem.objects.create(
                    meal_request=meal_request,
                    meal_period=random.choice(["BREAKFAST", "LUNCH", "DINNER"]),
                    diet_type=diet,
                    normal_diet_qty=random.randint(5, 20),
                    low_diet_qty=random.randint(0, 10),
                    high_diet_qty=random.randint(0, 8),
                    liquid_diet_qty=random.randint(0, 6),
                    children_4_plus_qty=random.randint(0, 5),
                    children_2_4_qty=random.randint(0, 5),
                    relatives_qty=random.randint(0, 3),
                    patient_name="",
                )

            if random.random() < 0.8:
                SnackRequest.objects.create(
                    meal_request=meal_request,
                    snack_type=random.choice(["MILK", "BANANA", "YOGHURT", "JUICE", "BISCUITS"]),
                    quantity=random.randint(5, 20),
                    unit="pieces",
                )
        self.stdout.write(f"Meal requests ready: {len(meal_requests)} with items/snacks")

        # Food Stock Requisitions (12) with more items per requisition
        requisitions = []
        for idx in range(1, 13):
            ward = random.choice(wards)
            requestor = random.choice(kitchens) if kitchens else random.choice(nurses)
            requisition = FoodStockRequisition.objects.create(
                ward=ward,
                requestor=requestor,
                requestor_name=requestor.get_full_name() or requestor.username,
                status="SUBMITTED",
                order_date=today - timedelta(days=random.randint(0, 7)),
            )
            requisitions.append(requisition)

            # 4 items per requisition to broaden coverage across inventory
            for item_idx in range(4):
                inv = random.choice(inventory_items)
                FoodStockRequisitionItem.objects.create(
                    requisition=requisition,
                    inventory_item=inv,
                    item_number=item_idx + 1,
                    item_description=f"{inv.name}",
                    unit=inv.unit,
                    weekly_stock=Decimal(random.randint(5, 30)),
                    in_stock=Decimal(random.randint(0, int(inv.current_stock))),
                    request_quantity=Decimal(random.randint(5, 25)),
                )
        
        eggs_item = InventoryItem.objects.filter(name__icontains="egg").first()
        if eggs_item:
            for idx in range(1, 12):
                ward = random.choice(wards)
                requestor = random.choice(kitchens) if kitchens else random.choice(nurses)
                requisition = FoodStockRequisition.objects.create(
                    ward=ward,
                    requestor=requestor,
                    requestor_name=requestor.get_full_name() or requestor.username,
                    status="SUBMITTED",
                    order_date=today - timedelta(days=random.randint(0, 7)),
                )
                requisitions.append(requisition)

                FoodStockRequisitionItem.objects.create(
                    requisition=requisition,
                    inventory_item=eggs_item,
                    item_number=1,
                    item_description=f"{eggs_item.name}",
                    unit=eggs_item.unit,
                    weekly_stock=Decimal(random.randint(10, 40)),
                    in_stock=Decimal(random.randint(0, int(eggs_item.current_stock))),
                    request_quantity=Decimal(random.randint(20, 60)),
                )

                extra_item = random.choice(inventory_items)
                FoodStockRequisitionItem.objects.create(
                    requisition=requisition,
                    inventory_item=extra_item,
                    item_number=2,
                    item_description=f"{extra_item.name}",
                    unit=extra_item.unit,
                    weekly_stock=Decimal(random.randint(5, 30)),
                    in_stock=Decimal(random.randint(0, int(extra_item.current_stock))),
                    request_quantity=Decimal(random.randint(5, 25)),
                )
        self.stdout.write(f"Food stock requisitions ready: {len(requisitions)} with items")

        self.stdout.write(self.style.SUCCESS("Demo data seeding complete."))
        self.stdout.write(self.style.SUCCESS("Run again safely; uses get_or_create where possible."))
