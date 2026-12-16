from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.utils.safestring import mark_safe
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from datetime import timedelta
import os
import json
from meal_requests.view_decorators import role_required, logistics_only, print_app_required, printer_only, dept_form_manager_or_logistics, logistics_or_printer, print_request_staff, UserRole
from meal_requests.models import Department
from meal_requests.notifications import create_notification, notify_users, users_with_roles
from .models import FormTemplate, PrintRequest, PrintRequestItem


def _archive_old_form_file(old_file):
    """Move the previous form file to the 'old_edited_forms' folder instead of deleting it,
    so a history of replaced/edited forms is preserved."""
    if not old_file or not old_file.name:
        return
    if not default_storage.exists(old_file.name):
        return
    filename = os.path.basename(old_file.name)
    archive_path = f'old_edited_forms/{filename}'
    try:
        with default_storage.open(old_file.name, 'rb') as f:
            content = f.read()
        default_storage.save(archive_path, ContentFile(content))
        default_storage.delete(old_file.name)
    except Exception:
        # Never block the save/update flow if archiving fails
        pass


def _profile_scope_department_ids(profile):
    try:
        department_ids = profile.get_scope_department_ids()
    except Exception:
        department_ids = []
    if department_ids:
        return list(dict.fromkeys(department_ids))
    if getattr(profile, 'assigned_department_id', None):
        return [profile.assigned_department_id]
    return []


def _departments_for_user(user):
    qs = Department.objects.filter(is_active=True).order_by('name')
    if user.is_superuser:
        return qs
    try:
        profile = user.profile
    except Exception:
        return qs
    if profile.role == UserRole.LOGISTICS.value:
        return qs
    department_ids = _profile_scope_department_ids(profile)
    if department_ids:
        return qs.filter(id__in=department_ids)
    return qs.none()


def _can_manage_form(profile, form):
    if profile.role != UserRole.DEPT_FORM_MANAGER.value:
        return True
    department_ids = _profile_scope_department_ids(profile)
    if department_ids:
        return form.department_id in department_ids
    return form.department_id is None


def _forms_for_user(user):
    """Active form templates visible to this user.
    Users attached to a department or main department see those forms plus common forms.
    Superusers and logistics see everything."""
    qs = FormTemplate.objects.filter(active=True)
    if user.is_superuser:
        return qs
    try:
        profile = user.profile
    except Exception:
        return qs
    if profile.role == UserRole.LOGISTICS.value:
        return qs
    department_ids = _profile_scope_department_ids(profile)
    if department_ids:
        return qs.filter(Q(department_id__in=department_ids) | Q(is_common=True))
    # User has no department assigned - show only common forms
    return qs.filter(is_common=True)


def _dashboard_success_redirect(success_kind, request_id=None):
    redirect_url = f"{reverse('print_requests:dashboard')}?request_status={success_kind}"
    if request_id is not None:
        redirect_url += f"&request_id={request_id}"
    return redirect(redirect_url)


def _logistics_notification_recipients():
    return users_with_roles(UserRole.LOGISTICS.value, include_superusers=True)


def _printer_notification_recipients():
    return users_with_roles(UserRole.PRINTER.value, include_superusers=True)


def _requester_name(user):
    if not user:
        return 'A user'
    return user.get_full_name() or user.username


def _notify_print_request_submitted(print_request, resent=False):
    requester = print_request.requester
    requester_name = _requester_name(requester)
    printer_link = reverse('print_requests:printer_dashboard')
    requester_link = reverse('print_requests:dashboard')
    title = 'Print request resent' if resent else 'New print request'
    message = f'{requester_name} submitted print request #{print_request.id} — awaiting approval.'

    notify_users(
        _printer_notification_recipients(),
        title=title,
        message=message,
        notification_type='info',
        link=printer_link,
        metadata={'request_id': print_request.id, 'event': 'print_request_submitted'},
    )

    if requester:
        create_notification(
            recipient=requester,
            title='Print request received',
            message=f'Your print request #{print_request.id} has been sent to the print team for approval.',
            notification_type='success',
            link=requester_link,
            metadata={'request_id': print_request.id, 'event': 'print_request_received'},
        )


def _notify_print_request_approved(print_request):
    requester = print_request.requester
    requester_link = reverse('print_requests:dashboard')
    printer_link = reverse('print_requests:printer_dashboard')
    message = f'Print request #{print_request.id} has been approved and is ready for printing.'

    notify_users(
        _printer_notification_recipients(),
        title='Print request ready',
        message=message,
        notification_type='info',
        link=printer_link,
        metadata={'request_id': print_request.id, 'event': 'print_request_approved'},
    )

    if requester:
        create_notification(
            recipient=requester,
            title='Print request approved',
            message=message,
            notification_type='success',
            link=requester_link,
            metadata={'request_id': print_request.id, 'event': 'print_request_approved'},
        )


