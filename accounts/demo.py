"""Demo hesabiyla ilgili her sey tek yerde.

Canli sitede herkes ayni demo hesabina giriyor. Verileri (butce, islem)
degistirmek serbest; ama hesabi kilitleyecek ya da bozacak islemler
(sifre, e-posta, hesap silme) kapali. Hangi hesabin demo oldugunu
settings.DEMO_USERNAME soyluyor.
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.forms import PasswordResetForm
from django.shortcuts import redirect

DEMO_MESAJI = 'Demo hesabında bu işlem kapalı.'


def demo_mu(user):
    """Bu kullanici demo hesabi mi? Giris yapmamis biri icin False."""
    return bool(user and user.is_authenticated
                and user.get_username() == settings.DEMO_USERNAME)


class DemoKorumaMixin:
    """View'a eklenince demo kullanicisini profil sayfasina geri yollar.

    demo_kapali_metotlar:
      None        -> sayfa tamamen kapali (GET de, POST da)
      ('post',)   -> sayfa acilir ama kaydetme kapali
    Mixin'i sinif listesinde EN BASA yazin ki view calismadan once devreye girsin.
    """

    demo_kapali_metotlar = None

    def dispatch(self, request, *args, **kwargs):
        kapali = self.demo_kapali_metotlar
        if demo_mu(request.user) and (kapali is None or request.method.lower() in kapali):
            messages.info(request, DEMO_MESAJI)
            return redirect('profile')
        return super().dispatch(request, *args, **kwargs)


class DemoHaricSifirlamaFormu(PasswordResetForm):
    """Django'nun sifre sifirlama formu; tek farki demo hesabina mail atmamasi.

    get_users() "bu e-postaya sifirlama maili gidecek kullanicilar"i doner.
    Demo'yu listeden cikariyoruz; sayfa yine "mailini kontrol et" der,
    yani disaridan fark anlasilmaz.
    """

    def get_users(self, email):
        for user in super().get_users(email):
            if user.get_username() != settings.DEMO_USERNAME:
                yield user


def demo_hesabi(request):
    """Context processor: sablonlarda {% if demo_hesabi %} kullanabilmek icin."""
    return {'demo_hesabi': demo_mu(getattr(request, 'user', None))}
