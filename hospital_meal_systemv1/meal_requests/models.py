from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.core.exceptions import ValidationError


class UserProfile(models.Model):
    """Extended user profile with role information"""
    ROLE_CHOICES = [
        ('NURSE', 'Ward Nurse'),
        ('KITCHEN', 'Kitchen Staff'),
        ('LOGISTICS', 'Logistics Department'),
        ('PRINT', 'Print Request Clerk'),
        ('PRINTER', 'Printer Operator'),
        ('HOD', 'Head of Department'),
        ('ADMIN', 'Administrator'),
        ('DEPT_FORM_MANAGER', 'Department Form Manager'),
        ('LAUNDRY', 'Laundry Staff'),
    ]
    
    APP_CHOICES = [
        ('MEALS', 'Meal Request System'),
        ('PRINT', 'Print Request System'),
        ('LAUNDRY', 'Laundry System'),
        ('BOTH', 'Both Applications'),
        ('ALL', 'All Applications'),
    ]
    
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    app = models.CharField(max_length=10, choices=APP_CHOICES, default='BOTH',
                           help_text='Application this user is attached to')
    phone = models.CharField(max_length=15, blank=True)
    department = models.CharField(max_length=100, blank=True)
    assigned_main_department = models.ForeignKey(
        'MainDepartment', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='attached_users',
        help_text='Main department this user belongs to. Users can access linked departments.'
    )
    assigned_department = models.ForeignKey(
        'Department', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='attached_users',
        help_text='Department this user belongs to. Users only see request forms for their department.'
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.user.username} - {self.get_role_display()}"
    
    @property
    def can_access_meals(self):
        """Whether this user can access the Meal Request System"""
        return self.app in ('MEALS', 'BOTH', 'ALL')
    
    @property
    def can_access_print(self):
        """Whether this user can access the Print Request System"""
        return self.app in ('PRINT', 'BOTH', 'ALL')
    
    @property
    def can_access_laundry(self):
        """Whether this user can access the Laundry System"""
        return self.app in ('LAUNDRY', 'BOTH', 'ALL', 'MEALS')
    
    def get_accessible_interfaces(self):
        """Get list of interfaces accessible to this user"""
        from .roles import get_accessible_interfaces
        return get_accessible_interfaces(self.user)
    
    def has_permission(self, permission):
        """Check if user has specific permission"""
        from .roles import has_permission
        return has_permission(self.user, permission)

    def clean(self):
        if self.assigned_main_department_id and self.assigned_department_id:
            if self.assigned_department.main_department_id != self.assigned_main_department_id:
                raise ValidationError({
                    'assigned_department': 'Selected department must belong to the selected main department.'
                })

    def get_scope_department_ids(self):
        department_ids = []
        if self.assigned_main_department_id:
            department_ids.extend(
                self.assigned_main_department.departments.filter(is_active=True).values_list('id', flat=True)
            )
        if self.assigned_department_id and self.assigned_department_id not in department_ids:
            department_ids.append(self.assigned_department_id)
        return list(department_ids)
    
    class Meta:
        verbose_name = 'User Profile'
        verbose_name_plural = 'User Profiles'


class MainDepartment(models.Model):
    """Top-level department grouping"""
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=10, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.code} - {self.name}"

    class Meta:
        ordering = ['name']


class Department(models.Model):
    """Hospital departments"""
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=10, unique=True)
    description = models.TextField(blank=True)
    main_department = models.ForeignKey(
        MainDepartment, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='departments'
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.code} - {self.name}"
    
    class Meta:
        ordering = ['name']


class Ward(models.Model):
    """Hospital wards"""
    WARD_CHOICES = [
        ('WARD', 'Regular Ward'),
        ('NICU', 'Neonatal Intensive Care Unit'),
        ('PICU', 'Pediatric Intensive Care Unit'),
        ('GH', 'General Hospital'),
    ]
    
    name = models.CharField(max_length=100)
    ward_type = models.CharField(max_length=10, choices=WARD_CHOICES)
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name='wards')
    capacity = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.get_ward_type_display()} - {self.name}"
    
    class Meta:
        ordering = ['ward_type', 'name']


class MealCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=20, unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


class MealType(models.Model):
    """Types of meals available"""
    name = models.CharField(max_length=100)
    category = models.ForeignKey(MealCategory, on_delete=models.PROTECT, related_name='meal_types')
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    
    def __str__(self):
        return f"{self.category} - {self.name}"
    
    class Meta:
        ordering = ['category__name', 'name']


class DietType(models.Model):
    """Special dietary requirements"""
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    
    def __str__(self):
        return self.name
    
    class Meta:
        ordering = ['name']


