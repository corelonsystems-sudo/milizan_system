from django.utils.deprecation import MiddlewareMixin
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver
from django.urls import resolve
from .models import ActivityLog


# Map URL names to (action, description_template)
# {kwargs} placeholders are replaced with resolved object names
URL_ACTION_MAP = {
    # Meal requests
    'create_meal_request': ('create', 'Created a new meal request'),
    'create_meal_request_ajax': ('create', 'Created a new meal request (quick)'),
    'edit_meal_request': ('update', 'Edited meal request #{request_id}'),
    'edit_meal_request_ajax': ('update', 'Edited meal request #{request_id} (quick)'),

    # Food stock requisitions
    'create_food_stock_requisition': ('create', 'Created a food stock requisition'),
    'create_food_stock_requisition_ajax': ('create', 'Created a food stock requisition (quick)'),
    'edit_food_stock_requisition': ('update', 'Edited food stock requisition #{requisition_id}'),
    'approve_food_stock_requisition': ('update', 'Approved food stock requisition #{requisition_id}'),
    'print_food_stock_requisition': ('print', 'Printed food stock requisition #{requisition_id}'),

    # Kitchen
    'kitchen_record_delivery': ('update', 'Recorded kitchen delivery for meal request #{request_id}'),
    'kitchen_record_additional_meals': ('update', 'Recorded additional meals for meal request #{request_id}'),
    'add_inventory_item': ('create', 'Added a kitchen inventory item'),
    'edit_inventory_item': ('update', 'Edited kitchen inventory item "{item_name}"'),
    'delete_inventory_item': ('delete', 'Deleted kitchen inventory item "{item_name}"'),
    'record_inventory_movement': ('create', 'Recorded a kitchen inventory movement'),
    'inventory_item_report_export': ('download', 'Exported inventory item report for "{item_name}"'),

    # Logistics
    'generate_report': ('create', 'Generated a logistics report'),
    'generate_report_ajax': ('create', 'Generated a logistics report (AJAX)'),
    'generate_report_excel': ('download', 'Downloaded an Excel report'),
    'download_meal_count_report': ('download', 'Downloaded a meal count report'),
    'download_monthly_meal_report': ('download', 'Downloaded a monthly meal report'),
    'meal_count_adjustment': ('update', 'Adjusted daily meal counts'),
    'add_logistics_inventory_item': ('create', 'Added a logistics inventory item'),
    'edit_logistics_inventory_item': ('update', 'Edited logistics inventory item "{item_name}"'),
    'delete_logistics_inventory_item': ('delete', 'Deleted logistics inventory item "{item_name}"'),
    'record_logistics_inventory_movement': ('create', 'Recorded a logistics inventory movement'),
    'logistics_add_supplier': ('create', 'Added a supplier'),
    'logistics_edit_supplier': ('update', 'Edited supplier "{supplier_name}"'),
    'logistics_delete_supplier': ('delete', 'Deleted supplier "{supplier_name}"'),
    'logistics_price_control': ('update', 'Updated price control settings'),

    # Print requests
    'request_forms': ('create', 'Submitted a print request'),
    'resend_request': ('create', 'Resent print request #{request_id}'),
    'approve_print_request': ('update', 'Approved print request #{request_id}'),
    'reject_print_request': ('update', 'Rejected print request #{request_id}'),
    'form_templates_add': ('create', 'Added a new form template'),
    'form_templates_edit': ('update', 'Edited form template "{form_title}"'),
    'form_templates_delete': ('delete', 'Deleted form template "{form_title}"'),
    'printer_fulfill_request': ('update', 'Fulfilled print request #{request_id}'),
    'print_preview': ('print', 'Previewed a form for printing'),

    # Database
    'database_management': ('update', 'Accessed database management'),
    'import_database': ('update', 'Imported a database file'),
}


