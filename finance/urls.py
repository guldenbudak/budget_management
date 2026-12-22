from django.urls import path

from . import views

urlpatterns = [
    path('', views.DashboardView.as_view(), name='dashboard'),
    path('budgets/<int:budget_id>/', views.budget_detail, name='budget_detail'),
    path('budgets/<int:budget_id>/add/', views.TransactionCreateView.as_view(), name='transaction_create'),
    path('transactions/<int:transaction_id>/edit/', views.TransactionUpdateView.as_view(), name='transaction_edit'),
    path('transactions/<int:transaction_id>/delete/', views.TransactionDeleteView.as_view(), name='transaction_delete'),
    # --- Otomatik (tekrarlayan) islemler ---
    path('budgets/<int:budget_id>/recurring/new/',
         views.RecurringCreateView.as_view(), name='recurring_create'),
    path('recurring/<int:recurring_id>/edit/',
         views.RecurringUpdateView.as_view(), name='recurring_edit'),
    path('recurring/<int:recurring_id>/delete/',
         views.RecurringDeleteView.as_view(), name='recurring_delete'),
    path('recurring/<int:recurring_id>/toggle/',
         views.RecurringToggleView.as_view(), name='recurring_toggle'),

    # --- Birikim hedefleri ---
    path('budgets/<int:budget_id>/savings/',
         views.SavingsGoalListView.as_view(), name='savings_list'),
    path('budgets/<int:budget_id>/savings/new/',
         views.SavingsGoalCreateView.as_view(), name='savings_create'),
    path('savings/<int:goal_id>/edit/',
         views.SavingsGoalUpdateView.as_view(), name='savings_edit'),
    path('savings/<int:goal_id>/delete/',
         views.SavingsGoalDeleteView.as_view(), name='savings_delete'),
    path('savings/<int:goal_id>/toggle/',
         views.SavingsGoalToggleView.as_view(), name='savings_toggle'),
    path('savings/<int:goal_id>/deposit/',
         views.SavingsDepositCreateView.as_view(), name='savings_deposit'),
    path('savings/<int:goal_id>/withdraw/',
         views.SavingsWithdrawView.as_view(), name='savings_withdraw'),

    path('budgets/<int:budget_id>/categories/new/', views.category_create,
         name='category_create'),
    path('budgets/new/', views.budget_create, name='budget_create'),
    path('budgets/join/', views.budget_join, name='budget_join'),
    path('budgets/<int:budget_id>/leave/', views.budget_leave, name='budget_leave'),
    path('budgets/<int:budget_id>/members/<int:user_id>/remove/', views.budget_remove, name='budget_remove'),
]