def _notify_print_request_rejected(print_request, reason=''):
    requester = print_request.requester
    if not requester:
        return

    message = f'Print request #{print_request.id} was rejected.'
    if reason:
        message = f'{message} Reason: {reason}'

    create_notification(
        recipient=requester,
        title='Print request rejected',
        message=message,
        notification_type='warning',
        link=reverse('print_requests:dashboard'),
        metadata={'request_id': print_request.id, 'event': 'print_request_rejected'},
    )


def _notify_print_request_fulfilled(print_request):
    requester = print_request.requester
    message = f'Print request #{print_request.id} has been printed and marked as fulfilled.'

    notify_users(
        _logistics_notification_recipients(),
        title='Print request fulfilled',
        message=message,
        notification_type='success',
        link=reverse('print_requests:logistics_requests'),
        metadata={'request_id': print_request.id, 'event': 'print_request_fulfilled'},
    )

    if requester:
        create_notification(
            recipient=requester,
            title='Print request completed',
            message=message,
            notification_type='success',
            link=reverse('print_requests:dashboard'),
            metadata={'request_id': print_request.id, 'event': 'print_request_fulfilled'},
        )


@login_required
@print_app_required
def print_requests_dashboard(request):
    """Dashboard for print requesters showing their statistics and recent requests"""
    user_requests = PrintRequest.objects.filter(requester=request.user).prefetch_related('items__form')
    
    # Calculate statistics
    total_requests = user_requests.count()
    pending_requests = user_requests.filter(fulfilled=False).count()
    fulfilled_requests = user_requests.filter(fulfilled=True).count()
    user_items = PrintRequestItem.objects.filter(request__requester=request.user)
    total_copies = user_items.aggregate(Sum('copies'))['copies__sum'] or 0

    # Period boundaries (today, current week starting Monday, current month)
    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)

    def _count(qs, since):
        return qs.filter(created_at__date__gte=since).count()

    def _copies(qs, since):
        return qs.filter(request__created_at__date__gte=since).aggregate(Sum('copies'))['copies__sum'] or 0

    pending_qs = user_requests.filter(fulfilled=False)

    requests_today = _count(user_requests, today)
    requests_week = _count(user_requests, week_start)
    requests_month = _count(user_requests, month_start)

    pending_today = _count(pending_qs, today)
    pending_week = _count(pending_qs, week_start)
    pending_month = _count(pending_qs, month_start)

    copies_today = _copies(user_items, today)
    copies_week = _copies(user_items, week_start)
    copies_month = _copies(user_items, month_start)

    # Get recent requests (last 10) with total copies for each
    recent_requests = list(user_requests.order_by('-created_at')[:10])
    for req in recent_requests:
        req.total_items_copies = req.items.aggregate(Sum('copies'))['copies__sum'] or 0
        # Build items JSON for modal
        items_data = []
        for item in req.items.all():
            items_data.append({
                'title': item.form.title,
                'copies': item.copies,
                'pdf': item.form.pdf.url if item.form.pdf else '',
                'file_ext': item.form.file_extension if item.form.pdf else '',
                'binding': item.get_binding_display() if item.binding else 'No Binding',
                'stapling': 'Yes' if item.stapling else 'No',
                'notes': item.notes or '',
            })
        req.items_json = mark_safe(json.dumps(items_data))
    
    # Get active forms for the modal (limited to the user's department)
    forms = _forms_for_user(request.user)
    
    # Get all active departments for department filter in modal
    all_departments = _departments_for_user(request.user)
    
    # Build forms grouped by department for JavaScript
    forms_by_dept = {}
    for form in forms:
        dept_id = form.department_id or 'general'
        if dept_id not in forms_by_dept:
            forms_by_dept[dept_id] = []
        forms_by_dept[dept_id].append({
            'id': form.id,
            'title': form.title,
            'pdf_url': form.pdf.url if form.pdf else '',
        })

    request_status = request.GET.get('request_status')
    request_success_request_id = request.GET.get('request_id')
    success_modal_content = {
        'submitted': {
            'title': 'Request Acknowledged',
            'message': 'Your print request has been sent to the print team and is awaiting approval.',
        },
        'resent': {
            'title': 'Request Acknowledged',
            'message': 'Your print request has been resent to the print team and is awaiting approval.',
        },
    }.get(request_status)
    
    context = {
        'total_requests': total_requests,
        'pending_requests': pending_requests,
        'fulfilled_requests': fulfilled_requests,
        'total_copies': total_copies,
        'requests_today': requests_today,
        'requests_week': requests_week,
        'requests_month': requests_month,
        'pending_today': pending_today,
        'pending_week': pending_week,
        'pending_month': pending_month,
        'copies_today': copies_today,
        'copies_week': copies_week,
        'copies_month': copies_month,
        'recent_requests': recent_requests,
        'forms': forms,
        'all_departments': all_departments,
        'forms_by_dept_json': mark_safe(json.dumps(forms_by_dept)),
        'show_request_success_modal': bool(success_modal_content),
        'request_success_title': success_modal_content['title'] if success_modal_content else '',
        'request_success_message': success_modal_content['message'] if success_modal_content else '',
        'request_success_request_id': request_success_request_id or '',
    }
    return render(request, 'print_requests/dashboard.html', context)