def _resolve_object_names(url_name, kwargs):
    """Look up object names from URL kwargs to build meaningful descriptions."""
    names = {}

    if not kwargs:
        return names

    try:
        if 'request_id' in kwargs:
            rid = kwargs['request_id']
            # Try meal request
            try:
                from .models import MealRequest
                mr = MealRequest.objects.filter(id=rid).first()
                if mr:
                    ward = mr.ward.name if mr.ward else 'Unknown ward'
                    dept = mr.ward.department.name if mr.ward and mr.ward.department else ''
                    names['request_id'] = f"{rid} ({ward}{', ' + dept if dept else ''})"
                else:
                    names['request_id'] = str(rid)
            except Exception:
                names['request_id'] = str(rid)

            # Try print request (same param name but different context)
            if url_name in ('approve_print_request', 'reject_print_request', 'printer_fulfill_request', 'resend_request'):
                try:
                    from print_requests.models import PrintRequest
                    pr = PrintRequest.objects.filter(id=rid).first()
                    if pr:
                        items = list(pr.items.all()[:3])
                        if items:
                            form_names = ', '.join(item.form_template.title for item in items)
                            names['request_id'] = f"{rid} ({form_names})"
                        else:
                            names['request_id'] = str(rid)
                except Exception:
                    pass

        if 'requisition_id' in kwargs:
            names['requisition_id'] = str(kwargs['requisition_id'])

        if 'form_id' in kwargs:
            fid = kwargs['form_id']
            try:
                from print_requests.models import FormTemplate
                ft = FormTemplate.objects.filter(id=fid).first()
                if ft:
                    names['form_title'] = ft.title
                else:
                    names['form_title'] = f'#{fid}'
            except Exception:
                names['form_title'] = f'#{fid}'

        if 'item_id' in kwargs:
            iid = kwargs['item_id']
            try:
                from .models import InventoryItem
                item = InventoryItem.objects.filter(id=iid).first()
                if item:
                    names['item_name'] = item.name
                else:
                    names['item_name'] = f'#{iid}'
            except Exception:
                names['item_name'] = f'#{iid}'

        if 'supplier_id' in kwargs:
            sid = kwargs['supplier_id']
            try:
                from .models import Supplier
                sup = Supplier.objects.filter(id=sid).first()
                if sup:
                    names['supplier_name'] = sup.name
                else:
                    names['supplier_name'] = f'#{sid}'
            except Exception:
                names['supplier_name'] = f'#{sid}'

    except Exception:
        pass

    return names


class ActivityLoggingMiddleware(MiddlewareMixin):
    """Middleware to log user actions (POST/PUT/DELETE) only — not page views."""

    # Paths to skip entirely
    SKIP_PREFIXES = ('/static/', '/media/', '/admin/', '/activity-logs/')

    def process_request(self, request):
        """Log only action requests (POST, PUT, PATCH, DELETE), not GET page views."""
        # Skip static/media/admin/activity-logs paths
        if any(request.path.startswith(p) for p in self.SKIP_PREFIXES):
            return None

        # Only log action requests, not GET page views
        if request.method == 'GET':
            return None

        # Get user info
        user = request.user if not isinstance(request.user, AnonymousUser) else None
        if user is None:
            return None

        # Get IP address and user agent
        ip_address = self.get_client_ip(request)
        user_agent = request.META.get('HTTP_USER_AGENT', '')[:500] if 'HTTP_USER_AGENT' in request.META else ''

        # Resolve URL name and kwargs
        url_name = None
        url_kwargs = {}
        try:
            resolved = resolve(request.path)
            url_name = resolved.url_name
            url_kwargs = resolved.kwargs or {}
        except Exception:
            pass

        # Determine action and description from URL map
        if url_name and url_name in URL_ACTION_MAP:
            action, desc_template = URL_ACTION_MAP[url_name]
            # Resolve object names from URL kwargs
            names = _resolve_object_names(url_name, url_kwargs)
            # Also check POST data for form title (add views)
            if url_name == 'form_templates_add':
                # Title comes from uploaded filename, can't easily get it here
                pass
            try:
                description = desc_template.format(**names)
            except (KeyError, IndexError):
                description = desc_template
        else:
            # Fallback: use method-based action and generic description
            action = 'other'
            if request.method == 'POST':
                action = 'create'
            elif request.method in ('PUT', 'PATCH'):
                action = 'update'
            elif request.method == 'DELETE':
                action = 'delete'
            description = f"Performed action on {request.path}"

        # Log the activity
        try:
            ActivityLog.objects.create(
                user=user,
                action=action,
                description=description,
                url=request.path,
                ip_address=ip_address,
                user_agent=user_agent
            )
        except Exception:
            pass

        return None

    def get_client_ip(self, request):
        """Extract client IP address from request."""
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip


@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    """Log user login events."""
    try:
        ip_address = None
        user_agent = ''
        if request:
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip_address = x_forwarded_for.split(',')[0]
            else:
                ip_address = request.META.get('REMOTE_ADDR')
            user_agent = request.META.get('HTTP_USER_AGENT', '')[:500] if 'HTTP_USER_AGENT' in request.META else ''

        ActivityLog.objects.create(
            user=user,
            action='login',
            description=f"User '{user.username}' logged in",
            url='',
            ip_address=ip_address,
            user_agent=user_agent
        )
    except Exception:
        pass


@receiver(user_logged_out)
def log_user_logout(sender, request, user, **kwargs):
    """Log user logout events."""
    try:
        ip_address = None
        user_agent = ''
        if request:
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip_address = x_forwarded_for.split(',')[0]
            else:
                ip_address = request.META.get('REMOTE_ADDR')
            user_agent = request.META.get('HTTP_USER_AGENT', '')[:500] if 'HTTP_USER_AGENT' in request.META else ''

        ActivityLog.objects.create(
            user=user,
            action='logout',
            description=f"User '{user.username}' logged out",
            url='',
            ip_address=ip_address,
            user_agent=user_agent
        )
    except Exception:
        pass
