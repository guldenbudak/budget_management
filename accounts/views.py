from django.contrib.auth import login, logout
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.views.generic import UpdateView, FormView
from .demo import DemoKorumaMixin
from .forms import RegisterForm, ProfileForm, AvatarForm, HesapSilForm
from django.contrib.auth.views import PasswordChangeView
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.views.decorators.http import require_POST

from finance.models import Membership


class ProfileView(DemoKorumaMixin, LoginRequiredMixin, UpdateView):
    # Demo: profil sayfasi acilir ama ad/soyad/e-posta kaydedilemez.
    demo_kapali_metotlar = ('post',)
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


class SifreDegistirView(DemoKorumaMixin, PasswordChangeView):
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


class HesapSilView(DemoKorumaMixin, LoginRequiredMixin, FormView):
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


@require_POST   # GET ile gelen istege 405 doner; giris sadece formdaki butonla
def demo_giris(request):
    """Giris sayfasindaki "Demoyu dene" butonu: sifresiz, tek tikla demo hesabina girer.

    Demo hesabinin sifresi kullanilamaz (kur_demo oyle kuruyor); bu hesaba
    girmenin TEK yolu bu view.
    """
    if request.user.is_authenticated:
        # Kendi hesabiyla giris yapmis birini sessizce demoya gecirmiyoruz.
        if request.user.get_username() != settings.DEMO_USERNAME:
            messages.info(request, 'Zaten kendi hesabınla giriş yaptın. '
                                   'Demoyu denemek için önce çıkış yap.')
        return redirect('dashboard')

    demo = User.objects.filter(username=settings.DEMO_USERNAME, is_active=True).first()
    if demo is None:
        # kur_demo hic calistirilmamis.
        messages.error(request, 'Demo şu an hazır değil.')
        return redirect('login')

    # Sifre sorulmadigi icin authenticate() yok; hangi giris yontemiyle
    # girildigini login()'e biz soyluyoruz.
    login(request, demo, backend='django.contrib.auth.backends.ModelBackend')
    return redirect('dashboard')