@login_required
@print_app_required
def request_forms(request):
    forms = _forms_for_user(request.user)
    if request.method == 'POST':
        selected = []
        for f in forms:
            if request.POST.get(f'form_{f.id}'):
                copies = request.POST.get(f'copies_%d' % f.id, '1')
                binding = request.POST.get(f'binding_%d' % f.id, 'none')
                stapling = request.POST.get(f'stapling_%d' % f.id) == 'on'
                notes = request.POST.get(f'notes_%d' % f.id, '').strip()
                
                try:
                    copies = int(copies)
                except Exception:
                    copies = 1
                if copies < 1:
                    copies = 1
                
                # Validate copies against max_copies
                if copies > f.max_copies:
                    copies = f.max_copies
                
                selected.append((f, copies, binding, stapling, notes))
        if selected:
            # Requests go straight to the print clerk, who approves them into
            # the print queue (no logistics review step).
            pr = PrintRequest.objects.create(requester=request.user)
            items = [PrintRequestItem(request=pr, form=f, copies=c, binding=b, stapling=s, notes=n) for f, c, b, s, n in selected]
            PrintRequestItem.objects.bulk_create(items)
            _notify_print_request_submitted(pr)
            return _dashboard_success_redirect('submitted', pr.id)
    return render(request, 'print_requests/request_forms.html', {'forms': forms})


@login_required
@print_app_required
def request_thanks(request):
    request_status = request.GET.get('request_status')
    request_id = request.GET.get('request_id')
    if request_status not in {'submitted', 'resent'}:
        request_status = 'submitted'
    return _dashboard_success_redirect(request_status, request_id)


@login_required
@print_app_required
def resend_request(request, request_id):
    """Resend a pending print request by creating a duplicate."""
    original_request = get_object_or_404(PrintRequest, id=request_id)
    
    # Only allow the original requester to resend their own pending request
    if original_request.requester != request.user:
        messages.error(request, 'You can only resend your own requests.')
        return redirect('print_requests:dashboard')
    
    if original_request.fulfilled or original_request.status == PrintRequest.STATUS_REJECTED:
        messages.error(request, 'Only unfulfilled requests can be resent.')
        return redirect('print_requests:dashboard')

    # Create a new request with the same items, sent straight to the print clerk
    new_request = PrintRequest.objects.create(requester=request.user)
    
    for item in original_request.items.all():
        PrintRequestItem.objects.create(
            request=new_request,
            form=item.form,
            copies=item.copies,
            binding=item.binding,
            stapling=item.stapling,
            notes=item.notes
        )

    _notify_print_request_submitted(new_request, resent=True)
    return _dashboard_success_redirect('resent', new_request.id)


@login_required
def logistics_requests(request):
    """All print requests. Approve/reject controls are limited to staff roles
    (logistics, print clerks, dept form managers); regular requesters get a
    read-only view."""
    try:
        role = request.user.profile.role
    except Exception:
        role = None
    can_moderate = request.user.is_superuser or role in (
        UserRole.LOGISTICS.value,
        UserRole.PRINTER.value,
        UserRole.PRINT.value,
        UserRole.DEPT_FORM_MANAGER.value,
    )

    prs = PrintRequest.objects.order_by('-created_at').select_related('requester').prefetch_related('items__form')
    for pr in prs:
        if pr.requester:
            try:
                pr.requester_department = pr.requester.profile.department or 'Unknown'
            except Exception:
                pr.requester_department = 'Unknown'
        else:
            pr.requester_department = 'Unknown'
    stats = {
        'total': prs.count(),
        'pending': prs.filter(status=PrintRequest.STATUS_PENDING).count(),
        'ready': prs.filter(status=PrintRequest.STATUS_APPROVED, fulfilled=False).count(),
        'fulfilled': prs.filter(fulfilled=True).count(),
    }
    return render(request, 'print_requests/logistics_requests.html', {
        'requests': prs,
        'can_moderate': can_moderate,
        'stats': stats,
    })


@login_required
def logistics_request_detail_redirect(request, request_id):
    return redirect(f"{reverse('print_requests:logistics_requests')}?request_id={request_id}")


def _approval_redirect(request):
    """Send printer operators back to their dashboard, logistics to theirs."""
    try:
        if request.user.profile.role == UserRole.PRINTER.value:
            return redirect('print_requests:printer_dashboard')
    except Exception:
        pass
    return redirect('print_requests:logistics_requests')


@login_required
@print_request_staff
@require_POST
def approve_print_request(request, request_id):
    pr = get_object_or_404(PrintRequest, id=request_id)
    if pr.status == PrintRequest.STATUS_PENDING:
        pr.status = PrintRequest.STATUS_APPROVED
        pr.approved_by = request.user
        pr.approved_at = timezone.now()
        pr.rejection_reason = ''
        pr.save()
        _notify_print_request_approved(pr)
        messages.success(request, f'Print Request #{pr.id} has been approved.')
    else:
        messages.warning(request, f'Request #{pr.id} is already {pr.get_status_display()}.')
    return _approval_redirect(request)


