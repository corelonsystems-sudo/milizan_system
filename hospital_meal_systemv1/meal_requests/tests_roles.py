"""
Test suite for user roles and access control system
"""

from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from meal_requests.models import UserProfile
from meal_requests.roles import (
    has_permission, has_role, has_any_role, get_user_role,
    Permission, UserRole, get_accessible_interfaces
)


def set_test_profile(user, **defaults):
    """Update the profile auto-created for each test user."""
    profile, _ = UserProfile.objects.update_or_create(user=user, defaults=defaults)
    user.refresh_from_db()
    return profile


class UserRoleModelTestCase(TestCase):
    """Test UserProfile model and role functionality"""
    
    def setUp(self):
        """Create test users with different roles"""
        self.nurse_user = User.objects.create_user(
            username='nurse_test',
            email='nurse@test.com',
            password='testpass123'
        )
        self.nurse_profile = set_test_profile(
            self.nurse_user,
            role='NURSE',
            department='Pediatrics',
            phone='0712345678'
        )
        
        self.kitchen_user = User.objects.create_user(
            username='kitchen_test',
            email='kitchen@test.com',
            password='testpass123'
        )
        self.kitchen_profile = set_test_profile(
            self.kitchen_user,
            role='KITCHEN',
            department='Kitchen',
            phone='0787654321'
        )
    
    def test_user_profile_creation(self):
        """Test that user profile is created correctly"""
        self.assertIsNotNone(self.nurse_profile)
        self.assertEqual(self.nurse_profile.role, 'NURSE')
        self.assertEqual(self.nurse_profile.department, 'Pediatrics')
    
    def test_user_profile_string_representation(self):
        """Test string representation of user profile"""
        expected = f"{self.nurse_user.username} - Ward Nurse"
        self.assertEqual(str(self.nurse_profile), expected)
    
    def test_user_profile_is_active(self):
        """Test that user profile is active by default"""
        self.assertTrue(self.nurse_profile.is_active)
    
    def test_user_profile_timestamps(self):
        """Test that created_at and updated_at are set"""
        self.assertIsNotNone(self.nurse_profile.created_at)
        self.assertIsNotNone(self.nurse_profile.updated_at)


class RolePermissionTestCase(TestCase):
    """Test role and permission checking functions"""
    
    def setUp(self):
        """Create test users"""
        self.nurse_user = User.objects.create_user('nurse', 'nurse@test.com', 'pass')
        set_test_profile(self.nurse_user, role='NURSE')
        
        self.kitchen_user = User.objects.create_user('kitchen', 'kitchen@test.com', 'pass')
        set_test_profile(self.kitchen_user, role='KITCHEN')
        
        self.logistics_user = User.objects.create_user('logistics', 'logistics@test.com', 'pass')
        set_test_profile(self.logistics_user, role='LOGISTICS')
    
    def test_get_user_role(self):
        """Test getting user role"""
        role = get_user_role(self.nurse_user)
        self.assertEqual(role, UserRole.NURSE)
    
    def test_has_role_true(self):
        """Test has_role returns True for correct role"""
        self.assertTrue(has_role(self.nurse_user, 'NURSE'))
    
    def test_has_role_false(self):
        """Test has_role returns False for incorrect role"""
        self.assertFalse(has_role(self.nurse_user, 'KITCHEN'))
    
    def test_has_any_role_true(self):
        """Test has_any_role returns True when user has one of the roles"""
        self.assertTrue(has_any_role(self.nurse_user, ['NURSE', 'KITCHEN']))
    
    def test_has_any_role_false(self):
        """Test has_any_role returns False when user has none of the roles"""
        self.assertFalse(has_any_role(self.nurse_user, ['KITCHEN', 'LOGISTICS']))
    
    def test_nurse_has_create_meal_request_permission(self):
        """Test that nurses have create_meal_request permission"""
        self.assertTrue(has_permission(self.nurse_user, Permission.CREATE_MEAL_REQUEST))
    
    def test_nurse_does_not_have_confirm_permission(self):
        """Test that nurses don't have confirm_meal_request permission"""
        self.assertFalse(has_permission(self.nurse_user, Permission.CONFIRM_MEAL_REQUEST))
    
    def test_kitchen_has_confirm_permission(self):
        """Test that kitchen staff have confirm_meal_request permission"""
        self.assertTrue(has_permission(self.kitchen_user, Permission.CONFIRM_MEAL_REQUEST))
    
    def test_kitchen_does_not_have_create_permission(self):
        """Test that kitchen staff don't have create_meal_request permission"""
        self.assertFalse(has_permission(self.kitchen_user, Permission.CREATE_MEAL_REQUEST))
    
    def test_logistics_has_generate_reports_permission(self):
        """Test that logistics have generate_reports permission"""
        self.assertTrue(has_permission(self.logistics_user, Permission.GENERATE_REPORTS))
    
    def test_logistics_has_manage_inventory_permission(self):
        """Logistics must be able to manage stock-control workflows."""
        self.assertTrue(has_permission(self.logistics_user, Permission.MANAGE_INVENTORY))


