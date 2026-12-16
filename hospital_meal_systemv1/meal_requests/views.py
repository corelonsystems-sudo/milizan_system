from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse, FileResponse
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_exempt
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.models import User
from django.contrib.auth import login, logout, authenticate
from django.contrib import messages
from django.db.models import Count, Sum, Q, F, Max, Prefetch
from django.db.models.functions import TruncMonth
from django.urls import resolve, reverse
from django.utils import timezone
from django.core.exceptions import ValidationError
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta, date
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from pathlib import Path
import json
import os
import traceback
import tempfile
import calendar
from django.db import OperationalError, transaction

# Set temp directory to avoid FileNotFoundError on development server
# Ensure temp directory exists and is accessible for openpyxl operations
def _ensure_temp_directory():
    """Ensure temp directory exists and is accessible for openpyxl operations"""
    # Try multiple temp directory locations
    temp_dirs = [
        tempfile.gettempdir(),
        os.path.expandvars('%TEMP%'),
        'C:\\Windows\\Temp',
        os.path.join(os.path.dirname(__file__), 'temp')
    ]
    
    for temp_dir in temp_dirs:
        try:
            if not os.path.exists(temp_dir):
                os.makedirs(temp_dir, exist_ok=True)
            # Test if directory is writable
            test_file = os.path.join(temp_dir, 'test_write.tmp')
            with open(test_file, 'w') as f:
                f.write('test')
            os.remove(test_file)
            
            # Set environment variables for this session
            os.environ['TMP'] = temp_dir
            os.environ['TEMP'] = temp_dir
            return temp_dir
        except (OSError, IOError, PermissionError):
            continue
    
    # If all else fails, raise an error
    raise RuntimeError("Could not find or create a writable temp directory")

# Initialize temp directory on module load
_ensure_temp_directory()

from .models import (
    MealRequest, MealRequestItem, SnackRequest, SpecialRequest, Department, Ward, MealType,
    OrderConfirmation, MonthlyReport, InventoryItem, UserProfile,
    FoodStockRequisition, FoodStockRequisitionItem, Supplier, StockHistory,
    ItemCategory, ItemSubcategory, ItemSupplier,
    InventoryItemPriceHistory, ItemSupplierPriceHistory, ActivityLog, Notification,
    InventoryBatch, PurchaseOrder, PurchaseOrderLine, GoodsReceipt, GoodsReceiptLine,
    InventoryStocktake, InventoryStocktakeLine
)
from .forms import (
    MealRequestForm, MealRequestItemForm, MealRequestItemFormSet, 
    SnackRequestForm, SnackRequestFormSet, SpecialRequestForm, SpecialRequestFormSet,
    KitchenManualMealRequestForm, KitchenConfirmationForm, OrderFilterForm, ReportGenerationForm,
    FoodStockRequisitionForm, FoodStockRequisitionItemFormSet,
    KitchenMealRequestItemFormSet, KitchenSnackRequestFormSet, KitchenSpecialRequestFormSet
)
from .view_decorators import kitchen_only, logistics_only, kitchen_or_logistics, permission_required, UserRole
from .roles import Permission
from .inventory_services import post_stock_movement, post_opening_balance
from .notifications import (
    serialize_notification, unread_count_for_user, create_notification, notify_users, users_with_roles
)


def _meal_request_kitchen_recipients():
    return users_with_roles(UserRole.KITCHEN.value, include_superusers=True)


def _requester_name(user):
    if not user:
        return 'A nurse'
    return user.get_full_name() or user.username


def _notify_meal_request_submitted(meal_request):
    requester = meal_request.requested_by
    requester_name = _requester_name(requester)
    kitchen_link = reverse('kitchen_view_request', args=[meal_request.id])
    requester_link = reverse('view_meal_request', args=[meal_request.id])
    message = f'{requester_name} submitted meal request {meal_request.request_number} for {meal_request.ward}.'

    notify_users(
        _meal_request_kitchen_recipients(),
        title='New meal request',
        message=message,
        notification_type='info',
        link=kitchen_link,
        metadata={'request_id': meal_request.id, 'event': 'meal_request_submitted'},
    )

    if requester:
        create_notification(
            recipient=requester,
            title='Meal request submitted',
            message=f'Your meal request {meal_request.request_number} has been submitted and is pending kitchen confirmation.',
            notification_type='success',
            link=requester_link,
            metadata={'request_id': meal_request.id, 'event': 'meal_request_submitted'},
        )


def _notify_meal_request_confirmed(meal_request):
    requester = meal_request.requested_by
    if not requester:
        return
    create_notification(
        recipient=requester,
        title='Meal request confirmed',
        message=f'Your meal request {meal_request.request_number} has been confirmed by the kitchen.',
        notification_type='success',
        link=reverse('view_meal_request', args=[meal_request.id]),
        metadata={'request_id': meal_request.id, 'event': 'meal_request_confirmed'},
    )


def _notify_meal_request_rejected(meal_request):
    requester = meal_request.requested_by
    if not requester:
        return
    message = f'Your meal request {meal_request.request_number} was rejected by the kitchen.'
    if meal_request.rejection_reason:
        message = f'{message} Reason: {meal_request.rejection_reason}'
    create_notification(
        recipient=requester,
        title='Meal request rejected',
        message=message,
        notification_type='warning',
        link=reverse('view_meal_request', args=[meal_request.id]),
        metadata={'request_id': meal_request.id, 'event': 'meal_request_rejected'},
    )


def _notify_meal_request_finalized(meal_request):
    requester = meal_request.requested_by
    if not requester:
        return
    create_notification(
        recipient=requester,
        title='Meal request finalized',
        message=f'Your meal request {meal_request.request_number} has been finalized by the kitchen.',
        notification_type='success',
        link=reverse('view_meal_request', args=[meal_request.id]),
        metadata={'request_id': meal_request.id, 'event': 'meal_request_finalized'},
    )


def _notify_meal_request_delivered(meal_request):
    requester = meal_request.requested_by
    if not requester:
        return
    create_notification(
        recipient=requester,
        title='Meal request delivered',
        message=f'Your meal request {meal_request.request_number} has been delivered.',
        notification_type='success',
        link=reverse('view_meal_request', args=[meal_request.id]),
        metadata={'request_id': meal_request.id, 'event': 'meal_request_delivered'},
    )


def user_login(request):
    """User login view"""
    if request.user.is_authenticated:
        return redirect('dashboard')
    context = {}
    
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        
        if user is not None:
            login(request, user)
            messages.success(request, f'Welcome back, {user.get_full_name() or user.username}!')
            return redirect('dashboard')
        else:
            messages.error(request, 'Invalid username or password.')
            context.update({
                'auth_error': True,
                'auth_error_message': 'Invalid username or password.',
                'username': username,
            })
    
    return render(request, 'meal_requests/login.html', context)


@login_required
def user_logout(request):
    """User logout view"""
    logout(request)
    messages.success(request, 'You have been logged out successfully.')
    return redirect('login')


@login_required
def dashboard(request):
    """Main dashboard - redirects based on user role"""
    try:
        user_profile = request.user.profile
        role = user_profile.role
        
        # Printer Operators always go to the printer dashboard
        if role == 'PRINTER':
            return redirect('print_requests:printer_dashboard')
        
        # Users attached only to the Print Request System go straight there
        if user_profile.app == 'PRINT':
            return redirect('print_requests:dashboard')
        
        if role == 'NURSE':
            return redirect('nurse_dashboard')
        elif role == 'KITCHEN':
            return redirect('kitchen_dashboard')
        elif role == 'LOGISTICS':
            return redirect('logistics_dashboard')
        elif role == 'DEPT_FORM_MANAGER':
            return redirect('print_requests:form_templates_list')
        else:
            return render(request, 'meal_requests/dashboard.html', {
                'user_profile': user_profile
            })
    except UserProfile.DoesNotExist:
        # If no profile exists, show generic dashboard
        return render(request, 'meal_requests/dashboard.html')


def _stats_parse_dates(request):
    fmt = '%Y-%m-%d'
    try:
        start = datetime.strptime(request.GET.get('start_date', ''), fmt).date()
    except (ValueError, TypeError):
        start = timezone.now().date().replace(day=1)
    try:
        end = datetime.strptime(request.GET.get('end_date', ''), fmt).date()
    except (ValueError, TypeError):
        end = timezone.now().date()
    return start, end


@staff_member_required
def stats_dashboard(request):
    start, end = _stats_parse_dates(request)

    total_meal_requests = MealRequest.objects.all().count()
    meal_requests_in_range = MealRequest.objects.filter(request_date__range=[start, end]).count()
    pending_meal_requests = MealRequest.objects.filter(status='SUBMITTED').count()

    total_departments = Department.objects.filter(is_active=True).count()
    total_wards = Ward.objects.filter(is_active=True).count()
    total_users = User.objects.filter(is_active=True).count()

    total_inventory_items = InventoryItem.objects.all().count()
    total_requisitions = FoodStockRequisition.objects.all().count()
    requisitions_in_range = FoodStockRequisition.objects.filter(order_date__range=[start, end]).count()
    pending_requisitions = FoodStockRequisition.objects.filter(status='PENDING').count()

    context = {
        'title': 'Statistics Dashboard',
        'start_date': start,
        'end_date': end,
        'total_meal_requests': total_meal_requests,
        'meal_requests_in_range': meal_requests_in_range,
        'pending_meal_requests': pending_meal_requests,
        'total_departments': total_departments,
        'total_wards': total_wards,
        'total_users': total_users,
        'total_inventory_items': total_inventory_items,
        'total_requisitions': total_requisitions,
        'requisitions_in_range': requisitions_in_range,
        'pending_requisitions': pending_requisitions,
    }
    return render(request, 'admin/stats/dashboard.html', context)


# ==================== WARD NURSE VIEWS ====================

@login_required
def nurse_dashboard(request):
    """Ward nurse dashboard with filtering"""
    from datetime import datetime
    
    # Get filter parameters
    status = request.GET.get('status')
    month = request.GET.get('month')
    year = request.GET.get('year')
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    ward = request.GET.get('ward')
    department = request.GET.get('department')
    search = request.GET.get('search')
    
    # Base queryset
    user_requests = MealRequest.objects.filter(requested_by=request.user).select_related(
        'ward', 'department'
    ).order_by('-request_date')
    
    # Apply filters
    if status:
        user_requests = user_requests.filter(status=status)
    
    if month:
        user_requests = user_requests.filter(date__month=month)
    
    if year:
        user_requests = user_requests.filter(date__year=year)
    
    if date_from:
        user_requests = user_requests.filter(date__gte=date_from)
    
    if date_to:
        user_requests = user_requests.filter(date__lte=date_to)
    
    if ward:
        user_requests = user_requests.filter(ward_id=ward)
    
    if department:
        user_requests = user_requests.filter(department_id=department)
    
    if search:
        user_requests = user_requests.filter(
            Q(request_number__icontains=search) |
            Q(nurse_name__icontains=search) |
            Q(notes__icontains=search)
        )
    
    # Statistics (always based on all user requests)
    total_requests = MealRequest.objects.filter(requested_by=request.user).count()
    pending_requests = MealRequest.objects.filter(
        requested_by=request.user,
        status__in=['DRAFT', 'SUBMITTED']
    ).count()
    confirmed_requests = MealRequest.objects.filter(
        requested_by=request.user,
        status='CONFIRMED'
    ).count()
    
    # Get all wards and departments for filter dropdowns
    wards = Ward.objects.all().order_by('name')
    departments = Department.objects.all().order_by('name')
    
    # Generate year range (last 5 years + current year + next year)
    current_year = datetime.now().year
    years = range(current_year - 5, current_year + 2)
    
    # Get food stock requisitions for the user
    food_requisitions = FoodStockRequisition.objects.filter(
        requestor=request.user
    ).select_related('ward').order_by('-created_at')
    
    # Statistics for food requisitions
    total_food_requisitions = FoodStockRequisition.objects.filter(requestor=request.user).count()
    pending_food_requisitions = FoodStockRequisition.objects.filter(
        requestor=request.user,
        status__in=['DRAFT', 'SUBMITTED']
    ).count()
    approved_food_requisitions = FoodStockRequisition.objects.filter(
        requestor=request.user,
        status__in=['HOD_APPROVED', 'KITCHEN_APPROVED', 'RECEIVED']
    ).count()
    
    # Ensure minimum 5 items for tables
    user_requests_list = list(user_requests)
    food_requisitions_list = list(food_requisitions)
    
    context = {
        'user_requests': user_requests_list,
        'total_requests': total_requests,
        'pending_requests': pending_requests,
        'confirmed_requests': confirmed_requests,
        'food_requisitions': food_requisitions_list,
        'total_food_requisitions': total_food_requisitions,
        'pending_food_requisitions': pending_food_requisitions,
        'approved_food_requisitions': approved_food_requisitions,
        'wards': wards,
        'departments': departments,
        'years': years,
    }
    return render(request, 'meal_requests/nurse/dashboard.html', context)


@login_required
def create_meal_request(request):
    """Create a new meal request"""
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.GET.get('ajax')
    try:
        if request.method == 'POST':
            form = MealRequestForm(request.POST)
            meal_request = form.instance
            item_formset = MealRequestItemFormSet(request.POST, instance=meal_request, prefix='items')
            snack_formset = SnackRequestFormSet(request.POST, instance=meal_request, prefix='snacks')
            special_request_formset = SpecialRequestFormSet(request.POST, instance=meal_request, prefix='special_requests')
            
            if form.is_valid() and item_formset.is_valid() and snack_formset.is_valid() and special_request_formset.is_valid():
                meal_request = form.save(commit=False)
                meal_request.requested_by = request.user
                
                # Check if submitting or saving as draft
                if 'submit' in request.POST:
                    meal_request.status = 'SUBMITTED'
                    meal_request.submitted_at = timezone.now()
                else:
                    meal_request.status = 'DRAFT'
                
                meal_request.save()
                
                # Save meal items — skip forms with no meal_type selected
                for form in item_formset:
                    if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                        if not form.cleaned_data.get('meal_type'):
                            form.cleaned_data['DELETE'] = True
                item_formset.instance = meal_request
                item_formset.save()
                
                # Save snack requests — skip forms with no snack_type selected
                for form in snack_formset:
                    if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                        if not form.cleaned_data.get('snack_type'):
                            form.cleaned_data['DELETE'] = True
                snack_formset.instance = meal_request
                snack_formset.save()
                
                # Save special requests — skip forms with no request_type selected
                for form in special_request_formset:
                    if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                        if not form.cleaned_data.get('request_type'):
                            form.cleaned_data['DELETE'] = True
                special_request_formset.instance = meal_request
                special_request_formset.save()

                # Keep legacy header fields in sync for backward compatibility
                first_special = None
                for special_form in special_request_formset.cleaned_data:
                    if special_form and not special_form.get('DELETE', False):
                        first_special = special_form
                        break
                if first_special:
                    meal_request.special_requests_type = first_special.get('request_type', '')
                    meal_request.special_requests_number = first_special.get('quantity', 0) or 0
                else:
                    meal_request.special_requests_type = ''
                    meal_request.special_requests_number = 0
                meal_request.save(update_fields=['special_requests_type', 'special_requests_number'])
                
                if meal_request.status == 'SUBMITTED':
                    message = f'Meal request {meal_request.request_number} submitted successfully!'
                    _notify_meal_request_submitted(meal_request)
                else:
                    message = f'Meal request {meal_request.request_number} saved as draft.'
                
                # Return JSON for AJAX requests
                if is_ajax:
                    return JsonResponse({
                        'success': True,
                        'message': message,
                        'request_id': meal_request.id,
                        'request_number': meal_request.request_number
                    })
                else:
                    messages.success(request, message)
                    return redirect('nurse_dashboard')
            else:
                # Log validation errors for debugging
                import logging
                logger = logging.getLogger(__name__)
                if not form.is_valid():
                    logger.error(f"Form errors: {form.errors}")
                if not item_formset.is_valid():
                    logger.error(f"Item formset errors: {item_formset.errors}")
                    logger.error(f"Item formset non_form_errors: {item_formset.non_form_errors()}")
                if not snack_formset.is_valid():
                    logger.error(f"Snack formset errors: {snack_formset.errors}")
                if not special_request_formset.is_valid():
                    logger.error(f"Special request formset errors: {special_request_formset.errors}")
                
                # Handle validation errors for AJAX requests
                if is_ajax:
                    from django.template.loader import render_to_string
                    html = render_to_string('meal_requests/nurse/create_request_modal.html', {
                        'form': form,
                        'item_formset': item_formset,
                        'snack_formset': snack_formset,
                        'special_request_formset': special_request_formset,
                    }, request=request)
                    return JsonResponse({
                        'success': False,
                        'errors': True,
                        'html': html
                    })
    except OperationalError as oe:
        # Return JSON error for AJAX requests so client can display it instead of Django HTML 500 page
        if is_ajax:
            return JsonResponse({'success': False, 'message': 'Database OperationalError', 'details': str(oe)}, status=500)
        raise
    except Exception as e:
        if is_ajax:
            tb = traceback.format_exc()
            return JsonResponse({'success': False, 'message': 'Server error', 'details': str(e), 'trace': tb}, status=500)
        raise

    else:
        form = MealRequestForm()
        item_formset = MealRequestItemFormSet(queryset=MealRequestItem.objects.none(), prefix='items')
        snack_formset = SnackRequestFormSet(queryset=SnackRequest.objects.none(), prefix='snacks')
        # Create an empty special request formset explicitly to avoid any unexpected DB lookups
        special_request_formset = SpecialRequestFormSet(queryset=SpecialRequest.objects.none(), prefix='special_requests')
    
    context = {
        'form': form,
        'item_formset': item_formset,
        'snack_formset': snack_formset,
        'special_request_formset': special_request_formset,
    }
    
    # Return modal template for AJAX GET requests
    if is_ajax:
        from django.template.loader import render_to_string
        html = render_to_string('meal_requests/nurse/create_request_modal.html', context, request=request)
        return JsonResponse({
            'success': True,
            'html': html
        })
    
    # Return full page for non-AJAX requests
    return render(request, 'meal_requests/nurse/create_request.html', context)


@login_required
def view_meal_request(request, request_id):
    """View meal request details"""
    meal_request = get_object_or_404(MealRequest, id=request_id)
    
    # Check permissions
    if hasattr(request.user, 'profile'):
        if request.user.profile.role == 'NURSE' and meal_request.requested_by != request.user:
            messages.error(request, 'You do not have permission to view this request.')
            return redirect('nurse_dashboard')
    
    # Ensure minimum 5 items for tables
    items_list = list(meal_request.items.all())
    snacks_list = list(meal_request.snacks.all())

    # Pre-compute delivery variance for each item and snack
    for item in items_list:
        if item.delivered_qty is not None:
            item.delivery_variance = item.delivered_qty - item.get_total_quantity()
        else:
            item.delivery_variance = None

    for snack in snacks_list:
        if snack.delivered_qty is not None:
            snack.delivery_variance = snack.delivered_qty - snack.quantity
        else:
            snack.delivery_variance = None

    special_requests_variance = None
    if meal_request.delivered_special_requests_number is not None:
        special_requests_variance = meal_request.delivered_special_requests_number - (meal_request.special_requests_number or 0)

    decaf_mothers_variance = None
    if meal_request.delivered_decaffeinated_mothers is not None:
        decaf_mothers_variance = meal_request.delivered_decaffeinated_mothers - (meal_request.decaffeinated_mothers or 0)

    context = {
        'meal_request': meal_request,
        'items': items_list,
        'snacks': snacks_list,
        'special_requests_variance': special_requests_variance,
        'decaf_mothers_variance': decaf_mothers_variance,
    }
    return render(request, 'meal_requests/nurse/view_request.html', context)


@login_required
def edit_meal_request(request, request_id):
    """Edit an existing meal request (only if DRAFT status)"""
    meal_request = get_object_or_404(MealRequest, id=request_id, requested_by=request.user)
    
    if meal_request.status not in ['DRAFT']:
        messages.error(request, 'Cannot edit submitted requests.')
        return redirect('view_meal_request', request_id=request_id)
    
    if request.method == 'POST':
        form = MealRequestForm(request.POST, instance=meal_request)
        item_formset = MealRequestItemFormSet(request.POST, instance=meal_request, prefix='items')
        snack_formset = SnackRequestFormSet(request.POST, instance=meal_request, prefix='snacks')
        special_request_formset = SpecialRequestFormSet(request.POST, instance=meal_request, prefix='special_requests')
        
        if form.is_valid() and item_formset.is_valid() and snack_formset.is_valid() and special_request_formset.is_valid():
            meal_request = form.save(commit=False)
            
            if 'submit' in request.POST:
                meal_request.status = 'SUBMITTED'
                meal_request.submitted_at = timezone.now()
            
            meal_request.save()
            for form in item_formset:
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    if not form.cleaned_data.get('meal_type'):
                        form.cleaned_data['DELETE'] = True
            item_formset.save()
            for form in snack_formset:
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    if not form.cleaned_data.get('snack_type'):
                        form.cleaned_data['DELETE'] = True
            snack_formset.save()
            for form in special_request_formset:
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    if not form.cleaned_data.get('request_type'):
                        form.cleaned_data['DELETE'] = True
            special_request_formset.save()

            # Keep legacy header fields in sync for backward compatibility
            first_special = None
            for special_form in special_request_formset.cleaned_data:
                if special_form and not special_form.get('DELETE', False):
                    first_special = special_form
                    break
            if first_special:
                meal_request.special_requests_type = first_special.get('request_type', '')
                meal_request.special_requests_number = first_special.get('quantity', 0) or 0
            else:
                meal_request.special_requests_type = ''
                meal_request.special_requests_number = 0
            meal_request.save(update_fields=['special_requests_type', 'special_requests_number'])
            
            if meal_request.status == 'SUBMITTED':
                _notify_meal_request_submitted(meal_request)
            
            messages.success(request, 'Meal request updated successfully!')
            return redirect('nurse_dashboard')
    else:
        form = MealRequestForm(instance=meal_request)
        item_formset = MealRequestItemFormSet(instance=meal_request, prefix='items')
        snack_formset = SnackRequestFormSet(instance=meal_request, prefix='snacks')
        special_request_formset = SpecialRequestFormSet(instance=meal_request, prefix='special_requests')
    
    context = {
        'form': form,
        'item_formset': item_formset,
        'snack_formset': snack_formset,
        'special_request_formset': special_request_formset,
        'meal_request': meal_request,
    }
    return render(request, 'meal_requests/nurse/edit_request.html', context)


@login_required
def edit_meal_request_ajax(request, request_id):
    """AJAX version of edit meal request for modal"""
    meal_request = get_object_or_404(MealRequest, id=request_id, requested_by=request.user)
    
    if meal_request.status not in ['DRAFT']:
        return JsonResponse({
            'success': False,
            'message': 'Cannot edit submitted requests.'
        }, status=400)
    
    if request.method == 'POST':
        form = MealRequestForm(request.POST, instance=meal_request)
        item_formset = MealRequestItemFormSet(request.POST, instance=meal_request, prefix='items')
        snack_formset = SnackRequestFormSet(request.POST, instance=meal_request, prefix='snacks')
        special_request_formset = SpecialRequestFormSet(request.POST, instance=meal_request, prefix='special_requests')
        
        if form.is_valid() and item_formset.is_valid() and snack_formset.is_valid() and special_request_formset.is_valid():
            meal_request = form.save(commit=False)
            
            if 'submit' in request.POST:
                meal_request.status = 'SUBMITTED'
                meal_request.submitted_at = timezone.now()
            
            meal_request.save()
            for form in item_formset:
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    if not form.cleaned_data.get('meal_type'):
                        form.cleaned_data['DELETE'] = True
            item_formset.save()
            for form in snack_formset:
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    if not form.cleaned_data.get('snack_type'):
                        form.cleaned_data['DELETE'] = True
            snack_formset.save()
            for form in special_request_formset:
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    if not form.cleaned_data.get('request_type'):
                        form.cleaned_data['DELETE'] = True
            special_request_formset.save()

            # Keep legacy header fields in sync for backward compatibility
            first_special = None
            for special_form in special_request_formset.cleaned_data:
                if special_form and not special_form.get('DELETE', False):
                    first_special = special_form
                    break
            if first_special:
                meal_request.special_requests_type = first_special.get('request_type', '')
                meal_request.special_requests_number = first_special.get('quantity', 0) or 0
            else:
                meal_request.special_requests_type = ''
                meal_request.special_requests_number = 0
            meal_request.save(update_fields=['special_requests_type', 'special_requests_number'])
            
            if meal_request.status == 'SUBMITTED':
                _notify_meal_request_submitted(meal_request)
            
            return JsonResponse({
                'success': True,
                'message': 'Meal request updated successfully!',
                'redirect_url': '/nurse/'
            })
        else:
            errors = {}
            if form.errors:
                errors['form'] = form.errors
            if item_formset.errors:
                errors['items'] = item_formset.errors
            if snack_formset.errors:
                errors['snacks'] = snack_formset.errors
            if special_request_formset.errors:
                errors['special_requests'] = special_request_formset.errors
            
            return JsonResponse({
                'success': False,
                'message': 'Please correct the errors below.',
                'errors': errors
            }, status=400)
    else:
        form = MealRequestForm(instance=meal_request)
        item_formset = MealRequestItemFormSet(instance=meal_request, prefix='items')
        snack_formset = SnackRequestFormSet(instance=meal_request, prefix='snacks')
        special_request_formset = SpecialRequestFormSet(instance=meal_request, prefix='special_requests')
        
        context = {
            'form': form,
            'item_formset': item_formset,
            'snack_formset': snack_formset,
            'special_request_formset': special_request_formset,
            'meal_request': meal_request,
            'is_edit': True,
        }
        from django.template.loader import render_to_string
        html = render_to_string('meal_requests/nurse/create_request_modal.html', context, request=request)
        return JsonResponse({
            'success': True,
            'html': html
        })


# ==================== KITCHEN STAFF VIEWS ====================

@login_required
def kitchen_dashboard(request):
    """Kitchen staff dashboard"""
    # Get filter parameters
    filter_form = OrderFilterForm(request.GET)
    
    requests = MealRequest.objects.exclude(status='DRAFT').order_by('-request_date')
    
    # Apply filters
    if filter_form.is_valid():
        if filter_form.cleaned_data.get('status'):
            requests = requests.filter(status=filter_form.cleaned_data['status'])
        if filter_form.cleaned_data.get('department'):
            requests = requests.filter(department=filter_form.cleaned_data['department'])
        if filter_form.cleaned_data.get('ward'):
            requests = requests.filter(ward=filter_form.cleaned_data['ward'])
        if filter_form.cleaned_data.get('date_from'):
            requests = requests.filter(date__gte=filter_form.cleaned_data['date_from'])
        if filter_form.cleaned_data.get('date_to'):
            requests = requests.filter(date__lte=filter_form.cleaned_data['date_to'])
    
    # Statistics
    total_requests = MealRequest.objects.exclude(status='DRAFT').count()
    pending_confirmation = MealRequest.objects.filter(status='SUBMITTED').count()
    confirmed_today = MealRequest.objects.filter(
        status='CONFIRMED',
        confirmed_at__date=timezone.now().date()
    ).count()
    
    # Food Stock Requisitions - show all for debugging
    all_food_requisitions = FoodStockRequisition.objects.all().order_by('-created_at')
    food_requisitions_count = all_food_requisitions.count()
    food_requisitions = all_food_requisitions[:20]
    pending_food_requisitions = FoodStockRequisition.objects.filter(
        status__in=['SUBMITTED', 'HOD_APPROVED']
    ).count()
    
    # Ensure minimum 5 items for tables
    requests_list = list(requests[:50])  # Limit to 50 for performance
    food_requisitions_list = list(food_requisitions)
    
    context = {
        'requests': requests_list,
        'filter_form': filter_form,
        'total_requests': total_requests,
        'pending_confirmation': pending_confirmation,
        'confirmed_today': confirmed_today,
        'food_requisitions': food_requisitions_list,
        'food_requisitions_count': food_requisitions_count,
        'pending_food_requisitions': pending_food_requisitions,
    }
    return render(request, 'meal_requests/kitchen/dashboard.html', context)


@login_required
def kitchen_view_request(request, request_id):
    """Kitchen staff view request details"""
    meal_request = get_object_or_404(MealRequest, id=request_id)
    
    if request.method == 'POST':
        status = request.POST.get('status')
        kitchen_notes = request.POST.get('kitchen_notes', '').strip()
        rejection_reason = request.POST.get('rejection_reason', '').strip()
        estimated_time = request.POST.get('estimated_time', '').strip()

        if status in ['CONFIRMED', 'REJECTED', 'FINALIZED']:
            meal_request.status = status
            
            if kitchen_notes:
                if meal_request.kitchen_notes:
                    meal_request.kitchen_notes += '\n' + kitchen_notes
                else:
                    meal_request.kitchen_notes = kitchen_notes

            if status == 'CONFIRMED':
                meal_request.confirmed_at = timezone.now()

                # Create or update order confirmation
                confirmation, created = OrderConfirmation.objects.get_or_create(
                    meal_request=meal_request,
                    defaults={
                        'confirmed_by': request.user,
                        'notes': kitchen_notes
                    }
                )

                if not created:
                    confirmation.confirmed_by = request.user
                    confirmation.notes = kitchen_notes

                # Parse estimated time if provided
                if estimated_time:
                    try:
                        parts = estimated_time.split(':')
                        if len(parts) == 3:
                            from datetime import timedelta
                            hours, minutes, seconds = int(parts[0]), int(parts[1]), int(parts[2])
                            confirmation.estimated_preparation_time = timedelta(hours=hours, minutes=minutes, seconds=seconds)
                    except (ValueError, IndexError):
                        pass

                confirmation.save()
                messages.success(request, 'Order confirmed successfully!')

            elif status == 'REJECTED':
                if not rejection_reason:
                    messages.error(request, 'Rejection reason is required.')
                    return redirect('kitchen_view_request', request_id=meal_request.id)
                meal_request.rejected_at = timezone.now()
                meal_request.rejection_reason = rejection_reason
                messages.warning(request, 'Order rejected.')

            elif status == 'FINALIZED':
                meal_request.finalized_at = timezone.now()
                messages.success(request, 'Order finalized successfully!')

            meal_request.save()

            if status == 'CONFIRMED':
                _notify_meal_request_confirmed(meal_request)
            elif status == 'REJECTED':
                _notify_meal_request_rejected(meal_request)
            elif status == 'FINALIZED':
                _notify_meal_request_finalized(meal_request)

            return redirect('kitchen_dashboard')
        else:
            messages.error(request, 'Invalid status transition.')
            return redirect('kitchen_view_request', request_id=meal_request.id)
    else:
        form = KitchenConfirmationForm()
    
    # Ensure minimum 5 items for tables
    items_list = list(meal_request.items.all())
    snacks_list = list(meal_request.snacks.all())
    
    context = {
        'meal_request': meal_request,
        'items': items_list,
        'snacks': snacks_list,
        'form': form,
    }
    return render(request, 'meal_requests/kitchen/view_request.html', context)


@login_required
def kitchen_record_delivery(request, request_id):
    """Kitchen records actual delivered quantities per item and marks order DELIVERED."""
    meal_request = get_object_or_404(MealRequest, id=request_id)

    if meal_request.status not in ['CONFIRMED', 'FINALIZED']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'success': False,
                                 'message': 'Only confirmed or finalized orders can be marked delivered.'},
                                status=400)
        messages.error(request, 'Only confirmed or finalized orders can be marked delivered.')
        return redirect('kitchen_view_request', request_id=meal_request.id)

    if request.method != 'POST':
        return redirect('kitchen_view_request', request_id=meal_request.id)

    def _parse_int(raw):
        raw = (raw or '').strip()
        if raw == '':
            return None
        try:
            return int(raw)
        except ValueError:
            return None

    # Persist delivered quantities per meal item
    for item in meal_request.items.all():
        item.delivered_qty = _parse_int(request.POST.get(f'delivered_qty_{item.id}'))
        item.delivery_notes = (request.POST.get(f'delivery_notes_{item.id}', '') or '').strip()[:255]
        item.save(update_fields=['delivered_qty', 'delivery_notes'])

    # Persist delivered quantities per snack
    for snack in meal_request.snacks.all():
        snack.delivered_qty = _parse_int(request.POST.get(f'snack_delivered_qty_{snack.id}'))
        snack.delivery_notes = (request.POST.get(f'snack_delivery_notes_{snack.id}', '') or '').strip()[:255]
        snack.save(update_fields=['delivered_qty', 'delivery_notes'])

    # Special requests & decaffeinated mothers delivered counts
    if meal_request.special_requests_number or meal_request.special_requests_type:
        meal_request.delivered_special_requests_number = _parse_int(
            request.POST.get('delivered_special_requests_number')
        )
    if meal_request.decaffeinated_mothers:
        meal_request.delivered_decaffeinated_mothers = _parse_int(
            request.POST.get('delivered_decaffeinated_mothers')
        )

    overall_notes = request.POST.get('delivery_overall_notes', '').strip()
    if overall_notes:
        meal_request.kitchen_notes = (
            (meal_request.kitchen_notes + '\n' if meal_request.kitchen_notes else '')
            + f'[Delivery] {overall_notes}'
        )
    meal_request.status = 'DELIVERED'
    meal_request.delivered_at = timezone.now()
    meal_request.save()

    _notify_meal_request_delivered(meal_request)

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({
            'success': True,
            'message': f'Order {meal_request.request_number} marked as delivered.',
            'redirect_url': str(reverse('kitchen_view_request', args=[meal_request.id])),
        })

    messages.success(request, f'Order {meal_request.request_number} marked as delivered.')
    return redirect('kitchen_view_request', request_id=meal_request.id)