@login_required
@print_request_staff
@require_POST
def reject_print_request(request, request_id):
    pr = get_object_or_404(PrintRequest, id=request_id)
    if pr.status in (PrintRequest.STATUS_PENDING, PrintRequest.STATUS_APPROVED) and not pr.fulfilled:
        reason = request.POST.get('rejection_reason', '').strip()
        pr.status = PrintRequest.STATUS_REJECTED
        pr.rejection_reason = reason
        pr.approved_by = None
        pr.approved_at = None
        pr.save()
        _notify_print_request_rejected(pr, reason)
        messages.success(request, f'Print Request #{pr.id} has been rejected.')
    else:
        messages.warning(request, f'Request #{pr.id} is already {pr.get_status_display()}.')
    return _approval_redirect(request)


@login_required
@printer_only
def printer_dashboard(request):
    """Dashboard for Printer Operators (print clerks).

    Incoming requests arrive directly here pending approval; once approved they
    move to the print queue until fulfilled.
    """
    pending_requests = PrintRequest.objects.filter(
        status=PrintRequest.STATUS_PENDING
    ).order_by('created_at').select_related('requester').prefetch_related('items__form')

    for pr in pending_requests:
        if pr.requester:
            try:
                pr.requester_department = pr.requester.profile.department or 'Unknown'
            except Exception:
                pr.requester_department = 'Unknown'
        else:
            pr.requester_department = 'Unknown'

    approved_requests = PrintRequest.objects.filter(
        status=PrintRequest.STATUS_APPROVED, fulfilled=False
    ).order_by('-approved_at').select_related('requester').prefetch_related('items__form')

    for pr in approved_requests:
        if pr.requester:
            try:
                pr.requester_department = pr.requester.profile.department or 'Unknown'
            except Exception:
                pr.requester_department = 'Unknown'
        else:
            pr.requester_department = 'Unknown'
        items_data = []
        for item in pr.items.all():
            items_data.append({
                'title': item.form.title,
                'copies': item.copies,
                'pdf': item.form.pdf.url if item.form.pdf else '',
            })
        pr.items_json = mark_safe(json.dumps(items_data))

    fulfilled_requests = PrintRequest.objects.filter(
        status=PrintRequest.STATUS_APPROVED, fulfilled=True
    ).order_by('-approved_at').select_related('requester').prefetch_related('items__form')[:20]

    for pr in fulfilled_requests:
        if pr.requester:
            try:
                pr.requester_department = pr.requester.profile.department or 'Unknown'
            except Exception:
                pr.requester_department = 'Unknown'
        else:
            pr.requester_department = 'Unknown'

    total_requests = PrintRequest.objects.filter(status=PrintRequest.STATUS_APPROVED).count()
    total_copies = PrintRequestItem.objects.filter(
        request__status=PrintRequest.STATUS_APPROVED
    ).aggregate(Sum('copies'))['copies__sum'] or 0

    context = {
        'incoming_requests': pending_requests,
        'incoming_count': pending_requests.count(),
        'approved_requests': approved_requests,
        'fulfilled_requests': fulfilled_requests,
        'pending_count': approved_requests.count(),
        'fulfilled_count': PrintRequest.objects.filter(status=PrintRequest.STATUS_APPROVED, fulfilled=True).count(),
        'total_requests': total_requests,
        'total_copies': total_copies,
    }
    return render(request, 'print_requests/printer_dashboard.html', context)


@login_required
@printer_only
@require_POST
def printer_fulfill_request(request, request_id):
    """Mark an approved print request as fulfilled after printing"""
    pr = get_object_or_404(PrintRequest, id=request_id, status=PrintRequest.STATUS_APPROVED)
    pr.fulfilled = True
    pr.save()
    _notify_print_request_fulfilled(pr)
    messages.success(request, f'Print Request #{pr.id} marked as fulfilled.')
    return redirect('print_requests:printer_dashboard')