class MealRequest(models.Model):
    """Main meal request from ward nurses"""
    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('SUBMITTED', 'Submitted'),
        ('CONFIRMED', 'Confirmed by Kitchen'),
        ('REJECTED', 'Rejected by Kitchen'),
        ('FINALIZED', 'Finalized'),
        ('DELIVERED', 'Delivered'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]
    
    request_number = models.CharField(max_length=50, unique=True, editable=False)
    ward = models.ForeignKey(Ward, on_delete=models.CASCADE, related_name='meal_requests')
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name='meal_requests')
    
    # Request details
    requested_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='meal_requests')
    nurse_name = models.CharField(max_length=100)
    date = models.DateField(default=timezone.now)
    request_date = models.DateTimeField(auto_now_add=True)
    
    # Status
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    
    # Extra snacks
    extra_snacks_requested = models.BooleanField(default=False)
    snack_notes = models.TextField(blank=True, help_text="e.g., 5 litres, 5 bananas, 5 yoghurts")
    
    # Special requests
    special_requests_type = models.CharField(max_length=200, blank=True)
    special_requests_number = models.IntegerField(default=0)
    
    # Decaffeinated mothers
    decaffeinated_mothers = models.IntegerField(default=0)

    # Delivered counts for special requests and decaffeinated mothers (recorded at delivery)
    delivered_special_requests_number = models.IntegerField(null=True, blank=True)
    delivered_decaffeinated_mothers = models.IntegerField(null=True, blank=True)
    
    # Notes and comments
    notes = models.TextField(blank=True)
    kitchen_notes = models.TextField(blank=True)
    rejection_reason = models.TextField(blank=True)

    # Timestamps
    submitted_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    finalized_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.request_number} - {self.ward} - {self.date}"
    
    def save(self, *args, **kwargs):
        if not self.request_number:
            # Generate unique request number
            last_request = MealRequest.objects.order_by('-id').first()
            if last_request:
                last_number = int(last_request.request_number.split('-')[-1])
                new_number = last_number + 1
            else:
                new_number = 1
            self.request_number = f"MR-{timezone.now().strftime('%Y%m%d')}-{new_number:04d}"
        super().save(*args, **kwargs)
    
    class Meta:
        ordering = ['-request_date']
        verbose_name = 'Meal Request'
        verbose_name_plural = 'Meal Requests'


class MealRequestItem(models.Model):
    """Individual meal items in a request"""
    meal_request = models.ForeignKey(MealRequest, on_delete=models.CASCADE, related_name='items')
    meal_type = models.ForeignKey(MealType, on_delete=models.CASCADE, null=True, blank=True, verbose_name='Meal Type')
    diet_type = models.ForeignKey(DietType, on_delete=models.SET_NULL, null=True, blank=True)
    
    # Quantities for different diets
    normal_diet_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Normal Diet")
    low_diet_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Smatched Diet")
    high_diet_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Light Diet")
    liquid_diet_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Liquid Diet")
    children_4_plus_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Children 4+")
    children_2_4_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Children 2-4")
    relatives_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Relatives")
    
    # Cross-tabulation fields: Consumer Type × Diet Type
    # Child 4+ by diet type
    child4_normal_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Child 4+ Normal")
    child4_smatched_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Child 4+ Smatched")
    child4_light_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Child 4+ Light")
    child4_liquid_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Child 4+ Liquid")
    
    # Child 2-4 by diet type
    child24_normal_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Child 2-4 Normal")
    child24_smatched_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Child 2-4 Smatched")
    child24_light_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Child 2-4 Light")
    child24_liquid_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Child 2-4 Liquid")
    
    # Relatives by diet type
    relatives_normal_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Relatives Normal")
    relatives_smatched_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Relatives Smatched")
    relatives_light_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Relatives Light")
    relatives_liquid_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Relatives Liquid")
    
    # Additional meal categories (for kitchen recording)
    staff_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Staff")
    donor_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Donor")
    other_qty = models.IntegerField(default=0, blank=True, null=True, verbose_name="Other")
    
    # Patient specific
    patient_name = models.CharField(max_length=100, blank=True)
    patient_breakfast = models.BooleanField(default=False)
    
    # Dinner and breakfast combo
    dinner_breakfast_combo = models.BooleanField(default=False, help_text="Dinner + Breakfast")

    # Delivery tracking (filled by kitchen at delivery time)
    delivered_qty = models.IntegerField(null=True, blank=True, verbose_name="Delivered Quantity")
    delivery_notes = models.CharField(max_length=255, blank=True, verbose_name="Delivery Notes")

    notes = models.TextField(blank=True)
    
    def get_total_quantity(self):
        # Prefer cross-tabulation values; fall back to legacy totals if no cross-tab data exists.
        cross_total = (
            (self.child4_normal_qty or 0)
            + (self.child4_smatched_qty or 0)
            + (self.child4_light_qty or 0)
            + (self.child4_liquid_qty or 0)
            + (self.child24_normal_qty or 0)
            + (self.child24_smatched_qty or 0)
            + (self.child24_light_qty or 0)
            + (self.child24_liquid_qty or 0)
            + (self.relatives_normal_qty or 0)
            + (self.relatives_smatched_qty or 0)
            + (self.relatives_light_qty or 0)
            + (self.relatives_liquid_qty or 0)
        )
        if cross_total > 0:
            return cross_total
        return (
            (self.normal_diet_qty or 0)
            + (self.low_diet_qty or 0)
            + (self.high_diet_qty or 0)
            + (self.liquid_diet_qty or 0)
            + (self.children_4_plus_qty or 0)
            + (self.children_2_4_qty or 0)
            + (self.relatives_qty or 0)
        )

    def _has_cross_tab_data(self):
        return any([
            self.child4_normal_qty,
            self.child4_smatched_qty,
            self.child4_light_qty,
            self.child4_liquid_qty,
            self.child24_normal_qty,
            self.child24_smatched_qty,
            self.child24_light_qty,
            self.child24_liquid_qty,
            self.relatives_normal_qty,
            self.relatives_smatched_qty,
            self.relatives_light_qty,
            self.relatives_liquid_qty,
        ])

    def _legacy_diet_total(self):
        return (
            (self.normal_diet_qty or 0)
            + (self.low_diet_qty or 0)
            + (self.high_diet_qty or 0)
            + (self.liquid_diet_qty or 0)
        )

    def normal_diet_total(self):
        cross = (
            (self.child4_normal_qty or 0)
            + (self.child24_normal_qty or 0)
            + (self.relatives_normal_qty or 0)
        )
        return cross if cross > 0 else (self.normal_diet_qty or 0)

    def smatched_diet_total(self):
        cross = (
            (self.child4_smatched_qty or 0)
            + (self.child24_smatched_qty or 0)
            + (self.relatives_smatched_qty or 0)
        )
        return cross if cross > 0 else (self.low_diet_qty or 0)

    def light_diet_total(self):
        cross = (
            (self.child4_light_qty or 0)
            + (self.child24_light_qty or 0)
            + (self.relatives_light_qty or 0)
        )
        return cross if cross > 0 else (self.high_diet_qty or 0)

    def liquid_diet_total(self):
        cross = (
            (self.child4_liquid_qty or 0)
            + (self.child24_liquid_qty or 0)
            + (self.relatives_liquid_qty or 0)
        )
        return cross if cross > 0 else (self.liquid_diet_qty or 0)

    def child4_total(self):
        cross = (
            (self.child4_normal_qty or 0)
            + (self.child4_smatched_qty or 0)
            + (self.child4_light_qty or 0)
            + (self.child4_liquid_qty or 0)
        )
        return cross if cross > 0 else (self.children_4_plus_qty or 0)

    def child24_total(self):
        cross = (
            (self.child24_normal_qty or 0)
            + (self.child24_smatched_qty or 0)
            + (self.child24_light_qty or 0)
            + (self.child24_liquid_qty or 0)
        )
        return cross if cross > 0 else (self.children_2_4_qty or 0)

    def relatives_total(self):
        cross = (
            (self.relatives_normal_qty or 0)
            + (self.relatives_smatched_qty or 0)
            + (self.relatives_light_qty or 0)
            + (self.relatives_liquid_qty or 0)
        )
        return cross if cross > 0 else (self.relatives_qty or 0)

    @property
    def meal_period(self):
        """Get meal period from meal type's category"""
        if self.meal_type and self.meal_type.category:
            return self.meal_type.category.name
        return None
    
    def __str__(self):
        return f"{self.meal_request.request_number} - {self.meal_period}"
    
    class Meta:
        ordering = ['meal_type__category__name', 'meal_type__name']


