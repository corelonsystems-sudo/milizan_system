from django.urls import path
from . import views

app_name = 'print_requests'

urlpatterns = [
    path('', views.print_requests_dashboard, name='dashboard'),
    path('forms/', views.form_templates_browse, name='form_templates_browse'),
    path('request/', views.request_forms, name='request_forms'),
    path('request/thanks/', views.request_thanks, name='request_thanks'),
    path('request/<int:request_id>/resend/', views.resend_request, name='resend_request'),
    path('logistics/requests/', views.logistics_requests, name='logistics_requests'),
    path('logistics/requests/<int:request_id>/', views.logistics_request_detail_redirect, name='logistics_request_detail'),
    path('logistics/requests/<int:request_id>/approve/', views.approve_print_request, name='approve_print_request'),
    path('logistics/requests/<int:request_id>/reject/', views.reject_print_request, name='reject_print_request'),
    path('logistics/forms/', views.form_templates_list, name='form_templates_list'),
    path('logistics/forms/add/', views.form_templates_add, name='form_templates_add'),
    path('logistics/forms/<int:form_id>/edit/', views.form_templates_edit, name='form_templates_edit'),
    path('logistics/forms/<int:form_id>/delete/', views.form_templates_delete, name='form_templates_delete'),
    path('logistics/stats/', views.print_stats, name='print_stats'),
    path('printer/', views.printer_dashboard, name='printer_dashboard'),
    path('printer/fulfill/<int:request_id>/', views.printer_fulfill_request, name='printer_fulfill_request'),
    path('print-preview/', views.print_preview, name='print_preview'),
]