@login_required
@print_app_required
def print_preview(request):
    """Print preview for a single form item"""
    pdf_url = request.GET.get('pdf_url')
    copies = request.GET.get('copies', '1')
    title = request.GET.get('title', 'Form')
    file_ext = request.GET.get('file_ext', 'pdf')
    try:
        copies = max(1, int(copies))
    except (ValueError, TypeError):
        copies = 1
    
    from django.http import HttpResponse
    
    # For non-PDF files, show a print page with a button to open the file
    if file_ext and file_ext.lower() != 'pdf':
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Print {copies} copy(ies) — {title}</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ background: #525659; display: flex; flex-direction: column; height: 100vh; font-family: Arial, sans-serif; }}
  #info-bar {{
    background: #323639; color: #fff;
    padding: 8px 16px;
    display: flex; align-items: center; justify-content: space-between;
    font-size: 13px; flex-shrink: 0;
  }}
  #info-bar strong {{ color: #90caf9; }}
  #info-bar .copies-badge {{
    background: #1976d2; color: #fff;
    padding: 3px 12px; border-radius: 12px;
    font-weight: 700; font-size: 14px; margin-left: 12px;
  }}
  #print-btn {{
    background: #1976d2; color: #fff; border: none;
    padding: 6px 18px; border-radius: 4px; cursor: pointer;
    font-size: 13px; font-weight: 600;
  }}
  #print-btn:hover {{ background: #1565c0; }}
  #content {{
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    color: #fff;
    text-align: center;
    padding: 20px;
  }}
  #content h2 {{ margin-bottom: 20px; }}
  #content p {{ margin-bottom: 30px; color: #b0b0b0; }}
  .file-type-badge {{
    background: #4caf50;
    color: #fff;
    padding: 5px 15px;
    border-radius: 15px;
    font-size: 12px;
    font-weight: bold;
    margin-bottom: 20px;
    display: inline-block;
  }}
  @media print {{
    #info-bar {{ display: none; }}
    #content {{ display: none; }}
  }}
</style>
</head>
<body>
<div id="info-bar">
  <span>
    <strong>{title}</strong>
    <span class="copies-badge">{copies} &times; copies</span>
  </span>
  <button id="print-btn" onclick="openAndPrint()">&#128438; Open & Print</button>
</div>
<div id="content">
  <div class="file-type-badge">{file_ext.upper()} FILE</div>
  <h2>Document Ready for Printing</h2>
  <p>Click the button above to open the document in its native application for printing.</p>
  <p style="font-size: 12px; color: #888;">For Word, Excel, and PowerPoint files, the document will open in Microsoft Office or your default application where you can print it.</p>
</div>
<script>
  function openAndPrint() {{
    window.open('{pdf_url}', '_blank');
  }}
</script>
</body>
</html>"""
        return HttpResponse(html)
    
    # For PDF files, use the existing iframe preview
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Print {copies} copy(ies) — {title}</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ background: #525659; display: flex; flex-direction: column; height: 100vh; font-family: Arial, sans-serif; }}
  #info-bar {{
    background: #323639; color: #fff;
    padding: 8px 16px;
    display: flex; align-items: center; justify-content: space-between;
    font-size: 13px; flex-shrink: 0;
  }}
  #info-bar strong {{ color: #90caf9; }}
  #info-bar .copies-badge {{
    background: #1976d2; color: #fff;
    padding: 3px 12px; border-radius: 12px;
    font-weight: 700; font-size: 14px; margin-left: 12px;
  }}
  #print-btn {{
    background: #1976d2; color: #fff; border: none;
    padding: 6px 18px; border-radius: 4px; cursor: pointer;
    font-size: 13px; font-weight: 600;
  }}
  #print-btn:hover {{ background: #1565c0; }}
  iframe {{ flex: 1; border: none; width: 100%; }}
  @media print {{
    #info-bar {{ display: none; }}
    iframe {{ height: 100vh; }}
  }}
</style>
</head>
<body>
<div id="info-bar">
  <span>
    <strong>{title}</strong>
    <span class="copies-badge">{copies} &times; copies</span>
  </span>
  <button id="print-btn" onclick="window.print()">&#128438; Print Now</button>
</div>
<iframe src="{pdf_url}" id="pdf-frame"></iframe>
<script>
  window.addEventListener('load', function() {{
    setTimeout(function() {{ window.print(); }}, 1200);
  }});
</script>
</body>
</html>"""
    return HttpResponse(html)


@login_required
@print_app_required
def form_templates_browse(request):
    """Browse available form templates for print requesters (read-only view)"""
    forms = _forms_for_user(request.user).order_by('title')
    departments = _departments_for_user(request.user)
    
    # Apply filters
    department_id = request.GET.get('department')
    if department_id:
        try:
            forms = forms.filter(department_id=int(department_id))
        except (ValueError, TypeError):
            pass
    
    form_type = request.GET.get('form_type', '').strip()
    if form_type:
        forms = forms.filter(form_type__icontains=form_type)
    
    return render(request, 'print_requests/form_templates_browse.html', {
        'forms': forms,
        'departments': departments,
    })