class SnackRequest(models.Model):
    """Extra snack requests"""
    SNACK_TYPES = [
        ('MILK', 'Milk (litres)'),
        ('BANANA', 'Bananas'),
        ('YOGHURT', 'Yoghurts'),
        ('JUICE', 'Juice'),
        ('BISCUITS', 'Biscuits'),
        ('OTHER', 'Other'),
    ]
    
    meal_request = models.ForeignKey(MealRequest, on_delete=models.CASCADE, related_name='snacks')
    snack_type = models.CharField(max_length=20, choices=SNACK_TYPES)
    quantity = models.IntegerField(default=0)
    unit = models.CharField(max_length=20, default='pieces')
    notes = models.TextField(blank=True)

    # Delivery tracking
    delivered_qty = models.IntegerField(null=True, blank=True)
    delivery_notes = models.CharField(max_length=255, blank=True)
    
    def __str__(self):
        return f"{self.get_snack_type_display()} - {self.quantity} {self.unit}"
    
    class Meta:
        ordering = ['snack_type']


class SpecialRequest(models.Model):
    """Special meal requests per meal request"""
    REQUEST_TYPE_CHOICES = [
        ('HIGH_PROTEIN', 'High Proteins'),
        ('HIGH_FIBER', 'High Fiber'),
        ('HIGH_CALORIC', 'High caloric'),
        ('LOW_SODIUM', 'Low sodium'),
    ]

    CONSUMER_TYPE_CHOICES = [
        ('CHILD_4_PLUS', 'Child 4+'),
        ('CHILD_2_4', 'Child 2-4'),
        ('RELATIVES', 'Relatives'),
        ('STAFF', 'Staff'),
        ('DONOR', 'Donor'),
        ('OTHER', 'Other'),
    ]

    meal_request = models.ForeignKey(MealRequest, on_delete=models.CASCADE, related_name='special_requests')
    request_type = models.CharField(max_length=50, choices=REQUEST_TYPE_CHOICES)
    consumer_type = models.CharField(max_length=30, choices=CONSUMER_TYPE_CHOICES, default='OTHER')
    quantity = models.IntegerField(default=0)

    def __str__(self):
        return f"{self.get_request_type_display()} - {self.quantity}"

    class Meta:
        ordering = ['request_type']