class AccessibleInterfacesTestCase(TestCase):
    """Test accessible interfaces for different roles"""
    
    def setUp(self):
        """Create test users"""
        self.nurse_user = User.objects.create_user('nurse', 'nurse@test.com', 'pass')
        set_test_profile(self.nurse_user, role='NURSE')
        
        self.kitchen_user = User.objects.create_user('kitchen', 'kitchen@test.com', 'pass')
        set_test_profile(self.kitchen_user, role='KITCHEN')
    
    def test_nurse_accessible_interfaces(self):
        """Test that nurses can access nurse interfaces"""
        interfaces = get_accessible_interfaces(self.nurse_user)
        self.assertIn('nurse_dashboard', interfaces)
        self.assertIn('create_meal_request', interfaces)
    
    def test_nurse_cannot_access_kitchen_interfaces(self):
        """Test that nurses cannot access kitchen interfaces"""
        interfaces = get_accessible_interfaces(self.nurse_user)
        self.assertNotIn('kitchen_dashboard', interfaces)
    
    def test_kitchen_accessible_interfaces(self):
        """Test that kitchen staff can access kitchen interfaces"""
        interfaces = get_accessible_interfaces(self.kitchen_user)
        self.assertIn('kitchen_dashboard', interfaces)
        self.assertIn('finalized_order_list', interfaces)
    
    def test_kitchen_cannot_access_nurse_interfaces(self):
        """Test that kitchen staff cannot access nurse interfaces"""
        interfaces = get_accessible_interfaces(self.kitchen_user)
        self.assertNotIn('nurse_dashboard', interfaces)


class RoleBasedAccessControlTestCase(TestCase):
    """Test role-based access control in views"""
    
    def setUp(self):
        """Create test users and client"""
        self.client = Client()
        
        self.nurse_user = User.objects.create_user('nurse', 'nurse@test.com', 'pass')
        set_test_profile(self.nurse_user, role='NURSE')
        
        self.kitchen_user = User.objects.create_user('kitchen', 'kitchen@test.com', 'pass')
        set_test_profile(self.kitchen_user, role='KITCHEN')
    
    def test_unauthenticated_redirect_to_login(self):
        """Test that unauthenticated users are redirected to login"""
        response = self.client.get(reverse('nurse_dashboard'))
        self.assertEqual(response.status_code, 302)
        # Check if redirected to login page (could be / or /login depending on settings)
        self.assertTrue('next=' in response.url or response.url.endswith('/'))
    
    def test_nurse_can_access_nurse_dashboard(self):
        """Test that nurses can access nurse dashboard"""
        self.client.login(username='nurse', password='pass')
        response = self.client.get(reverse('nurse_dashboard'))
        self.assertEqual(response.status_code, 200)
    
    def test_kitchen_cannot_access_nurse_dashboard(self):
        """Test that kitchen staff cannot access nurse dashboard"""
        self.client.login(username='kitchen', password='pass')
        response = self.client.get(reverse('nurse_dashboard'))
        # Should be redirected or get 403
        self.assertIn(response.status_code, [302, 403])
    
    def test_kitchen_can_access_kitchen_dashboard(self):
        """Test that kitchen staff can access kitchen dashboard"""
        self.client.login(username='kitchen', password='pass')
        response = self.client.get(reverse('kitchen_dashboard'))
        self.assertEqual(response.status_code, 200)
    
    def test_nurse_cannot_access_kitchen_dashboard(self):
        """Test that nurses cannot access kitchen dashboard"""
        self.client.login(username='nurse', password='pass')
        response = self.client.get(reverse('kitchen_dashboard'))
        # Should be redirected or get 403
        self.assertIn(response.status_code, [302, 403])