@login_required
@dept_form_manager_or_logistics
def form_templates_list(request):
    """List all form templates for management with filtering.
    Dept Form Managers only see forms for their assigned department."""
    forms = FormTemplate.objects.all().order_by('title')
    departments = Department.objects.filter(is_active=True).order_by('name')
    is_dept_manager = False
    user_dept_id = None
    disable_department_filter = False

    if not request.user.is_superuser:
        try:
            profile = request.user.profile
            if profile.role == UserRole.DEPT_FORM_MANAGER.value:
                is_dept_manager = True
                departments = _departments_for_user(request.user)
                manager_department_ids = list(departments.values_list('id', flat=True))
                if manager_department_ids:
                    forms = forms.filter(department_id__in=manager_department_ids)
                    if len(manager_department_ids) == 1:
                        user_dept_id = manager_department_ids[0]
                        disable_department_filter = True
                else:
                    forms = forms.filter(department__isnull=True)
                    disable_department_filter = True
        except Exception:
            pass

    # Apply filters
    department_id = request.GET.get('department')
    if department_id and (not is_dept_manager or not disable_department_filter):
        try:
            forms = forms.filter(department_id=int(department_id))
        except (ValueError, TypeError):
            pass
    
    form_type = request.GET.get('form_type', '').strip()
    if form_type:
        forms = forms.filter(form_type__icontains=form_type)
    
    status = request.GET.get('status', '').strip()
    if status == 'active':
        forms = forms.filter(active=True)
    elif status == 'inactive':
        forms = forms.filter(active=False)
    
    return render(request, 'print_requests/form_templates_list.html', {
        'forms': forms,
        'departments': departments,
        'is_dept_manager': is_dept_manager,
        'disable_department_filter': disable_department_filter,
        'user_dept_id': user_dept_id,
    })


@login_required
@dept_form_manager_or_logistics
def form_templates_add(request):
    """Add new form templates (single or multiple).
    Dept Form Managers can only add forms for their own department."""
    departments = Department.objects.filter(is_active=True).order_by('name')
    is_dept_manager = False
    user_dept = None
    manager_department_locked = False

    if not request.user.is_superuser:
        try:
            profile = request.user.profile
            if profile.role == UserRole.DEPT_FORM_MANAGER.value:
                is_dept_manager = True
                departments = _departments_for_user(request.user)
                if departments.count() == 1:
                    user_dept = departments.first()
                    manager_department_locked = True
        except Exception:
            pass

    if request.method == 'POST':
        pdfs = request.FILES.getlist('pdfs')
        department_id = request.POST.get('department')
        form_type = request.POST.get('form_type', '').strip()
        max_copies = request.POST.get('max_copies', '100').strip()
        is_common = request.POST.get('is_common') == 'on'
        printable = request.POST.get('printable') == 'True'
        
        if not pdfs:
            messages.error(request, 'At least one PDF file is required.')
            return render(request, 'print_requests/form_templates_add.html', {
                'departments': departments, 'is_dept_manager': is_dept_manager, 'user_dept': user_dept,
                'manager_department_locked': manager_department_locked,
            })
        
        department = None
        if is_dept_manager:
            if manager_department_locked:
                department = user_dept
            else:
                if not department_id:
                    messages.error(request, 'Please select a department.')
                    return render(request, 'print_requests/form_templates_add.html', {
                        'departments': departments, 'is_dept_manager': is_dept_manager, 'user_dept': user_dept,
                        'manager_department_locked': manager_department_locked,
                    })
                try:
                    department = departments.get(id=int(department_id))
                except (ValueError, TypeError, Department.DoesNotExist):
                    messages.error(request, 'Please select a valid department.')
                    return render(request, 'print_requests/form_templates_add.html', {
                        'departments': departments, 'is_dept_manager': is_dept_manager, 'user_dept': user_dept,
                        'manager_department_locked': manager_department_locked,
                    })
        elif department_id:
            try:
                department = Department.objects.get(id=int(department_id))
            except (ValueError, Department.DoesNotExist):
                pass
        
        created_count = 0
        for pdf in pdfs:
            # Extract filename without extension as the form title
            title = pdf.name.rsplit('.', 1)[0] if '.' in pdf.name else pdf.name
            title = title.strip()
            
            if title:
                try:
                    max_copies_int = int(max_copies) if max_copies else 100
                except ValueError:
                    max_copies_int = 100
                FormTemplate.objects.create(
                    title=title,
                    pdf=pdf,
                    form_type=form_type if form_type else None,
                    department=department,
                    active=True,
                    max_copies=max_copies_int,
                    is_common=is_common,
                    printable=printable
                )
                created_count += 1
        
        if created_count > 0:
            messages.success(request, f'{created_count} form(s) added successfully.')
        else:
            messages.error(request, 'No valid forms were created.')
        return redirect('print_requests:form_templates_list')
    
    return render(request, 'print_requests/form_templates_add.html', {
        'departments': departments, 'is_dept_manager': is_dept_manager, 'user_dept': user_dept,
        'manager_department_locked': manager_department_locked,
    })