class OrderConfirmation(models.Model):
    """Kitchen confirmation of orders"""
    meal_request = models.OneToOneField(MealRequest, on_delete=models.CASCADE, related_name='confirmation')
    confirmed_by = models.ForeignKey(User, on_delete=models.CASCADE)
    confirmed_at = models.DateTimeField(auto_now_add=True)
    estimated_preparation_time = models.DurationField(null=True, blank=True)
    notes = models.TextField(blank=True)
    
    def __str__(self):
        return f"Confirmation for {self.meal_request.request_number}"
    
    class Meta:
        verbose_name = 'Order Confirmation'
        verbose_name_plural = 'Order Confirmations'


class MonthlyReport(models.Model):
    """Monthly reports for logistics"""
    month = models.DateField()
    generated_by = models.ForeignKey(User, on_delete=models.CASCADE)
    generated_at = models.DateTimeField(auto_now_add=True)
    
    total_requests = models.IntegerField(default=0)
    total_meals_served = models.IntegerField(default=0)
    total_snacks = models.IntegerField(default=0)
    
    # Analytics data stored as JSON
    department_breakdown = models.JSONField(default=dict)
    ward_breakdown = models.JSONField(default=dict)
    meal_type_breakdown = models.JSONField(default=dict)
    diet_type_breakdown = models.JSONField(default=dict)
    
    report_file = models.FileField(upload_to='reports/', null=True, blank=True)
    
    def __str__(self):
        return f"Report for {self.month.strftime('%B %Y')}"
    
    class Meta:
        ordering = ['-month']
        unique_together = ['month']


class Supplier(models.Model):
    """Supplier information for inventory items"""
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return self.name
    
    class Meta:
        ordering = ['name']


class ItemSupplier(models.Model):
    """Link inventory items to multiple suppliers with individual pricing"""
    inventory_item = models.ForeignKey('InventoryItem', on_delete=models.CASCADE, related_name='supplier_links')
    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name='item_links')
    price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default='UGX')
    lead_time_days = models.PositiveIntegerField(default=0, help_text='Average delivery time in days')
    is_preferred = models.BooleanField(default=False, help_text='Mark as preferred/default supplier')
    is_active = models.BooleanField(default=True, help_text='Inactive links are retained for supplier price history.')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ['inventory_item', 'supplier']
        ordering = ['-is_preferred', 'supplier__name']
        constraints = [
            models.UniqueConstraint(
                fields=['inventory_item'],
                condition=models.Q(is_active=True, is_preferred=True),
                name='one_active_preferred_supplier_per_item',
            ),
        ]

    def clean(self):
        if self.is_active and self.is_preferred:
            conflicts = ItemSupplier.objects.filter(
                inventory_item=self.inventory_item,
                is_active=True,
                is_preferred=True,
            ).exclude(pk=self.pk)
            if conflicts.exists():
                raise ValidationError({
                    'is_preferred': 'Only one active supplier can be preferred for an item.'
                })

    def __str__(self):
        return f"{self.inventory_item.name} - {self.supplier.name}"


class ItemCategory(models.Model):
    """Categories for inventory items"""
    code = models.CharField(max_length=20, primary_key=True)
    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


class ItemSubcategory(models.Model):
    """Subcategories for inventory item categories"""
    category = models.ForeignKey(ItemCategory, on_delete=models.CASCADE, related_name='subcategories')
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.category.name} - {self.name}"

    class Meta:
        ordering = ['category__name', 'name']
        unique_together = ['category', 'name']


