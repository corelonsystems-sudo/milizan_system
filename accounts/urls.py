from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

app_name = 'accounts'

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(template_name='accounts/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='accounts:login'), name='logout'),
    path('profile/', views.profile, name='profile'),
    
    # User Management (Admin only)
    path('users/', views.user_list, name='user_list'),
    path('users/create/', views.user_create, name='user_create'),
    path('users/<int:pk>/edit/', views.user_edit, name='user_edit'),
    path('users/<int:pk>/delete/', views.user_delete, name='user_delete'),
    
    # AJAX endpoints
    path('ajax/users/', views.get_users_ajax, name='get_users_ajax'),
    
    # Data Management (Admin only)
    path('data-management/', views.data_management, name='data_management'),
    path('data-management/export/', views.export_all_data_excel, name='export_all_data'),
    path('data-management/import/', views.import_data_excel, name='import_data'),
]
