from django.contrib.auth import login, logout
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.views.generic import UpdateView, FormView
from .forms import RegisterForm, ProfileForm, AvatarForm, HesapSilForm
from django.contrib.auth.views import PasswordChangeView
from django.db import transaction

from finance.models import Membership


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


class HesapSilView(LoginRequiredMixin, FormView):
    form_class = HesapSilForm
    template_name = 'accounts/hesap_sil.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = context['form']
        context['silinecek_butceler'] = form.silinecek_butceler
        context['devret_alanlari'] = form.devret_alanlari()
        return context

    def form_valid(self, form):
        user = self.request.user
        # atomic: blok icinde bir adim hata verirse HEPSI geri alinir.
        # Yani "butce devredildi ama kullanici silinemedi" gibi yarim bir durum olmaz.
        with transaction.atomic():
            for budget, yeni_sahip in form.devredilecek_butceler():
                budget.owner = yeni_sahip
                budget.save()
                # Yeni sahibin uyelik kaydindaki rolu de "sahip" olsun.
                Membership.objects.filter(budget=budget, user=yeni_sahip).update(
                    role=Membership.Role.OWNER)

            logout(self.request)
            # Sahibi oldugu, devredilmeyen butceler (owner CASCADE) burada silinir.
            # Baska butcelere girdigi islemler kalir, created_by bosalir (SET_NULL).
            user.delete()
        messages.success(self.request, 'Hesabın silindi. Seni özleyeceğiz! 👋')
        return redirect('login')