def _manual_entry_template_response():
    """Download an Excel template laid out like the manual entry form."""
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Border, Side

    RED_FILL = PatternFill('solid', fgColor='D11E20')
    HDR_FILL = PatternFill('solid', fgColor='1F1F1F')
    SEC_FONT = Font(bold=True, size=12, color='A01518')
    HDR_FONT = Font(bold=True, color='FFFFFF', size=10)
    THIN = Border(*[Side(style='thin', color='B0B7C0')] * 4)

    wb = Workbook()
    ws = wb.active
    ws.title = 'Meal Request'
    ws.column_dimensions['A'].width = 16
    for letter in 'BCDEFGHIJKL':
        ws.column_dimensions[letter].width = 12

    ward = Ward.objects.select_related('department').first()
    meal_name = MealType.objects.values_list('name', flat=True).first() or 'BREAKFAST'

    ws['A1'] = 'MANUAL MEAL REQUEST ENTRY'
    ws['A1'].font = Font(bold=True, size=14, color='D11E20')
    ws['A3'] = 'Basic Information'; ws['A3'].font = SEC_FONT
    for r, (la, va, lb, vb) in enumerate([
        ('Department', ward.department.name if ward else '',
         'Ward/Unit', ward.name if ward else ''),
        ('Date', str(date.today()), 'Nurse Name', ''),
    ], start=4):
        ws.cell(r, 1, la).font = Font(bold=True)
        ws.cell(r, 2, va)
        ws.cell(r, 4, lb).font = Font(bold=True)
        ws.cell(r, 5, vb)

    def section(row_no, title, headers, rows):
        ws.cell(row_no, 1, title).font = SEC_FONT
        for j, h in enumerate(headers, 1):
            c = ws.cell(row_no + 1, j, h)
            c.font = HDR_FONT
            c.fill = HDR_FILL
        for i, data in enumerate(rows, 1):
            for j, val in enumerate(data, 1):
                c = ws.cell(row_no + 1 + i, j, val)
                c.border = THIN
        return row_no + 2 + len(rows) + 1

    # Meal blocks: same consumer × diet matrix as the manual entry form
    r = 6
    for n in range(1, 4):
        ws.cell(r, 1, f'Meal #{n}').font = SEC_FONT
        ws.cell(r + 1, 1, 'Meal Type').font = Font(bold=True)
        ws.cell(r + 1, 2, meal_name if n == 1 else '').border = THIN
        diet_hdrs = ['CONSUMER', 'NORMAL', 'SMATCHED', 'LIGHT', 'LIQUID']
        for j, h in enumerate(diet_hdrs, 1):
            c = ws.cell(r + 2, j, h)
            c.font = HDR_FONT
            c.fill = HDR_FILL
        for i, consumer in enumerate(['Child 4+', 'Child <4', 'Relatives'], 1):
            ws.cell(r + 2 + i, 1, consumer).font = Font(bold=True)
            ws.cell(r + 2 + i, 1).border = THIN
            for j in range(2, 6):
                ws.cell(r + 2 + i, j, 0).border = THIN
        ws.cell(r + 6, 1, 'Notes:').font = Font(bold=True)
        ws.cell(r + 6, 2, 'Sample entry' if n == 1 else '').border = THIN
        ws.merge_cells(start_row=r + 6, start_column=2, end_row=r + 6, end_column=5)
        r += 8

    snack_row = r
    r = section(r, 'Snack Requests', ['Snack Type', 'Quantity', 'Unit'],
                [['Milk (litres)', 5, 'litres']] + [['', '', '']] * 2)
    special_row = r
    r = section(r, 'Special Requests (optional)',
                ['Special Request', 'Consumer', 'Quantity'],
                [['High Proteins', 'Child 4+', 2]] + [['', '', '']] * 2)

    ref = wb.create_sheet('Reference')
    ref.append(['Departments', 'Wards', 'Meal Types', 'Snack Types',
                'Special Types', 'Special Consumers'])
    refs = [
        [d.name for d in Department.objects.all().order_by('name')],
        [w.name for w in Ward.objects.all().order_by('name')],
        [m.name for m in MealType.objects.all().order_by('name')],
        [label for _, label in SnackRequest.SNACK_TYPES],
        [label for _, label in SpecialRequest.REQUEST_TYPE_CHOICES],
        [label for _, label in SpecialRequest.CONSUMER_TYPE_CHOICES],
    ]
    for i in range(max(len(r) for r in refs)):
        ref.append([x[i] if i < len(x) else '' for x in refs])
    for cell in ref[1]:
        cell.font = Font(bold=True)

    # Dropdowns sourced from the database via the Reference sheet
    from openpyxl.worksheet.datavalidation import DataValidation

    def add_dv(ref_col, last, cells):
        dv = DataValidation(type='list',
                            formula1=f'=Reference!${ref_col}$2:${ref_col}${last}',
                            allow_blank=True, showDropDown=False)
        ws.add_data_validation(dv)
        for cell in cells:
            dv.add(cell)

    add_dv('A', 60, ['B4'])
    add_dv('B', 80, ['E4'])
    add_dv('C', 50, ['B7', 'B15', 'B23'])
    add_dv('D', 15, [f'A{snack_row + 2 + i}' for i in range(3)])
    add_dv('E', 15, [f'A{special_row + 2 + i}' for i in range(3)])
    add_dv('F', 15, [f'B{special_row + 2 + i}' for i in range(3)])

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return FileResponse(buf, as_attachment=True,
                        filename='meal_request_entry_template.xlsx')


def _match_choice(choices, text):
    """Match a cell value to a choice code by code or display label."""
    if not text:
        return ''
    t = str(text).strip().lower()
    for code, label in choices:
        if t in (code.lower(), str(label).lower()):
            return code
    return ''


def _cell_int(v):
    if v in (None, ''):
        return 0
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _manual_entry_import(request):
    """Import a meal request from the form-like Excel template (one per file)."""
    from openpyxl import load_workbook

    try:
        ws = load_workbook(request.FILES['excel_file'], data_only=True).active
    except Exception:
        return JsonResponse(
            {'success': False, 'message': 'Could not read the Excel file.'}, status=400)

    rows = list(ws.iter_rows(values_only=True))

    def norm(x):
        return str(x).strip() if x not in (None, '') else ''

    def norm_l(x):
        return norm(x).lower()

    # Header block: find label cells, read the value in the next column
    fields = {}
    for row in rows:
        for i, cell in enumerate(row[:8]):
            label = norm_l(cell)
            if label in ('department', 'ward/unit', 'date', 'nurse name'):
                val = row[i + 1] if i + 1 < len(row) else None
                fields[label] = val

    dept_name = norm(fields.get('department'))
    ward_name = norm(fields.get('ward/unit'))
    nurse = norm(fields.get('nurse name'))
    date_v = fields.get('date')
    if hasattr(date_v, 'date'):
        date_v = date_v.date()
    elif isinstance(date_v, str):
        try:
            date_v = datetime.strptime(date_v.strip()[:10], '%Y-%m-%d').date()
        except ValueError:
            return JsonResponse(
                {'success': False, 'message': f'Bad date "{date_v}" — use YYYY-MM-DD.'}, status=400)

    dept = Department.objects.filter(name__iexact=dept_name).first() if dept_name else None
    ward = Ward.objects.filter(department=dept, name__iexact=ward_name).first() if dept else None
    if not ward:
        ward = Ward.objects.filter(name__iexact=ward_name).first()
    if not ward or not isinstance(date_v, date):
        return JsonResponse({
            'success': False,
            'message': 'Could not match the Department/Ward or Date — check the Reference sheet for valid names.'}, status=400)
    dept = dept or ward.department

    # Section tables: find the section title in column A, header row follows it
    def find_section(marker):
        for i, row in enumerate(rows):
            if row and norm_l(row[0]).startswith(marker):
                return i
        return None

    def read_table(section_marker, max_cols):
        """Rows after a section's header row until the first fully-empty row."""
        start = find_section(section_marker)
        if start is None:
            return []
        out = []
        for row in rows[start + 2:]:
            if not any(norm(x) for x in row[:max_cols]):
                if out:
                    break
                continue
            out.append(row)
        return out

    mr = MealRequest.objects.create(
        ward=ward, department=dept, requested_by=request.user,
        nurse_name=nurse or request.user.get_full_name() or request.user.username,
        date=date_v, status='SUBMITTED', submitted_at=timezone.now())

    errors = []
    # Meal blocks: 'Meal Type' label row, CONSUMER header, 3 consumer rows, Notes row
    CONSUMER_MAP = {
        'child 4+': ('child4_normal_qty', 'child4_smatched_qty',
                     'child4_light_qty', 'child4_liquid_qty'),
        'child <4': ('child24_normal_qty', 'child24_smatched_qty',
                     'child24_light_qty', 'child24_liquid_qty'),
        'relatives': ('relatives_normal_qty', 'relatives_smatched_qty',
                      'relatives_light_qty', 'relatives_liquid_qty'),
    }
    i = 0
    while i < len(rows):
        row = rows[i]
        if norm_l(row[0]) == 'meal type':
            meal_name = norm(row[1])
            i += 1
            consumer_rows = {}
            notes = ''
            # scan the block until the next 'Meal #' or section title
            while i < len(rows) and norm_l(rows[i][0]) not in (
                    'meal type',) and not norm_l(rows[i][0]).startswith('meal #'):
                label = norm_l(rows[i][0])
                if label in CONSUMER_MAP:
                    consumer_rows[label] = rows[i]
                elif label in ('notes:', 'notes'):
                    notes = norm(rows[i][1] if len(rows[i]) > 1 else '')
                    break
                i += 1
            if meal_name:
                mt = MealType.objects.filter(name__iexact=meal_name).first()
                if mt:
                    vals = {'notes': notes}
                    for cons, r in consumer_rows.items():
                        f = CONSUMER_MAP[cons]
                        for k, fname in enumerate(f):
                            vals[fname] = _cell_int(r[k + 1])
                    vals.setdefault('child4_normal_qty', 0)
                    MealRequestItem.objects.create(meal_request=mr, meal_type=mt, **vals)
                else:
                    errors.append(f'meal type "{meal_name}" not found')
            continue
        i += 1

    for row in read_table('snack requests', 3):
        code = _match_choice(SnackRequest.SNACK_TYPES, norm(row[0]))
        if code:
            SnackRequest.objects.create(
                meal_request=mr, snack_type=code,
                quantity=_cell_int(row[1]), unit=norm(row[2]) or 'units')
        elif norm(row[0]):
            errors.append(f'snack type "{norm(row[0])}" not recognised')

    for row in read_table('special requests', 3):
        code = _match_choice(SpecialRequest.REQUEST_TYPE_CHOICES, norm(row[0]))
        if code:
            consumer = _match_choice(
                SpecialRequest.CONSUMER_TYPE_CHOICES, norm(row[1])) or 'OTHER'
            SpecialRequest.objects.create(
                meal_request=mr, request_type=code,
                consumer_type=consumer, quantity=_cell_int(row[2]))
        elif norm(row[0]):
            errors.append(f'special type "{norm(row[0])}" not recognised')

    _notify_meal_request_submitted(mr)
    return JsonResponse({
        'success': True,
        'created': [mr.request_number],
        'errors': errors,
        'message': f'Meal request {mr.request_number} imported'
                   + (f' ({len(errors)} row(s) skipped)' if errors else ''),
    })


@login_required
@permission_required(Permission.MANUAL_MEAL_REQUEST_ENTRY)
def kitchen_manual_entry(request):
    """Kitchen staff manually enter meal requests from paper forms"""
    
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.GET.get('ajax')

    if request.GET.get('template'):
        return _manual_entry_template_response()

    if request.method == 'POST' and request.FILES.get('excel_file'):
        return _manual_entry_import(request)
    
    try:
        if request.method == 'POST':
            form = KitchenManualMealRequestForm(request.POST)
            meal_request = form.instance
            item_formset = KitchenMealRequestItemFormSet(request.POST, instance=meal_request, prefix='items')
            snack_formset = KitchenSnackRequestFormSet(request.POST, instance=meal_request, prefix='snacks')
            special_request_formset = KitchenSpecialRequestFormSet(request.POST, instance=meal_request, prefix='special_requests')
            
            if form.is_valid() and item_formset.is_valid() and snack_formset.is_valid() and special_request_formset.is_valid():
                meal_request = form.save(commit=False)
                meal_request.requested_by = request.user  # Kitchen staff is the requester
                
                # Kitchen entries should be submitted directly
                meal_request.status = 'SUBMITTED'
                meal_request.submitted_at = timezone.now()
                
                meal_request.save()
                
                # Save meal items — skip forms with no meal_type selected
                for form in item_formset:
                    if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                        if not form.cleaned_data.get('meal_type'):
                            form.cleaned_data['DELETE'] = True
                item_formset.instance = meal_request
                item_formset.save()
                
                # Save snack requests — skip forms with no snack_type selected
                for form in snack_formset:
                    if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                        if not form.cleaned_data.get('snack_type'):
                            form.cleaned_data['DELETE'] = True
                snack_formset.instance = meal_request
                snack_formset.save()
                
                # Save special requests — skip forms with no request_type selected
                for form in special_request_formset:
                    if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                        if not form.cleaned_data.get('request_type'):
                            form.cleaned_data['DELETE'] = True
                special_request_formset.instance = meal_request
                special_request_formset.save()
                
                # Keep legacy header fields in sync for backward compatibility
                first_special = None
                for special_form in special_request_formset.cleaned_data:
                    if special_form and not special_form.get('DELETE', False):
                        first_special = special_form
                        break
                if first_special:
                    meal_request.special_requests_type = first_special.get('request_type', '')
                    meal_request.special_requests_number = first_special.get('quantity', 0) or 0
                else:
                    meal_request.special_requests_type = ''
                    meal_request.special_requests_number = 0
                meal_request.save(update_fields=['special_requests_type', 'special_requests_number'])
                
                message = f'Manual meal request {meal_request.request_number} entered successfully!'
                _notify_meal_request_submitted(meal_request)
                
                # Return JSON for AJAX requests
                if is_ajax:
                    return JsonResponse({
                        'success': True,
                        'message': message,
                        'request_id': meal_request.id,
                        'request_number': meal_request.request_number
                    })
                else:
                    messages.success(request, message)
                    return redirect('kitchen_dashboard')
            else:
                # Log validation errors for debugging
                import logging
                logger = logging.getLogger(__name__)
                if not form.is_valid():
                    logger.error(f"Form errors: {form.errors}")
                if not item_formset.is_valid():
                    logger.error(f"Item formset errors: {item_formset.errors}")
                if not snack_formset.is_valid():
                    logger.error(f"Snack formset errors: {snack_formset.errors}")
                if not special_request_formset.is_valid():
                    logger.error(f"Special request formset errors: {special_request_formset.errors}")
                
                # Handle validation errors for AJAX requests
                if is_ajax:
                    from django.template.loader import render_to_string
                    html = render_to_string('meal_requests/kitchen/manual_entry_modal.html', {
                        'form': form,
                        'item_formset': item_formset,
                        'snack_formset': snack_formset,
                        'special_request_formset': special_request_formset,
                    }, request=request)
                    return JsonResponse({
                        'success': False,
                        'errors': True,
                        'html': html
                    })
    except OperationalError as oe:
        # Return JSON error for AJAX requests
        if is_ajax:
            return JsonResponse({'success': False, 'message': 'Database OperationalError', 'details': str(oe)}, status=500)
        raise
    except Exception as e:
        if is_ajax:
            tb = traceback.format_exc()
            return JsonResponse({'success': False, 'message': 'Server error', 'details': str(e), 'trace': tb}, status=500)
        raise
    
    else:
        form = KitchenManualMealRequestForm()
        item_formset = KitchenMealRequestItemFormSet(queryset=MealRequestItem.objects.none(), prefix='items')
        snack_formset = KitchenSnackRequestFormSet(queryset=SnackRequest.objects.none(), prefix='snacks')
        special_request_formset = KitchenSpecialRequestFormSet(queryset=SpecialRequest.objects.none(), prefix='special_requests')
    
    context = {
        'form': form,
        'item_formset': item_formset,
        'snack_formset': snack_formset,
        'special_request_formset': special_request_formset,
    }
    
    # Return modal template for AJAX GET requests
    if is_ajax:
        from django.template.loader import render_to_string
        html = render_to_string('meal_requests/kitchen/manual_entry_modal.html', context, request=request)
        return JsonResponse({
            'success': True,
            'html': html
        })
    
    # Return full page for non-AJAX requests
    return render(request, 'meal_requests/kitchen/manual_entry.html', context)


@login_required
def kitchen_record_additional_meals(request, request_id):
    """Kitchen records staff, donor, and other meal quantities via popup form"""
    meal_request = get_object_or_404(MealRequest, id=request_id)
    
    if meal_request.status not in ['CONFIRMED', 'FINALIZED', 'DELIVERED']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'success': False,
                'message': 'Only confirmed, finalized, or delivered orders can record additional meals.'
            }, status=400)
        messages.error(request, 'Cannot record additional meals for this order status.')
        return redirect('kitchen_view_request', request_id=meal_request.id)
    
    if request.method != 'POST':
        return redirect('kitchen_view_request', request_id=meal_request.id)
    
    def _parse_int(raw):
        raw = (raw or '').strip()
        if raw == '':
            return 0
        try:
            return int(raw)
        except ValueError:
            return 0
    
    # Get or create a meal item for additional meals
    # Use the first meal type as default, or create a special "Additional" entry
    meal_type = None
    if meal_request.items.exists():
        meal_type = meal_request.items.first().meal_type
    
    if meal_type:
        # Get or create an item for this meal type
        item, created = meal_request.items.get_or_create(
            meal_type=meal_type,
            defaults={
                'normal_diet_qty': 0,
                'low_diet_qty': 0,
                'high_diet_qty': 0,
                'liquid_diet_qty': 0,
                'children_4_plus_qty': 0,
                'children_2_4_qty': 0,
                'relatives_qty': 0,
                'staff_qty': 0,
                'donor_qty': 0,
                'other_qty': 0,
            }
        )
        
        # Update the quantities
        item.staff_qty = _parse_int(request.POST.get('staff_qty', 0))
        item.donor_qty = _parse_int(request.POST.get('donor_qty', 0))
        item.other_qty = _parse_int(request.POST.get('other_qty', 0))
        item.save(update_fields=['staff_qty', 'donor_qty', 'other_qty'])
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'success': True,
                'message': 'Additional meals recorded successfully.',
                'staff_qty': item.staff_qty,
                'donor_qty': item.donor_qty,
                'other_qty': item.other_qty,
            })
        
        messages.success(request, 'Additional meals recorded successfully.')
    else:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'success': False,
                'message': 'No meal items found to record additional meals.'
            }, status=400)
        messages.error(request, 'No meal items found to record additional meals.')
    
    return redirect('kitchen_view_request', request_id=meal_request.id)


@login_required
def finalized_order_list(request):
    """Generate finalized order list for kitchen"""
    date = request.GET.get('date', timezone.now().date())
    
    if isinstance(date, str):
        date = datetime.strptime(date, '%Y-%m-%d').date()
    
    finalized_orders = MealRequest.objects.filter(
        status='FINALIZED',
        date=date
    ).select_related('ward', 'department')
    
    # Aggregate totals
    totals = {}
    for order in finalized_orders:
        for item in order.items.all():
            meal_period = item.get_meal_period_display()
            if meal_period not in totals:
                totals[meal_period] = {
                    'normal': 0, 'smatched': 0, 'light': 0, 'liquid': 0,
                    'children_4': 0, 'children_2_4': 0, 'relatives': 0
                }
            
            totals[meal_period]['normal'] += item.normal_diet_qty
            totals[meal_period]['smatched'] += item.low_diet_qty
            totals[meal_period]['light'] += item.high_diet_qty
            totals[meal_period]['liquid'] += item.liquid_diet_qty
            totals[meal_period]['children_4'] += item.children_4_plus_qty
            totals[meal_period]['children_2_4'] += item.children_2_4_qty
            totals[meal_period]['relatives'] += item.relatives_qty
    
    # Ensure minimum 5 items for tables
    orders_list = list(finalized_orders)
    
    context = {
        'date': date,
        'orders': orders_list,
        'totals': totals,
    }
    return render(request, 'meal_requests/kitchen/finalized_list.html', context)


# ==================== LOGISTICS DEPARTMENT VIEWS ====================

@login_required
def logistics_food_monitoring(request):
    """Display a selected worksheet from the food monitoring workbook."""
    import warnings
    from django.core.paginator import Paginator
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    workbook_name = 'UGK_H-GH_FOOD MONITORING_2026_.xlsx'
    workbook_path = Path(os.environ.get(
        'FOOD_MONITORING_WORKBOOK_PATH',
        Path(__file__).resolve().parents[2] / workbook_name,
    ))

    if not workbook_path.is_file():
        return render(request, 'meal_requests/logistics/food_monitoring.html', {
            'workbook_missing': True,
            'workbook_name': workbook_name,
        })

    if request.GET.get('download') == 'excel':
        return FileResponse(workbook_path.open('rb'), as_attachment=True, filename=workbook_name)

    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', message='Data Validation extension is not supported and will be removed')
        formula_workbook = load_workbook(workbook_path, data_only=False, read_only=True)
        value_workbook = load_workbook(workbook_path, data_only=True, read_only=True)

    import re
    import calendar

    sheet_names = formula_workbook.sheetnames
    sheet_sections = []
    month_sheet_sections = []
    month_sheet_by_name = {}
    for sheet_name in sheet_names:
        match = re.fullmatch(r'(\d{1,2})_(\d{4})', sheet_name)
        if match and 1 <= int(match.group(1)) <= 12:
            month_number = int(match.group(1))
            section = {
                'name': sheet_name,
                'label': f'{calendar.month_name[month_number]} {match.group(2)}',
                'month': month_number,
                'year': int(match.group(2)),
                'is_month': True,
            }
            month_sheet_sections.append(section)
            month_sheet_by_name[sheet_name] = section
            sheet_sections.append(section)
        else:
            sheet_sections.append({'name': sheet_name, 'label': sheet_name, 'is_month': False})
    month_sheet_sections.sort(key=lambda section: (section['year'], section['month']))
    other_sheet_sections = [section for section in sheet_sections if not section['is_month']]
    sheet_sections = month_sheet_sections + other_sheet_sections

    selected_sheet = request.GET.get('sheet')
    if selected_sheet not in sheet_names:
        today = timezone.localdate()
        available_months = [
            section for section in month_sheet_sections
            if (section['year'], section['month']) <= (today.year, today.month)
        ]
        default_sheet = available_months[-1]['name'] if available_months else 'DATA'
        selected_sheet = default_sheet if default_sheet in sheet_names else sheet_names[0]

    formula_sheet = formula_workbook[selected_sheet]
    value_sheet = value_workbook[selected_sheet]
    sheet_rows = formula_sheet.max_row
    sheet_columns = formula_sheet.max_column
    selected_sheet_label = next(section['label'] for section in sheet_sections if section['name'] == selected_sheet)
    monthly_info = month_sheet_by_name.get(selected_sheet)
    search_query = request.GET.get('q', '').strip()
    rows = []
    monthly_inventory_rows = []
    formula_count = 0
    nonempty_cell_count = 0
    received_item_count = 0
    issued_item_count = 0
    positive_balance_count = 0

    formula_rows = formula_sheet.iter_rows(
        min_row=1,
        max_row=formula_sheet.max_row,
        min_col=1,
        max_col=formula_sheet.max_column,
    )
    value_rows = value_sheet.iter_rows(
        min_row=1,
        max_row=value_sheet.max_row,
        min_col=1,
        max_col=value_sheet.max_column,
    )

    def workbook_rows():
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore', message='Data Validation extension is not supported and will be removed')
            yield from zip(formula_rows, value_rows)

    for excel_row, (formula_row, value_row) in enumerate(workbook_rows(), start=1):
        row_cells = []
        row_search_text = []
        row_has_content = False

        for formula_cell, value_cell in zip(formula_row, value_row):
            formula = formula_cell.value if isinstance(formula_cell.value, str) and formula_cell.value.startswith('=') else ''
            value = value_cell.value if formula and value_cell.value is not None else formula_cell.value
            if formula:
                formula_count += 1
                row_search_text.append(formula)
            if value is not None:
                row_has_content = True
                row_search_text.append(str(value))
                if isinstance(value, (datetime, date)):
                    display_value = value.strftime('%d %b %Y')
                else:
                    display_value = str(value)
                nonempty_cell_count += 1
            else:
                display_value = ''
            row_cells.append({
                'value': display_value,
                'formula': formula,
            })

        row_matches = not search_query or search_query.casefold() in ' '.join(row_search_text).casefold()
        if row_has_content and row_matches:
            rows.append({'number': excel_row, 'cells': row_cells})

        if monthly_info and 7 <= excel_row <= min(256, sheet_rows) and row_has_content and row_matches:
            monthly_values = [cell.value for cell in value_row]
            item_name = monthly_values[4] if len(monthly_values) > 4 else None
            if item_name:
                total_in = monthly_values[100] if len(monthly_values) > 100 else None
                total_out = monthly_values[101] if len(monthly_values) > 101 else None
                inventory = monthly_values[102] if len(monthly_values) > 102 else None
                closing_balance = monthly_values[105] if len(monthly_values) > 105 else None
                if isinstance(total_in, (int, float, Decimal)) and total_in > 0:
                    received_item_count += 1
                if isinstance(total_out, (int, float, Decimal)) and total_out > 0:
                    issued_item_count += 1
                if isinstance(closing_balance, (int, float, Decimal)) and closing_balance > 0:
                    positive_balance_count += 1
                monthly_inventory_rows.append({
                    'row_number': excel_row,
                    'meal': monthly_values[0],
                    'supplier': monthly_values[1],
                    'order_type': monthly_values[2],
                    'category': monthly_values[3],
                    'item': item_name,
                    'unit': monthly_values[5],
                    'received': total_in,
                    'issued': total_out,
                    'inventory': inventory,
                    'inventory_date': monthly_values[103] if len(monthly_values) > 103 else None,
                    'opening_balance': monthly_values[104] if len(monthly_values) > 104 else None,
                    'closing_balance': closing_balance,
                    'consumption': monthly_values[106] if len(monthly_values) > 106 else None,
                    'average_unit_price': monthly_values[108] if len(monthly_values) > 108 else None,
                })

    formula_workbook.close()
    value_workbook.close()

    page_obj = Paginator(rows, 12 if monthly_info else 35).get_page(request.GET.get('page'))
    context = {
        'workbook_name': workbook_name,
        'sheet_names': sheet_names,
        'sheet_sections': sheet_sections,
        'month_sheet_sections': month_sheet_sections,
        'selected_sheet': selected_sheet,
        'selected_sheet_label': selected_sheet_label,
        'monthly_info': monthly_info,
        'monthly_inventory_rows': monthly_inventory_rows,
        'received_item_count': received_item_count,
        'issued_item_count': issued_item_count,
        'positive_balance_count': positive_balance_count,
        'column_names': [get_column_letter(column) for column in range(1, sheet_columns + 1)],
        'page_obj': page_obj,
        'search_query': search_query,
        'formula_count': formula_count,
        'nonempty_cell_count': nonempty_cell_count,
        'sheet_rows': sheet_rows,
        'sheet_columns': sheet_columns,
    }
    return render(request, 'meal_requests/logistics/food_monitoring.html', context)


@login_required
def logistics_dashboard(request):
    """Logistics department dashboard focused on inventory management"""
    try:
        from reportlab.lib.pagesizes import letter, A4
        from reportlab.lib import colors as rl_colors
        from reportlab.lib.units import inch
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        REPORTLAB_AVAILABLE = True
    except ImportError:
        REPORTLAB_AVAILABLE = False

    # Date range for analytics
    today = timezone.localdate()
    month_start = today.replace(day=1)
    days_elapsed = (today - month_start).days + 1

    # Handle export requests
    export_format = request.GET.get('export')

    # ===== Inventory statistics =====
    category_filter = request.GET.get('category', '').strip()
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    all_items = InventoryItem.objects.select_related('category')
    if category_filter:
        all_items = all_items.filter(category_id=category_filter)
    total_items = all_items.count()
    low_stock_items = all_items.filter(
        current_stock__lte=F('minimum_stock'), current_stock__gt=0)
    low_stock_count = low_stock_items.count()
    out_of_stock_count = all_items.filter(current_stock__lte=0).count()
    healthy_stock_count = all_items.filter(current_stock__gt=F('minimum_stock')).count()

    # Total stock value (current_stock x unit price)
    stock_value_by_currency = {}
    for inventory_item in all_items:
        currency = inventory_item.price_currency or 'UGX'
        stock_value_by_currency[currency] = (
            stock_value_by_currency.get(currency, Decimal('0'))
            + (inventory_item.current_stock or Decimal('0'))
            * (inventory_item.price or Decimal('0'))
        )
    total_stock_value_display = ' · '.join(
        f'{currency} {value:,.0f}'
        for currency, value in sorted(stock_value_by_currency.items())
    ) or '0'

    # Selected period — drives every movement-based panel on the dashboard
    try:
        mu_month = int(request.GET.get('mu_month')) if request.GET.get('mu_month') else today.month
    except (ValueError, TypeError):
        mu_month = today.month
    try:
        mu_year = int(request.GET.get('mu_year')) if request.GET.get('mu_year') else today.year
    except (ValueError, TypeError):
        mu_year = today.year
    if not (1 <= mu_month <= 12):
        mu_month = today.month

    mu_start = date(mu_year, mu_month, 1)
    mu_end = date(mu_year, mu_month, calendar.monthrange(mu_year, mu_month)[1])
    mu_days = (mu_end - mu_start).days + 1
    # Cap at today when filtering the current month
    if mu_year == today.year and mu_month == today.month:
        mu_end = today
        mu_days = days_elapsed

    # Movements in the selected month
    month_movements = StockHistory.objects.filter(
        changed_at__date__gte=mu_start, changed_at__date__lte=mu_end)
    if category_filter:
        month_movements = month_movements.filter(
            inventory_item__category_id=category_filter)
    stock_in_count = month_movements.filter(action__in=['ADD', 'REQUISITION']).count()
    stock_out_count = month_movements.filter(action='DEDUCT').count()

    # Movement trend across the selected year; months after today stay
    # empty so the line stops at the current month.
    month_keys = [date(mu_year, m, 1) for m in range(1, 13)]
    chart_start = month_keys[0]
    movement_rows = (
        StockHistory.objects.filter(changed_at__date__gte=chart_start, changed_at__date__lte=today)
        .filter(inventory_item__category_id=category_filter) if category_filter
        else StockHistory.objects.filter(
            changed_at__date__gte=chart_start, changed_at__date__lte=today)
    ).annotate(month=TruncMonth('changed_at')).values('month', 'action').annotate(total=Count('id'))
    counts_by_month = {
        month: {'in': 0, 'out': 0, 'adjust': 0} for month in month_keys
    }
    for row in movement_rows:
        row_month = date(row['month'].year, row['month'].month, 1)
        if row_month not in counts_by_month:
            continue
        if row['action'] in ('ADD', 'REQUISITION'):
            counts_by_month[row_month]['in'] += row['total']
        elif row['action'] == 'DEDUCT':
            counts_by_month[row_month]['out'] += row['total']
        elif row['action'] == 'ADJUST':
            counts_by_month[row_month]['adjust'] += row['total']

    def _series(kind):
        return [
            counts_by_month[key][kind] if key <= month_start else None
            for key in month_keys
        ]

    movement_chart_data = {
        'labels': [key.strftime('%b') for key in month_keys],
        'stockIn': _series('in'),
        'stockOut': _series('out'),
        'adjustments': _series('adjust'),
    }

    # Distinct categories and suppliers
    categories_count = ItemCategory.objects.count()
    suppliers_count = Supplier.objects.count()

    # Most commonly used items in the selected month
    month_deductions = StockHistory.objects.filter(
        action='DEDUCT',
        changed_at__date__gte=mu_start,
        changed_at__date__lte=mu_end
    )
    if category_filter:
        month_deductions = month_deductions.filter(
            inventory_item__category_id=category_filter)
    month_deductions = month_deductions.values(
        'inventory_item__name', 'inventory_item__unit').annotate(
        total_used=Sum('quantity_changed'),
        usage_count=Count('id')
    ).order_by('-total_used')

    most_used_items = []
    for item in month_deductions[:8]:
        total_used = item['total_used'] or 0
        usage_count = item['usage_count'] or 0
        most_used_items.append({
            'name': item['inventory_item__name'],
            'unit': item['inventory_item__unit'],
            'total_used': total_used,
            'usage_count': usage_count,
            'avg_per_day': total_used / mu_days if mu_days > 0 else 0,
            'avg_per_event': total_used / usage_count if usage_count > 0 else 0,
        })

    # Recent stock movements in the selected month
    recent_movements = StockHistory.objects.select_related(
        'inventory_item', 'changed_by'
    ).filter(changed_at__date__gte=mu_start, changed_at__date__lte=mu_end)
    if category_filter:
        recent_movements = recent_movements.filter(
            inventory_item__category_id=category_filter)
    recent_movements = recent_movements.order_by('-changed_at')[:12]

    # Category breakdown (items and stock value per category)
    category_stats_raw = all_items.values('category__name').annotate(
        item_count=Count('id'),
        total_stock=Sum('current_stock')
    ).order_by('-item_count')

    category_breakdown = []
    for cat in category_stats_raw:
        cat_items = all_items.filter(category__name=cat['category__name'])
        cat_value = sum((i.current_stock or 0) * (i.price or 0) for i in cat_items)
        category_breakdown.append({
            'name': cat['category__name'] or 'Uncategorized',
            'item_count': cat['item_count'],
            'total_stock': cat['total_stock'] or 0,
            'value': cat_value,
        })

    low_stock_items_list = list(low_stock_items)
    category_chart_data = {
        'labels': [row['name'] for row in category_breakdown],
        'values': [row['item_count'] for row in category_breakdown],
    }

    context = {
        'today': today,
        'month_start': month_start,
        'total_items': total_items,
        'low_stock_count': low_stock_count,
        'out_of_stock_count': out_of_stock_count,
        'healthy_stock_count': healthy_stock_count,
        'total_stock_value': sum(stock_value_by_currency.values(), Decimal('0')),
        'total_stock_value_display': total_stock_value_display,
        'stock_in_count': stock_in_count,
        'stock_out_count': stock_out_count,
        'categories_count': categories_count,
        'suppliers_count': suppliers_count,
        'most_used_items': most_used_items,
        'mu_month': mu_month,
        'mu_year': mu_year,
        'mu_label': calendar.month_name[mu_month] + ' ' + str(mu_year),
        'mu_years': list(range(today.year - 5, today.year + 1)),
        'months': [calendar.month_name[m] for m in range(1, 13)],
        'recent_movements': recent_movements,
        'category_breakdown': category_breakdown,
        'categories': categories,
        'selected_category': category_filter,
        'low_stock_items': low_stock_items_list,
        'movement_chart_data': movement_chart_data,
        'category_chart_data': category_chart_data,
        'stock_status_chart_data': {
            'healthy': healthy_stock_count,
            'low': low_stock_count,
            'out': out_of_stock_count,
        },
    }
    return render(request, 'meal_requests/logistics/dashboard.html', context)