@login_required
@dept_form_manager_or_logistics
def form_templates_edit(request, form_id):
    """Edit an existing form template.
    Dept Form Managers can only edit forms for their own department."""
    form = get_object_or_404(FormTemplate, id=form_id)
    departments = Department.objects.filter(is_active=True).order_by('name')
    is_dept_manager = False
    user_dept = None
    manager_department_locked = False

    if not request.user.is_superuser:
        try:
            profile = request.user.profile
            if profile.role == UserRole.DEPT_FORM_MANAGER.value:
                is_dept_manager = True
                departments = _departments_for_user(request.user)
                if departments.count() == 1:
                    user_dept = departments.first()
                    manager_department_locked = True
                # Restrict to own department's forms
                if not _can_manage_form(profile, form):
                    messages.error(request, 'You can only edit forms for your own department.')
                    return redirect('print_requests:form_templates_list')
        except Exception:
            pass
    
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        form_type = request.POST.get('form_type', '').strip()
        pdf = request.FILES.get('pdf')
        department_id = request.POST.get('department')
        active = request.POST.get('active') == 'on'
        max_copies = request.POST.get('max_copies', '100').strip()
        is_common = request.POST.get('is_common') == 'on'
        printable = request.POST.get('printable') == 'True'
        
        if not title:
            messages.error(request, 'Form title is required.')
            return render(request, 'print_requests/form_templates_edit.html', {
                'form': form, 'departments': departments,
                'is_dept_manager': is_dept_manager, 'user_dept': user_dept,
                'manager_department_locked': manager_department_locked,
            })
        
        form.title = title
        form.form_type = form_type if form_type else None
        form.active = active
        form.is_common = is_common
        form.printable = printable
        
        try:
            form.max_copies = int(max_copies) if max_copies else 100
        except ValueError:
            form.max_copies = 100
        
        if is_dept_manager:
            if manager_department_locked:
                form.department = user_dept
            else:
                if not department_id:
                    messages.error(request, 'Please select a department.')
                    return render(request, 'print_requests/form_templates_edit.html', {
                        'form': form, 'departments': departments,
                        'is_dept_manager': is_dept_manager, 'user_dept': user_dept,
                        'manager_department_locked': manager_department_locked,
                    })
                try:
                    form.department = departments.get(id=int(department_id))
                except (ValueError, TypeError, Department.DoesNotExist):
                    messages.error(request, 'Please select a valid department.')
                    return render(request, 'print_requests/form_templates_edit.html', {
                        'form': form, 'departments': departments,
                        'is_dept_manager': is_dept_manager, 'user_dept': user_dept,
                        'manager_department_locked': manager_department_locked,
                    })
        else:
            department = None
            if department_id:
                try:
                    department = Department.objects.get(id=int(department_id))
                except (ValueError, Department.DoesNotExist):
                    pass
            form.department = department
        
        if pdf:
            _archive_old_form_file(form.pdf)
            form.pdf = pdf
        form.save()
        messages.success(request, f'Form "{title}" updated successfully.')
        return redirect('print_requests:form_templates_list')
    
    return render(request, 'print_requests/form_templates_edit.html', {
        'form': form, 'departments': departments,
        'is_dept_manager': is_dept_manager, 'user_dept': user_dept,
        'manager_department_locked': manager_department_locked,
    })


@login_required
@dept_form_manager_or_logistics
def form_templates_delete(request, form_id):
    """Delete a form template.
    Dept Form Managers can only delete forms for their own department."""
    form = get_object_or_404(FormTemplate, id=form_id)

    if not request.user.is_superuser:
        try:
            profile = request.user.profile
            if profile.role == UserRole.DEPT_FORM_MANAGER.value:
                if not _can_manage_form(profile, form):
                    messages.error(request, 'You can only delete forms for your own department.')
                    return redirect('print_requests:form_templates_list')
        except Exception:
            pass
    
    if request.method == 'POST':
        title = form.title
        form.delete()
        messages.success(request, f'Form "{title}" deleted successfully.')
        return redirect('print_requests:form_templates_list')
    
    return render(request, 'print_requests/form_templates_delete.html', {'form': form})


