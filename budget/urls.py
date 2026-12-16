from django.urls import path
from . import views

app_name = 'budget'

urlpatterns = [
    path('', views.budget_dashboard, name='dashboard'),
    path('budgets/', views.budget_list, name='budget_list'),
    path('budgets/<int:budget_id>/detail/', views.budget_detail, name='budget_detail'),
    path('expenses/', views.expense_list, name='expense_list'),
    path('expenses/<int:pk>/', views.expense_detail, name='expense_detail'),
    path('expenses/<int:pk>/edit/', views.expense_edit, name='expense_edit'),
    path('expenses/<int:pk>/transition/', views.expense_transition, name='expense_transition'),
    path('categories/', views.category_list, name='category_list'),
    path('categories/<int:pk>/', views.category_detail, name='category_detail'),
    path('budgets/<int:pk>/', views.budget_get_ajax, name='budget_get_ajax'),
    path('budgets/<int:pk>/update/', views.budget_update_ajax, name='budget_update_ajax'),
    path('budgets/<int:pk>/delete/', views.budget_delete_ajax, name='budget_delete_ajax'),
    
    # AJAX endpoints
    path('ajax/category/create/', views.category_create_ajax, name='category_create_ajax'),
    path('ajax/category/<int:pk>/', views.category_get_ajax, name='category_get_ajax'),
    path('ajax/category/<int:pk>/update/', views.category_update_ajax, name='category_update_ajax'),
    path('ajax/category/<int:pk>/delete/', views.category_delete_ajax, name='category_delete_ajax'),
    path('ajax/budget/create/', views.budget_create_ajax, name='budget_create_ajax'),
    path('ajax/expense/create/', views.expense_create_ajax, name='expense_create_ajax'),
    path('ajax/categories/', views.get_categories_ajax, name='get_categories_ajax'),
    path('ajax/budgets/', views.get_budgets_ajax, name='get_budgets_ajax'),
    
    # Excel exports
    path('expenses/export/excel/', views.export_expenses_excel, name='export_expenses_excel'),
]