class InventoryItem(models.Model):
    """Inventory items for logistics planning"""
    name = models.CharField(max_length=100)
    brand = models.CharField(max_length=100, blank=True, help_text="Brand or manufacturer name")
    category = models.ForeignKey(ItemCategory, on_delete=models.PROTECT, related_name='inventory_items', null=True, blank=True)
    subcategory = models.ForeignKey(ItemSubcategory, on_delete=models.PROTECT, related_name='inventory_items', null=True, blank=True)
    unit = models.CharField(max_length=20, help_text="Primary unit (e.g., KG, LITERS)")
    unit2 = models.CharField(max_length=20, blank=True, help_text="Alternative/Secondary unit (e.g., BAGS, BOXES)")
    unit2_conversion_rate = models.DecimalField(max_digits=10, decimal_places=2, default=1, help_text="How many primary units = 1 secondary unit (e.g., 50 for 1 bag = 50 kg)")
    current_stock = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    minimum_stock = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    target_stock = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        help_text="Preferred replenishment level; zero uses demand and supplier lead time."
    )
    expiry_date = models.DateField(null=True, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    price_currency = models.CharField(max_length=3, default='UGX')
    suppliers = models.ManyToManyField(Supplier, through='ItemSupplier', related_name='inventory_items', blank=True)
    visible_in_food_stock = models.BooleanField(default=True, help_text="Show this item in food stock requisition forms")
    last_updated = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        # Automatically set category from subcategory only if category is None
        # Never override an existing category
        if self.subcategory and not self.category:
            self.category = self.subcategory.category
        super().save(*args, **kwargs)

    def is_low_stock(self):
        return self.current_stock <= self.minimum_stock

    def get_preferred_supplier(self):
        """Get the preferred supplier for this item"""
        preferred = self.supplier_links.filter(is_active=True, is_preferred=True).first()
        if preferred:
            return preferred.supplier
        return Supplier.objects.filter(item_links__inventory_item=self, item_links__is_active=True).first()

    def __str__(self):
        return f"{self.name} ({self.current_stock} {self.unit})"

    class Meta:
        ordering = ['category__name', 'name']


class StockHistory(models.Model):
    """Track all inventory stock changes"""
    ACTION_CHOICES = [
        ('ADD', 'Stock Added'),
        ('DEDUCT', 'Stock Deducted'),
        ('ADJUST', 'Manual Adjustment'),
    ('REQUISITION', 'Requisition Received'),
    ]
    
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name='stock_history')
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    quantity_changed = models.DecimalField(max_digits=10, decimal_places=2)
    entered_quantity = models.DecimalField(
        max_digits=12, decimal_places=3, null=True, blank=True,
        help_text="Quantity as entered in the selected unit; quantity_changed is in the item's primary unit."
    )
    unit_conversion_factor = models.DecimalField(
        max_digits=12, decimal_places=4, default=1,
        help_text="Primary units per entered unit at the time of this movement."
    )
    unit_used = models.CharField(max_length=20, blank=True, help_text="Unit in which the quantity was recorded")
    unit_cost = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    currency = models.CharField(max_length=3, default='UGX')
    previous_stock = models.DecimalField(max_digits=10, decimal_places=2)
    new_stock = models.DecimalField(max_digits=10, decimal_places=2)
    reference = models.CharField(max_length=100, blank=True)
    
    # Reference to related objects
    food_stock_requisition = models.ForeignKey('FoodStockRequisition', on_delete=models.SET_NULL, null=True, blank=True)
    meal_request = models.ForeignKey('MealRequest', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_movements')
    supplier = models.ForeignKey('Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_movements', help_text="Supplier for stock-in transactions")
    batch = models.ForeignKey('InventoryBatch', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_movements')
    purchase_order = models.ForeignKey('PurchaseOrder', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_movements')
    goods_receipt = models.ForeignKey('GoodsReceipt', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_movements')
    stocktake = models.ForeignKey('InventoryStocktake', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_movements')
    
    # User and timestamp
    changed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    changed_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)
    
    def __str__(self):
        entered = self.entered_quantity if self.entered_quantity is not None else self.quantity_changed
        unit_display = self.unit_used or self.inventory_item.unit
        return (
            f"{self.inventory_item.name} - {self.action} "
            f"({entered} {unit_display}; {self.quantity_changed} {self.inventory_item.unit} base)"
        )
    
    class Meta:
        ordering = ['-changed_at']
        verbose_name = 'Stock History'
        verbose_name_plural = 'Stock Histories'
        indexes = [
            models.Index(fields=['inventory_item', 'changed_at']),
            models.Index(fields=['action', 'changed_at']),
        ]


class StockHistoryBatch(models.Model):
    """Batch quantities consumed by a stock movement (supports FEFO allocation)."""
    stock_history = models.ForeignKey(StockHistory, on_delete=models.CASCADE, related_name='batch_allocations')
    batch = models.ForeignKey('InventoryBatch', on_delete=models.PROTECT, related_name='consumption_allocations')
    quantity = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ['batch__expiry_date', 'batch__received_date', 'id']


class InventoryBatch(models.Model):
    """A received lot with its own balance and expiry date."""
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name='batches')
    batch_number = models.CharField(max_length=100, blank=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.SET_NULL, null=True, blank=True, related_name='inventory_batches')
    received_date = models.DateField(default=timezone.localdate)
    expiry_date = models.DateField(null=True, blank=True)
    quantity_received = models.DecimalField(max_digits=12, decimal_places=2)
    quantity_remaining = models.DecimalField(max_digits=12, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    currency = models.CharField(max_length=3, default='UGX')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['expiry_date', 'received_date', 'id']
        indexes = [models.Index(fields=['inventory_item', 'expiry_date'])]

    def __str__(self):
        return f"{self.inventory_item.name} · {self.batch_number or self.pk}"


class PurchaseOrder(models.Model):
    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('APPROVED', 'Approved'),
        ('PARTIAL', 'Partially received'),
        ('RECEIVED', 'Received'),
        ('CANCELLED', 'Cancelled'),
    ]
    order_number = models.CharField(max_length=32, unique=True, blank=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name='purchase_orders')
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='DRAFT')
    order_date = models.DateField(default=timezone.localdate)
    expected_date = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, default='UGX')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='created_purchase_orders')
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_purchase_orders')
    approved_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-order_date', '-id']

    def save(self, *args, **kwargs):
        if not self.order_number:
            super().save(*args, **kwargs)
            self.order_number = f"PO-{self.order_date:%Y%m%d}-{self.pk:05d}"
            return super().save(update_fields=['order_number'])
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.order_number or f"Purchase order {self.pk}"