class UserProfileMethodsTestCase(TestCase):
    """Test UserProfile model methods"""
    
    def setUp(self):
        """Create test user"""
        self.nurse_user = User.objects.create_user('nurse', 'nurse@test.com', 'pass')
        self.nurse_profile = set_test_profile(
            self.nurse_user,
            role='NURSE'
        )
    
    def test_get_accessible_interfaces_method(self):
        """Test get_accessible_interfaces method on UserProfile"""
        interfaces = self.nurse_profile.get_accessible_interfaces()
        self.assertIn('nurse_dashboard', interfaces)
    
    def test_has_permission_method(self):
        """Test has_permission method on UserProfile"""
        self.assertTrue(self.nurse_profile.has_permission(Permission.CREATE_MEAL_REQUEST))
        self.assertFalse(self.nurse_profile.has_permission(Permission.CONFIRM_MEAL_REQUEST))


class MultipleRoleTestCase(TestCase):
    """Test scenarios with multiple roles"""
    
    def setUp(self):
        """Create test users"""
        self.hod_user = User.objects.create_user('hod', 'hod@test.com', 'pass')
        set_test_profile(self.hod_user, role='HOD')
        
        self.admin_user = User.objects.create_user('admin', 'admin@test.com', 'pass')
        set_test_profile(self.admin_user, role='ADMIN')
    
    def test_hod_has_approval_permission(self):
        """Test that HOD has approval permission"""
        self.assertTrue(has_permission(self.hod_user, Permission.APPROVE_FOOD_REQUISITION))
    
    def test_hod_has_view_permission(self):
        """Test that HOD has view permission"""
        self.assertTrue(has_permission(self.hod_user, Permission.VIEW_MEAL_REQUEST))
    
    def test_admin_has_manage_users_permission(self):
        """Test that admin has manage_users permission"""
        self.assertTrue(has_permission(self.admin_user, Permission.MANAGE_USERS))
    
    def test_admin_has_manage_roles_permission(self):
        """Test that admin has manage_roles permission"""
        self.assertTrue(has_permission(self.admin_user, Permission.MANAGE_ROLES))


class RoleInactiveUserTestCase(TestCase):
    """Test behavior with inactive users"""
    
    def setUp(self):
        """Create inactive user"""
        self.user = User.objects.create_user('inactive', 'inactive@test.com', 'pass')
        self.profile = set_test_profile(
            self.user,
            role='NURSE',
            is_active=False
        )
    
    def test_inactive_user_profile(self):
        """Test that inactive user profile is marked as inactive"""
        self.assertFalse(self.profile.is_active)
    
    def test_inactive_user_still_has_permissions(self):
        """Test that inactive users still technically have permissions (enforcement at view level)"""
        # Note: Middleware should handle this, but permissions are still defined
        self.assertTrue(has_permission(self.user, Permission.CREATE_MEAL_REQUEST))
