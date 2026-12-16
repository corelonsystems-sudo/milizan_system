"""
URL configuration for hospital_meal_system project.
"""
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from meal_requests.admin_data_tools import (
    data_tools_view,
    data_tools_import_model_view,
    download_sample_excel_by_model,
)
from meal_requests import views

urlpatterns = [
    path('jet/', include('jet.urls', 'jet')),
    path('admin/data-tools/', admin.site.admin_view(data_tools_view), name='admin_data_tools'),
    path(
        'admin/data-tools/<str:app_label>/<str:model_name>/sample/',
        admin.site.admin_view(download_sample_excel_by_model),
        name='admin_data_tools_sample',
    ),
    path(
        'admin/data-tools/<str:app_label>/<str:model_name>/import/',
        admin.site.admin_view(data_tools_import_model_view),
        name='admin_data_tools_import_model',
    ),
    path('admin/database/', admin.site.admin_view(views.database_management), name='database_management'),
    path('admin/database/download/', admin.site.admin_view(views.download_database), name='download_database'),
    path('admin/database/import/', admin.site.admin_view(views.import_database), name='import_database'),
    path('admin/', admin.site.urls),
    path('print-requests/', include('print_requests.urls')),
    path('laundry/', include('laundry.urls')),
    path('', include('meal_requests.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