class PurchaseOrderLine(models.Model):
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='lines')
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name='purchase_order_lines')
    quantity_ordered = models.DecimalField(max_digits=12, decimal_places=2)
    quantity_received = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    unit = models.CharField(max_length=20)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    notes = models.CharField(max_length=255, blank=True)

    @property
    def remaining_quantity(self):
        return max(self.quantity_ordered - self.quantity_received, 0)

    @property
    def line_total(self):
        return self.quantity_ordered * self.unit_cost

    def __str__(self):
        return f"{self.purchase_order} · {self.inventory_item.name}"


class GoodsReceipt(models.Model):
    receipt_number = models.CharField(max_length=32, unique=True, blank=True)
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name='receipts')
    received_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    received_at = models.DateTimeField(default=timezone.now)
    supplier_reference = models.CharField(max_length=100, blank=True)
    invoice_number = models.CharField(max_length=100, blank=True)
    invoice_date = models.DateField(null=True, blank=True)
    invoice_total = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, default='UGX')
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-received_at', '-id']

    def save(self, *args, **kwargs):
        if not self.receipt_number:
            super().save(*args, **kwargs)
            self.receipt_number = f"GR-{self.received_at:%Y%m%d}-{self.pk:05d}"
            return super().save(update_fields=['receipt_number'])
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.receipt_number or f"Goods receipt {self.pk}"


class GoodsReceiptLine(models.Model):
    goods_receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name='lines')
    purchase_order_line = models.ForeignKey(PurchaseOrderLine, on_delete=models.PROTECT, related_name='receipt_lines')
    batch = models.ForeignKey(InventoryBatch, on_delete=models.PROTECT, related_name='receipt_lines')
    quantity_received = models.DecimalField(max_digits=12, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    currency = models.CharField(max_length=3, default='UGX')


class InventoryStocktake(models.Model):
    STATUS_CHOICES = [
        ('OPEN', 'Open for counting'),
        ('PENDING_APPROVAL', 'Pending variance approval'),
        ('POSTED', 'Posted'),
        ('CANCELLED', 'Cancelled'),
    ]
    reference = models.CharField(max_length=32, unique=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='OPEN')
    notes = models.TextField(blank=True)
    opened_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='opened_stocktakes')
    posted_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='posted_stocktakes')
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_stocktakes')
    approved_at = models.DateTimeField(null=True, blank=True)
    opened_at = models.DateTimeField(auto_now_add=True)
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-opened_at', '-id']

    def save(self, *args, **kwargs):
        if not self.reference:
            super().save(*args, **kwargs)
            self.reference = f"ST-{self.opened_at:%Y%m%d}-{self.pk:05d}"
            return super().save(update_fields=['reference'])
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.reference or f"Stocktake {self.pk}"


class InventoryStocktakeLine(models.Model):
    stocktake = models.ForeignKey(InventoryStocktake, on_delete=models.CASCADE, related_name='lines')
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name='stocktake_lines')
    system_quantity = models.DecimalField(max_digits=12, decimal_places=2)
    counted_quantity = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        unique_together = [('stocktake', 'inventory_item')]
        ordering = ['inventory_item__category__name', 'inventory_item__name']


class FoodStockRequisition(models.Model):
    """Weekly Food Stock Requisition Form"""
    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('SUBMITTED', 'Submitted'),
        ('HOD_APPROVED', 'HOD Approved'),
        ('KITCHEN_APPROVED', 'Kitchen Approved'),
        ('RECEIVED', 'Received'),
        ('REJECTED', 'Rejected'),
    ]
    
    requisition_number = models.CharField(max_length=50, unique=True, editable=False)
    ward = models.ForeignKey(Ward, on_delete=models.CASCADE, related_name='food_requisitions')
    order_date = models.DateField(default=timezone.now)
    
    # Requestor information
    requestor_name = models.CharField(max_length=100)
    requestor = models.ForeignKey(User, on_delete=models.CASCADE, related_name='food_requisitions')
    
    # Status and timestamps
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    
    # Approval fields
    hod_name = models.CharField(max_length=100, blank=True)
    hod_approved_at = models.DateTimeField(null=True, blank=True)
    hod_signature = models.CharField(max_length=200, blank=True)
    
    kitchen_supervisor_name = models.CharField(max_length=100, blank=True)
    kitchen_approved_at = models.DateTimeField(null=True, blank=True)
    kitchen_signature = models.CharField(max_length=200, blank=True)
    
    receiver_name = models.CharField(max_length=100, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    receiver_signature = models.CharField(max_length=200, blank=True)
    
    # Notes
    notes = models.TextField(blank=True)
    
    def __str__(self):
        return f"{self.requisition_number} - {self.ward} - {self.order_date}"
    
    def save(self, *args, **kwargs):
        if not self.requisition_number:
            # Generate unique requisition number
            last_requisition = FoodStockRequisition.objects.order_by('-id').first()
            if last_requisition:
                last_number = int(last_requisition.requisition_number.split('-')[-1])
                new_number = last_number + 1
            else:
                new_number = 1
            self.requisition_number = f"FSR-{timezone.now().strftime('%Y%m%d')}-{new_number:04d}"
        super().save(*args, **kwargs)
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Food Stock Requisition'
        verbose_name_plural = 'Food Stock Requisitions'


class FoodStockRequisitionItem(models.Model):
    """Individual items in a food stock requisition"""
    requisition = models.ForeignKey(FoodStockRequisition, on_delete=models.CASCADE, related_name='items')
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.SET_NULL, null=True, blank=True, related_name='requisition_items')
    item_number = models.IntegerField(default=1)
    item_description = models.CharField(max_length=200)
    unit = models.CharField(max_length=50, default='KG')
    weekly_stock = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    in_stock = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    request_quantity = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    delivered_quantity = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="Actual quantity delivered")
    delivery_notes = models.TextField(blank=True, help_text="Notes about delivery")
    
    def __str__(self):
        return f"{self.item_number}. {self.item_description}"
    
    class Meta:
        ordering = ['item_number']


