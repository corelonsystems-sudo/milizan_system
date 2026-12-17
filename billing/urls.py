from django.urls import path
from . import views

app_name = 'billing'

urlpatterns = [
    path('', views.billing_dashboard, name='dashboard'),
    path('invoices/', views.invoice_list, name='invoice_list'),
    path('invoices/<int:pk>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<int:pk>/print/', views.invoice_print, name='invoice_print'),
    path('invoices/<int:pk>/send-email/', views.invoice_send_email, name='invoice_send_email'),
    path('payments/', views.payment_list, name='payment_list'),
    path('payments/create/', views.payment_create, name='payment_create'),
    path('payments/<int:pk>/receipt/', views.receipt_print, name='receipt_print'),
    path('payments/<int:pk>/send-receipt/', views.receipt_send_email, name='receipt_send_email'),
    path('tax-reports/', views.tax_report_list, name='tax_report_list'),
    path('tax-reports/<int:pk>/', views.tax_report_detail, name='tax_report_detail'),
    path('tax-reports/<int:pk>/export/', views.tax_report_export_excel, name='tax_report_export_excel'),
    path('tax-reports/<int:pk>/submit-ura/', views.tax_report_submit_ura, name='tax_report_submit_ura'),
    path('tax-reports/generate/', views.generate_tax_report, name='generate_tax_report'),
    path('tax-settings/update/', views.tax_settings_update, name='tax_settings_update'),
    
    # AJAX endpoints
    path('ajax/payment/create/', views.payment_create_ajax, name='payment_create_ajax'),
    path('ajax/invoice/create/', views.invoice_create_ajax, name='invoice_create_ajax'),
    path('ajax/invoice/<int:pk>/send-email/', views.invoice_send_email_ajax, name='invoice_send_email_ajax'),
    path('ajax/sales/', views.get_sales_ajax, name='get_sales_ajax'),
    path('ajax/tax-report/generate/', views.tax_report_generate_ajax, name='tax_report_generate_ajax'),
    path('ajax/tax-report/<int:pk>/', views.tax_report_detail_ajax, name='tax_report_detail_ajax'),
    
    # Excel exports
    path('invoices/export/excel/', views.export_invoices_excel, name='export_invoices_excel'),
    path('payments/export/excel/', views.export_payments_excel, name='export_payments_excel'),
]
