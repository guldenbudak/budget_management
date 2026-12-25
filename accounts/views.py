from django.contrib.auth import login
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.views.generic import UpdateView
from .forms import RegisterForm, ProfileForm, AvatarForm
from django.contrib.auth.views import PasswordChangeView


class ProfileView(LoginRequiredMixin, UpdateView):
    form_class = ProfileForm
    template_name = 'accounts/profile.html'
    success_url = reverse_lazy('profile')

    def get_object(self, queryset=None):
        return self.request.user

    def form_valid(self, form):
        messages.success(self.request, 'Bilgilerin güncellendi.')
        return super().form_valid(form)


class AvatarView(LoginRequiredMixin, UpdateView):
    form_class = AvatarForm
    template_name = 'accounts/avatar.html'
    success_url = reverse_lazy('profile')

    def get_object(self, queryset=None):
        return self.request.user.profile

    def form_valid(self, form):
        messages.success(self.request, 'Avatarın güncellendi.')
        return super().form_valid(form)


class SifreDegistirView(PasswordChangeView):
    template_name = 'accounts/sifre_degistir.html'
    success_url = reverse_lazy('profile')

    def form_valid(self, form):
        messages.success(self.request, 'Şifren değiştirildi.')
        return super().form_valid(form)


def register(request):
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('dashboard')
    else:
        form = RegisterForm()

    return render(request, 'registration/register.html', {'form': form})