class ProcurementSheet(models.Model):
    project = models.CharField(max_length=200)
    igk = models.CharField(max_length=100, blank=True)
    cdc = models.CharField(max_length=100, blank=True)
    hospital = models.CharField(max_length=200, blank=True)
    currency = models.CharField(max_length=10, default='UGX')
    year = models.PositiveIntegerField()
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.project} - {self.year}"

    class Meta:
        ordering = ['-year', 'project']


class ProcurementLine(models.Model):
    ORDER_TYPE_CHOICES = [
        ('WEEKLY', 'Weekly'),
        ('MONTHLY', 'Monthly'),
        ('ON_DEMAND', 'On Demand'),
    ]

    sheet = models.ForeignKey(ProcurementSheet, on_delete=models.CASCADE, related_name='lines')
    row_number = models.PositiveIntegerField(default=1)

    meal_category = models.CharField(max_length=50, blank=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.SET_NULL, null=True, blank=True, related_name='procurement_lines')
    order_type = models.CharField(max_length=20, choices=ORDER_TYPE_CHOICES, default='WEEKLY')
    food_category = models.CharField(max_length=100, blank=True)

    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.SET_NULL, null=True, blank=True, related_name='procurement_lines')
    food = models.CharField(max_length=200)
    uom = models.CharField(max_length=20, blank=True)

    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"{self.food} ({self.sheet.year})"

    class Meta:
        ordering = ['row_number']
        unique_together = ['sheet', 'row_number']


class ProcurementLineMonth(models.Model):
    MONTH_CHOICES = [
        (1, 'January'),
        (2, 'February'),
        (3, 'March'),
        (4, 'April'),
        (5, 'May'),
        (6, 'June'),
        (7, 'July'),
        (8, 'August'),
        (9, 'September'),
        (10, 'October'),
        (11, 'November'),
        (12, 'December'),
    ]

    line = models.ForeignKey(ProcurementLine, on_delete=models.CASCADE, related_name='months')
    month = models.PositiveSmallIntegerField(choices=MONTH_CHOICES)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)

    class Meta:
        ordering = ['month']
        unique_together = ['line', 'month']


class InventoryItemPriceHistory(models.Model):
    """Track price history for inventory items"""
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name='price_history')
    price = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='UGX')
    effective_date = models.DateField(help_text='Date when this price became effective')
    end_date = models.DateField(null=True, blank=True, help_text='Date when price changed or ended')
    changed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True, help_text='Reason for price change')
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.inventory_item.name} - {self.price} (from {self.effective_date})"
    
    class Meta:
        ordering = ['-effective_date']
        verbose_name = 'Item Price History'
        verbose_name_plural = 'Item Price Histories'


class DailyMealCountAdjustment(models.Model):
    """Patient / relative / staff / donor / other meal counts recorded by
    logistics for a given day.

    Ward meal requests already capture patient and relative counts, but
    logistics may need to top up or correct any of the daily totals. The values
    stored here are the difference against the counts recorded on the ward
    request items (negative when logistics lowers a total), and are reflected
    in the on-screen meal report sheet and in all Excel exports.
    """
    date = models.DateField()
    meal_category = models.ForeignKey(
        MealCategory, on_delete=models.CASCADE, related_name='daily_count_adjustments'
    )
    patient_qty = models.IntegerField(default=0, verbose_name='Patient')
    copatient_qty = models.IntegerField(default=0, verbose_name='Relative')
    staff_qty = models.IntegerField(default=0, verbose_name='Staff')
    donor_qty = models.IntegerField(default=0, verbose_name='Donor')
    other_qty = models.IntegerField(default=0, verbose_name='Other')
    notes = models.TextField(blank=True)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return (
            f"{self.date} - {self.meal_category.name}: patient {self.patient_qty}, "
            f"relative {self.copatient_qty}, staff {self.staff_qty}, "
            f"donor {self.donor_qty}, other {self.other_qty}"
        )

    class Meta:
        unique_together = ['date', 'meal_category']
        ordering = ['-date', 'meal_category__code']
        verbose_name = 'Daily Meal Count Adjustment'
        verbose_name_plural = 'Daily Meal Count Adjustments'