@login_required
def generate_report(request):
    """Generate comprehensive reports with date range"""
    from collections import defaultdict
    from django.template.defaultfilters import floatformat
    
    # Get date parameters
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    
    context = {}
    
    if start_date_str and end_date_str:
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        
        # Get requests for the period
        requests = MealRequest.objects.filter(
            date__gte=start_date,
            date__lte=end_date
        ).exclude(status='DRAFT').select_related('ward', 'department')
        
        total_requests = requests.count()
        
        # Calculate total meals
        total_meals = 0
        for req in requests:
            for item in req.items.all():
                total_meals += item.get_total_quantity()
        
        # Calculate total snacks
        total_snacks = 0
        for req in requests:
            for snack in req.snacks.all():
                total_snacks += snack.quantity
        
        # Calculate days in period
        days_in_period = (end_date - start_date).days + 1
        avg_per_day = total_requests / days_in_period if days_in_period > 0 else 0
        
        # Trend data (daily)
        trend_data = defaultdict(int)
        current_date = start_date
        while current_date <= end_date:
            trend_data[current_date.strftime('%Y-%m-%d')] = 0
            current_date += timedelta(days=1)
        
        for req in requests:
            date_key = req.date.strftime('%Y-%m-%d')
            if date_key in trend_data:
                trend_data[date_key] += 1
        
        trend_labels = list(trend_data.keys())
        trend_values = list(trend_data.values())
        
        # Status breakdown
        status_data = requests.values('status').annotate(count=Count('id'))
        status_colors = {
            'SUBMITTED': '#FFC107',
            'CONFIRMED': '#2196F3',
            'FINALIZED': '#9C27B0',
            'COMPLETED': '#4CAF50',
            'CANCELLED': '#F44336'
        }
        status_breakdown = []
        status_labels = []
        status_values = []
        status_color_list = []
        
        for stat in status_data:
            label = dict(MealRequest.STATUS_CHOICES).get(stat['status'], stat['status'])
            color = status_colors.get(stat['status'], '#999')
            status_breakdown.append({
                'label': label,
                'value': stat['count'],
                'color': color
            })
            status_labels.append(label)
            status_values.append(stat['count'])
            status_color_list.append(color)
        
        # Meal period distribution
        meal_period_data = defaultdict(int)
        for req in requests:
            for item in req.items.all():
                meal_period_data[item.meal_period] += 1
        
        # Get meal period labels from database
        from meal_requests.models import MealType, MealCategory
        meal_period_labels = []
        for k in meal_period_data.keys():
            try:
                meal_type = MealType.objects.get(category__code=k)
                meal_period_labels.append(meal_type.name)
            except MealType.DoesNotExist:
                meal_period_labels.append(k)  # Fallback to the key
        meal_period_values = list(meal_period_data.values())
        
        # Diet type analysis
        diet_data = defaultdict(int)
        for req in requests:
            for item in req.items.all():
                diet_data['Normal'] += item.normal_diet_qty or 0
                diet_data['Smatched'] += item.low_diet_qty or 0
                diet_data['Light'] += item.high_diet_qty or 0
                diet_data['Liquid'] += item.liquid_diet_qty or 0
                diet_data['Children 4+'] += item.children_4_plus_qty or 0
                diet_data['Children 2-4'] += item.children_2_4_qty or 0
                diet_data['Relatives'] += item.relatives_qty or 0
        
        diet_type_labels = list(diet_data.keys())
        diet_type_values = list(diet_data.values())
        
        # Department breakdown
        dept_data = requests.values('department__name').annotate(count=Count('id')).order_by('-count')
        dept_labels = [d['department__name'] or 'Unknown' for d in dept_data]
        dept_values = [d['count'] for d in dept_data]
        
        # Ward breakdown
        ward_data = requests.values('ward__name').annotate(count=Count('id')).order_by('-count')
        ward_labels = [w['ward__name'] or 'Unknown' for w in ward_data]
        ward_values = [w['count'] for w in ward_data]
        
        context.update({
            'start_date': start_date_str,
            'end_date': end_date_str,
            'report_data': {
                'total_requests': total_requests,
                'total_meals': total_meals,
                'total_snacks': total_snacks,
                'days_in_period': days_in_period,
                'avg_per_day': avg_per_day,
                'period_label': f"{start_date.strftime('%b %d')} - {end_date.strftime('%b %d, %Y')}",
                'status_breakdown': status_breakdown,
                'chart_json': {
                    'trend_labels': trend_labels,
                    'trend_data': trend_values,
                    'status_labels': status_labels,
                    'status_data': status_values,
                    'status_colors': status_color_list,
                    'meal_period_labels': meal_period_labels,
                    'meal_period_data': meal_period_values,
                    'diet_type_labels': diet_type_labels,
                    'diet_type_data': diet_type_values,
                    'dept_labels': dept_labels,
                    'dept_data': dept_values,
                    'ward_labels': ward_labels,
                    'ward_data': ward_values,
                    'total_requests': total_requests,
                    'total_meals': total_meals,
                    'total_snacks': total_snacks,
                    'avg_per_day': floatformat(avg_per_day, 0),
                },
            }
        })
    else:
        # Default to current month
        today = datetime.now().date()
        context['start_date'] = today.replace(day=1).strftime('%Y-%m-%d')
        context['end_date'] = today.strftime('%Y-%m-%d')
    
    # Add years for the monthly Excel report
    current_year = datetime.now().year
    context['years'] = [current_year - 2, current_year - 1, current_year, current_year + 1]
    
    return render(request, 'meal_requests/logistics/generate_report.html', context)


@login_required
def generate_report_ajax(request):
    """AJAX endpoint to return statistics data for date range"""
    import json
    from collections import defaultdict
    import traceback

    try:
        start_date_str = request.POST.get('start_date')
        end_date_str = request.POST.get('end_date')

        if not start_date_str or not end_date_str:
            return JsonResponse({'error': 'Missing date parameters'}, status=400)

        start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()

        # Get requests for the period
        requests = MealRequest.objects.filter(
            date__gte=start_date,
            date__lte=end_date
        ).exclude(status='DRAFT').select_related('ward', 'department')

        total_requests = requests.count()

        # Calculate total meals
        total_meals = 0
        for req in requests:
            for item in req.items.all():
                total_meals += item.get_total_quantity()

        # Calculate total snacks
        total_snacks = 0
        for req in requests:
            for snack in req.snacks.all():
                total_snacks += snack.quantity

        # Calculate days in period
        days_in_period = (end_date - start_date).days + 1
        avg_per_day = total_requests / days_in_period if days_in_period > 0 else 0
        period_label = f"{days_in_period} days"

        # Trend data (daily)
        trend_data = defaultdict(int)
        current_date = start_date
        while current_date <= end_date:
            trend_data[current_date.strftime('%Y-%m-%d')] = 0
            current_date += timedelta(days=1)

        for req in requests:
            date_key = req.date.strftime('%Y-%m-%d')
            if date_key in trend_data:
                trend_data[date_key] += 1

        trend_labels = list(trend_data.keys())
        trend_values = list(trend_data.values())

        # Status breakdown
        status_data = requests.values('status').annotate(count=Count('id'))
        status_colors = {
            'SUBMITTED': '#FFC107',
            'CONFIRMED': '#2196F3',
            'FINALIZED': '#9C27B0',
            'COMPLETED': '#4CAF50',
            'CANCELLED': '#F44336'
        }
        status_breakdown = []
        status_labels = []
        status_values = []
        status_color_list = []

        for stat in status_data:
            label = dict(MealRequest.STATUS_CHOICES).get(stat['status'], stat['status'])
            color = status_colors.get(stat['status'], '#999')
            status_breakdown.append({
                'label': label,
                'value': stat['count'],
                'color': color
            })
            status_labels.append(label)
            status_values.append(stat['count'])
            status_color_list.append(color)

        # Meal period distribution
        meal_period_data = defaultdict(int)
        for req in requests:
            for item in req.items.all():
                if item.meal_type:
                    meal_period_data[item.meal_type.name] += item.get_total_quantity()

        meal_period_labels = list(meal_period_data.keys())
        meal_period_values = list(meal_period_data.values())

        # Diet type analysis
        diet_type_data = defaultdict(int)
        for req in requests:
            for item in req.items.all():
                if item.diet_type:
                    diet_type_data[item.diet_type.name] += item.get_total_quantity()

        diet_type_labels = list(diet_type_data.keys())
        diet_type_values = list(diet_type_data.values())

        # Department breakdown
        dept_data = defaultdict(int)
        for req in requests:
            if req.department:
                dept_data[req.department.name] += 1

        dept_labels = list(dept_data.keys())
        dept_values = list(dept_data.values())

        # Ward breakdown
        ward_data = defaultdict(int)
        for req in requests:
            if req.ward:
                ward_data[req.ward.name] += 1

        ward_labels = list(ward_data.keys())
        ward_values = list(ward_data.values())

        return JsonResponse({
            'total_requests': total_requests,
            'total_meals': total_meals,
            'total_snacks': total_snacks,
            'avg_per_day': avg_per_day,
            'period_label': period_label,
            'days_in_period': days_in_period,
            'trend_labels': trend_labels,
            'trend_data': trend_values,
            'status_labels': status_labels,
            'status_data': status_values,
            'status_colors': status_color_list,
            'meal_period_labels': meal_period_labels,
            'meal_period_data': meal_period_values,
            'diet_type_labels': diet_type_labels,
            'diet_type_data': diet_type_values,
            'dept_labels': dept_labels,
            'dept_data': dept_values,
            'ward_labels': ward_labels,
            'ward_data': ward_values,
        })
    except Exception as e:
        print(f"Error in generate_report_ajax: {str(e)}")
        print(traceback.format_exc())
        return JsonResponse({'error': str(e)}, status=500)


@login_required
def logistics_view_request(request, request_id):
    """View detailed meal request information for logistics"""
    meal_request = get_object_or_404(MealRequest, id=request_id)
    
    # Ensure minimum 5 items for tables
    items_list = list(meal_request.items.all())
    snacks_list = list(meal_request.snacks.all())
    
    context = {
        'meal_request': meal_request,
        'items': items_list,
        'snacks': snacks_list,
    }
    # Render using the kitchen layout so logistics page matches kitchen request layout
    # Include a KitchenConfirmationForm instance in case the kitchen template expects it
    context['form'] = KitchenConfirmationForm()
    return render(request, 'meal_requests/kitchen/view_request.html', context)


@login_required
def create_meal_request_ajax(request):
    """AJAX endpoint to create quick meal request from modal"""
    if request.method == 'POST':
        form = MealRequestForm(request.POST)
        meal_request = form.instance
        item_formset = MealRequestItemFormSet(request.POST, instance=meal_request, prefix='items')
        snack_formset = SnackRequestFormSet(request.POST, instance=meal_request, prefix='snacks')
        special_request_formset = SpecialRequestFormSet(request.POST, instance=meal_request, prefix='special_requests')

        if form.is_valid() and item_formset.is_valid() and snack_formset.is_valid() and special_request_formset.is_valid():
            meal_request = form.save(commit=False)
            meal_request.requested_by = request.user

            if request.POST.get('submit') is not None:
                meal_request.status = 'SUBMITTED'
                meal_request.submitted_at = timezone.now()
            else:
                meal_request.status = 'DRAFT'

            meal_request.save()

            # Save meal items — skip forms with no meal_type selected
            for form in item_formset:
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    if not form.cleaned_data.get('meal_type'):
                        form.cleaned_data['DELETE'] = True
            item_formset.instance = meal_request
            item_formset.save()

            # Save snack requests — skip forms with no snack_type selected
            for form in snack_formset:
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    if not form.cleaned_data.get('snack_type'):
                        form.cleaned_data['DELETE'] = True
            snack_formset.instance = meal_request
            snack_formset.save()

            # Save special requests — skip forms with no request_type selected
            for form in special_request_formset:
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    if not form.cleaned_data.get('request_type'):
                        form.cleaned_data['DELETE'] = True
            special_request_formset.instance = meal_request
            special_request_formset.save()

            first_special = None
            for special_form in special_request_formset.cleaned_data:
                if special_form and not special_form.get('DELETE', False):
                    first_special = special_form
                    break
            if first_special:
                meal_request.special_requests_type = first_special.get('request_type', '')
                meal_request.special_requests_number = first_special.get('quantity', 0) or 0
            else:
                meal_request.special_requests_type = ''
                meal_request.special_requests_number = 0
            meal_request.save(update_fields=['special_requests_type', 'special_requests_number'])

            message = f'Request {meal_request.request_number} '
            if meal_request.status == 'SUBMITTED':
                message += 'submitted successfully!'
                _notify_meal_request_submitted(meal_request)
            else:
                message += 'saved as draft.'

            return JsonResponse({
                'success': True,
                'message': message,
                'request_id': meal_request.id
            })

        errors = {}
        if form.errors:
            errors['form'] = form.errors
        if item_formset.errors:
            errors['items'] = item_formset.errors
        if snack_formset.errors:
            errors['snacks'] = snack_formset.errors
        if special_request_formset.errors:
            errors['special_requests'] = special_request_formset.errors

        return JsonResponse({
            'success': False,
            'message': 'Please correct the errors in the form.',
            'errors': errors
        }, status=400)

    return JsonResponse({'success': False, 'message': 'Invalid request'}, status=400)


@login_required
def logistics_all_requests(request):
    """View all meal requests with filtering for logistics"""
    from datetime import datetime
    
    # Get filter parameters
    status = request.GET.get('status')
    month = request.GET.get('month')
    year = request.GET.get('year')
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    ward = request.GET.get('ward')
    department = request.GET.get('department')
    search = request.GET.get('search')
    
    # Base queryset
    meal_requests = MealRequest.objects.all().select_related(
        'ward', 'department', 'requested_by'
    ).order_by('-submitted_at')
    
    # Apply filters
    if status:
        meal_requests = meal_requests.filter(status=status)
    
    if month:
        meal_requests = meal_requests.filter(date__month=month)
    
    if year:
        meal_requests = meal_requests.filter(date__year=year)
    
    if date_from:
        meal_requests = meal_requests.filter(date__gte=date_from)
    
    if date_to:
        meal_requests = meal_requests.filter(date__lte=date_to)
    
    if ward:
        meal_requests = meal_requests.filter(ward_id=ward)
    
    if department:
        meal_requests = meal_requests.filter(department_id=department)
    
    if search:
        meal_requests = meal_requests.filter(
            Q(request_number__icontains=search) |
            Q(nurse_name__icontains=search) |
            Q(notes__icontains=search)
        )
    
    # Get all wards and departments for filter dropdowns
    wards = Ward.objects.all().order_by('name')
    departments = Department.objects.all().order_by('name')
    
    # Generate year range (last 5 years + current year + next year)
    current_year = datetime.now().year
    years = range(current_year - 5, current_year + 2)
    
    # Ensure minimum 5 items for tables
    meal_requests_list = list(meal_requests)
    
    context = {
        'meal_requests': meal_requests_list,
        'wards': wards,
        'departments': departments,
        'years': years,
    }
    return render(request, 'meal_requests/logistics/all_requests.html', context)


@login_required
def generate_report_excel(request):
    """Generate Excel report with horizontal month layout"""
    # Import our horizontal layout function
    from .excel_reports import download_meal_count_report
    return download_meal_count_report(request)


@login_required
def logistics_download_reports(request):
    """Generate and download Excel report matching the yearly report format for a single month/period"""
    from .excel_reports import download_single_month_report
    return download_single_month_report(request)


@login_required
@permission_required(Permission.GENERATE_REPORTS)
def meal_count_adjustment(request):
    """Load or save the logistics-recorded daily meal counts for a day.

    GET  ?date=YYYY-MM-DD  -> the totals currently shown on the report sheet
         for every meal category (ward-request counts plus any stored
         adjustment), so the popup edits the figures the user actually sees.
    POST JSON {date, notes, rows: [{category_id, patient_qty, copatient_qty,
         staff_qty, donor_qty, other_qty}]}
         The submitted values are the desired final totals; the difference
         against the current ward-request counts is stored as the adjustment
         (which may therefore be negative). All rows for the day are saved in
         a single transaction.
    """
    from django.db import transaction
    from .models import (
        DailyMealCountAdjustment, MealCategory, get_daily_ward_meal_counts,
    )

    if request.method == 'POST':
        try:
            payload = json.loads(request.body or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'success': False, 'error': 'Malformed request payload.'})

        date_value = _parse_report_date(payload.get('date'))
        if not date_value:
            return JsonResponse({'success': False, 'error': 'A valid date is required.'})

        rows = payload.get('rows') or []
        if not rows:
            return JsonResponse({'success': False, 'error': 'There is nothing to save.'})

        notes = payload.get('notes', '') or ''

        def _to_int(raw, label):
            if raw in (None, ''):
                return 0
            try:
                value = int(float(raw))
            except (TypeError, ValueError):
                raise ValueError(f'{label} must be a whole number.')
            if value < 0:
                raise ValueError(f'{label} cannot be negative.')
            return value

        valid_categories = dict(
            MealCategory.objects.filter(is_active=True).values_list('id', 'code')
        )

        cleaned = []
        try:
            for row in rows:
                category_id = row.get('category_id')
                try:
                    category_id = int(category_id)
                except (TypeError, ValueError):
                    return JsonResponse({'success': False, 'error': 'Unknown meal category.'})
                if category_id not in valid_categories:
                    return JsonResponse({'success': False, 'error': 'Unknown meal category.'})
                cleaned.append({
                    'category_id': category_id,
                    'patient_qty': _to_int(row.get('patient_qty'), 'Patient'),
                    'copatient_qty': _to_int(row.get('copatient_qty'), 'Relative'),
                    'staff_qty': _to_int(row.get('staff_qty'), 'Staff'),
                    'donor_qty': _to_int(row.get('donor_qty'), 'Donor'),
                    'other_qty': _to_int(row.get('other_qty'), 'Other'),
                })
        except ValueError as exc:
            return JsonResponse({'success': False, 'error': str(exc)})

        # The form submits the desired final totals (what should appear on the
        # sheet). The stored adjustment is the difference against the counts
        # already recorded on ward requests, so it can be negative.
        ward_counts = get_daily_ward_meal_counts(date_value)

        # Save every category for the day in one transaction so that concurrent
        # requests cannot collide on the database.
        with transaction.atomic():
            for row in cleaned:
                base = ward_counts.get(
                    (valid_categories.get(row['category_id']) or '').upper(), {}
                )
                DailyMealCountAdjustment.objects.update_or_create(
                    date=date_value,
                    meal_category_id=row['category_id'],
                    defaults={
                        'patient_qty': row['patient_qty'] - base.get('patient', 0),
                        'copatient_qty': row['copatient_qty'] - base.get('copatient', 0),
                        'staff_qty': row['staff_qty'] - base.get('staff', 0),
                        'donor_qty': row['donor_qty'] - base.get('donor', 0),
                        'other_qty': row['other_qty'] - base.get('other', 0),
                        'notes': notes,
                        'updated_by': request.user,
                    },
                )

        return JsonResponse({
            'success': True,
            'date': date_value.strftime('%Y-%m-%d'),
            'saved': len(cleaned),
        })

    date_value = _parse_report_date(request.GET.get('date'))
    if not date_value:
        return JsonResponse({'success': False, 'error': 'A valid date is required.'})

    stored = {
        adjustment.meal_category_id: adjustment
        for adjustment in DailyMealCountAdjustment.objects.filter(date=date_value)
    }
    ward_counts = get_daily_ward_meal_counts(date_value)

    # Only categories that have an active meal type appear as rows in the report,
    # so those are the only ones worth recording counts against.
    reportable_categories = MealCategory.objects.filter(
        is_active=True, meal_types__is_active=True
    ).distinct().order_by('code').prefetch_related('meal_types')

    categories = []
    for category in reportable_categories:
        adjustment = stored.get(category.id)
        base = ward_counts.get((category.code or '').upper(), {})

        def _total(field):
            # What the sheet currently shows: ward requests + stored adjustment
            return base.get(field, 0) + (getattr(adjustment, f'{field}_qty') if adjustment else 0)

        row_labels = ', '.join(
            meal_type.name for meal_type in category.meal_types.all() if meal_type.is_active
        )
        categories.append({
            'id': category.id,
            'name': row_labels or category.name,
            'code': category.code,
            'patient_qty': _total('patient'),
            'copatient_qty': _total('copatient'),
            'staff_qty': _total('staff'),
            'donor_qty': _total('donor'),
            'other_qty': _total('other'),
            'notes': adjustment.notes if adjustment else '',
        })

    return JsonResponse({
        'success': True,
        'date': date_value.strftime('%Y-%m-%d'),
        'categories': categories,
    })


