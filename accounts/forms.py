from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from finance.models import Budget
from .models import Profile


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True, label='E-posta')

    class Meta(UserCreationForm.Meta):
        fields = ('username', 'email')

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Bu e-posta adresi zaten kullanılıyor.')
        return email


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email')
        labels = {
            'first_name': 'Ad',
            'last_name': 'Soyad',
            'email': 'E-posta',
        }


class AvatarForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ('avatar',)
        widgets = {'avatar': forms.RadioSelect}


class HesapSilForm(forms.Form):
    sifre = forms.CharField(label='Şifren', widget=forms.PasswordInput)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

        # Kullanicinin SAHIBI oldugu butceleri ikiye ayiriyoruz:
        #  - baska uyesi olanlar  -> devredilecek (her biri icin bir secim alani)
        #  - baska uyesi olmayanlar -> hesapla birlikte silinecek
        self.devredilecek = []          # alan eklenen butceler
        self.silinecek_butceler = []    # sablonda uyari listesi icin

        for budget in Budget.objects.filter(owner=user).order_by('name'):
            digerleri = budget.members.exclude(pk=user.pk).order_by('username')
            if not digerleri.exists():
                self.silinecek_butceler.append(budget)
                continue

            alan = forms.ModelChoiceField(
                queryset=digerleri,                 # sadece bu butcenin diger uyeleri secilebilir
                label=f'{budget.name} kime devredilsin?',
                empty_label='Bir üye seç',
                required=True,
            )
            alan.label_from_instance = lambda uye: uye.username   # secenekte kullanici adi
            self.fields[f'devret_{budget.id}'] = alan
            self.devredilecek.append(budget)

        # Sifre alani en altta dursun: once devir secimleri, en son onay.
        self.order_fields([f'devret_{b.id}' for b in self.devredilecek] + ['sifre'])

    def devret_alanlari(self):
        """Sablon icin: sadece devretme secim kutulari (sifre haric)."""
        return [self[f'devret_{b.id}'] for b in self.devredilecek]

    def devredilecek_butceler(self):
        """Form gecerli olduktan sonra: [(butce, secilen_yeni_sahip), ...]"""
        return [(b, self.cleaned_data[f'devret_{b.id}']) for b in self.devredilecek]

    def clean_sifre(self):
        sifre = self.cleaned_data['sifre']
        if not self.user.check_password(sifre):
            raise forms.ValidationError('Şifre yanlış.')
        return sifre