@login_required
@dept_form_manager_or_logistics
def print_stats(request):
    """Statistics dashboard for print requests and completed prints.
    Dept Form Managers see stats scoped to their department's forms."""
    forms = FormTemplate.objects.all().order_by('title')
    departments = Department.objects.filter(is_active=True).order_by('name')
    is_dept_manager = False
    user_dept = None
    disable_department_filter = False
    scope_label = ''

    if not request.user.is_superuser:
        try:
            profile = request.user.profile
            if profile.role == UserRole.DEPT_FORM_MANAGER.value:
                is_dept_manager = True
                departments = _departments_for_user(request.user)
                manager_department_ids = list(departments.values_list('id', flat=True))
                scope_label = profile.assigned_main_department.name if profile.assigned_main_department_id else ''
                if manager_department_ids:
                    forms = forms.filter(department_id__in=manager_department_ids)
                    if len(manager_department_ids) == 1:
                        user_dept = departments.first()
                        disable_department_filter = True
                else:
                    forms = forms.filter(department__isnull=True)
                    disable_department_filter = True
        except Exception:
            pass

    # Apply department filter for logistics/superuser
    department_id = request.GET.get('department')
    if department_id and (not is_dept_manager or not disable_department_filter):
        try:
            forms = forms.filter(department_id=int(department_id))
        except (ValueError, TypeError):
            pass

    stat_form_ids = list(forms.values_list('id', flat=True))
    stat_items = PrintRequestItem.objects.filter(form_id__in=stat_form_ids)
    stat_requests = PrintRequest.objects.filter(items__form_id__in=stat_form_ids).distinct()

    total_print_requests = stat_requests.count()
    pending_requests = stat_requests.filter(status=PrintRequest.STATUS_PENDING).count()
    approved_requests = stat_requests.filter(status=PrintRequest.STATUS_APPROVED).count()
    rejected_requests = stat_requests.filter(status=PrintRequest.STATUS_REJECTED).count()
    fulfilled_requests = stat_requests.filter(status=PrintRequest.STATUS_APPROVED, fulfilled=True).count()
    unfulfilled_requests = stat_requests.filter(status=PrintRequest.STATUS_APPROVED, fulfilled=False).count()

    total_copies_requested = stat_items.aggregate(Sum('copies'))['copies__sum'] or 0
    total_copies_printed = stat_items.filter(
        request__status=PrintRequest.STATUS_APPROVED, request__fulfilled=True
    ).aggregate(Sum('copies'))['copies__sum'] or 0

    # Per-form statistics
    form_stats = []
    for f in forms:
        f_items = stat_items.filter(form_id=f.id)
        req_count = f_items.count()
        copies_count = f_items.aggregate(Sum('copies'))['copies__sum'] or 0
        printed_copies = f_items.filter(
            request__status=PrintRequest.STATUS_APPROVED, request__fulfilled=True
        ).aggregate(Sum('copies'))['copies__sum'] or 0
        # Calculate completion rate
        completion_rate = 0
        if copies_count > 0:
            completion_rate = (printed_copies / copies_count) * 100
        form_stats.append({
            'id': f.id,
            'title': f.title,
            'request_count': req_count,
            'copies_requested': copies_count,
            'copies_printed': printed_copies,
            'completion_rate': completion_rate,
        })
    
    # Apply search filter
    search = request.GET.get('search', '').strip()
    if search:
        form_stats = [fs for fs in form_stats if search.lower() in fs['title'].lower()]
    
    # Apply min_requests filter
    min_requests = request.GET.get('min_requests')
    if min_requests:
        try:
            min_req = int(min_requests)
            form_stats = [fs for fs in form_stats if fs['request_count'] >= min_req]
        except (ValueError, TypeError):
            pass
    
    # Apply sorting
    sort = request.GET.get('sort', '')
    if sort:
        if sort == 'title_asc':
            form_stats.sort(key=lambda x: x['title'].lower())
        elif sort == 'title_desc':
            form_stats.sort(key=lambda x: x['title'].lower(), reverse=True)
        elif sort == 'requests_desc':
            form_stats.sort(key=lambda x: x['request_count'], reverse=True)
        elif sort == 'requests_asc':
            form_stats.sort(key=lambda x: x['request_count'])
        elif sort == 'completion_desc':
            form_stats.sort(key=lambda x: x['completion_rate'], reverse=True)
        elif sort == 'completion_asc':
            form_stats.sort(key=lambda x: x['completion_rate'])

    # Last 7 days trend
    today = timezone.now().date()
    trend_labels = []
    trend_data = []
    trend_fulfilled = []
    trend_rejected = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        trend_labels.append(day.strftime('%a %d'))
        day_count = stat_requests.filter(created_at__date=day).count()
        day_fulfilled = stat_requests.filter(
            status=PrintRequest.STATUS_APPROVED, fulfilled=True, approved_at__date=day
        ).count()
        day_rejected = stat_requests.filter(
            status=PrintRequest.STATUS_REJECTED, created_at__date=day
        ).count()
        trend_data.append(day_count)
        trend_fulfilled.append(day_fulfilled)
        trend_rejected.append(day_rejected)

    # Status distribution for doughnut chart
    status_labels = ['Pending', 'Approved', 'Rejected']
    status_data = [pending_requests, approved_requests, rejected_requests]

    context = {
        'total_print_requests': total_print_requests,
        'pending_requests': pending_requests,
        'approved_requests': approved_requests,
        'rejected_requests': rejected_requests,
        'fulfilled_requests': fulfilled_requests,
        'unfulfilled_requests': unfulfilled_requests,
        'total_copies_requested': total_copies_requested,
        'total_copies_printed': total_copies_printed,
        'form_stats': form_stats,
        'trend_labels': json.dumps(trend_labels),
        'trend_data': json.dumps(trend_data),
        'trend_fulfilled': json.dumps(trend_fulfilled),
        'trend_rejected': json.dumps(trend_rejected),
        'status_labels': json.dumps(status_labels),
        'status_data': json.dumps(status_data),
        'is_dept_manager': is_dept_manager,
        'user_dept': user_dept,
        'departments': departments,
        'total_forms': forms.count(),
        'disable_department_filter': disable_department_filter,
        'scope_label': scope_label,
    }
    return render(request, 'print_requests/print_stats.html', context)