@login_required
def meal_report_sheet(request):
    """Display meal requests in Excel-like sheet format with summary and daily breakdown"""
    from datetime import datetime, timedelta
    from .models import MealRequest, MealRequestItem, MealCategory
    from django.db.models import Sum, Prefetch
    
    # Get view type and date parameters
    view_type = request.GET.get('view', 'current_month')
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    
    today = datetime.now().date()
    
    if start_date_str and end_date_str:
        # Custom date range
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        view_type = 'custom'
    elif view_type == 'last_month':
        # Last month
        if today.month == 1:
            start_date = today.replace(year=today.year - 1, month=12, day=1)
            end_date = today.replace(year=today.year - 1, month=12, day=31)
        else:
            start_date = today.replace(month=today.month - 1, day=1)
            # Get last day of previous month
            if today.month == 3:
                end_date = today.replace(month=2, day=28)
                # Handle leap year
                if (today.year % 4 == 0 and today.year % 100 != 0) or (today.year % 400 == 0):
                    end_date = today.replace(month=2, day=29)
            elif today.month in [5, 7, 10, 12]:
                end_date = today.replace(month=today.month - 1, day=30)
            else:
                end_date = today.replace(month=today.month - 1, day=31)
    elif view_type == 'year':
        # Full year view
        year = int(request.GET.get('year', today.year))
        start_date = datetime(year, 1, 1).date()
        end_date = datetime(year, 12, 31).date()
    else:
        # Default to current month
        view_type = 'current_month'
        start_date = today.replace(day=1)
        end_date = today
    
    # Check for Excel export
    if request.GET.get('export') == 'excel':
        # If the user requests the full year view, use the dedicated yearly report generator
        if view_type == 'year':
            from .excel_reports import download_meal_count_report
            return download_meal_count_report(request)
        from .excel_reports import download_single_month_report
        return download_single_month_report(request)
    
    # Get meal categories for mapping
    meal_categories = MealCategory.objects.filter(is_active=True)
    
    # Build name_to_code mapping - maps category NAME to category CODE
    name_to_code = {}
    for cat in meal_categories:
        # Map both the original name and uppercase version
        name_to_code[cat.name] = cat.code
        name_to_code[cat.name.upper()] = cat.code.upper()
    
    # Define meal types with their weights
    meal_types = []
    for cat in meal_categories.order_by('name'):
        weight = 0.5 if 'SNACK' in cat.code.upper() else 1.0
        meal_types.append((cat.name, cat.code.upper(), weight))
    
    if not meal_types:
        # Fallback meal types if no categories defined
        meal_types = [
            ('BREAKFAST', 'BREAKFAST', 0.5),
            ('LUNCH', 'LUNCH', 1.0),
            ('DINNER', 'DINNER', 1.0),
            ('SNACK', 'SNACK', 0.5),
            ('SPECIAL', 'SPECIAL', 1.0),
        ]
        # Also build name_to_code mapping for fallback
        name_to_code = {code: code for _, code, _ in meal_types}
        # Also add uppercase versions
        name_to_code.update({code.upper(): code.upper() for _, code, _ in meal_types})
    
    # Get meal requests for the period
    meal_requests = MealRequest.objects.filter(
        date__gte=start_date,
        date__lte=end_date,
        status__in=['CONFIRMED', 'FINALIZED', 'COMPLETED', 'DELIVERED', 'SUBMITTED']
    ).prefetch_related('items', 'items__meal_type', 'items__meal_type__category')
    
    # Initialize summary data structure
    summary_data = {}
    for display, code, weight in meal_types:
        # Use the original display name (from database) as key
        summary_data[display] = {
            'meal_num': 0,
            'patient': 0,
            'copatient': 0,
            'staff': 0,
            'donor': 0,
            'other': 0,
            'tot_ponderato': 0,
            'weight': weight
        }
    
    # Initialize daily data
    daily_data_dict = {}
    current = start_date
    while current <= end_date:
        daily_data_dict[current] = {}
        for display, code, weight in meal_types:
            daily_data_dict[current][code] = {
                'meal_type': display,
                'meal_num': 0,
                'patient': 0,
                'copatient': 0,
                'staff': 0,
                'donor': 0,
                'other': 0,
                'tot_ponderato': 0,
                'weight': weight
            }
        current += timedelta(days=1)
    
    # Aggregate data
    for meal_request in meal_requests:
        req_date = meal_request.date
        seen_categories = set()
        for item in meal_request.items.all():
            raw_period = item.meal_period
            
            # If no meal period, skip this item entirely as we can't categorize it
            if not raw_period:
                continue
            
            # Map period to code
            meal_code = name_to_code.get(raw_period.upper(), raw_period.upper())
            
            # Calculate quantities (match kitchen criteria)
            # Use cross-tab-aware helpers with legacy fallback
            patient_qty = (
                (item.normal_diet_qty or 0)
                + (item.low_diet_qty or 0)
                + (item.high_diet_qty or 0)
                + (item.liquid_diet_qty or 0)
                + item.child4_total()
                + item.child24_total()
            )
            copatient_qty = item.relatives_total()
            staff_qty = item.staff_qty or 0
            donor_qty = item.donor_qty or 0
            other_qty = item.other_qty or 0

            # Only count staff/donor/other once per meal category per request
            # (multiple items in the same category share the same staff/donor/other values)
            category_seen = meal_code in seen_categories
            sdo_qty = 0 if category_seen else (staff_qty + donor_qty + other_qty)
            total_qty = patient_qty + copatient_qty + sdo_qty
            seen_categories.add(meal_code)
            
            # If total qty is 0, skip this item (no one being served)
            if total_qty == 0 and category_seen:
                continue
            
            # Find the meal type display name and weight by matching the code
            # raw_period is the category name, use it to find matching entry in meal_types
            meal_display = raw_period  # Start with the raw period name
            weight = 1.0
            found = False
            
            for display, code, w in meal_types:
                if code == meal_code:
                    meal_display = display  # Use the exact display name from meal_types
                    weight = w
                    found = True
                    break
            
            # Update summary - only if meal_display exists in our data structure
            # If not found in meal_types, the item's meal category doesn't match any in summary_data
            if meal_display in summary_data:
                summary_data[meal_display]['patient'] += patient_qty
                summary_data[meal_display]['copatient'] += copatient_qty
                if not category_seen:
                    summary_data[meal_display]['staff'] += staff_qty
                    summary_data[meal_display]['donor'] += donor_qty
                    summary_data[meal_display]['other'] += other_qty
                summary_data[meal_display]['meal_num'] += total_qty
                summary_data[meal_display]['tot_ponderato'] += total_qty / 2
            
            # Update daily data
            if req_date in daily_data_dict and meal_code in daily_data_dict[req_date]:
                daily_data_dict[req_date][meal_code]['patient'] += patient_qty
                daily_data_dict[req_date][meal_code]['copatient'] += copatient_qty
                if not category_seen:
                    daily_data_dict[req_date][meal_code]['staff'] += staff_qty
                    daily_data_dict[req_date][meal_code]['donor'] += donor_qty
                    daily_data_dict[req_date][meal_code]['other'] += other_qty
                daily_data_dict[req_date][meal_code]['meal_num'] += total_qty
                daily_data_dict[req_date][meal_code]['tot_ponderato'] += total_qty / 2
    
    # Apply logistics-recorded daily meal counts for each day
    from .models import get_meal_count_adjustments
    adjustments = get_meal_count_adjustments(start_date, end_date)
    code_to_display = {code: display for display, code, _ in meal_types}
    for (adj_date, adj_code), extra in adjustments.items():
        if adj_date not in daily_data_dict or adj_code not in daily_data_dict[adj_date]:
            continue
        extra_total = extra['patient'] + extra['copatient'] + extra['staff'] + extra['donor'] + extra['other']
        day_entry = daily_data_dict[adj_date][adj_code]
        day_entry['patient'] += extra['patient']
        day_entry['copatient'] += extra['copatient']
        day_entry['staff'] += extra['staff']
        day_entry['donor'] += extra['donor']
        day_entry['other'] += extra['other']
        day_entry['meal_num'] += extra_total
        day_entry['tot_ponderato'] += extra_total / 2

        display_name = code_to_display.get(adj_code)
        if display_name in summary_data:
            summary_data[display_name]['patient'] += extra['patient']
            summary_data[display_name]['copatient'] += extra['copatient']
            summary_data[display_name]['staff'] += extra['staff']
            summary_data[display_name]['donor'] += extra['donor']
            summary_data[display_name]['other'] += extra['other']
            summary_data[display_name]['meal_num'] += extra_total
            summary_data[display_name]['tot_ponderato'] += extra_total / 2

    # Calculate totals for summary
    total_meal_num = sum(d['meal_num'] for d in summary_data.values())
    total_patient = sum(d['patient'] for d in summary_data.values())
    total_copatient = sum(d['copatient'] for d in summary_data.values())
    total_staff = sum(d['staff'] for d in summary_data.values())
    total_donor = sum(d['donor'] for d in summary_data.values())
    total_other = sum(d['other'] for d in summary_data.values())
    total_ponderato = sum(d['tot_ponderato'] for d in summary_data.values())
    
    summary_data['TOTAL'] = {
        'meal_num': total_meal_num,
        'patient': total_patient,
        'copatient': total_copatient,
        'staff': total_staff,
        'donor': total_donor,
        'other': total_other,
        'tot_ponderato': total_ponderato
    }
    
    # Prepare daily data for template
    daily_data_list = []
    current = start_date
    while current <= end_date:
        day_meals = []
        for display, code, weight in meal_types:
            data = daily_data_dict[current][code]
            day_meals.append({
                'meal_type': display,
                'meal_num': data['meal_num'],
                'patient': data['patient'],
                'copatient': data['copatient'],
                'staff': data['staff'],
                'donor': data['donor'],
                'other': data['other'],
                'tot_ponderato': data['tot_ponderato']
            })
        daily_data_list.append({
            'date': current,
            'meals': day_meals
        })
        current += timedelta(days=1)
    
    context = {
        'start_date': start_date,
        'end_date': end_date,
        'month_name': start_date.strftime('%B %Y'),
        'summary_data': summary_data,
        'daily_data': daily_data_list,
        'view_type': view_type,
    }
    
    # Handle year view - generate data for all 12 months
    if view_type == 'year':
        from calendar import month_name
        year = start_date.year
        yearly_data = []
        
        for month_num in range(1, 13):
            month_start = datetime(year, month_num, 1).date()
            # Get last day of month
            if month_num == 12:
                month_end = datetime(year + 1, 1, 1).date() - timedelta(days=1)
            else:
                month_end = datetime(year, month_num + 1, 1).date() - timedelta(days=1)
            
            # Get requests for this month
            period_requests = MealRequest.objects.filter(
                date__gte=month_start,
                date__lte=month_end,
                status__in=['CONFIRMED', 'FINALIZED', 'COMPLETED', 'DELIVERED', 'SUBMITTED']
            ).prefetch_related('items', 'items__meal_type', 'items__meal_type__category')
            
            # Initialize month summary data
            month_summary = {}
            for display, code, weight in meal_types:
                month_summary[display] = {
                    'meal_num': 0,
                    'patient': 0,
                    'copatient': 0,
                    'staff': 0,
                    'donor': 0,
                    'other': 0,
                    'tot_ponderato': 0,
                    'weight': weight
                }

            month_daily_dict = {}
            current_day = month_start
            while current_day <= month_end:
                month_daily_dict[current_day] = {
                    'meal_num': 0,
                    'patient': 0,
                    'copatient': 0,
                    'staff': 0,
                    'donor': 0,
                    'other': 0,
                    'tot_ponderato': 0,
                }
                current_day += timedelta(days=1)
            
            # Aggregate data for this month
            for m_request in period_requests:
                seen_categories = set()
                for item in m_request.items.all():
                    raw_period = item.meal_period
                    if not raw_period:
                        continue
                    
                    meal_code = name_to_code.get(raw_period.upper(), raw_period.upper())
                    # Calculate quantities using all patient diet counts plus children
                    patient_qty = (
                        (item.normal_diet_qty or 0)
                        + (item.low_diet_qty or 0)
                        + (item.high_diet_qty or 0)
                        + (item.liquid_diet_qty or 0)
                        + item.child4_total()
                        + item.child24_total()
                    )
                    copatient_qty = item.relatives_total()
                    staff_qty = item.staff_qty or 0
                    donor_qty = item.donor_qty or 0
                    other_qty = item.other_qty or 0

                    # Only count staff/donor/other once per meal category per request
                    category_seen = meal_code in seen_categories
                    sdo_qty = 0 if category_seen else (staff_qty + donor_qty + other_qty)
                    total_qty = patient_qty + copatient_qty + sdo_qty
                    seen_categories.add(meal_code)
                    
                    # Skip items with 0 total quantity
                    if total_qty == 0 and category_seen:
                        continue
                    
                    # Find meal type display name and weight
                    meal_display = raw_period  # Use the raw period name
                    weight = 1.0
                    for display, code, w in meal_types:
                        if code == meal_code:
                            meal_display = display  # Use the exact display name from meal_types
                            weight = w
                            break
                    
                    if meal_display in month_summary:
                        month_summary[meal_display]['patient'] += patient_qty
                        month_summary[meal_display]['copatient'] += copatient_qty
                        if not category_seen:
                            month_summary[meal_display]['staff'] += staff_qty
                            month_summary[meal_display]['donor'] += donor_qty
                            month_summary[meal_display]['other'] += other_qty
                        month_summary[meal_display]['meal_num'] += total_qty
                        month_summary[meal_display]['tot_ponderato'] += total_qty / 2

                    if m_request.date in month_daily_dict:
                        month_daily_dict[m_request.date]['patient'] += patient_qty
                        month_daily_dict[m_request.date]['copatient'] += copatient_qty
                        if not category_seen:
                            month_daily_dict[m_request.date]['staff'] += staff_qty
                            month_daily_dict[m_request.date]['donor'] += donor_qty
                            month_daily_dict[m_request.date]['other'] += other_qty
                        month_daily_dict[m_request.date]['meal_num'] += total_qty
                        month_daily_dict[m_request.date]['tot_ponderato'] += total_qty / 2

            month_adjustments = get_meal_count_adjustments(month_start, month_end)
            for (adj_date, adj_code), extra in month_adjustments.items():
                extra_total = extra['patient'] + extra['copatient'] + extra['staff'] + extra['donor'] + extra['other']
                if adj_date in month_daily_dict:
                    month_daily_dict[adj_date]['patient'] += extra['patient']
                    month_daily_dict[adj_date]['copatient'] += extra['copatient']
                    month_daily_dict[adj_date]['staff'] += extra['staff']
                    month_daily_dict[adj_date]['donor'] += extra['donor']
                    month_daily_dict[adj_date]['other'] += extra['other']
                    month_daily_dict[adj_date]['meal_num'] += extra_total
                    month_daily_dict[adj_date]['tot_ponderato'] += extra_total / 2

                display_name = code_to_display.get(adj_code)
                if display_name in month_summary:
                    month_summary[display_name]['patient'] += extra['patient']
                    month_summary[display_name]['copatient'] += extra['copatient']
                    month_summary[display_name]['staff'] += extra['staff']
                    month_summary[display_name]['donor'] += extra['donor']
                    month_summary[display_name]['other'] += extra['other']
                    month_summary[display_name]['meal_num'] += extra_total
                    month_summary[display_name]['tot_ponderato'] += extra_total / 2
            
            # Calculate month totals
            total_meal_num = sum(d['meal_num'] for d in month_summary.values())
            total_patient = sum(d['patient'] for d in month_summary.values())
            total_copatient = sum(d['copatient'] for d in month_summary.values())
            total_staff = sum(d['staff'] for d in month_summary.values())
            total_donor = sum(d['donor'] for d in month_summary.values())
            total_other = sum(d['other'] for d in month_summary.values())
            total_ponderato = sum(d['tot_ponderato'] for d in month_summary.values())
            
            month_summary['TOTAL'] = {
                'meal_num': total_meal_num,
                'patient': total_patient,
                'copatient': total_copatient,
                'staff': total_staff,
                'donor': total_donor,
                'other': total_other,
                'tot_ponderato': total_ponderato
            }

            month_dates = []
            current_day = month_start
            while current_day <= month_end:
                month_dates.append({
                    'date': current_day,
                    'meal_num': month_daily_dict[current_day]['meal_num'],
                    'patient': month_daily_dict[current_day]['patient'],
                    'copatient': month_daily_dict[current_day]['copatient'],
                    'staff': month_daily_dict[current_day]['staff'],
                    'donor': month_daily_dict[current_day]['donor'],
                    'other': month_daily_dict[current_day]['other'],
                    'tot_ponderato': month_daily_dict[current_day]['tot_ponderato'],
                })
                current_day += timedelta(days=1)
            
            yearly_data.append({
                'month_num': month_num,
                'month_name': month_name[month_num],
                'short_name': month_name[month_num][:3],
                'days_in_month': month_end.day,
                'summary': month_summary,
                'dates': month_dates,
            })
        
        context['year'] = year
        context['yearly_data'] = yearly_data

    # Determine which template to use based on the URL
    if 'kitchen/reports/sheet' in request.path:
        template = 'meal_requests/kitchen/meal_report_sheet.html'
    else:
        template = 'meal_requests/logistics/meal_report_sheet.html'

    return render(request, template, context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def inventory_planning(request):
    """Demand- and supplier-lead-time-based replenishment recommendations."""
    from django.db.models import Sum

    today = timezone.localdate()
    window_days = 90
    start = today - timedelta(days=window_days - 1)
    search = request.GET.get('q', '').strip()
    items = InventoryItem.objects.select_related('category').prefetch_related(
        'supplier_links__supplier'
    ).all()
    if search:
        items = items.filter(
            Q(name__icontains=search) | Q(category__name__icontains=search)
        )

    recommendations = []
    for item in items:
        used = StockHistory.objects.filter(
            inventory_item=item, action='DEDUCT', changed_at__date__gte=start,
            changed_at__date__lte=today,
        ).aggregate(total=Sum('quantity_changed'))['total'] or Decimal('0')
        daily_use = used / Decimal(window_days)
        preferred = item.get_preferred_supplier()
        supplier_link = item.supplier_links.filter(is_active=True, is_preferred=True).first()
        lead_time = supplier_link.lead_time_days if supplier_link else 0
        target = item.target_stock or max(
            item.minimum_stock,
            item.minimum_stock + daily_use * Decimal(lead_time + 14),
        )
        suggested = max(Decimal('0'), target - item.current_stock)
        days_left = (
            item.current_stock / daily_use if daily_use > 0 else None
        )
        recommendations.append({
            'item': item,
            'supplier': preferred,
            'lead_time': lead_time,
            'used': used,
            'daily_use': daily_use,
            'target': target,
            'suggested': suggested,
            'days_left': days_left,
            'priority': item.current_stock <= 0 or (
                daily_use > 0 and days_left is not None and days_left <= lead_time
            ),
        })
    recommendations.sort(key=lambda row: (
        not row['priority'], row['suggested'] <= 0, -row['suggested']))
    context = {
        'recommendations': recommendations,
        'search': search,
        'window_days': window_days,
        'today': today,
    }
    return render(request, 'meal_requests/logistics/inventory.html', context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@transaction.atomic
def logistics_stocktakes(request):
    """Create and list physical inventory count sessions."""
    if request.method == 'POST':
        stocktake = InventoryStocktake.objects.create(
            opened_by=request.user, notes=request.POST.get('notes', '').strip())
        InventoryStocktakeLine.objects.bulk_create([
            InventoryStocktakeLine(
                stocktake=stocktake, inventory_item=item,
                system_quantity=item.current_stock,
            )
            for item in InventoryItem.objects.all().only('id', 'current_stock')
        ])
        messages.success(request, f'Stocktake {stocktake.reference} opened for counting.')
        return redirect('logistics_stocktake_detail', stocktake_id=stocktake.pk)
    return render(request, 'meal_requests/logistics/stocktakes.html', {
        'stocktakes': InventoryStocktake.objects.select_related('opened_by', 'posted_by')[:50],
        'item_count': InventoryItem.objects.count(),
    })


@login_required
@transaction.atomic
def logistics_stocktake_detail(request, stocktake_id):
    role = getattr(getattr(request.user, 'profile', None), 'role', '')
    if not (request.user.is_superuser or role in ('LOGISTICS', 'ADMIN', 'HOD')):
        return HttpResponseForbidden('You do not have access to this stocktake.')
    stocktake = get_object_or_404(
        InventoryStocktake.objects.select_for_update(), pk=stocktake_id)
    lines = list(stocktake.lines.select_related(
        'inventory_item', 'inventory_item__category'))
    for line in lines:
        line.variance = (
            line.counted_quantity - line.system_quantity
            if line.counted_quantity is not None else None
        )
    if request.method == 'POST':
        action = request.POST.get('action', 'save')
        can_approve = request.user.is_superuser or role in ('ADMIN', 'HOD')
        if stocktake.status == 'PENDING_APPROVAL' and action == 'approve_post' and can_approve:
            for line in lines:
                post_stock_movement(
                    item=line.inventory_item, action='ADJUST',
                    quantity=line.counted_quantity, unit=line.inventory_item.unit,
                    user=request.user, notes=line.notes or 'Approved physical stocktake adjustment',
                    reference=stocktake.reference, stocktake=stocktake,
                )
            stocktake.status = 'POSTED'
            stocktake.approved_by = request.user
            stocktake.approved_at = timezone.now()
            stocktake.posted_by = request.user
            stocktake.posted_at = timezone.now()
            stocktake.save(update_fields=[
                'status', 'approved_by', 'approved_at', 'posted_by', 'posted_at'])
            messages.success(request, f'{stocktake.reference} approved and posted.')
            return redirect('logistics_stocktake_detail', stocktake_id=stocktake.pk)
        if stocktake.status != 'OPEN':
            messages.error(request, 'This stocktake has already been posted or cancelled.')
            return redirect('logistics_stocktake_detail', stocktake_id=stocktake.pk)
        parsed = {}
        try:
            for line in lines:
                raw = request.POST.get(f'count_{line.pk}', '').strip()
                if not raw:
                    if action == 'post':
                        raise ValidationError(f'Enter a physical count for {line.inventory_item.name}.')
                    continue
                value = Decimal(raw)
                if not value.is_finite() or value < 0:
                    raise ValidationError(f'Count for {line.inventory_item.name} must be non-negative.')
                parsed[line.pk] = value
        except (InvalidOperation, TypeError, ValueError, ValidationError) as exc:
            message = ' '.join(exc.messages) if isinstance(exc, ValidationError) else 'Enter valid non-negative counts.'
            messages.error(request, message)
            return render(request, 'meal_requests/logistics/stocktake_detail.html', {
                'stocktake': stocktake, 'lines': lines, 'error': message,
            })
        for line in lines:
            if line.pk in parsed:
                line.counted_quantity = parsed[line.pk]
                line.notes = request.POST.get(f'note_{line.pk}', '').strip()
                line.variance = line.counted_quantity - line.system_quantity
                line.save(update_fields=['counted_quantity', 'notes'])
        if action == 'post':
            has_large_variance = any(
                abs(line.counted_quantity - line.system_quantity)
                > max(Decimal('1'), abs(line.system_quantity) * Decimal('0.20'))
                for line in lines
            )
            if has_large_variance and not can_approve:
                stocktake.status = 'PENDING_APPROVAL'
                stocktake.save(update_fields=['status'])
                messages.warning(request, 'Large variances require approval by an HOD or administrator before posting.')
                return redirect('logistics_stocktake_detail', stocktake_id=stocktake.pk)
            for line in lines:
                post_stock_movement(
                    item=line.inventory_item, action='ADJUST',
                    quantity=line.counted_quantity, unit=line.inventory_item.unit,
                    user=request.user, notes=line.notes or 'Physical stocktake reconciliation',
                    reference=stocktake.reference, stocktake=stocktake,
                )
            stocktake.status = 'POSTED'
            stocktake.posted_by = request.user
            stocktake.posted_at = timezone.now()
            stocktake.save(update_fields=['status', 'posted_by', 'posted_at'])
            messages.success(request, f'{stocktake.reference} posted; adjustments are recorded in the stock ledger.')
        else:
            messages.success(request, 'Count entries saved.')
        return redirect('logistics_stocktake_detail', stocktake_id=stocktake.pk)
    return render(request, 'meal_requests/logistics/stocktake_detail.html', {
        'stocktake': stocktake, 'lines': lines,
    })


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@transaction.atomic
def logistics_inventory_batches(request):
    today = timezone.localdate()
    expiry_filter = request.GET.get('expiry', '')
    batches = InventoryBatch.objects.select_related(
        'inventory_item', 'supplier').filter(quantity_remaining__gt=0)
    if expiry_filter == 'expired':
        batches = batches.filter(expiry_date__lt=today)
    elif expiry_filter == 'soon':
        batches = batches.filter(
            expiry_date__gte=today, expiry_date__lte=today + timedelta(days=30))
    elif expiry_filter == 'no_date':
        batches = batches.filter(expiry_date__isnull=True)
    batch_rows = list(batches.order_by('expiry_date', 'received_date', 'id'))
    for batch_row in batch_rows:
        batch_row.expired = bool(batch_row.expiry_date and batch_row.expiry_date < today)
        batch_row.expiring_soon = bool(
            batch_row.expiry_date and today <= batch_row.expiry_date <= today + timedelta(days=30))
    if request.method == 'POST':
        try:
            item = InventoryItem.objects.get(pk=request.POST.get('item'))
            quantity = Decimal(request.POST.get('quantity', ''))
            unit = request.POST.get('unit') or item.unit
            if unit not in (item.unit, item.unit2) or (unit == item.unit2 and not item.unit2):
                raise ValidationError('Select a valid stock unit for this item.')
            factor = item.unit2_conversion_rate if unit == item.unit2 else Decimal('1')
            if not quantity.is_finite() or quantity <= 0:
                raise ValidationError('Received quantity must be greater than zero.')
            received_date = datetime.strptime(
                request.POST.get('received_date') or str(today), '%Y-%m-%d').date()
            expiry = datetime.strptime(request.POST['expiry_date'], '%Y-%m-%d').date() if request.POST.get('expiry_date') else None
            supplier = Supplier.objects.filter(
                pk=request.POST.get('supplier'), is_active=True).first()
            cost = Decimal(request.POST['unit_cost']) if request.POST.get('unit_cost') else None
            if cost is not None and (not cost.is_finite() or cost < 0):
                raise ValidationError('Unit cost cannot be negative.')
            primary_qty = quantity * factor
            batch_number = request.POST.get('batch_number', '').strip()
            batch = InventoryBatch.objects.create(
                inventory_item=item, batch_number=batch_number, supplier=supplier,
                received_date=received_date, expiry_date=expiry,
                quantity_received=primary_qty, quantity_remaining=primary_qty,
                unit_cost=(cost / factor if cost is not None else None),
                currency=request.POST.get('currency', 'UGX'),
                notes=request.POST.get('notes', '').strip(),
            )
            post_stock_movement(
                item=item, action='ADD', quantity=quantity, unit=unit, user=request.user,
                supplier=supplier, unit_cost=cost, currency=request.POST.get('currency', 'UGX'),
                notes=request.POST.get('notes', ''),
                reference=request.POST.get('reference') or batch_number or f'BATCH-{batch.pk}',
                batch=batch,
            )
            messages.success(request, f'{quantity} {unit} received into batch {batch_number or batch.pk}.')
            return redirect('logistics_inventory_batches')
        except (InventoryItem.DoesNotExist, InvalidOperation, TypeError, ValueError, ValidationError) as exc:
            transaction.set_rollback(True)
            message = ' '.join(exc.messages) if isinstance(exc, ValidationError) else 'Check the item, date, quantity and cost values.'
            messages.error(request, message)
    return render(request, 'meal_requests/logistics/batches.html', {
        'batches': batch_rows,
        'items': InventoryItem.objects.order_by('name'),
        'suppliers': Supplier.objects.filter(is_active=True).order_by('name'),
        'expiry_filter': expiry_filter, 'today': today,
    })


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_purchase_orders(request):
    if request.method == 'POST':
        try:
            supplier = Supplier.objects.get(pk=request.POST.get('supplier'), is_active=True)
            lines = []
            for idx in range(50):
                item_id = request.POST.get(f'item_{idx}')
                if not item_id:
                    continue
                item = InventoryItem.objects.get(pk=item_id)
                qty = Decimal(request.POST.get(f'quantity_{idx}', ''))
                cost = Decimal(request.POST.get(f'cost_{idx}', ''))
                if (not qty.is_finite() or qty <= 0
                        or not cost.is_finite() or cost < 0):
                    raise ValidationError(f'Quantity and cost must be valid for {item.name}.')
                lines.append((item, qty, cost))
            if not lines:
                raise ValidationError('Add at least one order line.')
            order_date = datetime.strptime(
                request.POST.get('order_date') or str(timezone.localdate()), '%Y-%m-%d').date()
            expected_raw = request.POST.get('expected_date') or ''
            expected_date = datetime.strptime(expected_raw, '%Y-%m-%d').date() if expected_raw else None
            currency = request.POST.get('currency', 'UGX').upper()
            if currency not in ('UGX', 'USD', 'EUR', 'GBP'):
                raise ValidationError('Select a supported order currency.')
            with transaction.atomic():
                order = PurchaseOrder.objects.create(
                    supplier=supplier, order_date=order_date, expected_date=expected_date,
                    currency=currency, created_by=request.user,
                    notes=request.POST.get('notes', '').strip(),
                )
                PurchaseOrderLine.objects.bulk_create([
                    PurchaseOrderLine(
                        purchase_order=order, inventory_item=item,
                        quantity_ordered=qty, unit=item.unit, unit_cost=cost,
                    ) for item, qty, cost in lines
                ])
            messages.success(request, f'Purchase order {order.order_number} created as a draft.')
            return redirect('logistics_purchase_order_detail', order_id=order.pk)
        except (Supplier.DoesNotExist, InventoryItem.DoesNotExist,
                InvalidOperation, TypeError, ValueError, ValidationError) as exc:
            message = ' '.join(exc.messages) if isinstance(exc, ValidationError) else 'Check supplier, dates, quantities and prices.'
            messages.error(request, message)
    return render(request, 'meal_requests/logistics/purchase_orders.html', {
        'orders': PurchaseOrder.objects.select_related('supplier', 'created_by')[:50],
        'suppliers': Supplier.objects.filter(is_active=True).order_by('name'),
        'items': InventoryItem.objects.order_by('name'),
        'today': timezone.localdate(),
    })


@login_required
@transaction.atomic
def logistics_purchase_order_detail(request, order_id):
    role = getattr(getattr(request.user, 'profile', None), 'role', '')
    if not (request.user.is_superuser or role in ('LOGISTICS', 'ADMIN', 'HOD')):
        return HttpResponseForbidden('You do not have access to this purchase order.')
    order = get_object_or_404(
        PurchaseOrder.objects.select_for_update().select_related('supplier'), pk=order_id)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'approve' and order.status == 'DRAFT':
            if not (request.user.is_superuser or role in ('ADMIN', 'HOD')):
                messages.error(request, 'Purchase order approval requires an HOD or administrator.')
                return redirect('logistics_purchase_order_detail', order_id=order.pk)
            if order.created_by_id == request.user.id and not request.user.is_superuser:
                messages.error(request, 'The person who created this order cannot approve it.')
                return redirect('logistics_purchase_order_detail', order_id=order.pk)
            order.status = 'APPROVED'
            order.approved_by = request.user
            order.approved_at = timezone.now()
            order.save(update_fields=['status', 'approved_by', 'approved_at', 'updated_at'])
            messages.success(request, f'{order.order_number} approved for receiving.')
            return redirect('logistics_purchase_order_detail', order_id=order.pk)
        if action == 'cancel' and order.status in ('DRAFT', 'APPROVED'):
            if not (request.user.is_superuser or role in ('LOGISTICS', 'ADMIN')):
                return HttpResponseForbidden('You cannot cancel this order.')
            order.status = 'CANCELLED'
            order.save(update_fields=['status', 'updated_at'])
            messages.success(request, f'{order.order_number} cancelled.')
            return redirect('logistics_purchase_orders')
        if action == 'receive' and order.status in ('APPROVED', 'PARTIAL'):
            if not (request.user.is_superuser or role in ('LOGISTICS', 'ADMIN')):
                return HttpResponseForbidden('Only Logistics or an administrator can receive stock.')
            receipt_lines = []
            try:
                receipt_currency = request.POST.get('invoice_currency', order.currency).upper()
                if receipt_currency not in ('UGX', 'USD', 'EUR', 'GBP'):
                    raise ValidationError('Select a supported invoice currency.')
                invoice_date_raw = request.POST.get('invoice_date', '').strip()
                invoice_date = (
                    datetime.strptime(invoice_date_raw, '%Y-%m-%d').date()
                    if invoice_date_raw else None
                )
                invoice_total_raw = request.POST.get('invoice_total', '').strip()
                invoice_total = Decimal(invoice_total_raw) if invoice_total_raw else None
                if invoice_total is not None and (
                        not invoice_total.is_finite() or invoice_total < 0):
                    raise ValidationError('Invoice total cannot be negative.')
                for line in order.lines.select_for_update().select_related('inventory_item'):
                    qty_raw = request.POST.get(f'receive_{line.pk}', '').strip()
                    if not qty_raw:
                        continue
                    qty = Decimal(qty_raw)
                    if (not qty.is_finite() or qty <= 0
                            or qty > line.remaining_quantity):
                        raise ValidationError(
                            f'Receipt quantity for {line.inventory_item.name} must be positive and no more than {line.remaining_quantity}.')
                    expiry_raw = request.POST.get(f'expiry_{line.pk}', '').strip()
                    expiry = datetime.strptime(expiry_raw, '%Y-%m-%d').date() if expiry_raw else None
                    cost_raw = request.POST.get(f'actual_cost_{line.pk}', '').strip()
                    actual_cost = Decimal(cost_raw) if cost_raw else line.unit_cost
                    if not actual_cost.is_finite() or actual_cost < 0:
                        raise ValidationError(f'Actual unit cost for {line.inventory_item.name} must be non-negative.')
                    receipt_lines.append((
                        line, qty, request.POST.get(f'batch_{line.pk}', '').strip(),
                        expiry, actual_cost))
                if not receipt_lines:
                    raise ValidationError('Enter at least one received quantity.')
            except (InvalidOperation, TypeError, ValueError, ValidationError) as exc:
                message = ' '.join(exc.messages) if isinstance(exc, ValidationError) else 'Enter valid quantities and expiry dates.'
                messages.error(request, message)
                return redirect('logistics_purchase_order_detail', order_id=order.pk)

            receipt = GoodsReceipt.objects.create(
                purchase_order=order, received_by=request.user,
                supplier_reference=request.POST.get('supplier_reference', '').strip(),
                invoice_number=request.POST.get('invoice_number', '').strip(),
                invoice_date=invoice_date, invoice_total=invoice_total,
                currency=receipt_currency,
                notes=request.POST.get('receipt_notes', '').strip(),
            )
            for line, qty, batch_number, expiry, actual_cost in receipt_lines:
                item = line.inventory_item
                batch = InventoryBatch.objects.create(
                    inventory_item=item, batch_number=batch_number,
                    supplier=order.supplier, received_date=timezone.localdate(),
                    expiry_date=expiry, quantity_received=qty,
                    quantity_remaining=qty, unit_cost=actual_cost,
                    currency=receipt_currency,
                )
                GoodsReceiptLine.objects.create(
                    goods_receipt=receipt, purchase_order_line=line,
                    batch=batch, quantity_received=qty,
                    unit_cost=actual_cost, currency=receipt_currency,
                )
                post_stock_movement(
                    item=item, action='ADD', quantity=qty, unit=item.unit,
                    user=request.user, supplier=order.supplier,
                    unit_cost=actual_cost, currency=receipt_currency,
                    notes=f'Received against {order.order_number}',
                    reference=receipt.receipt_number,
                    purchase_order=order, goods_receipt=receipt, batch=batch,
                )
                line.quantity_received += qty
                line.save(update_fields=['quantity_received'])
            order.status = (
                'RECEIVED' if all(line.remaining_quantity <= 0 for line in order.lines.all())
                else 'PARTIAL'
            )
            order.save(update_fields=['status', 'updated_at'])
            messages.success(request, f'Receipt {receipt.receipt_number} posted; inventory balances updated.')
            return redirect('logistics_purchase_order_detail', order_id=order.pk)
        messages.error(request, 'That action is not valid for the purchase order status.')
        return redirect('logistics_purchase_order_detail', order_id=order.pk)
    return render(request, 'meal_requests/logistics/purchase_order_detail.html', {
        'order': order,
        'lines': order.lines.select_related('inventory_item'),
        'receipts': order.receipts.prefetch_related('lines__batch').all(),
    })


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_item_ledger(request, item_id):
    import csv
    from django.utils.text import slugify

    item = get_object_or_404(InventoryItem, pk=item_id)
    entries = item.stock_history.select_related(
        'changed_by', 'supplier', 'purchase_order', 'goods_receipt', 'stocktake'
    ).prefetch_related('batch_allocations__batch').order_by('-changed_at', '-id')
    action_filter = request.GET.get('action', '')
    if action_filter in dict(StockHistory.ACTION_CHOICES):
        entries = entries.filter(action=action_filter)
    if request.GET.get('format') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = (
            f'attachment; filename="{slugify(item.name) or "item"}_stock_ledger.csv"')
        writer = csv.writer(response)
        writer.writerow([
            'Date/time', 'Action', 'Entered quantity', 'Entered unit', 'Conversion factor',
            'Primary-unit change', 'Primary unit', 'Previous balance',
            'New balance', 'Reference', 'Supplier', 'Batch', 'Unit cost',
            'Currency', 'User', 'Notes',
        ])
        for entry in entries[:500]:
            writer.writerow([
                entry.changed_at.isoformat(), entry.get_action_display(),
                entry.entered_quantity or '', entry.unit_used,
                entry.unit_conversion_factor,
                entry.quantity_changed, item.unit, entry.previous_stock,
                entry.new_stock, entry.reference, entry.supplier or '',
                entry.batch.batch_number if entry.batch else '',
                entry.unit_cost or '', entry.currency,
                entry.changed_by.username if entry.changed_by else 'System',
                entry.notes,
            ])
        return response
    return render(request, 'meal_requests/logistics/item_ledger.html', {
        'item': item, 'entries': entries[:500],
        'action_choices': StockHistory.ACTION_CHOICES, 'action_filter': action_filter,
    })


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_price_control(request):
    """Price control report for logistics inventory"""
    category_id = request.GET.get('category')
    subcategory_id = request.GET.get('subcategory')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    query = request.GET.get('query', '').strip()
    currency_filter = request.GET.get('currency', 'UGX').upper()
    if currency_filter not in ('UGX', 'USD', 'EUR', 'GBP'):
        currency_filter = 'UGX'

    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    subcategories = ItemSubcategory.objects.filter(is_active=True).order_by('category__name', 'name')
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')

    items_qs = InventoryItem.objects.select_related('category', 'subcategory').prefetch_related(
        Prefetch('supplier_links',
                 queryset=ItemSupplier.objects.filter(is_active=True).select_related('supplier'),
                 to_attr='active_supplier_links')
    ).all()
    if category_id:
        items_qs = items_qs.filter(category_id=category_id)
    if subcategory_id:
        items_qs = items_qs.filter(subcategory_id=subcategory_id)
    if query:
        items_qs = items_qs.filter(
            Q(name__icontains=query) |
            Q(supplier_links__is_active=True, supplier_links__supplier__name__icontains=query)
        )

    items_qs = items_qs.distinct()
    history_qs = StockHistory.objects.select_related('inventory_item').filter(
        inventory_item__in=items_qs, currency=currency_filter
    ).order_by('-changed_at')
    date_filter_min = None
    date_filter_max = None

    if start_date:
        try:
            date_filter_min = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            date_filter_min = None
    if end_date:
        try:
            date_filter_max = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            date_filter_max = None

    if date_filter_min and date_filter_max:
        if date_filter_min > date_filter_max:
            date_filter_min, date_filter_max = date_filter_max, date_filter_min
        history_qs = history_qs.filter(changed_at__date__range=(date_filter_min, date_filter_max))
    elif date_filter_min:
        history_qs = history_qs.filter(changed_at__date__gte=date_filter_min)
    elif date_filter_max:
        history_qs = history_qs.filter(changed_at__date__lte=date_filter_max)

    items = items_qs.order_by('category__name', 'name')

    item_values = {
        item.id: {
            'item': item,
            'stock_in_value': Decimal('0.00'),
            'stock_out_value': Decimal('0.00'),
            'currency': item.price_currency,
            'current_stock_value': (
                (item.current_stock or Decimal('0.00')) * (item.price or Decimal('0.00'))
                if item.price_currency == currency_filter else Decimal('0.00')
            ),
            'supplier_names': ', '.join(
                link.supplier.name for link in item.active_supplier_links
            )
        }
        for item in items
    }

    for record in history_qs:
        if record.inventory_item_id not in item_values:
            continue
        item_data = item_values[record.inventory_item_id]
        price = record.unit_cost
        if price is None:
            price = (
                record.inventory_item.price or Decimal('0.00')
                if record.inventory_item.price_currency == currency_filter
                else Decimal('0.00')
            )
        if record.action in ['ADD', 'REQUISITION']:
            item_data['stock_in_value'] += (record.quantity_changed or Decimal('0.00')) * price
        elif record.action == 'DEDUCT':
            item_data['stock_out_value'] += (record.quantity_changed or Decimal('0.00')) * price
        elif record.action == 'ADJUST':
            delta = (record.new_stock or Decimal('0.00')) - (record.previous_stock or Decimal('0.00'))
            if delta >= 0:
                item_data['stock_in_value'] += delta * price
            else:
                item_data['stock_out_value'] += abs(delta) * price

    item_data_list = list(item_values.values())
    total_stock_in_value = sum(row['stock_in_value'] for row in item_data_list)
    total_stock_out_value = sum(row['stock_out_value'] for row in item_data_list)
    total_current_stock_value = sum(row['current_stock_value'] for row in item_data_list)

    # Pagination
    from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
    per_page = request.GET.get('per_page', 5)
    try:
        per_page = int(per_page)
        if per_page not in [5, 10, 25, 50]:
            per_page = 5
    except (ValueError, TypeError):
        per_page = 5
    
    paginator = Paginator(item_data_list, per_page)
    page = request.GET.get('page', 1)
    try:
        items_page = paginator.page(page)
    except (PageNotAnInteger, EmptyPage):
        items_page = paginator.page(1)

    context = {
        'items': items_page.object_list,
        'page_obj': items_page,
        'paginator': paginator,
        'per_page': per_page,
        'per_page_options': [5, 10, 25, 50],
        'total_stock_in_value': total_stock_in_value,
        'total_stock_out_value': total_stock_out_value,
        'total_current_stock_value': total_current_stock_value,
        'categories': categories,
        'subcategories': subcategories,
        'suppliers': suppliers,
        'selected_category': int(category_id) if category_id and category_id.isdigit() else None,
        'selected_subcategory': int(subcategory_id) if subcategory_id and subcategory_id.isdigit() else None,
        'selected_start_date': start_date,
        'selected_end_date': end_date,
        'selected_query': query,
        'selected_currency': currency_filter,
    }
    return render(request, 'meal_requests/logistics/price_control.html', context)


def _record_inventory_price_history(item, old_price, old_currency, new_price,
                                    new_currency, user, effective_date, notes=''):
    if old_price == new_price and old_currency == new_currency:
        return
    active = InventoryItemPriceHistory.objects.filter(
        inventory_item=item, end_date__isnull=True
    ).order_by('-effective_date', '-id').first()
    if active and effective_date < active.effective_date:
        raise ValidationError('Price effective date cannot be earlier than the latest recorded price.')
    if active and active.effective_date == effective_date:
        active.price = new_price
        active.currency = new_currency
        active.changed_by = user
        active.notes = notes or 'Price updated'
        active.save(update_fields=['price', 'currency', 'changed_by', 'notes'])
        return
    if active:
        active.end_date = effective_date - timedelta(days=1)
        active.save(update_fields=['end_date'])
    InventoryItemPriceHistory.objects.create(
        inventory_item=item, price=new_price, currency=new_currency,
        effective_date=effective_date, changed_by=user,
        notes=notes or f'Price updated from {old_currency} {old_price} to {new_currency} {new_price}',
    )


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@require_POST
@transaction.atomic
def logistics_update_item_price(request, item_id):
    """Update an inventory item's price via AJAX, creating a price history entry."""
    item = get_object_or_404(InventoryItem, id=item_id)

    new_price_str = request.POST.get('price', '').strip()
    effective_date_str = request.POST.get('effective_date', '').strip()
    notes = request.POST.get('notes', '').strip()

    if not new_price_str:
        return JsonResponse({'success': False, 'error': 'Price is required.'}, status=400)

    try:
        new_price = Decimal(new_price_str)
    except (InvalidOperation, ValueError):
        return JsonResponse({'success': False, 'error': 'Invalid price value.'}, status=400)

    if new_price < 0:
        return JsonResponse({'success': False, 'error': 'Price cannot be negative.'}, status=400)
    currency = request.POST.get('currency', item.price_currency).upper()
    if currency not in ('UGX', 'USD', 'EUR', 'GBP'):
        return JsonResponse({'success': False, 'error': 'Select a supported currency.'}, status=400)

    if not effective_date_str:
        effective_date = timezone.now().date()
    else:
        try:
            effective_date = datetime.strptime(effective_date_str, '%Y-%m-%d').date()
        except ValueError:
            return JsonResponse({'success': False, 'error': 'Invalid date format.'}, status=400)

    if effective_date > timezone.localdate():
        return JsonResponse({'success': False, 'error': 'Future-dated price changes are not supported.'}, status=400)
    old_price, old_currency = item.price, item.price_currency

    # Update the item's current price
    item.price = new_price
    item.price_currency = currency
    try:
        _record_inventory_price_history(
            item, old_price, old_currency, new_price, currency,
            request.user, effective_date, notes)
    except ValidationError as exc:
        return JsonResponse({'success': False, 'error': ' '.join(exc.messages)}, status=400)
    item.save(update_fields=['price', 'price_currency', 'last_updated'])

    return JsonResponse({
        'success': True,
        'new_price': str(new_price),
        'old_price': str(old_price),
        'currency': currency,
        'effective_date': effective_date.strftime('%Y-%m-%d'),
    })


# ==================== LOGISTICS INVENTORY MANAGEMENT ====================

@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_inventory_list(request):
    """Logistics inventory list and management"""
    search_query = request.GET.get('search', '')
    category = request.GET.get('category', '')
    status_filter = request.GET.get('status', '')  # low / ok / out
    expiry_filter = request.GET.get('expiry', '')  # soon / expired / no_date

    items = InventoryItem.objects.all()

    if search_query:
        items = items.filter(
            Q(name__icontains=search_query) |
            Q(category__name__icontains=search_query) |
            Q(supplier_links__is_active=True, supplier_links__supplier__name__icontains=search_query)
        ).distinct()

    if category:
        items = items.filter(category_id=category)

    if status_filter == 'low':
        items = items.filter(current_stock__lte=F('minimum_stock'), current_stock__gt=0)
    elif status_filter == 'ok':
        items = items.filter(current_stock__gt=F('minimum_stock'))
    elif status_filter == 'out':
        items = items.filter(current_stock__lte=0)

    today = timezone.localdate()
    soon_threshold = today + timedelta(days=7)

    if expiry_filter == 'soon':
        items = items.filter(expiry_date__gte=today, expiry_date__lte=soon_threshold)
    elif expiry_filter == 'expired':
        items = items.filter(expiry_date__lt=today)
    elif expiry_filter == 'no_date':
        items = items.filter(expiry_date__isnull=True)

    items = items.select_related('category', 'subcategory').prefetch_related(
        Prefetch('supplier_links',
                 queryset=ItemSupplier.objects.filter(is_active=True).select_related('supplier'),
                 to_attr='active_supplier_links')
    ).order_by('category__name', 'name')
    
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    
    # Statistics
    total_items = InventoryItem.objects.count()
    low_stock_items = InventoryItem.objects.filter(current_stock__lte=F('minimum_stock')).count()
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')

    # Expiry tracking
    soon_expiring_qs = InventoryItem.objects.filter(expiry_date__gte=today, expiry_date__lte=soon_threshold)
    expired_qs = InventoryItem.objects.filter(expiry_date__lt=today)

    soon_expiring_items = list(soon_expiring_qs.order_by('expiry_date', 'name')[:5])
    expired_items = list(expired_qs.order_by('expiry_date', 'name')[:5])
    soon_expiring_count = soon_expiring_qs.count()
    expired_count = expired_qs.count()
    
    items_list = list(items)
    
    context = {
        'items': items_list,
        'categories': categories,
        'suppliers': suppliers,
        'total_items': total_items,
        'low_stock_items': low_stock_items,
        'search_query': search_query,
        'selected_category': category,
        'selected_status': status_filter,
        'selected_expiry': expiry_filter,
        'soon_expiring_items': soon_expiring_items,
        'expired_items': expired_items,
        'soon_expiring_count': soon_expiring_count,
        'expired_count': expired_count,
    }
    return render(request, 'meal_requests/kitchen/inventory_list.html', context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@transaction.atomic
def add_logistics_inventory_item(request):
    """Add new inventory item (Logistics)"""
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    subcategories = ItemSubcategory.objects.filter(is_active=True).select_related(
        'category').order_by('category__name', 'name')
    
    if request.method == 'POST':
        name = request.POST.get('name')
        brand = request.POST.get('brand', '')
        category_id = request.POST.get('category')
        subcategory_id = request.POST.get('subcategory')
        unit = request.POST.get('unit')
        unit2 = request.POST.get('unit2', '')
        unit2_conversion_rate = request.POST.get('unit2_conversion_rate', 1)
        try:
            opening_stock = Decimal(request.POST.get('current_stock') or '0')
            minimum_stock = Decimal(request.POST.get('minimum_stock') or '0')
            target_stock = Decimal(request.POST.get('target_stock') or '0')
            price = Decimal(request.POST.get('price') or '0')
            unit2_conversion_rate = Decimal(unit2_conversion_rate or '1')
            if (not all(v.is_finite() for v in (
                    opening_stock, minimum_stock, target_stock, price, unit2_conversion_rate))
                    or min(opening_stock, minimum_stock, target_stock, price) < 0
                    or unit2_conversion_rate <= 0):
                raise InvalidOperation
        except (InvalidOperation, TypeError, ValueError):
            messages.error(request, 'Stock, price and conversion values must be valid and non-negative.')
            return render(request, 'meal_requests/logistics/add_inventory_item.html', {
                'suppliers': suppliers, 'categories': categories,
                'subcategories': subcategories, 'form_data': request.POST,
            })
        price_currency = request.POST.get('price_currency', 'UGX').upper()
        if price_currency not in ('UGX', 'USD', 'EUR', 'GBP'):
            messages.error(request, 'Select a supported price currency.')
            return render(request, 'meal_requests/logistics/add_inventory_item.html', {
                'suppliers': suppliers, 'categories': categories,
                'subcategories': subcategories, 'form_data': request.POST,
            })
        try:
            expiry_raw = request.POST.get('expiry_date', '').strip()
            expiry_date = datetime.strptime(expiry_raw, '%Y-%m-%d').date() if expiry_raw else None
        except ValueError:
            messages.error(request, 'Expiry date must be a valid date.')
            return render(request, 'meal_requests/logistics/add_inventory_item.html', {
                'suppliers': suppliers, 'categories': categories,
                'subcategories': subcategories, 'form_data': request.POST,
            })
        batch_number = request.POST.get('batch_number', '').strip()
        supplier_ids = request.POST.getlist('suppliers')
        visible_in_food_stock = request.POST.get('visible_in_food_stock') == 'on'
        
        category = ItemCategory.objects.filter(code=category_id).first() if category_id else None
        subcategory = ItemSubcategory.objects.filter(id=subcategory_id).first() if subcategory_id else None
        if subcategory and category and subcategory.category_id != category.pk:
            messages.error(request, 'The subcategory must belong to the selected category.')
            return render(request, 'meal_requests/logistics/add_inventory_item.html', {
                'suppliers': suppliers, 'categories': categories,
                'subcategories': subcategories, 'form_data': request.POST,
            })
        if not unit or (unit2 and unit2 == unit):
            messages.error(request, 'Enter a primary unit and use a different alternative unit.')
            return render(request, 'meal_requests/logistics/add_inventory_item.html', {
                'suppliers': suppliers, 'categories': categories,
                'subcategories': subcategories, 'form_data': request.POST,
            })
        
        item = InventoryItem.objects.create(
            name=name,
            brand=brand,
            category=category,
            subcategory=subcategory,
            unit=unit,
            unit2=unit2,
            unit2_conversion_rate=unit2_conversion_rate,
            current_stock=0,
            minimum_stock=minimum_stock,
            target_stock=target_stock or 0,
            expiry_date=expiry_date,
            price=price,
            price_currency=price_currency,
            visible_in_food_stock=visible_in_food_stock,
        )
        if item.price:
            _record_inventory_price_history(
                item, Decimal('0'), 'UGX', item.price, item.price_currency,
                request.user, timezone.localdate(), 'Initial item price')
        
        # Create supplier links for all selected suppliers
        preferred_link_created = False
        for supplier_id in supplier_ids:
            supplier = Supplier.objects.filter(id=supplier_id, is_active=True).first()
            if supplier:
                is_preferred = not preferred_link_created
                ItemSupplier.objects.create(
                    inventory_item=item,
                    supplier=supplier,
                    price=price or 0,
                    currency=price_currency,
                    is_preferred=is_preferred,
                    is_active=True,
                )
                preferred_link_created = True

        if opening_stock > 0:
            opening_batch = None
            if expiry_date or batch_number:
                opening_batch = InventoryBatch.objects.create(
                    inventory_item=item, batch_number=batch_number,
                    received_date=timezone.localdate(), expiry_date=expiry_date,
                    quantity_received=opening_stock, quantity_remaining=opening_stock,
                    unit_cost=price or None, currency=price_currency,
                    notes='Opening stock lot',
                )
            post_opening_balance(
                item=item, quantity=opening_stock, user=request.user,
                notes='Opening balance entered when item was created',
                batch=opening_batch)
        
        messages.success(request, f'Inventory item "{name}" added successfully!')
        return redirect('logistics_inventory_list')
    
    context = {
        'suppliers': suppliers,
        'categories': categories,
        'subcategories': subcategories,
    }
    return render(request, 'meal_requests/logistics/add_inventory_item.html', context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def view_logistics_inventory_item(request, item_id):
    """View inventory item details (Logistics)

    Shares the same detail page (and report context) as the kitchen view.
    """
    return view_inventory_item(request, item_id)


def _item_has_stock_activity(item):
    return any((
        item.current_stock != 0,
        item.stock_history.exists(),
        item.batches.exists(),
        item.purchase_order_lines.exists(),
        item.stocktake_lines.exists(),
        item.price_history.exists(),
        item.supplier_links.filter(price_history__isnull=False).exists(),
    ))


def _sync_item_supplier_links(item, supplier_ids):
    selected_ids = set()
    for raw_id in supplier_ids:
        try:
            selected_ids.add(int(raw_id))
        except (TypeError, ValueError):
            continue
    item.supplier_links.filter(is_active=True).exclude(
        supplier_id__in=selected_ids).update(is_active=False, is_preferred=False)
    for supplier in Supplier.objects.filter(id__in=selected_ids, is_active=True):
        link = ItemSupplier.objects.filter(
            inventory_item=item, supplier=supplier).first()
        if link:
            if not link.is_active:
                link.is_active = True
                link.save(update_fields=['is_active', 'updated_at'])
        else:
            ItemSupplier.objects.create(
                inventory_item=item, supplier=supplier, price=item.price or 0,
                currency=item.price_currency, is_preferred=False, is_active=True,
            )
    active_links = item.supplier_links.filter(is_active=True).order_by('id')
    preferred = active_links.filter(is_preferred=True).first()
    if not preferred:
        preferred = active_links.first()
        if preferred:
            preferred.is_preferred = True
            preferred.save(update_fields=['is_preferred', 'updated_at'])
    if preferred:
        active_links.exclude(pk=preferred.pk).filter(is_preferred=True).update(is_preferred=False)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@transaction.atomic
def edit_logistics_inventory_item(request, item_id):
    """Edit inventory item (Logistics)"""
    item = get_object_or_404(InventoryItem, id=item_id)
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    subcategories = ItemSubcategory.objects.filter(is_active=True).select_related(
        'category').order_by('category__name', 'name')
    item_suppliers = item.supplier_links.filter(is_active=True)
    
    if request.method == 'POST':
        new_unit = request.POST.get('unit', item.unit).strip()
        new_unit2 = request.POST.get('unit2', '').strip()
        try:
            counted_stock = Decimal(request.POST.get('current_stock', item.current_stock))
            minimum_stock = Decimal(request.POST.get('minimum_stock', item.minimum_stock))
            target_stock = Decimal(request.POST.get('target_stock', item.target_stock))
            price = Decimal(request.POST.get('price', item.price))
            price_currency = request.POST.get('price_currency', item.price_currency).upper()
            conversion_rate = Decimal(
                request.POST.get('unit2_conversion_rate') or ('1' if not new_unit2 else item.unit2_conversion_rate))
            if (min(counted_stock, minimum_stock, target_stock, price) < 0
                    or conversion_rate <= 0
                    or price_currency not in ('UGX', 'USD', 'EUR', 'GBP')):
                raise InvalidOperation
        except (InvalidOperation, TypeError, ValueError):
            messages.error(request, 'Check stock, price and unit values; they must be valid and non-negative.')
            return redirect('edit_logistics_inventory_item', item_id=item.id)
        if not new_unit or (new_unit2 and new_unit2 == new_unit):
            messages.error(request, 'Enter a primary unit and use a different alternative unit.')
            return redirect('edit_logistics_inventory_item', item_id=item.id)
        if new_unit != item.unit and _item_has_stock_activity(item):
            messages.error(
                request,
                'The primary unit cannot be changed after stock activity. Create a new item or perform an audited conversion.',
            )
            return redirect('edit_logistics_inventory_item', item_id=item.id)

        previous_stock = item.current_stock
        previous_price, previous_currency = item.price, item.price_currency
        item.name = request.POST.get('name', item.name)
        item.brand = request.POST.get('brand', item.brand)
        
        category_id = request.POST.get('category')
        category = ItemCategory.objects.filter(code=category_id).first() if category_id else None
        
        subcategory_id = request.POST.get('subcategory')
        subcategory = ItemSubcategory.objects.filter(id=subcategory_id).first() if subcategory_id else None
        if subcategory and category and subcategory.category_id != category.pk:
            messages.error(request, 'The subcategory must belong to the selected category.')
            return redirect('edit_logistics_inventory_item', item_id=item.id)
        item.category = category
        item.subcategory = subcategory
        
        item.unit = new_unit
        item.unit2 = new_unit2
        item.unit2_conversion_rate = conversion_rate
        item.minimum_stock = minimum_stock
        item.target_stock = target_stock
        item.price = price
        item.price_currency = price_currency
        expiry_raw = request.POST.get('expiry_date', '').strip()
        try:
            item.expiry_date = datetime.strptime(expiry_raw, '%Y-%m-%d').date() if expiry_raw else None
        except ValueError:
            messages.error(request, 'Expiry date must be a valid date.')
            return redirect('edit_logistics_inventory_item', item_id=item.id)
        item.visible_in_food_stock = request.POST.get('visible_in_food_stock') == 'on'
        item.save()
        _record_inventory_price_history(
            item, previous_price, previous_currency, item.price,
            item.price_currency, request.user, timezone.localdate(),
            'Price or currency updated from item edit')

        if counted_stock != previous_stock:
            post_stock_movement(
                item=item, action='ADJUST', quantity=counted_stock, unit=item.unit,
                user=request.user, notes='Stock count adjustment via item edit',
                reference='ITEM EDIT COUNT')
        
        # Update supplier links
        supplier_ids = request.POST.getlist('suppliers')
        _sync_item_supplier_links(item, supplier_ids)
        
        messages.success(request, f'Inventory item "{item.name}" updated successfully!')
        return redirect('view_logistics_inventory_item', item_id=item.id)
    
    context = {
        'item': item,
        'suppliers': suppliers,
        'item_suppliers': item_suppliers,
        'categories': categories,
        'subcategories': subcategories,
    }
    return render(request, 'meal_requests/logistics/edit_inventory_item.html', context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def delete_logistics_inventory_item(request, item_id):
    """Delete inventory item (Logistics)"""
    item = get_object_or_404(InventoryItem, id=item_id)
    can_delete = _can_delete_inventory_item(item)
    
    if request.method == 'POST':
        if not can_delete:
            messages.error(request, 'This item has stock or movement history and cannot be deleted. Preserve its audit trail.')
            return redirect('logistics_inventory_list')
        item_name = item.name
        item.delete()
        messages.success(request, f'Inventory item "{item_name}" deleted successfully!')
        return redirect('logistics_inventory_list')
    
    context = {'item': item, 'can_delete': can_delete}
    return render(request, 'meal_requests/logistics/delete_inventory_item.html', context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_inventory_movements(request):
    """Record and view logistics inventory movements"""
    search_query = request.GET.get('search', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    action_filter = request.GET.get('action', '')
    category_filter = request.GET.get('category', '')
    
    movements = StockHistory.objects.select_related(
        'inventory_item', 'changed_by', 'supplier', 'batch',
        'inventory_item__category',
    ).all().order_by('-changed_at')
    
    if search_query:
        movements = movements.filter(
            Q(inventory_item__name__icontains=search_query) |
            Q(notes__icontains=search_query)
        )
    
    if action_filter:
        movements = movements.filter(action=action_filter)
    
    if category_filter:
        movements = movements.filter(inventory_item__category__code=category_filter)
    
    if date_from:
        movements = movements.filter(changed_at__date__gte=date_from)
    
    if date_to:
        movements = movements.filter(changed_at__date__lte=date_to)
    
    movements_list = list(movements)
    
    # Calculate stats
    total_movements = movements.count()
    total_additions = movements.filter(action='ADD').count()
    total_deductions = movements.filter(action='DEDUCT').count()
    total_requisitions = movements.filter(action='REQUISITION').count()
    
    # Get categories for filter
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    
    context = {
        'movements': movements_list,
        'search_query': search_query,
        'date_from': date_from,
        'date_to': date_to,
        'action_filter': action_filter,
        'category_filter': category_filter,
        'action_choices': StockHistory.ACTION_CHOICES,
        'categories': categories,
        'total_movements': total_movements,
        'total_additions': total_additions,
        'total_deductions': total_deductions,
        'total_requisitions': total_requisitions,
    }
    return render(request, 'meal_requests/kitchen/inventory_movements.html', context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@transaction.atomic
def record_logistics_inventory_movement(request):
    """Record a new inventory movement"""
    items = InventoryItem.objects.all().order_by('name')
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')
    
    if request.method == 'POST':
        try:
            item = InventoryItem.objects.get(pk=request.POST.get('inventory_item'))
            action = request.POST.get('action', '')
            supplier = None
            if request.POST.get('supplier'):
                supplier = Supplier.objects.get(pk=request.POST['supplier'], is_active=True)
            batch = None
            batch_number = request.POST.get('batch_number', '').strip()
            expiry_raw = request.POST.get('expiry_date', '').strip()
            if action == 'ADD' and (batch_number or expiry_raw):
                unit = request.POST.get('unit_used') or item.unit
                quantity = Decimal(request.POST.get('quantity_changed', ''))
                if not quantity.is_finite() or quantity <= 0:
                    raise ValidationError('Quantity must be greater than zero.')
                factor = item.unit2_conversion_rate if unit == item.unit2 and item.unit2 else Decimal('1')
                expiry = datetime.strptime(expiry_raw, '%Y-%m-%d').date() if expiry_raw else None
                unit_cost = Decimal(request.POST['unit_cost']) if request.POST.get('unit_cost') else None
                batch = InventoryBatch.objects.create(
                    inventory_item=item, batch_number=batch_number, supplier=supplier,
                    received_date=timezone.localdate(), expiry_date=expiry,
                    quantity_received=quantity * factor, quantity_remaining=quantity * factor,
                    unit_cost=(unit_cost / factor if unit_cost is not None else None),
                    currency=request.POST.get('currency', 'UGX'),
                    notes=request.POST.get('notes', ''),
                )
            post_stock_movement(
                item=item,
                action=action,
                quantity=request.POST.get('quantity_changed'),
                unit=request.POST.get('unit_used') or item.unit,
                user=request.user,
                notes=request.POST.get('notes', ''),
                reference=request.POST.get('reference', ''),
                supplier=supplier,
                unit_cost=request.POST.get('unit_cost') or None,
                currency=request.POST.get('currency', 'UGX'),
                batch=batch,
            )
            messages.success(request, f'Inventory movement recorded for "{item.name}".')
            return redirect('logistics_inventory_movements')
        except (InventoryItem.DoesNotExist, Supplier.DoesNotExist):
            transaction.set_rollback(True)
            error = 'Select a valid item and active supplier.'
        except ValidationError as exc:
            transaction.set_rollback(True)
            error = ' '.join(exc.messages)
        except (InvalidOperation, TypeError, ValueError):
            transaction.set_rollback(True)
            error = 'Quantity, expiry date, unit cost or currency is invalid.'
        return render(request, 'meal_requests/logistics/record_inventory_movement.html', {
            'items': items, 'suppliers': suppliers,
            'action_choices': StockHistory.ACTION_CHOICES,
            'error': error, 'form_data': request.POST,
        })
    
    context = {
        'items': items,
        'suppliers': suppliers,
        'action_choices': StockHistory.ACTION_CHOICES,
    }
    return render(request, 'meal_requests/logistics/record_inventory_movement.html', context)


def _serialize_price_entry(entry):
    """Flatten a price history record for the month-details popup."""
    return {
        'id': entry.id,
        'price': str(entry.price),
        'currency': entry.currency,
        'effective_date': entry.effective_date.strftime('%Y-%m-%d'),
        'end_date': entry.end_date.strftime('%Y-%m-%d') if entry.end_date else None,
        'notes': entry.notes or '',
        'changed_by': entry.changed_by.username if entry.changed_by else '',
    }


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_price_history(request):
    """View price history for all items, structured as Jan-Dec per item"""
    import calendar
    from datetime import date as date_cls

    year_str = request.GET.get('year', '')
    try:
        year = int(year_str)
    except (ValueError, TypeError):
        year = timezone.now().year

    # Filters
    item_search = request.GET.get('item_search', '').strip()
    item_category = request.GET.get('item_category', '')
    supplier_search = request.GET.get('supplier_search', '').strip()
    supplier_filter = request.GET.get('supplier', '')
    active_tab = request.GET.get('tab', 'item')

    months = list(range(1, 13))
    month_names = [calendar.month_name[m] for m in months]

    # Months after the current one are left blank - no price is shown ahead of time
    current_month_start = timezone.localdate().replace(day=1)
    future_months = {m for m in months if date_cls(year, m, 1) > current_month_start}

    # --- Item price history matrix ---
    item_history_qs = InventoryItemPriceHistory.objects.select_related(
        'inventory_item', 'inventory_item__category', 'changed_by'
    ).all()

    # Apply item filters
    if item_search:
        item_history_qs = item_history_qs.filter(inventory_item__name__icontains=item_search)
    if item_category:
        item_history_qs = item_history_qs.filter(inventory_item__category__code=item_category)

    # Build a dict: item_id -> list of price history entries
    items_map = {}
    for h in item_history_qs:
        item = h.inventory_item
        if item.id not in items_map:
            items_map[item.id] = {
                'item': item,
                'entries': [],
            }
        items_map[item.id]['entries'].append(h)

    # For each item, determine the price effective for each month of the selected year
    price_entry_map = {}
    item_rows = []
    for item_id, data in items_map.items():
        entries = sorted(data['entries'], key=lambda e: e.effective_date)
        price_entry_map[f'item:{item_id}'] = [_serialize_price_entry(e) for e in entries]
        monthly_prices = [None] * 12
        for m_idx, m in enumerate(months):
            if m in future_months:
                continue
            last_of_month = date_cls(year, m, calendar.monthrange(year, m)[1])
            # The newest record effective on or before the end of the month is
            # the price shown; this also carries an unchanged price forward.
            best = None
            for e in entries:
                if e.effective_date <= last_of_month:
                    best = e
                else:
                    break
            if best:
                monthly_prices[m_idx] = {'price': best.price, 'currency': best.currency}
        item_rows.append({
            'item': data['item'],
            'monthly_prices': monthly_prices,
        })

    item_rows.sort(key=lambda r: r['item'].name)

    # --- Supplier price history matrix ---
    supplier_history_qs = ItemSupplierPriceHistory.objects.select_related(
        'item_supplier__inventory_item', 'item_supplier__inventory_item__category',
        'item_supplier__supplier', 'changed_by'
    ).all()

    # Apply supplier tab filters
    if supplier_search:
        supplier_history_qs = supplier_history_qs.filter(item_supplier__inventory_item__name__icontains=supplier_search)
    if supplier_filter:
        supplier_history_qs = supplier_history_qs.filter(item_supplier__supplier_id=supplier_filter)

    supplier_map = {}
    for h in supplier_history_qs:
        key = h.item_supplier_id
        if key not in supplier_map:
            supplier_map[key] = {
                'item_supplier': h.item_supplier,
                'entries': [],
            }
        supplier_map[key]['entries'].append(h)

    supplier_rows = []
    for key, data in supplier_map.items():
        entries = sorted(data['entries'], key=lambda e: e.effective_date)
        price_entry_map[f'supplier:{key}'] = [_serialize_price_entry(e) for e in entries]
        monthly_prices = [None] * 12
        for m_idx, m in enumerate(months):
            if m in future_months:
                continue
            last_of_month = date_cls(year, m, calendar.monthrange(year, m)[1])
            # The newest record effective on or before the end of the month is
            # the price shown; this also carries an unchanged price forward.
            best = None
            for e in entries:
                if e.effective_date <= last_of_month:
                    best = e
                else:
                    break
            if best:
                monthly_prices[m_idx] = {'price': best.price, 'currency': best.currency}
        supplier_rows.append({
            'item_supplier': data['item_supplier'],
            'monthly_prices': monthly_prices,
        })

    supplier_rows.sort(key=lambda r: r['item_supplier'].inventory_item.name)

    # Available years for the filter dropdown
    all_item_history = InventoryItemPriceHistory.objects.all()
    all_supplier_history = ItemSupplierPriceHistory.objects.all()
    available_years = set()
    for h in all_item_history:
        available_years.add(h.effective_date.year)
    for h in all_supplier_history:
        available_years.add(h.effective_date.year)
    available_years = sorted(available_years, reverse=True)
    if year not in available_years:
        available_years.insert(0, year)

    # Categories and suppliers for filter dropdowns
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')

    # Pagination
    from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
    per_page_str = request.GET.get('per_page', '10')
    try:
        per_page = int(per_page_str)
        if per_page not in [5, 10, 25, 50]:
            per_page = 10
    except (ValueError, TypeError):
        per_page = 10

    item_paginator = Paginator(item_rows, per_page)
    item_page_num = request.GET.get('item_page', 1)
    try:
        item_page_obj = item_paginator.page(item_page_num)
    except (PageNotAnInteger, EmptyPage):
        item_page_obj = item_paginator.page(1)

    supplier_paginator = Paginator(supplier_rows, per_page)
    supplier_page_num = request.GET.get('supplier_page', 1)
    try:
        supplier_page_obj = supplier_paginator.page(supplier_page_num)
    except (PageNotAnInteger, EmptyPage):
        supplier_page_obj = supplier_paginator.page(1)

    # Pad with empty rows to ensure minimum 5 rows displayed
    item_display_rows = list(item_page_obj.object_list)
    while len(item_display_rows) < 5:
        item_display_rows.append(None)

    supplier_display_rows = list(supplier_page_obj.object_list)
    while len(supplier_display_rows) < 5:
        supplier_display_rows.append(None)

    context = {
        'item_rows': item_display_rows,
        'item_page_obj': item_page_obj,
        'item_paginator': item_paginator,
        'supplier_rows': supplier_display_rows,
        'supplier_page_obj': supplier_page_obj,
        'supplier_paginator': supplier_paginator,
        'month_names': month_names,
        'year': year,
        'available_years': available_years,
        'item_search': item_search,
        'item_category': item_category,
        'supplier_search': supplier_search,
        'supplier_filter': supplier_filter,
        'active_tab': active_tab,
        'categories': categories,
        'suppliers': suppliers,
        'per_page': per_page,
        'per_page_options': [5, 10, 25, 50],
        'price_entry_map': price_entry_map,
        'future_months': future_months,
    }
    return render(request, 'meal_requests/logistics/price_history.html', context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@require_POST
@transaction.atomic
def logistics_price_history_entry(request):
    """Create or update a single price history record.

    Lets logistics correct or backfill past item/supplier prices straight from
    the price history matrix. After saving, any open-ended older record is
    closed so only the newest entry stays open, and the parent's current price
    is synced to the newest history record.
    """
    kind = request.POST.get('kind')
    if kind == 'item':
        history_model = InventoryItemPriceHistory
        parent_model = InventoryItem
        parent_field = 'inventory_item'
        currency_field = 'price_currency'
    elif kind == 'supplier':
        history_model = ItemSupplierPriceHistory
        parent_model = ItemSupplier
        parent_field = 'item_supplier'
        currency_field = 'currency'
    else:
        return JsonResponse({'success': False, 'error': 'Unknown price history type.'}, status=400)

    price_str = request.POST.get('price', '').strip()
    if not price_str:
        return JsonResponse({'success': False, 'error': 'Price is required.'}, status=400)
    try:
        price = Decimal(price_str)
    except (InvalidOperation, ValueError):
        return JsonResponse({'success': False, 'error': 'Invalid price value.'}, status=400)
    if price < 0:
        return JsonResponse({'success': False, 'error': 'Price cannot be negative.'}, status=400)

    currency = request.POST.get('currency', 'UGX').upper()
    if currency not in ('UGX', 'USD', 'EUR', 'GBP'):
        return JsonResponse({'success': False, 'error': 'Select a supported currency.'}, status=400)

    effective_str = request.POST.get('effective_date', '').strip()
    try:
        effective_date = datetime.strptime(effective_str, '%Y-%m-%d').date()
    except ValueError:
        return JsonResponse({'success': False, 'error': 'A valid effective date is required.'}, status=400)

    end_str = request.POST.get('end_date', '').strip()
    if end_str:
        try:
            end_date = datetime.strptime(end_str, '%Y-%m-%d').date()
        except ValueError:
            return JsonResponse({'success': False, 'error': 'Invalid end date.'}, status=400)
        if end_date < effective_date:
            return JsonResponse({'success': False, 'error': 'End date cannot be earlier than the effective date.'}, status=400)
    else:
        end_date = None

    notes = request.POST.get('notes', '').strip()

    history_id = request.POST.get('history_id', '').strip()
    if history_id:
        entry = get_object_or_404(history_model, id=history_id)
        parent = getattr(entry, parent_field)
        entry.price = price
        entry.currency = currency
        entry.effective_date = effective_date
        entry.end_date = end_date
        entry.notes = notes
        entry.changed_by = request.user
        entry.save(update_fields=['price', 'currency', 'effective_date', 'end_date', 'notes', 'changed_by'])
    else:
        subject_id = request.POST.get('subject_id', '').strip()
        parent = get_object_or_404(parent_model, id=subject_id)
        entry = history_model.objects.create(
            **{parent_field: parent},
            price=price, currency=currency,
            effective_date=effective_date, end_date=end_date,
            changed_by=request.user,
            notes=notes or 'Price recorded from history matrix',
        )

    # Normalise open-ended records: only the newest entry may run open-ended;
    # every earlier record ends the day before the next one starts.
    siblings = list(
        history_model.objects.filter(**{parent_field: parent}).order_by('effective_date', 'id')
    )
    for index, record in enumerate(siblings[:-1]):
        next_start = siblings[index + 1].effective_date
        if record.end_date is None or record.end_date >= next_start:
            record.end_date = next_start - timedelta(days=1)
            history_model.objects.filter(pk=record.pk).update(end_date=record.end_date)

    # Keep the parent's current price aligned with the newest history record.
    # A queryset .update() is used so the price-tracking signals do not record
    # a duplicate history entry for today.
    latest = siblings[-1] if siblings else None
    if latest:
        parent_model.objects.filter(pk=parent.pk).update(
            price=latest.price, **{currency_field: latest.currency}
        )

    return JsonResponse({'success': True})


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_supplier_quotes(request):
    """Compare supplier quotes per item without mixing currencies."""
    query = request.GET.get('q', '').strip()
    category = request.GET.get('category', '')
    links = ItemSupplier.objects.select_related(
        'inventory_item', 'inventory_item__category', 'supplier'
    ).filter(supplier__is_active=True)
    if query:
        links = links.filter(
            Q(inventory_item__name__icontains=query) |
            Q(supplier__name__icontains=query)
        )
    if category:
        links = links.filter(inventory_item__category_id=category)
    links = list(links.order_by('inventory_item__name', 'currency', 'price', 'supplier__name'))
    lowest = {}
    for link in links:
        key = (link.inventory_item_id, link.currency)
        lowest[key] = min(lowest.get(key, link.price), link.price)
    for link in links:
        link.is_lowest_quote = link.price == lowest[(link.inventory_item_id, link.currency)]
    return render(request, 'meal_requests/logistics/supplier_quotes.html', {
        'links': links,
        'categories': ItemCategory.objects.filter(is_active=True).order_by('name'),
        'query': query,
        'selected_category': category,
    })


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_supplier_list(request):
    """List all suppliers"""
    search_query = request.GET.get('search', '')
    suppliers = Supplier.objects.all().order_by('name')
    
    if search_query:
        suppliers = suppliers.filter(
            Q(name__icontains=search_query) |
            Q(contact_person__icontains=search_query) |
            Q(phone__icontains=search_query) |
            Q(email__icontains=search_query)
        )
    
    # Annotate with item counts
    supplier_list = []
    for s in suppliers:
        item_count = s.item_links.filter(is_active=True).count()
        supplier_list.append({
            'supplier': s,
            'item_count': item_count,
        })
    
    context = {
        'supplier_list': supplier_list,
        'search_query': search_query,
    }
    return render(request, 'meal_requests/logistics/supplier_list.html', context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_add_supplier(request):
    """Add a new supplier"""
    if request.method == 'POST':
        name = request.POST.get('name')
        contact_person = request.POST.get('contact_person', '')
        phone = request.POST.get('phone', '')
        email = request.POST.get('email', '')
        address = request.POST.get('address', '')
        is_active = request.POST.get('is_active') == 'on'
        
        if name:
            Supplier.objects.create(
                name=name,
                contact_person=contact_person,
                phone=phone,
                email=email,
                address=address,
                is_active=is_active,
            )
            messages.success(request, f'Supplier "{name}" added successfully!')
            return redirect('logistics_supplier_list')
        else:
            messages.error(request, 'Supplier name is required.')
    
    return render(request, 'meal_requests/logistics/supplier_form.html', {'action': 'Add'})


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_supplier_detail(request, supplier_id):
    """View supplier details with items supplied and stock movements"""
    supplier = get_object_or_404(Supplier, id=supplier_id)

    # Get filter parameters
    fin_date_from = request.GET.get('fin_date_from', '')
    fin_date_to = request.GET.get('fin_date_to', '')
    fin_item = request.GET.get('fin_item', '')

    # All items this supplier supplies
    item_links = ItemSupplier.objects.filter(supplier=supplier, is_active=True).select_related(
        'inventory_item', 'inventory_item__category'
    ).order_by('inventory_item__name')

    all_item_links = ItemSupplier.objects.filter(supplier=supplier).select_related('inventory_item')

    # Stock movements from this supplier
    stock_movements = StockHistory.objects.filter(
        supplier=supplier
    ).select_related('inventory_item', 'changed_by').order_by('-changed_at')[:50]

    # Stats
    total_items = item_links.count()
    stock_in_by_unit = StockHistory.objects.filter(
        supplier=supplier, action__in=['ADD', 'REQUISITION']
    ).values('inventory_item__unit').annotate(total=Sum('quantity_changed')).order_by(
        'inventory_item__unit')
    total_stock_in_display = ' · '.join(
        f"{row['total'] or 0} {row['inventory_item__unit']}"
        for row in stock_in_by_unit
    ) or '0'
    preferred_count = item_links.filter(is_preferred=True).count()

    # Stock In report — individual records with price and new stock
    item_ids = list(all_item_links.values_list('inventory_item_id', flat=True).distinct())

    # Preserve historical links for reporting even if no longer active.
    price_map, supplier_currency_map = {}, {}
    for link in all_item_links.order_by('-is_active', '-updated_at'):
        price_map.setdefault(link.inventory_item_id, link.price)
        supplier_currency_map.setdefault(link.inventory_item_id, link.currency)

    stock_in_records = StockHistory.objects.filter(
        supplier=supplier, action__in=['ADD', 'REQUISITION'],
        inventory_item_id__in=item_ids,
    ).select_related('inventory_item', 'inventory_item__category', 'changed_by').order_by('-changed_at')[:200]

    report_rows = []
    for record in stock_in_records:
        price = record.unit_cost if record.unit_cost is not None else price_map.get(
            record.inventory_item_id, Decimal('0.00'))
        currency = record.currency if record.unit_cost is not None else supplier_currency_map.get(
            record.inventory_item_id, 'UGX')
        qty = record.quantity_changed
        line_value = price * qty
        report_rows.append({
            'date': record.changed_at,
            'item_name': record.inventory_item.name,
            'category': record.inventory_item.category.name if record.inventory_item.category else '—',
            'unit': record.inventory_item.unit,
            'quantity': qty,
            'price': price,
            'line_value': line_value,
            'currency': currency,
            'new_stock': record.new_stock,
            'action': record.action,
            'changed_by': record.changed_by.username if record.changed_by else 'System',
            'notes': record.notes,
        })

    # Financial Report - aggregated by item with filters
    financial_data = StockHistory.objects.filter(
        supplier=supplier, action__in=['ADD', 'REQUISITION'],
        inventory_item_id__in=item_ids,
    ).select_related('inventory_item', 'inventory_item__category', 'changed_by').order_by('-changed_at')

    # Apply date filters
    if fin_date_from:
        financial_data = financial_data.filter(changed_at__date__gte=fin_date_from)
    if fin_date_to:
        financial_data = financial_data.filter(changed_at__date__lte=fin_date_to)

    # Apply item filter
    if fin_item:
        financial_data = financial_data.filter(inventory_item_id=fin_item)

    financial_rows = []
    currency_totals = {}
    item_currency_totals = {}
    total_purchases = financial_data.count()
    for index, record in enumerate(financial_data.iterator()):
        price = record.unit_cost if record.unit_cost is not None else price_map.get(
            record.inventory_item_id, Decimal('0.00'))
        currency = record.currency if record.unit_cost is not None else supplier_currency_map.get(
            record.inventory_item_id, 'UGX')
        qty = record.quantity_changed or Decimal('0.00')
        line_value = price * qty
        currency_totals[currency] = currency_totals.get(currency, Decimal('0')) + line_value
        key = (currency, record.inventory_item_id)
        old_qty, old_value = item_currency_totals.get(key, (Decimal('0'), Decimal('0')))
        item_currency_totals[key] = (old_qty + qty, old_value + line_value)
        if index < 200:
            financial_rows.append({
                'date': record.changed_at,
                'item_name': record.inventory_item.name,
                'category': record.inventory_item.category.name if record.inventory_item.category else '—',
                'unit': record.inventory_item.unit,
                'quantity': qty,
                'price': price,
                'line_value': line_value,
                'currency': currency,
                'changed_by': record.changed_by.username if record.changed_by else 'System',
            })
    total_value_display = ' · '.join(
        f'{currency} {value:,.0f}' for currency, value in sorted(currency_totals.items())
    ) or '0'
    avg_price = None
    avg_price_display = 'Select one item for a meaningful unit average'
    if fin_item and len(item_currency_totals) == 1:
        (avg_currency, _), (qty, value) = next(iter(item_currency_totals.items()))
        if qty > 0:
            avg_price = value / qty
            avg_price_display = f'{avg_currency} {avg_price:,.2f} / {InventoryItem.objects.get(pk=fin_item).unit}'

    context = {
        'supplier': supplier,
        'item_links': item_links,
        'stock_movements': stock_movements,
        'total_items': total_items,
        'total_stock_in': total_stock_in_display,
        'preferred_count': preferred_count,
        'report_rows': report_rows,
        'financial_rows': financial_rows,
        'total_purchases': total_purchases,
        'total_value': sum(currency_totals.values(), Decimal('0')),
        'total_value_display': total_value_display,
        'currency_totals': currency_totals,
        'avg_price': avg_price,
        'avg_price_display': avg_price_display,
        'fin_date_from': fin_date_from,
        'fin_date_to': fin_date_to,
        'fin_item': fin_item,
    }
    return render(request, 'meal_requests/logistics/supplier_detail.html', context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def supplier_financial_report_ajax(request, supplier_id):
    """AJAX endpoint for financial report filtering"""
    supplier = get_object_or_404(Supplier, id=supplier_id)

    fin_date_from = request.GET.get('fin_date_from', '')
    fin_date_to = request.GET.get('fin_date_to', '')
    fin_item = request.GET.get('fin_item', '')

    item_links = ItemSupplier.objects.filter(supplier=supplier).select_related(
        'inventory_item', 'inventory_item__category'
    ).order_by('inventory_item__name')

    item_ids = list(ItemSupplier.objects.filter(
        supplier=supplier).values_list('inventory_item_id', flat=True).distinct())
    price_map = {link.inventory_item_id: link.price for link in item_links}
    supplier_currency_map = {link.inventory_item_id: link.currency for link in item_links}

    financial_data = StockHistory.objects.filter(
        supplier=supplier, action__in=['ADD', 'REQUISITION'],
        inventory_item_id__in=item_ids,
    ).select_related('inventory_item', 'inventory_item__category', 'changed_by').order_by('-changed_at')

    if fin_date_from:
        financial_data = financial_data.filter(changed_at__date__gte=fin_date_from)
    if fin_date_to:
        financial_data = financial_data.filter(changed_at__date__lte=fin_date_to)
    if fin_item:
        financial_data = financial_data.filter(inventory_item_id=fin_item)

    financial_rows = []
    currency_totals = {}
    item_currency_totals = {}
    total_purchases = financial_data.count()
    for index, record in enumerate(financial_data.iterator()):
        price = record.unit_cost if record.unit_cost is not None else price_map.get(
            record.inventory_item_id, Decimal('0.00'))
        currency = record.currency if record.unit_cost is not None else supplier_currency_map.get(
            record.inventory_item_id, 'UGX')
        qty = record.quantity_changed or Decimal('0.00')
        line_value = price * qty
        currency_totals[currency] = currency_totals.get(currency, Decimal('0')) + line_value
        key = (currency, record.inventory_item_id)
        old_qty, old_value = item_currency_totals.get(key, (Decimal('0'), Decimal('0')))
        item_currency_totals[key] = (old_qty + qty, old_value + line_value)
        if index < 200:
            financial_rows.append({
                'date': record.changed_at.strftime('%Y-%m-%d %H:%M'),
                'item_name': record.inventory_item.name,
                'category': record.inventory_item.category.name if record.inventory_item.category else '—',
                'unit': record.inventory_item.unit,
                'quantity': str(qty),
                'price': str(price),
                'line_value': str(line_value),
                'currency': currency,
                'changed_by': record.changed_by.username if record.changed_by else 'System',
            })
    total_value = sum(currency_totals.values(), Decimal('0'))
    total_value_display = ' · '.join(
        f'{currency} {value:,.0f}' for currency, value in sorted(currency_totals.items())
    ) or '0'
    avg_price_display = 'Select one item for a meaningful unit average'
    if fin_item and len(item_currency_totals) == 1:
        (avg_currency, _), (qty, value) = next(iter(item_currency_totals.items()))
        if qty > 0:
            avg_price_display = f'{avg_currency} {value / qty:,.2f}'

    return JsonResponse({
        'financial_rows': financial_rows,
        'total_purchases': total_purchases,
        'total_value': str(total_value),
        'total_value_display': total_value_display,
        'avg_price_display': avg_price_display,
    })


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@transaction.atomic
def logistics_edit_supplier(request, supplier_id):
    """Edit an existing supplier and the items it supplies"""
    supplier = get_object_or_404(Supplier, id=supplier_id)
    
    if request.method == 'POST':
        supplier.name = request.POST.get('name')
        supplier.contact_person = request.POST.get('contact_person', '')
        supplier.phone = request.POST.get('phone', '')
        supplier.email = request.POST.get('email', '')
        supplier.address = request.POST.get('address', '')
        supplier.is_active = request.POST.get('is_active') == 'on'
        supplier.save()
        
        # Update the items this supplier supplies
        selected_ids = set()
        for raw_id in request.POST.getlist('item_ids'):
            try:
                selected_ids.add(int(raw_id))
            except (TypeError, ValueError):
                continue
        
        # Remove links that were unselected
        ItemSupplier.objects.filter(supplier=supplier, is_active=True).exclude(
            inventory_item_id__in=selected_ids
        ).update(is_active=False, is_preferred=False)
        
        # Create/update links for the selected items
        for item_id in selected_ids:
            item = InventoryItem.objects.filter(id=item_id).first()
            if not item:
                continue
            
            raw_price = request.POST.get(f'price_{item_id}', '')
            try:
                price = Decimal(raw_price) if raw_price not in ('', None) else (item.price or Decimal('0.00'))
            except (InvalidOperation, TypeError):
                price = item.price or Decimal('0.00')
            currency = request.POST.get(
                f'currency_{item_id}', item.price_currency or 'UGX').upper()
            if currency not in ('UGX', 'USD', 'EUR', 'GBP'):
                currency = item.price_currency or 'UGX'
            
            raw_lead_time = request.POST.get(f'lead_time_{item_id}', '')
            try:
                lead_time_days = int(raw_lead_time) if raw_lead_time not in ('', None) else 0
            except (TypeError, ValueError):
                lead_time_days = 0
            
            is_preferred = request.POST.get(f'preferred_{item_id}') == 'on'
            if is_preferred:
                ItemSupplier.objects.filter(
                    inventory_item=item, is_active=True, is_preferred=True
                ).exclude(supplier=supplier).update(is_preferred=False)
            ItemSupplier.objects.update_or_create(
                inventory_item=item,
                supplier=supplier,
                defaults={
                    'price': price,
                    'currency': currency,
                    'lead_time_days': max(lead_time_days, 0),
                    'is_preferred': is_preferred,
                    'is_active': True,
                },
            )
        
        messages.success(request, f'Supplier "{supplier.name}" updated successfully!')
        return redirect('logistics_supplier_detail', supplier_id=supplier.id)
    
    existing_links = {
        link.inventory_item_id: link
        for link in ItemSupplier.objects.filter(supplier=supplier, is_active=True)
    }
    
    item_rows = []
    for item in InventoryItem.objects.select_related('category').order_by('name'):
        link = existing_links.get(item.id)
        item_rows.append({
            'item': item,
            'selected': link is not None,
            'price': link.price if link else (item.price or Decimal('0.00')),
            'currency': link.currency if link else (item.price_currency or 'UGX'),
            'lead_time_days': link.lead_time_days if link else 0,
            'is_preferred': link.is_preferred if link else False,
        })
    
    return render(request, 'meal_requests/logistics/supplier_form.html', {
        'supplier': supplier,
        'action': 'Edit',
        'item_rows': item_rows,
        'selected_count': len(existing_links),
    })


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def logistics_delete_supplier(request, supplier_id):
    """Deactivate a supplier without destroying purchasing and price history."""
    supplier = get_object_or_404(Supplier, id=supplier_id)
    
    if request.method == 'POST':
        supplier_name = supplier.name
        supplier.is_active = False
        supplier.save(update_fields=['is_active', 'updated_at'])
        ItemSupplier.objects.filter(supplier=supplier, is_active=True).update(
            is_active=False, is_preferred=False)
        messages.success(request, f'Supplier "{supplier_name}" deactivated; its purchase and price history was retained.')
        return redirect('logistics_supplier_list')
    
    return render(request, 'meal_requests/logistics/delete_supplier.html', {'supplier': supplier})

@login_required
def food_stock_requisition_list(request):
    """List all food stock requisitions for nurses"""
    # Get filter parameters
    status = request.GET.get('status')
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    
    # Base queryset for nurse - only their own requisitions
    requisitions = FoodStockRequisition.objects.filter(
        requestor=request.user
    ).select_related('ward').order_by('-created_at')
    
    # Apply filters
    if status:
        requisitions = requisitions.filter(status=status)
    if date_from:
        requisitions = requisitions.filter(order_date__gte=date_from)
    if date_to:
        requisitions = requisitions.filter(order_date__lte=date_to)
    
    # Statistics
    total_requisitions = FoodStockRequisition.objects.filter(requestor=request.user).count()
    pending_requisitions = FoodStockRequisition.objects.filter(
        requestor=request.user,
        status__in=['DRAFT', 'SUBMITTED']
    ).count()
    approved_requisitions = FoodStockRequisition.objects.filter(
        requestor=request.user,
        status__in=['HOD_APPROVED', 'KITCHEN_APPROVED', 'RECEIVED']
    ).count()
    
    # Ensure minimum 5 items for tables
    requisitions_list = list(requisitions)
    
    context = {
        'requisitions': requisitions_list,
        'total_requisitions': total_requisitions,
        'pending_requisitions': pending_requisitions,
        'approved_requisitions': approved_requisitions,
    }
    return render(request, 'meal_requests/nurse/food_stock_requisition_list.html', context)


@login_required
def create_food_stock_requisition(request):
    """Create a new food stock requisition"""
    if request.method == 'POST':
        form = FoodStockRequisitionForm(request.POST)
        item_formset = FoodStockRequisitionItemFormSet(request.POST)
        
        if form.is_valid() and item_formset.is_valid():
            requisition = form.save(commit=False)
            requisition.requestor = request.user
            
            # Check if submitting or saving as draft
            if 'submit' in request.POST:
                requisition.status = 'SUBMITTED'
                requisition.submitted_at = timezone.now()
            else:
                requisition.status = 'DRAFT'
            
            requisition.save()
            
            # Save items
            item_formset.instance = requisition
            item_formset.save()
            
            if requisition.status == 'SUBMITTED':
                message = f'Food stock requisition {requisition.requisition_number} submitted successfully!'
            else:
                message = f'Food stock requisition {requisition.requisition_number} saved as draft.'
            
            messages.success(request, message)
            return redirect('food_stock_requisition_list')
        else:
            # Log validation errors
            import logging
            logger = logging.getLogger(__name__)
            if not form.is_valid():
                logger.error(f"Form errors: {form.errors}")
            if not item_formset.is_valid():
                logger.error(f"Item formset errors: {item_formset.errors}")
                logger.error(f"Item formset non_form_errors: {item_formset.non_form_errors()}")
    else:
        form = FoodStockRequisitionForm()
        item_formset = FoodStockRequisitionItemFormSet(queryset=FoodStockRequisitionItem.objects.none())
    
    context = {
        'form': form,
        'item_formset': item_formset,
    }
    return render(request, 'meal_requests/nurse/create_food_stock_requisition.html', context)


@login_required
def view_food_stock_requisition(request, requisition_id):
    """View food stock requisition details"""
    requisition = get_object_or_404(FoodStockRequisition, id=requisition_id)
    
    # Check permissions - nurses can only view their own requisitions
    if hasattr(request.user, 'profile'):
        if request.user.profile.role == 'NURSE' and requisition.requestor != request.user:
            messages.error(request, 'You do not have permission to view this requisition.')
            return redirect('food_stock_requisition_list')
    
    context = {
        'requisition': requisition,
        'items': requisition.items.all(),
    }
    return render(request, 'meal_requests/nurse/view_food_stock_requisition.html', context)


@login_required
def edit_food_stock_requisition(request, requisition_id):
    """Edit an existing food stock requisition (only if DRAFT status)"""
    requisition = get_object_or_404(FoodStockRequisition, id=requisition_id, requestor=request.user)
    
    if requisition.status not in ['DRAFT']:
        messages.error(request, 'Cannot edit submitted requisitions.')
        return redirect('view_food_stock_requisition', requisition_id=requisition_id)
    
    if request.method == 'POST':
        form = FoodStockRequisitionForm(request.POST, instance=requisition)
        item_formset = FoodStockRequisitionItemFormSet(request.POST, instance=requisition)
        
        if form.is_valid() and item_formset.is_valid():
            requisition = form.save(commit=False)
            
            if 'submit' in request.POST:
                requisition.status = 'SUBMITTED'
                requisition.submitted_at = timezone.now()
            
            requisition.save()
            item_formset.save()
            
            messages.success(request, 'Food stock requisition updated successfully!')
            return redirect('food_stock_requisition_list')
    else:
        form = FoodStockRequisitionForm(instance=requisition)
        item_formset = FoodStockRequisitionItemFormSet(instance=requisition)
    
    context = {
        'form': form,
        'item_formset': item_formset,
        'requisition': requisition,
    }
    return render(request, 'meal_requests/nurse/edit_food_stock_requisition.html', context)


@login_required
def print_food_stock_requisition(request, requisition_id):
    """Print view for food stock requisition"""
    requisition = get_object_or_404(FoodStockRequisition, id=requisition_id)
    
    # Check permissions
    if hasattr(request.user, 'profile'):
        if request.user.profile.role == 'NURSE' and requisition.requestor != request.user:
            messages.error(request, 'You do not have permission to view this requisition.')
            return redirect('food_stock_requisition_list')
    
    context = {
        'requisition': requisition,
        'items': requisition.items.all(),
    }
    return render(request, 'meal_requests/nurse/print_food_stock_requisition.html', context)


@login_required
def approve_food_stock_requisition(request, requisition_id):
    """HOD approve food stock requisition"""
    requisition = get_object_or_404(FoodStockRequisition, id=requisition_id)
    
    if request.method == 'POST':
        action = request.POST.get('action')
        
        # Check if it's an AJAX request
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        
        if action == 'hod_approve':
            requisition.status = 'HOD_APPROVED'
            requisition.hod_name = request.user.get_full_name() or request.user.username
            requisition.hod_approved_at = timezone.now()
            requisition.hod_signature = request.user.username
            requisition.save()
            
            if is_ajax:
                return JsonResponse({
                    'success': True,
                    'message': f'Requisition {requisition.requisition_number} approved successfully!',
                    'new_status': 'HOD_APPROVED',
                    'status_display': 'HOD Approved'
                })
            
            messages.success(request, f'Requisition {requisition.requisition_number} approved successfully!')
            return redirect('nurse_dashboard')
        
        elif action == 'hod_reject':
            requisition.status = 'REJECTED'
            requisition.save()
            
            if is_ajax:
                return JsonResponse({
                    'success': True,
                    'message': f'Requisition {requisition.requisition_number} rejected.',
                    'new_status': 'REJECTED',
                    'status_display': 'Rejected'
                })
            
            messages.warning(request, f'Requisition {requisition.requisition_number} rejected.')
            return redirect('nurse_dashboard')
        
        if is_ajax:
            return JsonResponse({'success': False, 'message': 'Invalid action'}, status=400)
    
    context = {
        'requisition': requisition,
        'items': requisition.items.all(),
    }
    return render(request, 'meal_requests/nurse/approve_food_requisition.html', context)


@login_required
@csrf_exempt
def create_food_stock_requisition_ajax(request):
    """AJAX endpoint to create food stock requisition from modal"""
    if request.method == 'POST':
        try:
            import json
            
            # Create requisition
            requisition = FoodStockRequisition()
            requisition.requestor = request.user
            requisition.ward_id = request.POST.get('ward')
            requisition.order_date = request.POST.get('order_date')
            requisition.requestor_name = request.POST.get('requestor_name')
            requisition.notes = request.POST.get('notes', '')
            
            # Set status based on action
            action = request.POST.get('action', 'draft')
            if action == 'submit':
                requisition.status = 'SUBMITTED'
                requisition.submitted_at = timezone.now()
            else:
                requisition.status = 'DRAFT'
            
            requisition.save()
            
            # Parse and create items
            items_json = request.POST.get('items')
            if items_json:
                items_data = json.loads(items_json)
                for item_data in items_data:
                    # Get inventory item if ID is provided
                    inventory_item = None
                    if item_data.get('inventory_id'):
                        try:
                            inventory_item = InventoryItem.objects.get(id=item_data['inventory_id'])
                        except InventoryItem.DoesNotExist:
                            pass
                    
                    FoodStockRequisitionItem.objects.create(
                        requisition=requisition,
                        inventory_item=inventory_item,
                        item_number=item_data['number'],
                        item_description=item_data['description'],
                        unit=item_data['unit'],
                        weekly_stock=float(item_data['weekly_stock']) if item_data['weekly_stock'] else 0,
                        in_stock=float(item_data['in_stock']) if item_data['in_stock'] else 0,
                        request_quantity=float(item_data['request']) if item_data['request'] else 0
                    )
            
            message = f'Requisition {requisition.requisition_number} '
            if action == 'submit':
                message += 'submitted successfully!'
            else:
                message += 'saved as draft.'
            
            return JsonResponse({
                'success': True,
                'message': message,
                'requisition_id': requisition.id
            })
            
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error creating food stock requisition: {str(e)}")
            return JsonResponse({
                'success': False,
                'message': f'Error: {str(e)}'
            }, status=400)
    
    return JsonResponse({'success': False, 'message': 'Invalid request'}, status=400)


# ==================== API VIEWS ====================

@login_required
def get_wards_by_department(request, department_id):
    """API endpoint to get wards by department"""
    wards = Ward.objects.filter(
        department_id=department_id,
        is_active=True
    ).values('id', 'name', 'ward_type')
    
    return JsonResponse(list(wards), safe=False)


@csrf_exempt
def get_inventory_items(request):
    """API endpoint to get all inventory items"""
    # Check if user is authenticated
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentication required'}, status=401)

    items = InventoryItem.objects.filter(
        visible_in_food_stock=True
    ).values(
        'id', 'name', 'category', 'unit', 'current_stock', 'minimum_stock'
    ).order_by('category', 'name')

    return JsonResponse(list(items), safe=False)


# ==================== KITCHEN INVENTORY MANAGEMENT ====================

@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def kitchen_inventory_list(request):
    """Kitchen inventory list and management"""
    search_query = request.GET.get('search', '')
    category = request.GET.get('category', '')
    status_filter = request.GET.get('status', '')  # low / ok / out
    expiry_filter = request.GET.get('expiry', '')  # soon / expired / no_date
    
    items = InventoryItem.objects.all()
    
    if search_query:
        items = items.filter(
            Q(name__icontains=search_query) | 
            Q(category__name__icontains=search_query)
        )
    
    if category:
        items = items.filter(category_id=category)

    if status_filter == 'low':
        items = items.filter(current_stock__lte=F('minimum_stock'), current_stock__gt=0)
    elif status_filter == 'ok':
        items = items.filter(current_stock__gt=F('minimum_stock'))
    elif status_filter == 'out':
        items = items.filter(current_stock__lte=0)

    today = timezone.localdate()
    soon_threshold = today + timedelta(days=7)

    if expiry_filter == 'soon':
        items = items.filter(expiry_date__gte=today, expiry_date__lte=soon_threshold)
    elif expiry_filter == 'expired':
        items = items.filter(expiry_date__lt=today)
    elif expiry_filter == 'no_date':
        items = items.filter(expiry_date__isnull=True)

    items = items.select_related('category', 'subcategory').prefetch_related(
        Prefetch('supplier_links',
                 queryset=ItemSupplier.objects.filter(is_active=True).select_related('supplier'),
                 to_attr='active_supplier_links')
    ).order_by('category__name', 'name')
    
    # Get all active categories
    from .models import ItemCategory
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    
    # Statistics
    total_items = InventoryItem.objects.count()
    low_stock_items = InventoryItem.objects.filter(current_stock__lte=F('minimum_stock')).count()
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')

    # Expiry tracking
    soon_expiring_qs = InventoryItem.objects.filter(expiry_date__gte=today, expiry_date__lte=soon_threshold)
    expired_qs = InventoryItem.objects.filter(expiry_date__lt=today)

    soon_expiring_items = list(soon_expiring_qs.order_by('expiry_date', 'name')[:5])
    expired_items = list(expired_qs.order_by('expiry_date', 'name')[:5])
    soon_expiring_count = soon_expiring_qs.count()
    expired_count = expired_qs.count()
    
    # Ensure minimum 5 items for tables
    items_list = list(items)
    
    # Get all items for visibility management (unfiltered)
    all_items = InventoryItem.objects.select_related('category').order_by('category__name', 'name')
    
    context = {
        'items': items_list,
        'all_items': all_items,
        'categories': categories,
        'suppliers': suppliers,
        'total_items': total_items,
        'low_stock_items': low_stock_items,
        'search_query': search_query,
        'selected_category': category,
        'selected_status': status_filter,
        'selected_expiry': expiry_filter,
        'soon_expiring_items': soon_expiring_items,
        'expired_items': expired_items,
        'soon_expiring_count': soon_expiring_count,
        'expired_count': expired_count,
    }
    return render(request, 'meal_requests/kitchen/inventory_list.html', context)


@login_required
@require_POST
def update_inventory_visibility(request):
    """Update visibility settings for inventory items in food stock requisitions"""
    try:
        data = json.loads(request.body)
        visible_items = data.get('visible_items', [])
        
        # Update all inventory items
        InventoryItem.objects.all().update(visible_in_food_stock=False)
        
        # Set visible items to True
        if visible_items:
            InventoryItem.objects.filter(id__in=visible_items).update(visible_in_food_stock=True)
        
        return JsonResponse({
            'success': True,
            'message': f'Updated visibility for {len(visible_items)} items'
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': f'Error: {str(e)}'
        }, status=400)


@login_required
def consumption_cost_report(request):
    """Generate consumption cost report with monthly matrix format"""
    from collections import defaultdict
    import calendar

    # Get year parameter
    year_raw = request.GET.get('year')
    try:
        year = int(year_raw) if year_raw else timezone.localdate().year
    except (TypeError, ValueError):
        year = timezone.localdate().year
    currency = request.GET.get('currency', 'UGX').upper()
    if currency not in ('UGX', 'USD', 'EUR', 'GBP'):
        currency = 'UGX'

    # Get item filter
    item_filter = request.GET.get('item', '')

    # Get all inventory items
    items = InventoryItem.objects.all().order_by('name')
    if item_filter:
        items = items.filter(name__icontains=item_filter)

    # Get stock movements for the entire year
    start_date = datetime(year, 1, 1).date()
    end_date = datetime(year, 12, 31).date()

    consumption_movements = StockHistory.objects.filter(
        action='DEDUCT',
        currency=currency,
        changed_at__date__gte=start_date,
        changed_at__date__lte=end_date
    ).select_related('inventory_item')

    # Create matrix: items x months
    month_names = [calendar.month_name[i] for i in range(1, 13)]
    item_month_data = defaultdict(lambda: defaultdict(lambda: {'quantity': 0, 'cost': 0}))

    for movement in consumption_movements:
        item = movement.inventory_item
        month = movement.changed_at.month
        quantity = abs(movement.quantity_changed)
        unit_cost = movement.unit_cost
        if unit_cost is None:
            unit_cost = item.price if item.price_currency == currency else Decimal('0')
        cost = quantity * unit_cost

        item_month_data[item.id][month]['quantity'] += quantity
        item_month_data[item.id][month]['cost'] += cost

    # Structure data for template
    matrix_data = []
    for item in items:
        row_data = {
            'item_id': item.id,
            'item_name': item.name,
            'unit': item.unit,
            'months': []
        }
        
        for month_num in range(1, 13):
            month_data = item_month_data[item.id].get(month_num, {'quantity': 0, 'cost': 0})
            row_data['months'].append({
                'month': month_num,
                'month_name': month_names[month_num - 1],
                'quantity': month_data['quantity'],
                'cost': month_data['cost']
            })
        
        # Calculate row totals
        row_data['total_quantity'] = sum(m['quantity'] for m in row_data['months'])
        row_data['total_cost'] = sum(m['cost'] for m in row_data['months'])
        
        matrix_data.append(row_data)

    # Calculate column totals
    column_totals = []
    for month_num in range(1, 13):
        month_quantity = sum(row['months'][month_num - 1]['quantity'] for row in matrix_data)
        month_cost = sum(row['months'][month_num - 1]['cost'] for row in matrix_data)
        column_totals.append({
            'quantity': month_quantity,
            'cost': month_cost
        })

    # Grand totals
    grand_total_quantity = sum(row['total_quantity'] for row in matrix_data)
    grand_total_cost = sum(row['total_cost'] for row in matrix_data)

    # Year range for dropdown
    current_year = timezone.now().year
    year_range = range(current_year - 5, current_year + 2)

    if request.GET.get('export') == 'excel':
        from io import BytesIO
        from openpyxl import Workbook
        from openpyxl.chart import LineChart, Reference
        from openpyxl.worksheet.datavalidation import DataValidation
        from openpyxl.workbook.defined_name import DefinedName
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = 'Consumption Report'
        worksheet.sheet_view.showGridLines = False

        last_column = 28
        worksheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_column)
        title_cell = worksheet.cell(row=1, column=1, value=f'Consumption Cost Report — {year}')
        title_cell.font = Font(name='Segoe UI', size=16, bold=True, color='FFFFFF')
        title_cell.fill = PatternFill('solid', fgColor='D11E20')
        title_cell.alignment = Alignment(vertical='center')
        worksheet.row_dimensions[1].height = 30

        filter_label = f'Item filter: {item_filter}' if item_filter else 'Items: All'
        worksheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=last_column)
        worksheet.cell(row=2, column=1, value=f'{filter_label} | Generated {timezone.localtime().strftime("%d %b %Y %H:%M")}')

        header_fill = PatternFill('solid', fgColor='A01518')
        header_font = Font(name='Segoe UI', bold=True, color='FFFFFF')
        worksheet.merge_cells(start_row=4, start_column=1, end_row=5, end_column=1)
        worksheet.merge_cells(start_row=4, start_column=2, end_row=5, end_column=2)
        worksheet.cell(row=4, column=1, value='Item')
        worksheet.cell(row=4, column=2, value='Unit')
        for column_index, month_name in enumerate(month_names):
            start_column = 3 + column_index * 2
            worksheet.merge_cells(start_row=4, start_column=start_column, end_row=4, end_column=start_column + 1)
            worksheet.cell(row=4, column=start_column, value=month_name)
            worksheet.cell(row=5, column=start_column, value='Quantity')
            worksheet.cell(row=5, column=start_column + 1, value=f'Cost ({currency})')
        totals_start = 27
        worksheet.merge_cells(start_row=4, start_column=totals_start, end_row=4, end_column=last_column)
        worksheet.cell(row=4, column=totals_start, value='Year Total')
        worksheet.cell(row=5, column=totals_start, value='Quantity')
        worksheet.cell(row=5, column=last_column, value=f'Cost ({currency})')

        for row_number in (4, 5):
            for cell in worksheet[row_number]:
                if cell.column <= last_column:
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal='center', vertical='center')

        for row_number, row_data in enumerate(matrix_data, start=6):
            worksheet.cell(row=row_number, column=1, value=row_data['item_name'])
            worksheet.cell(row=row_number, column=2, value=row_data['unit'])
            for month_index, month_data in enumerate(row_data['months']):
                quantity_column = 3 + month_index * 2
                quantity_cell = worksheet.cell(row=row_number, column=quantity_column, value=float(month_data['quantity']))
                cost_cell = worksheet.cell(row=row_number, column=quantity_column + 1, value=float(month_data['cost']))
                quantity_cell.number_format = '#,##0.##'
                cost_cell.number_format = f'"{currency}" #,##0.00'
            worksheet.cell(row=row_number, column=totals_start, value=float(row_data['total_quantity'])).number_format = '#,##0.##'
            worksheet.cell(row=row_number, column=last_column, value=float(row_data['total_cost'])).number_format = f'"{currency}" #,##0.00'
            if row_number % 2 == 0:
                for cell in worksheet[row_number]:
                    cell.fill = PatternFill('solid', fgColor='F5F7FA')

        total_row = len(matrix_data) + 6
        worksheet.cell(row=total_row, column=1, value='Monthly Totals')
        for month_index, column_data in enumerate(column_totals):
            quantity_column = 3 + month_index * 2
            worksheet.cell(row=total_row, column=quantity_column, value=float(column_data['quantity'])).number_format = '#,##0.##'
            worksheet.cell(row=total_row, column=quantity_column + 1, value=float(column_data['cost'])).number_format = f'"{currency}" #,##0.00'
        worksheet.cell(row=total_row, column=totals_start, value=float(grand_total_quantity)).number_format = '#,##0.##'
        worksheet.cell(row=total_row, column=last_column, value=float(grand_total_cost)).number_format = f'"{currency}" #,##0.00'
        for cell in worksheet[total_row]:
            cell.font = Font(name='Segoe UI', bold=True)
            cell.fill = PatternFill('solid', fgColor='E9EEF5')

        worksheet.column_dimensions['A'].width = 32
        worksheet.column_dimensions['B'].width = 12
        for column_index in range(3, last_column + 1):
            worksheet.column_dimensions[get_column_letter(column_index)].width = 16
        worksheet.freeze_panes = 'C6'
        worksheet.auto_filter.ref = f'A5:{get_column_letter(last_column)}{total_row - 1}' if matrix_data else None

        analysis = workbook.create_sheet('Graphical Analysis')
        analysis.sheet_view.showGridLines = False
        analysis.merge_cells('A1:H1')
        analysis_title = analysis['A1']
        analysis_title.value = f'Consumption Graphical Analysis — {year}'
        analysis_title.font = Font(name='Segoe UI', size=16, bold=True, color='FFFFFF')
        analysis_title.fill = PatternFill('solid', fgColor='D11E20')
        analysis_title.alignment = Alignment(vertical='center')
        analysis.row_dimensions[1].height = 30

        analysis['A3'] = 'Search / select item'
        analysis['A3'].font = Font(bold=True, color='526071')
        analysis['B3'] = item_filter if item_filter in {row['item_name'] for row in matrix_data} else 'All Items'
        analysis['B3'].fill = PatternFill('solid', fgColor='FFF2F2')
        analysis['B3'].font = Font(bold=True, color='A01518')
        analysis['B3'].alignment = Alignment(horizontal='left')
        analysis.merge_cells('C3:H3')
        analysis['C3'] = 'Choose an item from the dropdown to update both charts; All Items shows the filtered report total.'
        analysis['C3'].font = Font(italic=True, color='718096')

        item_options = ['All Items'] + sorted({row['item_name'] for row in matrix_data})
        options_sheet = workbook.create_sheet('Item Options')
        for row_number, item_name in enumerate(item_options, start=1):
            options_sheet.cell(row=row_number, column=1, value=item_name)
        options_sheet.sheet_state = 'hidden'
        workbook.defined_names['ConsumptionItems'] = DefinedName(
            name='ConsumptionItems',
            attr_text=f"'Item Options'!$A$1:$A${len(item_options)}",
        )
        item_selector = DataValidation(type='list', formula1='=ConsumptionItems', allow_blank=False)
        item_selector.error = 'Select an item from the list.'
        item_selector.errorTitle = 'Invalid item'
        item_selector.showErrorMessage = True
        item_selector.prompt = 'Select an item to view its monthly trend.'
        item_selector.promptTitle = 'Item search'
        item_selector.showInputMessage = True
        analysis.add_data_validation(item_selector)
        item_selector.add(analysis['B3'])

        analysis_headers = ['Month', 'Quantity', f'Cost ({currency})']
        for column_index, heading in enumerate(analysis_headers, start=1):
            cell = analysis.cell(row=6, column=column_index, value=heading)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal='center')

        data_start = 6
        data_end = data_start + len(matrix_data) - 1
        for month_index, month_name in enumerate(month_names):
            row_number = month_index + 7
            analysis.cell(row=row_number, column=1, value=month_name)
            if matrix_data:
                quantity_column = get_column_letter(3 + month_index * 2)
                cost_column = get_column_letter(4 + month_index * 2)
                item_range = f"'Consumption Report'!$A${data_start}:$A${data_end}"
                quantity_range = f"'Consumption Report'!${quantity_column}${data_start}:${quantity_column}${data_end}"
                cost_range = f"'Consumption Report'!${cost_column}${data_start}:${cost_column}${data_end}"
                analysis.cell(row=row_number, column=2, value=f'=IF($B$3="All Items",SUM({quantity_range}),SUMIF({item_range},$B$3,{quantity_range}))')
                analysis.cell(row=row_number, column=3, value=f'=IF($B$3="All Items",SUM({cost_range}),SUMIF({item_range},$B$3,{cost_range}))')
            else:
                analysis.cell(row=row_number, column=2, value=0)
                analysis.cell(row=row_number, column=3, value=0)
            analysis.cell(row=row_number, column=2).number_format = '#,##0.##'
            analysis.cell(row=row_number, column=3).number_format = f'"{currency}" #,##0.00'

        quantity_chart = LineChart()
        quantity_chart.title = 'Monthly Quantity Used'
        quantity_chart.style = 13
        quantity_chart.y_axis.title = 'Quantity'
        quantity_chart.x_axis.title = 'Month'
        quantity_chart.height = 8
        quantity_chart.width = 15
        quantity_chart.add_data(Reference(analysis, min_col=2, min_row=6, max_row=18), titles_from_data=True)
        quantity_chart.set_categories(Reference(analysis, min_col=1, min_row=7, max_row=18))
        quantity_chart.legend = None
        quantity_chart.series[0].graphicalProperties.line.solidFill = 'D11E20'
        quantity_chart.series[0].graphicalProperties.line.width = 24000
        analysis.add_chart(quantity_chart, 'E6')

        cost_chart = LineChart()
        cost_chart.title = 'Monthly Consumption Cost'
        cost_chart.style = 13
        cost_chart.y_axis.title = f'Cost ({currency})'
        cost_chart.x_axis.title = 'Month'
        cost_chart.height = 8
        cost_chart.width = 15
        cost_chart.add_data(Reference(analysis, min_col=3, min_row=6, max_row=18), titles_from_data=True)
        cost_chart.set_categories(Reference(analysis, min_col=1, min_row=7, max_row=18))
        cost_chart.legend = None
        cost_chart.series[0].graphicalProperties.line.solidFill = '2E7D32'
        cost_chart.series[0].graphicalProperties.line.width = 24000
        analysis.add_chart(cost_chart, 'E22')

        analysis.column_dimensions['A'].width = 20
        analysis.column_dimensions['B'].width = 18
        analysis.column_dimensions['C'].width = 20
        for column in 'DEFGH':
            analysis.column_dimensions[column].width = 16
        analysis.freeze_panes = 'A7'
        workbook.calculation.fullCalcOnLoad = True
        workbook.calculation.forceFullCalc = True
        workbook.calculation.calcMode = 'auto'

        buffer = BytesIO()
        workbook.save(buffer)
        filename = f'consumption_cost_report_{year}.xlsx'
        if item_filter:
            safe_item = ''.join(char if char.isalnum() or char in ('-', '_') else '_' for char in item_filter)[:40]
            filename = f'consumption_cost_report_{safe_item}_{year}.xlsx'
        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response

    context = {
        'year': year,
        'currency': currency,
        'year_range': year_range,
        'item_filter': item_filter,
        'month_names': month_names,
        'matrix_data': matrix_data,
        'column_totals': column_totals,
        'grand_total_quantity': grand_total_quantity,
        'grand_total_cost': grand_total_cost,
        'items': items,
    }

    return render(request, 'meal_requests/kitchen/consumption_cost_report.html', context)


@login_required
def item_usage_details(request):
    """Get detailed usage data for a specific item for charts"""
    from django.db.models.functions import TruncDate
    from collections import defaultdict
    import calendar

    try:
        item_name = request.GET.get('item_name')
        start_date_str = request.GET.get('start_date')
        end_date_str = request.GET.get('end_date')
        currency = request.GET.get('currency', 'UGX').upper()
        if currency not in ('UGX', 'USD', 'EUR', 'GBP'):
            currency = 'UGX'

        if not item_name or not start_date_str or not end_date_str:
            return JsonResponse({'error': 'Missing parameters'}, status=400)

        start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()

        # Get the inventory item
        try:
            item = InventoryItem.objects.get(name__icontains=item_name)
        except InventoryItem.DoesNotExist:
            return JsonResponse({'error': 'Item not found'}, status=404)

        # Get stock movements for this item
        movements = StockHistory.objects.filter(
            inventory_item=item,
            action='DEDUCT',
            currency=currency,
            changed_at__date__gte=start_date,
            changed_at__date__lte=end_date
        ).order_by('changed_at')

        # Prepare daily data
        daily_usage = defaultdict(lambda: {'quantity': 0, 'cost': 0})
        monthly_usage = defaultdict(lambda: {'quantity': 0, 'cost': 0})

        total_quantity = 0
        total_cost = 0

        for movement in movements:
            date = movement.changed_at.date()
            month_key = date.replace(day=1)
            quantity = abs(movement.quantity_changed)
            unit_cost = movement.unit_cost
            if unit_cost is None:
                unit_cost = item.price if item.price_currency == currency else Decimal('0')
            cost = quantity * unit_cost

            daily_usage[date]['quantity'] += quantity
            daily_usage[date]['cost'] += cost
            monthly_usage[month_key]['quantity'] += quantity
            monthly_usage[month_key]['cost'] += cost

            total_quantity += quantity
            total_cost += cost

        # Prepare daily chart data
        daily_labels = sorted(daily_usage.keys())
        daily_data = [daily_usage[date]['quantity'] for date in daily_labels]

        # Prepare monthly chart data - include all 12 months
        year = start_date.year
        current_year = timezone.now().year
        current_month = timezone.now().month
        month_names = [calendar.month_name[i] for i in range(1, 13)]
        monthly_labels = []
        monthly_data = []

        for month_num in range(1, 13):
            month_key = datetime(year, month_num, 1).date()
            month_data = monthly_usage.get(month_key, {'quantity': 0, 'cost': 0})
            monthly_labels.append(month_names[month_num - 1])
            
            # If it's the current year and month is beyond current month, set to None to stop the line
            if year == current_year and month_num > current_month:
                monthly_data.append(None)  # This will break the line in the chart
            else:
                monthly_data.append(month_data['quantity'])

        # Calculate statistics
        days_used = len(daily_usage)
        avg_daily_usage = total_quantity / days_used if days_used > 0 else 0
        months_used = len([m for m in monthly_data if m and m > 0])

        return JsonResponse({
            'item_name': item.name,
            'unit': item.unit,
            'currency': currency,
            'total_quantity': float(total_quantity),
            'total_cost': float(total_cost),
            'avg_daily_usage': float(avg_daily_usage),
            'days_used': days_used,
            'months_used': months_used,
            'current_year': current_year,
            'current_month': current_month,
            'daily_labels': [date.strftime('%Y-%m-%d') for date in daily_labels],
            'daily_data': daily_data,
            'monthly_labels': monthly_labels,
            'monthly_data': monthly_data,
        })
    except Exception as e:
        import traceback
        return JsonResponse({'error': str(e), 'traceback': traceback.format_exc()}, status=500)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@transaction.atomic
def add_inventory_item(request):
    """Add new inventory item"""
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    if request.method == 'POST':
        name = request.POST.get('name')
        brand = request.POST.get('brand', '')
        category_id = request.POST.get('category')
        subcategory_id = request.POST.get('subcategory')
        unit = request.POST.get('unit')
        unit2 = request.POST.get('unit2', '')
        unit2_conversion_rate = request.POST.get('unit2_conversion_rate', 1)
        try:
            opening_stock = Decimal(request.POST.get('current_stock') or '0')
            minimum_stock = Decimal(request.POST.get('minimum_stock') or '0')
            target_stock = Decimal(request.POST.get('target_stock') or '0')
            price = Decimal(request.POST.get('price') or '0')
            unit2_conversion_rate = Decimal(unit2_conversion_rate or '1')
            if (not all(v.is_finite() for v in (
                    opening_stock, minimum_stock, target_stock, price, unit2_conversion_rate))
                    or min(opening_stock, minimum_stock, target_stock, price) < 0
                    or unit2_conversion_rate <= 0):
                raise InvalidOperation
        except (InvalidOperation, TypeError, ValueError):
            messages.error(request, 'Stock, price and conversion values must be valid and non-negative.')
            return render(request, 'meal_requests/kitchen/add_inventory_item.html', {
                'suppliers': suppliers, 'categories': categories,
            })
        price_currency = request.POST.get('price_currency', 'UGX').upper()
        if price_currency not in ('UGX', 'USD', 'EUR', 'GBP'):
            messages.error(request, 'Select a supported price currency.')
            return render(request, 'meal_requests/kitchen/add_inventory_item.html', {
                'suppliers': suppliers, 'categories': categories,
            })
        expiry_raw = request.POST.get('expiry_date', '').strip()
        try:
            expiry_date = datetime.strptime(expiry_raw, '%Y-%m-%d').date() if expiry_raw else None
        except ValueError:
            messages.error(request, 'Expiry date must be a valid date.')
            return render(request, 'meal_requests/kitchen/add_inventory_item.html', {
                'suppliers': suppliers, 'categories': categories,
            })
        batch_number = request.POST.get('batch_number', '').strip()
        supplier_ids = request.POST.getlist('suppliers')
        visible_in_food_stock = request.POST.get('visible_in_food_stock') == 'on'
        
        category = ItemCategory.objects.filter(code=category_id).first() if category_id else None
        subcategory = ItemSubcategory.objects.filter(id=subcategory_id).first() if subcategory_id else None
        if subcategory and category and subcategory.category_id != category.pk:
            messages.error(request, 'The subcategory must belong to the selected category.')
            return render(request, 'meal_requests/kitchen/add_inventory_item.html', {
                'suppliers': suppliers, 'categories': categories,
            })
        if not unit or (unit2 and unit2 == unit):
            messages.error(request, 'Enter a primary unit and use a different alternative unit.')
            return render(request, 'meal_requests/kitchen/add_inventory_item.html', {
                'suppliers': suppliers, 'categories': categories,
            })
        
        item = InventoryItem.objects.create(
            name=name,
            brand=brand,
            category=category,
            subcategory=subcategory,
            unit=unit,
            unit2=unit2,
            unit2_conversion_rate=unit2_conversion_rate,
            current_stock=0,
            minimum_stock=minimum_stock,
            target_stock=target_stock or 0,
            expiry_date=expiry_date,
            price=price,
            price_currency=price_currency,
            visible_in_food_stock=visible_in_food_stock
        )
        if item.price:
            _record_inventory_price_history(
                item, Decimal('0'), 'UGX', item.price, item.price_currency,
                request.user, timezone.localdate(), 'Initial item price')
        
        # Create supplier links for all selected suppliers
        preferred_link_created = False
        for supplier_id in supplier_ids:
            supplier = Supplier.objects.filter(id=supplier_id, is_active=True).first()
            if supplier:
                is_preferred = not preferred_link_created
                ItemSupplier.objects.create(
                    inventory_item=item,
                    supplier=supplier,
                    price=price or 0,
                    currency=price_currency,
                    is_preferred=is_preferred,
                    is_active=True,
                )
                preferred_link_created = True

        if opening_stock > 0:
            opening_batch = None
            if expiry_date or batch_number:
                opening_batch = InventoryBatch.objects.create(
                    inventory_item=item, batch_number=batch_number,
                    received_date=timezone.localdate(), expiry_date=expiry_date,
                    quantity_received=opening_stock, quantity_remaining=opening_stock,
                    unit_cost=price or None, currency=price_currency,
                    notes='Opening stock lot',
                )
            post_opening_balance(
                item=item, quantity=opening_stock, user=request.user,
                notes='Opening balance entered when item was created',
                batch=opening_batch)
        
        messages.success(request, f'Inventory item "{name}" added successfully!')
        return redirect('kitchen_inventory_list')
    
    return render(request, 'meal_requests/kitchen/add_inventory_item.html', {
        'suppliers': suppliers,
        'categories': categories,
    })


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@transaction.atomic
def edit_inventory_item(request, item_id):
    """Edit inventory item"""
    item = get_object_or_404(InventoryItem, id=item_id)
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    
    if request.method == 'POST':
        previous_stock = item.current_stock
        previous_price, previous_currency = item.price, item.price_currency
        new_unit = request.POST.get('unit', item.unit).strip()
        new_unit2 = request.POST.get('unit2', '').strip()
        try:
            counted_stock = Decimal(request.POST.get('current_stock', item.current_stock))
            minimum_stock = Decimal(request.POST.get('minimum_stock', item.minimum_stock))
            target_stock = Decimal(request.POST.get('target_stock', item.target_stock))
            price = Decimal(request.POST.get('price', item.price))
            conversion_rate = Decimal(
                request.POST.get('unit2_conversion_rate') or ('1' if not new_unit2 else item.unit2_conversion_rate))
            if (not all(v.is_finite() for v in (
                    counted_stock, minimum_stock, target_stock, price, conversion_rate))
                    or min(counted_stock, minimum_stock, target_stock, price) < 0
                    or conversion_rate <= 0):
                raise InvalidOperation
        except (InvalidOperation, TypeError, ValueError):
            messages.error(request, 'Stock, price and conversion values must be valid and non-negative.')
            return redirect('edit_inventory_item', item_id=item.id)
        if not new_unit or (new_unit2 and new_unit2 == new_unit):
            messages.error(request, 'Enter a primary unit and use a different alternative unit.')
            return redirect('edit_inventory_item', item_id=item.id)
        if new_unit != item.unit and _item_has_stock_activity(item):
            messages.error(
                request,
                'The primary unit cannot be changed after stock activity. Use a new item or audited conversion.',
            )
            return redirect('edit_inventory_item', item_id=item.id)
        item.name = request.POST.get('name')
        item.brand = request.POST.get('brand', '')
        category_id = request.POST.get('category')
        subcategory_id = request.POST.get('subcategory')
        category = ItemCategory.objects.filter(code=category_id).first() if category_id else None
        subcategory = ItemSubcategory.objects.filter(id=subcategory_id).first() if subcategory_id else None
        if subcategory and category and subcategory.category_id != category.pk:
            messages.error(request, 'The subcategory must belong to the selected category.')
            return redirect('edit_inventory_item', item_id=item.id)
        item.category = category
        item.subcategory = subcategory
        item.unit = new_unit
        item.unit2 = new_unit2
        item.unit2_conversion_rate = conversion_rate
        item.minimum_stock = minimum_stock
        item.target_stock = target_stock
        item.price = price
        item.price_currency = request.POST.get('price_currency', item.price_currency).upper()
        if item.price_currency not in ('UGX', 'USD', 'EUR', 'GBP'):
            messages.error(request, 'Select a supported price currency.')
            return redirect('edit_inventory_item', item_id=item.id)
        expiry_raw = request.POST.get('expiry_date', '').strip()
        try:
            item.expiry_date = datetime.strptime(expiry_raw, '%Y-%m-%d').date() if expiry_raw else None
        except ValueError:
            messages.error(request, 'Expiry date must be a valid date.')
            return redirect('edit_inventory_item', item_id=item.id)
        item.visible_in_food_stock = request.POST.get('visible_in_food_stock') == 'on'
        supplier_ids = request.POST.getlist('suppliers')
        item.save()
        _record_inventory_price_history(
            item, previous_price, previous_currency, item.price,
            item.price_currency, request.user, timezone.localdate(),
            'Price or currency updated from item edit')
        
        # Keep historical quote rows; deactivate only the deselected association.
        _sync_item_supplier_links(item, supplier_ids)

        if counted_stock != previous_stock:
            post_stock_movement(
                item=item, action='ADJUST', quantity=counted_stock, unit=item.unit,
                user=request.user, notes='Physical balance entered from item edit',
                reference='ITEM EDIT COUNT')
        
        messages.success(request, f'Inventory item "{item.name}" updated successfully!')
        return redirect('kitchen_inventory_list')
    
    return render(request, 'meal_requests/kitchen/edit_inventory_item.html', {
        'item': item,
        'suppliers': suppliers,
        'item_suppliers': item.supplier_links.filter(is_active=True),
        'categories': categories,
    })


def _can_delete_inventory_item(item):
    """Only unused catalogue entries may be deleted; any audit trail must remain."""
    return not any((
        item.current_stock != 0,
        item.stock_history.exists(),
        item.batches.exists(),
        item.purchase_order_lines.exists(),
        item.stocktake_lines.exists(),
        item.price_history.exists(),
        item.supplier_links.filter(price_history__isnull=False).exists(),
    ))


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def delete_inventory_item(request, item_id):
    """Confirm deletion; retain any item with balance or movement history."""
    item = get_object_or_404(InventoryItem, id=item_id)
    can_delete = _can_delete_inventory_item(item)
    if request.method == 'POST':
        if not can_delete:
            messages.error(request, 'This item has stock or ledger history and cannot be deleted. Keep it for audit purposes.')
            return redirect('kitchen_inventory_list')
        item_name = item.name
        item.delete()
        messages.success(request, f'Inventory item "{item_name}" deleted.')
        return redirect('kitchen_inventory_list')
    return render(request, 'meal_requests/kitchen/delete_inventory_item.html', {
        'item': item, 'can_delete': can_delete,
    })


def _parse_report_date(value):
    """Parse a YYYY-MM-DD string, returning None when invalid/empty"""
    if not value:
        return None
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


ITEM_REPORT_TYPES = [
    ('stock_in', 'Stock In Report'),
    ('stock_out', 'Stock Out Report'),
    ('movements', 'All Movements Report'),
    ('meal_usage', 'Meal Usage Report'),
    ('price_changes', 'Price Changes Report'),
    ('supplier_prices', 'Supplier Prices Report'),
    ('suppliers', 'Suppliers Report'),
    ('monthly', 'Monthly Report'),
    ('consumption', 'Consumption Report'),
    ('cost', 'Cost Report'),
    ('daily_consumption', 'Daily Consumption Report'),
]


def build_item_report(item, report_type, start=None, end=None):
    """Build the columns/rows for an inventory item report.

    Returns a dict with 'type', 'label', 'columns' and 'rows'.
    """
    if start and end and start > end:
        start, end = end, start

    def _movement_qs(actions=None):
        qs = StockHistory.objects.filter(inventory_item=item).select_related(
            'changed_by', 'supplier', 'meal_request', 'meal_request__ward',
            'food_stock_requisition', 'purchase_order', 'goods_receipt', 'stocktake',
        )
        if actions:
            qs = qs.filter(action__in=actions)
        if start:
            qs = qs.filter(changed_at__date__gte=start)
        if end:
            qs = qs.filter(changed_at__date__lte=end)
        return qs.order_by('-changed_at')

    def _movement_reference(m):
        if m.reference:
            return m.reference
        if m.goods_receipt:
            return m.goods_receipt.receipt_number
        if m.purchase_order:
            return m.purchase_order.order_number
        if m.stocktake:
            return m.stocktake.reference
        if m.food_stock_requisition:
            return f"Req {m.food_stock_requisition.requisition_number}"
        if m.meal_request:
            return f"{m.meal_request.request_number} ({m.meal_request.ward})"
        return ''

    if report_type == 'stock_in':
        columns = ['Date', 'Action', 'Entered Qty', 'Entered Unit', 'Conversion', 'Base Qty In', 'Base Unit', 'Previous Stock', 'New Stock',
                   'Supplier', 'Reference', 'Recorded By', 'Notes']
        rows = []
        for m in _movement_qs(['ADD', 'REQUISITION', 'ADJUST']):
            if m.action == 'ADJUST' and m.new_stock <= m.previous_stock:
                continue
            rows.append([
                m.changed_at.strftime('%d %b %Y %H:%M'),
                m.get_action_display(),
                m.entered_quantity if m.entered_quantity is not None else m.quantity_changed,
                m.unit_used or item.unit,
                m.unit_conversion_factor,
                m.quantity_changed if m.quantity_changed is not None else '',
                item.unit,
                m.previous_stock,
                m.new_stock,
                m.supplier.name if m.supplier else '',
                _movement_reference(m),
                (m.changed_by.get_full_name() or m.changed_by.username) if m.changed_by else 'System',
                m.notes or '',
            ])
        return {'type': report_type, 'label': 'Stock In Report', 'columns': columns, 'rows': rows}

    if report_type == 'stock_out':
        columns = ['Date', 'Entered Qty', 'Entered Unit', 'Conversion', 'Base Qty Out', 'Base Unit', 'Previous Stock', 'New Stock',
                   'Reference', 'Recorded By', 'Notes']
        rows = []
        for m in _movement_qs(['DEDUCT', 'ADJUST']):
            if m.action == 'ADJUST' and m.new_stock >= m.previous_stock:
                continue
            rows.append([
                m.changed_at.strftime('%d %b %Y %H:%M'),
                m.entered_quantity if m.entered_quantity is not None else m.quantity_changed,
                m.unit_used or item.unit,
                m.unit_conversion_factor,
                m.quantity_changed if m.quantity_changed is not None else '',
                item.unit,
                m.previous_stock,
                m.new_stock,
                _movement_reference(m),
                (m.changed_by.get_full_name() or m.changed_by.username) if m.changed_by else 'System',
                m.notes or '',
            ])
        return {'type': report_type, 'label': 'Stock Out Report', 'columns': columns, 'rows': rows}

    if report_type == 'movements':
        columns = ['Date', 'Action', 'Entered Qty', 'Entered Unit', 'Conversion', 'Primary Qty Change', 'Primary Unit', 'Previous Stock',
                   'New Stock', 'Supplier', 'Reference', 'Recorded By', 'Notes']
        rows = []
        for m in _movement_qs():
            rows.append([
                m.changed_at.strftime('%d %b %Y %H:%M'),
                m.get_action_display(),
                m.entered_quantity if m.entered_quantity is not None else m.quantity_changed,
                m.unit_used or item.unit,
                m.unit_conversion_factor,
                m.quantity_changed if m.quantity_changed is not None else '',
                item.unit,
                m.previous_stock,
                m.new_stock,
                m.supplier.name if m.supplier else '',
                _movement_reference(m),
                (m.changed_by.get_full_name() or m.changed_by.username) if m.changed_by else 'System',
                m.notes or '',
            ])
        return {'type': report_type, 'label': 'All Movements Report', 'columns': columns, 'rows': rows}

    if report_type == 'meal_usage':
        columns = ['Date', 'Food Request', 'Ward', 'Entered Qty', 'Entered Unit', 'Conversion',
                   'Primary Qty Used', 'Primary Unit', 'Recorded By', 'Notes']
        rows = []
        for m in _movement_qs().filter(meal_request__isnull=False):
            rows.append([
                m.changed_at.strftime('%d %b %Y %H:%M'),
                m.meal_request.request_number,
                str(m.meal_request.ward) if m.meal_request.ward else '',
                m.entered_quantity if m.entered_quantity is not None else m.quantity_changed,
                m.unit_used or item.unit,
                m.unit_conversion_factor,
                m.quantity_changed if m.quantity_changed is not None else '',
                item.unit,
                (m.changed_by.get_full_name() or m.changed_by.username) if m.changed_by else 'System',
                m.notes or '',
            ])
        return {'type': report_type, 'label': 'Meal Usage Report', 'columns': columns, 'rows': rows}

    if report_type == 'price_changes':
        history = InventoryItemPriceHistory.objects.filter(
            inventory_item=item
        ).select_related('changed_by')
        if start:
            history = history.filter(effective_date__gte=start)
        if end:
            history = history.filter(effective_date__lte=end)
        history = history.order_by('-effective_date')

        columns = ['Effective Date', 'End Date', 'Price', 'Currency', 'Changed By', 'Notes']
        rows = []
        for h in history:
            rows.append([
                h.effective_date.strftime('%d %b %Y') if h.effective_date else '',
                h.end_date.strftime('%d %b %Y') if h.end_date else 'Current',
                h.price,
                h.currency,
                (h.changed_by.get_full_name() or h.changed_by.username) if h.changed_by else '',
                h.notes or '',
            ])
        return {'type': report_type, 'label': 'Price Changes Report', 'columns': columns, 'rows': rows}

    if report_type == 'supplier_prices':
        history = ItemSupplierPriceHistory.objects.filter(
            item_supplier__inventory_item=item
        ).select_related('item_supplier__supplier', 'changed_by')
        if start:
            history = history.filter(effective_date__gte=start)
        if end:
            history = history.filter(effective_date__lte=end)
        history = history.order_by('-effective_date')

        columns = ['Effective Date', 'End Date', 'Supplier', 'Price', 'Currency', 'Changed By', 'Notes']
        rows = []
        for h in history:
            rows.append([
                h.effective_date.strftime('%d %b %Y') if h.effective_date else '',
                h.end_date.strftime('%d %b %Y') if h.end_date else 'Current',
                h.item_supplier.supplier.name if h.item_supplier and h.item_supplier.supplier else '',
                h.price,
                h.currency,
                (h.changed_by.get_full_name() or h.changed_by.username) if h.changed_by else '',
                h.notes or '',
            ])
        return {'type': report_type, 'label': 'Supplier Prices Report', 'columns': columns, 'rows': rows}

    if report_type == 'suppliers':
        links = ItemSupplier.objects.filter(
            inventory_item=item
        ).select_related('supplier').order_by('-is_preferred', 'supplier__name')

        columns = ['Supplier', 'Contact Person', 'Phone', 'Price', 'Currency', 'Lead Time (days)',
                   'Preferred', 'Link Status', 'Supplier Status', 'Notes']
        rows = []
        for link in links:
            supplier = link.supplier
            rows.append([
                supplier.name if supplier else '',
                supplier.contact_person if supplier else '',
                supplier.phone if supplier else '',
                link.price,
                link.currency,
                link.lead_time_days,
                'Yes' if link.is_preferred else 'No',
                'Active' if link.is_active else 'Inactive',
                'Active' if supplier and supplier.is_active else 'Inactive',
                link.notes or '',
            ])
        return {'type': report_type, 'label': 'Suppliers Report', 'columns': columns, 'rows': rows}

    if report_type == 'monthly':
        movements = StockHistory.objects.filter(inventory_item=item)
        if start:
            movements = movements.filter(changed_at__date__gte=start)
        if end:
            movements = movements.filter(changed_at__date__lte=end)

        # Get all movements ordered by date
        all_movements = movements.order_by('changed_at')

        # Build monthly data
        monthly = {}
        for m in all_movements:
            month_key = m.changed_at.replace(day=1).date()
            if month_key not in monthly:
                monthly[month_key] = {
                    'opening_stock': None,
                    'stock_in': Decimal('0.00'),
                    'stock_out': Decimal('0.00'),
                    'adjustment': Decimal('0.00'),
                    'closing_stock': None,
                }

            # First movement of the month sets opening stock
            if monthly[month_key]['opening_stock'] is None:
                monthly[month_key]['opening_stock'] = m.previous_stock or Decimal('0.00')

            # Track stock in
            if m.action in ('ADD', 'REQUISITION'):
                monthly[month_key]['stock_in'] += m.quantity_changed or Decimal('0.00')
            # Track stock out (consumption)
            elif m.action == 'DEDUCT':
                monthly[month_key]['stock_out'] += m.quantity_changed or Decimal('0.00')
            elif m.action == 'ADJUST':
                monthly[month_key]['adjustment'] += (
                    (m.new_stock or Decimal('0.00')) - (m.previous_stock or Decimal('0.00'))
                )

            # Last movement of the month sets closing stock
            monthly[month_key]['closing_stock'] = m.new_stock or Decimal('0.00')

        # If no movements, use current stock for current month
        if not monthly:
            today = timezone.localdate()
            month_key = date(today.year, today.month, 1)
            monthly[month_key] = {
                'opening_stock': item.current_stock or Decimal('0.00'),
                'stock_in': Decimal('0.00'),
                'stock_out': Decimal('0.00'),
                'adjustment': Decimal('0.00'),
                'closing_stock': item.current_stock or Decimal('0.00'),
            }

        columns = ['Month', 'Opening Stock', 'Stock In', 'Consumption', 'Adjustment', 'Closing Stock']
        rows = []
        for month in sorted(monthly.keys()):
            entry = monthly[month]
            # Format values to remove .00 when it's a whole number
            def format_value(val):
                if val == val.to_integral_value():
                    return int(val)
                return val
            rows.append([
                month.strftime('%b %Y'),
                format_value(entry['opening_stock']),
                format_value(entry['stock_in']),
                format_value(entry['stock_out']),
                format_value(entry['adjustment']),
                format_value(entry['closing_stock']),
            ])
        return {'type': report_type, 'label': 'Monthly Report', 'columns': columns, 'rows': rows}

    if report_type == 'consumption':
        movements = StockHistory.objects.filter(inventory_item=item, action='DEDUCT')
        if start:
            movements = movements.filter(changed_at__date__gte=start)
        if end:
            movements = movements.filter(changed_at__date__lte=end)

        columns = ['Date', 'Quantity Out', 'Unit', 'Previous Stock', 'New Stock', 'Reference', 'Recorded By']
        rows = []
        for m in movements.order_by('-changed_at'):
            rows.append([
                m.changed_at.strftime('%d %b %Y %H:%M'),
                m.quantity_changed if m.quantity_changed is not None else '',
                m.unit_used or item.unit,
                m.previous_stock,
                m.new_stock,
                _movement_reference(m),
                (m.changed_by.get_full_name() or m.changed_by.username) if m.changed_by else 'System',
            ])
        return {'type': report_type, 'label': 'Consumption Report', 'columns': columns, 'rows': rows}

    if report_type == 'cost':
        movements = StockHistory.objects.filter(inventory_item=item, action='DEDUCT')
        if start:
            movements = movements.filter(changed_at__date__gte=start)
        if end:
            movements = movements.filter(changed_at__date__lte=end)

        columns = ['Date', 'Quantity Out', 'Unit', 'Unit Price', 'Currency', 'Total Cost', 'Reference', 'Recorded By']
        rows = []
        totals_by_currency = {}
        for m in movements.order_by('-changed_at'):
            quantity = m.quantity_changed or Decimal('0.00')
            currency = m.currency or item.price_currency
            unit_cost = m.unit_cost
            if unit_cost is None:
                unit_cost = item.price if item.price_currency == currency else Decimal('0.00')
            cost = quantity * unit_cost
            totals_by_currency[currency] = totals_by_currency.get(
                currency, Decimal('0.00')) + cost
            rows.append([
                m.changed_at.strftime('%d %b %Y %H:%M'),
                quantity,
                item.unit,
                unit_cost,
                currency,
                cost,
                _movement_reference(m),
                (m.changed_by.get_full_name() or m.changed_by.username) if m.changed_by else 'System',
            ])
        for currency, total in sorted(totals_by_currency.items()):
            rows.append(['', '', '', '', currency, total, 'TOTAL', ''])
        return {'type': report_type, 'label': 'Cost Report', 'columns': columns, 'rows': rows}

    if report_type == 'daily_consumption':
        movements = StockHistory.objects.filter(inventory_item=item, action='DEDUCT')
        if start:
            movements = movements.filter(changed_at__date__gte=start)
        if end:
            movements = movements.filter(changed_at__date__lte=end)

        # Group by date
        daily = {}
        for m in movements.order_by('changed_at'):
            date_key = m.changed_at.date()
            if date_key not in daily:
                daily[date_key] = {
                    'quantity': Decimal('0.00'),
                    'count': 0,
                }
            daily[date_key]['quantity'] += m.quantity_changed or Decimal('0.00')
            daily[date_key]['count'] += 1

        columns = ['Date', 'Total Consumption', 'Unit', 'Number of Transactions']
        rows = []
        for date in sorted(daily.keys(), reverse=True):
            entry = daily[date]
            def format_value(val):
                if val == val.to_integral_value():
                    return int(val)
                return val
            rows.append([
                date.strftime('%d %b %Y'),
                format_value(entry['quantity']),
                item.unit,
                entry['count'],
            ])
        return {'type': report_type, 'label': 'Daily Consumption Report', 'columns': columns, 'rows': rows}

    # Default: requisition history
    requisition_items = FoodStockRequisitionItem.objects.filter(
        inventory_item=item
    ).select_related('requisition', 'requisition__ward')
    if start:
        requisition_items = requisition_items.filter(requisition__order_date__gte=start)
    if end:
        requisition_items = requisition_items.filter(requisition__order_date__lte=end)
    requisition_items = requisition_items.order_by('-requisition__order_date')

    columns = ['Order Date', 'Requisition No', 'Ward', 'Requested Quantity', 'Unit',
               'In Stock At Request', 'Weekly Stock', 'Status', 'Requestor']
    rows = []
    for ri in requisition_items:
        req = ri.requisition
        rows.append([
            req.order_date.strftime('%d %b %Y') if req and req.order_date else '',
            req.requisition_number if req else '',
            str(req.ward) if req and req.ward else '',
            ri.request_quantity,
            ri.unit or item.unit,
            ri.in_stock,
            ri.weekly_stock,
            req.get_status_display() if req else '',
            req.requestor_name if req else '',
        ])
    return {'type': report_type, 'label': 'Requisition History Report', 'columns': columns, 'rows': rows}


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def view_inventory_item(request, item_id):
    """View inventory item details and requisition history"""
    item = get_object_or_404(InventoryItem, id=item_id)
    
    # Get all requisition items that used this inventory item
    requisition_items = FoodStockRequisitionItem.objects.filter(
        inventory_item=item
    ).select_related('requisition', 'requisition__ward').order_by('-requisition__created_at')
    
    # Calculate total requested quantity
    total_requested = requisition_items.aggregate(
        total=Sum('request_quantity')
    )['total'] or Decimal('0.00')
    
    # Get requisitions count
    requisitions_count = requisition_items.values('requisition').distinct().count()

    # Preferred supplier lookup
    preferred_supplier_link = item.supplier_links.filter(
        is_active=True, is_preferred=True).select_related('supplier').first() or item.supplier_links.filter(
        is_active=True).select_related('supplier').first()
    preferred_supplier_name = preferred_supplier_link.supplier.name if preferred_supplier_link else None
    preferred_supplier_price = (
        preferred_supplier_link.price
        if preferred_supplier_link and preferred_supplier_link.currency == item.price_currency
        else Decimal('0.00')
    )
    price_for_calculation = item.price if item.price and item.price > 0 else preferred_supplier_price

    # Stock history calculations
    stock_out_movements = StockHistory.objects.filter(
        inventory_item=item, action='DEDUCT')
    stock_out_quantity = stock_out_movements.aggregate(
        total=Sum('quantity_changed'))['total'] or Decimal('0.00')
    stock_out_value_by_currency = {}
    for movement in stock_out_movements:
        movement_currency = movement.currency or item.price_currency
        movement_unit_price = movement.unit_cost
        if movement_unit_price is None:
            movement_unit_price = (
                item.price if item.price_currency == movement_currency
                else Decimal('0.00')
            )
        stock_out_value_by_currency[movement_currency] = (
            stock_out_value_by_currency.get(movement_currency, Decimal('0.00'))
            + movement.quantity_changed * movement_unit_price
        )
    current_stock_value = (item.current_stock or Decimal('0.00')) * price_for_calculation
    stock_out_price_display = ' · '.join(
        f'{currency} {value:,.2f}'
        for currency, value in sorted(stock_out_value_by_currency.items())
    ) or '0.00'

    # Requisition over time (monthly)
    requisition_over_time = (
        FoodStockRequisitionItem.objects.filter(inventory_item=item)
        .annotate(month=TruncMonth('requisition__order_date'))
        .values('month')
        .annotate(total=Sum('request_quantity'))
        .order_by('month')
    )
    chart_labels = []
    chart_data = []
    for row in requisition_over_time:
        if row['month']:
            chart_labels.append(row['month'].strftime('%b %Y'))
            chart_data.append(row['total'] or 0)

    stock_history = (
        StockHistory.objects.filter(inventory_item=item)
        .select_related('changed_by', 'food_stock_requisition', 'meal_request', 'meal_request__ward')
        .order_by('-changed_at')[:30]
    )
    
    # Get date filter parameters
    trend_start_str = request.GET.get('trend_start')
    trend_end_str = request.GET.get('trend_end')
    y_max_str = request.GET.get('y_max')
    trend_start = _parse_report_date(trend_start_str)
    trend_end = _parse_report_date(trend_end_str)
    y_max = int(y_max_str) if y_max_str else None

    today = timezone.localdate()

    # Default to current month if no filter provided
    if not trend_start and not trend_end:
        trend_start = date(today.year, today.month, 1)
        trend_end = (trend_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)

    chart_start_date = trend_start if trend_start else date(today.year, today.month, 1)
    chart_end_date = trend_end if trend_end else today

    # Get stock history for the date range
    stock_trend_history = StockHistory.objects.filter(
        inventory_item=item,
        changed_at__date__gte=chart_start_date,
        changed_at__date__lte=chart_end_date,
    ).order_by('changed_at')

    # Build trend points from individual stock history entries
    stock_trend_points = [
        {
            'date': entry.changed_at.strftime('%d %b %Y %H:%M'),
            'previous': float(entry.previous_stock or 0),
            'new': float(entry.new_stock or 0),
        }
        for entry in stock_trend_history
    ]

    # Calculate stock value for each day in the range
    stock_value_by_date = {}
    last_value = float(item.current_stock or 0)

    # Process history to get stock values per day
    for entry in stock_trend_history:
        entry_date = entry.changed_at.date()
        last_value = float(entry.new_stock or 0)
        stock_value_by_date[entry_date] = last_value

    # Generate daily labels and values for the entire month
    stock_trend_labels = []
    stock_trend_values = []
    current_date = chart_start_date
    while current_date <= chart_end_date:
        stock_trend_labels.append(current_date.strftime('%d %b %Y'))
        if current_date in stock_value_by_date:
            last_value = float(stock_value_by_date[current_date])
        stock_trend_values.append(last_value)
        current_date += timedelta(days=1)

    if not stock_trend_points:
        stock_trend_points = [{
            'date': chart_end_date.strftime('%d %b %Y'),
            'previous': float(item.current_stock or 0),
            'new': float(item.current_stock or 0),
        }]

    stock_filter_months = [
        (1, 'January'), (2, 'February'), (3, 'March'), (4, 'April'),
        (5, 'May'), (6, 'June'), (7, 'July'), (8, 'August'),
        (9, 'September'), (10, 'October'), (11, 'November'), (12, 'December')
    ]

    available_years = list(range(2024, today.year + 1))
    selected_year = today.year
    selected_month = today.month
    if not available_years or selected_year not in available_years:
        available_years.append(selected_year)

    selected_month_name = dict(stock_filter_months)[selected_month]
    
    recent_meal_requests = MealRequest.objects.filter(
        status__in=['CONFIRMED', 'FINALIZED', 'DELIVERED']
    ).select_related('ward').order_by('-date')[:50]
    
    # Ensure minimum 5 items for tables
    requisition_items_list = list(requisition_items)

    # Item report (table based, with filters + Excel export)
    report_type = request.GET.get('report_type', 'stock_in')
    report_start_raw = request.GET.get('report_start', '')
    report_end_raw = request.GET.get('report_end', '')
    report = build_item_report(
        item,
        report_type,
        _parse_report_date(report_start_raw),
        _parse_report_date(report_end_raw),
    )

    # Handle AJAX request for report data
    if request.GET.get('ajax') == '1':
        from django.http import JsonResponse
        return JsonResponse({
            'label': report['label'],
            'columns': report['columns'],
            'rows': report['rows'],
        })

    context = {
        'item': item,
        'requisition_items': requisition_items_list,
        'total_requested': total_requested,
        'requisitions_count': requisitions_count,
        'current_stock_value': current_stock_value,
        'stock_out_price': stock_out_price_display,
        'item_price_currency': item.price_currency,
        'preferred_supplier_name': preferred_supplier_name,
        'preferred_supplier_id': preferred_supplier_link.supplier_id if preferred_supplier_link else None,
        'suppliers': Supplier.objects.filter(is_active=True).order_by('name'),
        'price_for_calculation': price_for_calculation,
        'chart_labels': chart_labels,
        'chart_data': chart_data,
        'stock_history': stock_history,
        'stock_trend_labels': stock_trend_labels,
        'stock_trend_values': stock_trend_values,
        'stock_trend_points': json.dumps(stock_trend_points),
        'stock_trend_minimum': float(item.minimum_stock or 0),
        'y_max': y_max,
        'stock_filter_year': selected_year,
        'stock_filter_month': selected_month,
        'stock_filter_month_name': selected_month_name,
        'stock_filter_years': available_years,
        'stock_filter_months': [
            (1, 'January'), (2, 'February'), (3, 'March'), (4, 'April'),
            (5, 'May'), (6, 'June'), (7, 'July'), (8, 'August'),
            (9, 'September'), (10, 'October'), (11, 'November'), (12, 'December')
        ],
        'recent_meal_requests': recent_meal_requests,
        'report': report,
        'report_types': ITEM_REPORT_TYPES,
        'report_type': report['type'],
        'report_start': report_start_raw,
        'report_end': report_end_raw,
        'active_tab': request.GET.get('tab', ''),
        'trend_start': trend_start,
        'trend_end': trend_end,
    }
    return render(request, 'meal_requests/kitchen/view_inventory_item.html', context)


@login_required
def inventory_item_report_export(request, item_id):
    """Export the inventory item report as an Excel workbook"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill
    from openpyxl.utils import get_column_letter
    from io import BytesIO

    item = get_object_or_404(InventoryItem, id=item_id)
    report = build_item_report(
        item,
        request.GET.get('report_type', 'monthly'),
        _parse_report_date(request.GET.get('report_start')),
        _parse_report_date(request.GET.get('report_end')),
    )

    wb = Workbook()
    ws = wb.active
    ws.title = report['label'][:31]

    header_font = Font(bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='D11E20', end_color='D11E20', fill_type='solid')
    title_font = Font(bold=True, size=13)

    ws.cell(row=1, column=1, value=f"{item.name} — {report['label']}").font = title_font

    period_bits = []
    if request.GET.get('report_start'):
        period_bits.append(f"From {request.GET.get('report_start')}")
    if request.GET.get('report_end'):
        period_bits.append(f"To {request.GET.get('report_end')}")
    ws.cell(row=2, column=1, value=' '.join(period_bits) if period_bits else 'All dates')
    ws.cell(row=3, column=1, value=f"Generated {timezone.localtime().strftime('%d %b %Y %H:%M')}")

    header_row = 5
    for col_index, column in enumerate(report['columns'], start=1):
        cell = ws.cell(row=header_row, column=col_index, value=column)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center')

    for row_offset, row in enumerate(report['rows'], start=header_row + 1):
        for col_index, value in enumerate(row, start=1):
            if isinstance(value, Decimal):
                value = float(value)
            ws.cell(row=row_offset, column=col_index, value=value)

    for col_index, column in enumerate(report['columns'], start=1):
        width = len(str(column))
        for row in report['rows']:
            width = max(width, len(str(row[col_index - 1])))
        ws.column_dimensions[get_column_letter(col_index)].width = min(max(width + 2, 12), 45)

    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    safe_name = ''.join(c if c.isalnum() or c in ('-', '_') else '_' for c in item.name)[:40]
    filename = f"{safe_name}_{report['type']}_{timezone.localdate().strftime('%Y%m%d')}.xlsx"

    response = HttpResponse(
        buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@csrf_exempt
@login_required
def inventory_item_report_data(request, item_id):
    """Return filtered chart data for inventory item report"""
    item = get_object_or_404(InventoryItem, id=item_id)
    period_months = request.GET.get('months')
    start_date = request.GET.get('start')
    end_date = request.GET.get('end')

    requisition_items = FoodStockRequisitionItem.objects.filter(inventory_item=item)

    start = None
    end = None
    if start_date:
        try:
            start = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            start = None

    if end_date:
        try:
            end = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            end = None

    if start and end:
        if start > end:
            start, end = end, start
        requisition_items = requisition_items.filter(requisition__order_date__range=(start, end))
    elif start:
        requisition_items = requisition_items.filter(requisition__order_date__gte=start)
    elif end:
        requisition_items = requisition_items.filter(requisition__order_date__lte=end)

    if not start_date and not end_date and period_months and period_months.isdigit():
        months = int(period_months)
        if months > 0:
            end_day = timezone.localdate()
            start_day = end_day - timedelta(days=months * 30)
            requisition_items = requisition_items.filter(requisition__order_date__gte=start_day)

    total_requested = requisition_items.aggregate(total=Sum('request_quantity'))['total'] or 0
    requisitions_count = requisition_items.values('requisition').distinct().count()

    requisition_over_time = (
        requisition_items
        .annotate(month=TruncMonth('requisition__order_date'))
        .values('month')
        .annotate(total=Sum('request_quantity'))
        .order_by('month')
    )

    chart_labels = []
    chart_data = []
    for row in requisition_over_time:
        if row['month']:
            chart_labels.append(row['month'].strftime('%b %Y'))
            chart_data.append(row['total'] or 0)

    return JsonResponse({
        'labels': chart_labels,
        'data': chart_data,
        'total_requested': float(total_requested),
        'requisitions_count': requisitions_count,
        'current_stock': float(item.current_stock or 0),
        'minimum_stock': float(item.minimum_stock or 0),
    })


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
def kitchen_inventory_movements(request):
    """Kitchen view for inventory stock movements/history"""
    from .models import ItemCategory
    
    search_query = request.GET.get('search', '')
    action_filter = request.GET.get('action', '')
    category_filter = request.GET.get('category', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    
    movements = StockHistory.objects.select_related(
        'inventory_item', 'inventory_item__category', 'inventory_item__subcategory',
        'changed_by', 'food_stock_requisition', 'meal_request', 'meal_request__ward',
        'supplier'
    ).all()
    
    if search_query:
        movements = movements.filter(
            Q(inventory_item__name__icontains=search_query) |
            Q(notes__icontains=search_query) |
            Q(changed_by__username__icontains=search_query)
        )
    
    if action_filter:
        movements = movements.filter(action=action_filter)
    
    if category_filter:
        movements = movements.filter(inventory_item__category__code=category_filter)
    
    if date_from:
        movements = movements.filter(changed_at__date__gte=date_from)
    
    if date_to:
        movements = movements.filter(changed_at__date__lte=date_to)
    
    # Summary stats
    total_movements = movements.count()
    total_additions = movements.filter(action='ADD').count()
    total_deductions = movements.filter(action='DEDUCT').count()
    total_adjustments = movements.filter(action='ADJUST').count()
    total_requisitions = movements.filter(action='REQUISITION').count()
    
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    all_items = InventoryItem.objects.all().order_by('name')
    recent_meal_requests = MealRequest.objects.filter(
        status__in=['CONFIRMED', 'FINALIZED', 'DELIVERED']
    ).select_related('ward').order_by('-date')[:50]
    
    # Paginate
    from django.core.paginator import Paginator
    paginator = Paginator(movements, 50)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)
    
    context = {
        'movements': page_obj,
        'page_obj': page_obj,
        'search_query': search_query,
        'action_filter': action_filter,
        'category_filter': category_filter,
        'date_from': date_from,
        'date_to': date_to,
        'total_movements': total_movements,
        'total_additions': total_additions,
        'total_deductions': total_deductions,
        'total_adjustments': total_adjustments,
        'total_requisitions': total_requisitions,
        'categories': categories,
        'all_items': all_items,
        'suppliers': Supplier.objects.filter(is_active=True).order_by('name'),
        'recent_meal_requests': recent_meal_requests,
        'action_choices': StockHistory.ACTION_CHOICES,
    }
    return render(request, 'meal_requests/kitchen/inventory_movements.html', context)


@login_required
@permission_required(Permission.MANAGE_INVENTORY)
@require_POST
@transaction.atomic
def record_inventory_movement(request):
    """AJAX endpoint to record stock in/out movements"""
    item_id = request.POST.get('item_id')
    action = request.POST.get('movement_action')
    quantity = request.POST.get('quantity')
    unit_used = request.POST.get('unit_used', '')
    notes = request.POST.get('notes', '')
    meal_request_id = request.POST.get('meal_request_id')
    supplier_id = request.POST.get('supplier_id')
    unit_cost = request.POST.get('unit_cost', '').strip()
    currency = request.POST.get('currency', '').strip()
    reference = request.POST.get('reference', '').strip()
    batch_number = request.POST.get('batch_number', '').strip()
    expiry_raw = request.POST.get('expiry_date', '').strip()
    
    if not item_id or not action or not quantity:
        return JsonResponse({'success': False, 'error': 'Missing required fields'})
    
    if action not in ('ADD', 'DEDUCT'):
        return JsonResponse({'success': False, 'error': 'Invalid action'})
    
    try:
        item = InventoryItem.objects.get(id=item_id)
    except InventoryItem.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Item not found'})
    
    linked_meal_request = None
    if meal_request_id:
        try:
            linked_meal_request = MealRequest.objects.get(id=meal_request_id)
        except MealRequest.DoesNotExist:
            pass
    
    try:
        linked_supplier = (
            Supplier.objects.get(id=supplier_id, is_active=True)
            if supplier_id and action == 'ADD' else None
        )
        batch = None
        if action == 'ADD' and (batch_number or expiry_raw):
            entered_qty = Decimal(quantity)
            if not entered_qty.is_finite() or entered_qty <= 0:
                raise ValidationError('Received quantity must be greater than zero.')
            unit = unit_used or item.unit
            if unit == item.unit:
                factor = Decimal('1')
            elif item.unit2 and unit == item.unit2:
                factor = item.unit2_conversion_rate
            else:
                raise ValidationError('Select a valid primary or alternative unit.')
            expiry = datetime.strptime(expiry_raw, '%Y-%m-%d').date() if expiry_raw else None
            entered_cost = Decimal(unit_cost) if unit_cost else None
            if entered_cost is not None and (not entered_cost.is_finite() or entered_cost < 0):
                raise ValidationError('Unit cost must be a valid non-negative number.')
            batch = InventoryBatch.objects.create(
                inventory_item=item, batch_number=batch_number,
                supplier=linked_supplier, received_date=timezone.localdate(),
                expiry_date=expiry,
                quantity_received=entered_qty * factor,
                quantity_remaining=entered_qty * factor,
                unit_cost=(entered_cost / factor if entered_cost is not None else None),
                currency=(currency or item.price_currency),
                notes=notes,
            )
        history = post_stock_movement(
            item=item, action=action, quantity=quantity, unit=unit_used or item.unit,
            user=request.user, notes=notes, supplier=linked_supplier,
            meal_request=linked_meal_request, unit_cost=unit_cost or None,
            currency=currency or item.price_currency,
            reference=reference or batch_number, batch=batch,
        )
    except Supplier.DoesNotExist:
        transaction.set_rollback(True)
        return JsonResponse({'success': False, 'error': 'Supplier not found'}, status=400)
    except ValidationError as exc:
        transaction.set_rollback(True)
        return JsonResponse({'success': False, 'error': ' '.join(exc.messages)}, status=400)
    except (InvalidOperation, TypeError, ValueError):
        transaction.set_rollback(True)
        return JsonResponse({'success': False, 'error': 'Check quantity, cost and expiry values.'}, status=400)

    return JsonResponse({
        'success': True,
        'stock': str(history.new_stock),
        'unit': item.unit,
        'movement_id': history.pk,
    })


@login_required
def kitchen_food_requisitions(request):
    """Kitchen view all food stock requisitions"""
    status = request.GET.get('status', '')
    
    # Show all requisitions except DRAFT (nurses shouldn't submit drafts)
    requisitions = FoodStockRequisition.objects.all().select_related('ward').order_by('-created_at')
    
    if status:
        requisitions = requisitions.filter(status=status)
    
    # Statistics
    total_requisitions = FoodStockRequisition.objects.all().count()
    pending_approval = FoodStockRequisition.objects.filter(
        status__in=['SUBMITTED', 'HOD_APPROVED']
    ).count()
    approved = FoodStockRequisition.objects.filter(
        status='KITCHEN_APPROVED'
    ).count()
    
    # Ensure minimum 5 items for tables
    requisitions_list = list(requisitions)
    
    context = {
        'requisitions': requisitions_list,
        'total_requisitions': total_requisitions,
        'pending_approval': pending_approval,
        'approved': approved,
        'selected_status': status,
    }
    return render(request, 'meal_requests/kitchen/food_requisitions.html', context)


@login_required
@transaction.atomic
def kitchen_view_food_requisition(request, requisition_id):
    """Kitchen view and manage food stock requisition"""
    requisition = get_object_or_404(FoodStockRequisition, id=requisition_id)
    
    if request.method == 'POST':
        action = request.POST.get('action')
        
        if action == 'approve':
            requisition.status = 'KITCHEN_APPROVED'
            requisition.kitchen_supervisor_name = request.user.get_full_name() or request.user.username
            requisition.kitchen_approved_at = timezone.now()
            requisition.kitchen_signature = request.user.username
            requisition.save()
            messages.success(request, f'Requisition {requisition.requisition_number} approved successfully!')
            return redirect('kitchen_food_requisitions')
        
        elif action == 'reject':
            requisition.status = 'REJECTED'
            requisition.save()
            messages.warning(request, f'Requisition {requisition.requisition_number} rejected.')
            return redirect('kitchen_food_requisitions')
        
        elif action == 'received':
            if requisition.status == 'RECEIVED':
                messages.info(request, f'{requisition.requisition_number} was already received; stock was not changed again.')
                return redirect('kitchen_food_requisitions')
            if requisition.status != 'KITCHEN_APPROVED':
                messages.error(request, 'Only a kitchen-approved requisition can be issued from inventory.')
                return redirect('kitchen_food_requisitions')

            lines = list(requisition.items.select_related('inventory_item'))
            try:
                for line in lines:
                    if not line.inventory_item:
                        continue
                    qty = line.delivered_quantity if line.delivered_quantity is not None else line.request_quantity
                    if qty and qty > 0:
                        post_stock_movement(
                            item=line.inventory_item, action='DEDUCT', quantity=qty,
                            unit=(
                                line.unit if line.unit in (
                                    line.inventory_item.unit, line.inventory_item.unit2)
                                else line.inventory_item.unit
                            ), user=request.user,
                            notes=f'Issued for food requisition {requisition.requisition_number}',
                            reference=requisition.requisition_number,
                            food_stock_requisition=requisition,
                        )
            except ValidationError as exc:
                transaction.set_rollback(True)
                messages.error(request, ' '.join(exc.messages))
                return redirect('kitchen_view_food_requisition', requisition_id=requisition.id)

            requisition.status = 'RECEIVED'
            requisition.receiver_name = request.user.get_full_name() or request.user.username
            requisition.received_at = timezone.now()
            requisition.receiver_signature = request.user.username
            requisition.save(update_fields=['status', 'receiver_name', 'received_at', 'receiver_signature'])
            messages.success(request, f'Requisition {requisition.requisition_number} received and inventory movements recorded.')
            return redirect('kitchen_food_requisitions')
        
        elif action == 'record_delivery':
            # Save delivered quantities and notes for each item
            for item in requisition.items.all():
                delivered_qty_key = f'delivered_qty_{item.id}'
                delivery_notes_key = f'delivery_notes_{item.id}'
                
                delivered_qty = request.POST.get(delivered_qty_key)
                delivery_notes = request.POST.get(delivery_notes_key, '')
                
                if delivered_qty:
                    try:
                        item.delivered_quantity = Decimal(str(delivered_qty))
                    except (InvalidOperation, ValueError):
                        pass
                else:
                    item.delivered_quantity = None
                
                item.delivery_notes = delivery_notes
                item.save()
            
            messages.success(request, f'Delivery quantities saved for {requisition.requisition_number}')
            return redirect('kitchen_view_food_requisition', requisition_id=requisition.id)
    
    context = {
        'requisition': requisition,
        'items': requisition.items.all(),
        'delivered_count': requisition.items.filter(delivered_quantity__isnull=False).count(),
    }
    return render(request, 'meal_requests/kitchen/view_food_requisition.html', context)


# ==================== HELPER FUNCTIONS ====================

def ensure_minimum_items(queryset, min_count=5):
    """
    Ensure a queryset has at least min_count items.
    If there are fewer items, returns the queryset as-is (templates will handle empty state).
    This is a placeholder for future enhancement to add dummy data if needed.
    """
    items = list(queryset)
    return items if len(items) >= min_count else items


# ==================== DATABASE MANAGEMENT ====================

@login_required
@staff_member_required
def database_management(request):
    """
    Database management interface for downloading and importing the SQLite database.
    Only accessible to staff members (superusers).
    """
    context = {
        'page_title': 'Database Management',
    }
    return render(request, 'meal_requests/admin/database_management.html', context)


def _sqlite_backup_to_file(dest_path):
    from django.db import connection
    import sqlite3
    connection.ensure_connection()
    dest = sqlite3.connect(str(dest_path))
    try:
        connection.connection.backup(dest)
    finally:
        dest.close()


@login_required
@staff_member_required
def download_database(request):
    """
    Download the SQLite database file.
    Only accessible to staff members (superusers).
    """
    from django.conf import settings
    db_path = settings.DATABASES['default']['NAME']

    if not Path(db_path).exists():
        messages.error(request, 'Database file not found.')
        return redirect('database_management')

    # Create a backup copy before download (WAL-safe online backup)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_path = Path(db_path).parent / f'db_backup_{timestamp}.sqlite3'
    _sqlite_backup_to_file(backup_path)

    # Serve the backup file for download
    response = FileResponse(
        open(backup_path, 'rb'),
        content_type='application/x-sqlite3',
        as_attachment=True,
        filename=f'database_{timestamp}.sqlite3'
    )

    messages.success(request, f'Database downloaded successfully. Backup created: {backup_path.name}')
    return response


@login_required
@staff_member_required
def import_database(request):
    """
    Import a SQLite database file.
    Only accessible to staff members (superusers).
    Creates a backup of the current database before importing.
    """
    from django.conf import settings
    
    if request.method != 'POST':
        messages.error(request, 'Invalid request method.')
        return redirect('database_management')
    
    uploaded_file = request.FILES.get('database_file')
    if not uploaded_file:
        messages.error(request, 'No file uploaded.')
        return redirect('database_management')
    
    # Validate file type
    if not uploaded_file.name.endswith('.sqlite3') and not uploaded_file.name.endswith('.db'):
        messages.error(request, 'Invalid file type. Please upload a .sqlite3 or .db file.')
        return redirect('database_management')
    
    db_path = settings.DATABASES['default']['NAME']
    backup_path = None
    temp_path = None

    try:
        import sqlite3
        from django.db import connection

        # Create a backup of the current database (WAL-safe online backup)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_path = Path(db_path).parent / f'db_backup_before_import_{timestamp}.sqlite3'
        _sqlite_backup_to_file(backup_path)

        # Save the uploaded file to a temporary location
        temp_path = Path(db_path).parent / f'temp_import_{timestamp}.sqlite3'
        with open(temp_path, 'wb+') as destination:
            for chunk in uploaded_file.chunks():
                destination.write(chunk)

        # Validate the uploaded database
        try:
            conn = sqlite3.connect(temp_path)
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
            tables = cursor.fetchall()
            conn.close()

            if not tables:
                messages.error(request, 'Uploaded file does not appear to be a valid SQLite database.')
                os.remove(temp_path)
                return redirect('database_management')
        except Exception as e:
            messages.error(request, f'Invalid database file: {str(e)}')
            os.remove(temp_path)
            return redirect('database_management')

        # Restore the uploaded database into the live one via the backup API
        src = sqlite3.connect(str(temp_path))
        try:
            connection.ensure_connection()
            src.backup(connection.connection)
        finally:
            src.close()
        os.remove(temp_path)

        messages.success(
            request,
            f'Database imported successfully! Backup created: {backup_path.name}. '
            'Please restart the server to ensure all changes take effect.'
        )

    except Exception as e:
        messages.error(request, f'Error importing database: {str(e)}')
        # Restore from backup if import failed
        if backup_path is not None and backup_path.exists():
            import sqlite3
            from django.db import connection
            src = sqlite3.connect(str(backup_path))
            try:
                connection.ensure_connection()
                src.backup(connection.connection)
            finally:
                src.close()
        if temp_path is not None and temp_path.exists():
            os.remove(temp_path)

    return redirect('database_management')


@login_required
def activity_logs(request):
    """Display activity logs for superusers only."""
    if not request.user.is_superuser:
        messages.error(request, 'Only superusers can access activity logs.')
        return redirect('dashboard')

    # Get filter parameters
    user_filter = request.GET.get('user', '')
    action_filter = request.GET.get('action', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')

    # Build queryset
    logs = ActivityLog.objects.filter(user__isnull=False).select_related('user')

    # Apply filters
    if user_filter:
        logs = logs.filter(user__username__icontains=user_filter)
    if action_filter:
        logs = logs.filter(action=action_filter)
    if date_from:
        try:
            from datetime import datetime
            date_from_obj = datetime.strptime(date_from, '%Y-%m-%d').date()
            logs = logs.filter(timestamp__gte=date_from_obj)
        except ValueError:
            pass
    if date_to:
        try:
            from datetime import datetime
            date_to_obj = datetime.strptime(date_to, '%Y-%m-%d').date()
            # Include the entire day
            from django.utils import timezone
            date_to_obj = timezone.make_aware(datetime.combine(date_to_obj, datetime.max.time()))
            logs = logs.filter(timestamp__lte=date_to_obj)
        except ValueError:
            pass

    # Order by timestamp descending
    logs = logs.order_by('-timestamp')[:500]  # Limit to last 500 entries

    # Get available actions for filter dropdown
    action_choices = ActivityLog.ACTION_CHOICES

    context = {
        'logs': logs,
        'action_choices': action_choices,
        'user_filter': user_filter,
        'action_filter': action_filter,
        'date_from': date_from,
        'date_to': date_to,
        'log_count': logs.count() if hasattr(logs, 'count') else len(logs),
    }

    return render(request, 'meal_requests/activity_logs.html', context)


@login_required
def notifications_list(request):
    try:
        limit = int(request.GET.get('limit', 10))
    except (TypeError, ValueError):
        limit = 10
    limit = max(1, min(limit, 50))

    notifications = Notification.objects.filter(recipient=request.user).order_by('-created_at')[:limit]
    return JsonResponse({
        'notifications': [
            {
                'id': n.id,
                'message': n.message,
                'created_at': n.created_at.isoformat(),
                'is_read': n.is_read,
            }
            for n in notifications
        ]
    })


@login_required
@require_POST
def notification_mark_read(request, notification_id):
    notification = get_object_or_404(Notification, id=notification_id, recipient=request.user)
    notification.mark_as_read()
    return JsonResponse({
        'success': True,
        'notification_id': notification.id,
    })


@login_required
@require_POST
def notifications_mark_all_read(request):
    Notification.objects.filter(recipient=request.user, is_read=False).update(
        is_read=True,
        read_at=timezone.now(),
    )
    return JsonResponse({
        'success': True,
    })