def get_meal_count_adjustments(start_date, end_date):
    """Load logistics-recorded daily meal counts for a date range.

    Returns a dict keyed by ``(date, category_code_upper)`` with 'patient',
    'copatient', 'staff', 'donor' and 'other' entries.
    """
    adjustments = {}
    queryset = DailyMealCountAdjustment.objects.filter(
        date__gte=start_date, date__lte=end_date
    ).select_related('meal_category')
    for adjustment in queryset:
        key = (adjustment.date, adjustment.meal_category.code.upper())
        adjustments[key] = {
            'patient': adjustment.patient_qty or 0,
            'copatient': adjustment.copatient_qty or 0,
            'staff': adjustment.staff_qty or 0,
            'donor': adjustment.donor_qty or 0,
            'other': adjustment.other_qty or 0,
        }
    return adjustments


def get_daily_ward_meal_counts(target_date):
    """Aggregate ward-request meal counts for a single date.

    Mirrors the counting rules used by the meal report sheet: patient and
    relative counts come from every item, while staff / donor / other are
    counted once per meal category per request.

    Returns a dict keyed by category code (uppercase) with 'patient',
    'copatient', 'staff', 'donor' and 'other' entries.
    """
    name_to_code = {}
    for cat in MealCategory.objects.filter(is_active=True):
        name_to_code[cat.name] = cat.code
        name_to_code[cat.name.upper()] = cat.code.upper()

    requests = MealRequest.objects.filter(
        date=target_date,
        status__in=['CONFIRMED', 'FINALIZED', 'COMPLETED', 'DELIVERED', 'SUBMITTED']
    ).prefetch_related('items', 'items__meal_type', 'items__meal_type__category')

    counts = {}
    for meal_request in requests:
        seen_categories = set()
        for item in meal_request.items.all():
            raw_period = item.meal_period
            if not raw_period:
                continue
            meal_code = name_to_code.get(raw_period.upper(), raw_period.upper())

            patient_qty = (
                (item.normal_diet_qty or 0)
                + (item.low_diet_qty or 0)
                + (item.high_diet_qty or 0)
                + (item.liquid_diet_qty or 0)
                + item.child4_total()
                + item.child24_total()
            )
            copatient_qty = item.relatives_total()

            entry = counts.setdefault(meal_code, {
                'patient': 0, 'copatient': 0,
                'staff': 0, 'donor': 0, 'other': 0,
            })
            entry['patient'] += patient_qty
            entry['copatient'] += copatient_qty
            if meal_code not in seen_categories:
                entry['staff'] += item.staff_qty or 0
                entry['donor'] += item.donor_qty or 0
                entry['other'] += item.other_qty or 0
            seen_categories.add(meal_code)
    return counts


class ActivityLog(models.Model):
    """Log of user activities and form link clicks with account accountability."""
    ACTION_CHOICES = [
        ('view', 'View'),
        ('click', 'Click'),
        ('create', 'Create'),
        ('update', 'Update'),
        ('delete', 'Delete'),
        ('login', 'Login'),
        ('logout', 'Logout'),
        ('download', 'Download'),
        ('print', 'Print'),
        ('other', 'Other'),
    ]

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='activity_logs')
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    description = models.TextField()
    url = models.CharField(max_length=500, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        user_str = self.user.username if self.user else 'Anonymous'
        return f"{user_str} - {self.action} - {self.timestamp}"

    class Meta:
        ordering = ['-timestamp']
        verbose_name = 'Activity Log'
        verbose_name_plural = 'Activity Logs'


class Notification(models.Model):
    TYPE_INFO = 'info'
    TYPE_SUCCESS = 'success'
    TYPE_WARNING = 'warning'
    TYPE_ERROR = 'error'
    TYPE_CHOICES = [
        (TYPE_INFO, 'Info'),
        (TYPE_SUCCESS, 'Success'),
        (TYPE_WARNING, 'Warning'),
        (TYPE_ERROR, 'Error'),
    ]

    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_INFO)
    link = models.CharField(max_length=500, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    def mark_as_read(self):
        if self.is_read:
            return
        self.is_read = True
        self.read_at = timezone.now()
        self.save(update_fields=['is_read', 'read_at'])

    def __str__(self):
        return f"{self.recipient.username} - {self.title}"

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Notification'
        verbose_name_plural = 'Notifications'


class ItemSupplierPriceHistory(models.Model):
    """Track price history for supplier-specific item pricing"""
    item_supplier = models.ForeignKey(ItemSupplier, on_delete=models.CASCADE, related_name='price_history')
    price = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='UGX')
    effective_date = models.DateField(help_text='Date when this price became effective')
    end_date = models.DateField(null=True, blank=True, help_text='Date when price changed or ended')
    changed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True, help_text='Reason for price change')
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.item_supplier.inventory_item.name} from {self.item_supplier.supplier.name} - {self.price} (from {self.effective_date})"
    
    class Meta:
        ordering = ['-effective_date']
        verbose_name = 'Supplier Price History'
        verbose_name_plural = 'Supplier Price Histories'
