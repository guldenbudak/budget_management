from django.urls import path

from django.contrib.auth.views import (
    LoginView, LogoutView,
    PasswordResetView, PasswordResetDoneView,
    PasswordResetConfirmView, PasswordResetCompleteView,
)
from . import views
from .demo import DemoHaricSifirlamaFormu

urlpatterns = [
    path('login/', LoginView.as_view(redirect_authenticated_user=True), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('demo/', views.demo_giris, name='demo_giris'),
    path('register/', views.register, name='register'),
    path('profile/', views.ProfileView.as_view(), name='profile'),
    path('profile/avatar/', views.AvatarView.as_view(), name='avatar'),
    path('profile/password/', views.SifreDegistirView.as_view(), name='password_change'),
    path('profile/delete/', views.HesapSilView.as_view(), name='hesap_sil'),
    path('password-reset/', PasswordResetView.as_view(form_class=DemoHaricSifirlamaFormu), name='password_reset'),
    path('password-reset/done/', PasswordResetDoneView.as_view(), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', PasswordResetConfirmView.as_view(), name='password_reset_confirm'),
    path('reset/done/', PasswordResetCompleteView.as_view(), name='password_reset_complete'),
]
