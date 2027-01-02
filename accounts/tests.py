import re
from io import StringIO
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, TestCase
from django.urls import reverse

from finance.models import (Budget, Category, Membership, MoneyKind, RecurringTransaction,
                            SavingsDeposit, SavingsGoal, Transaction)

from .context_processors import tema
from .models import Profile


class ProfileViewTests(TestCase):

    def setUp(self):
        # Her testten önce: bir kullanıcı oluştur
        self.user = User.objects.create_user(username='gulden', password='Test12345!')
        self.url = reverse('profile')

    def test_giris_yapmayan_login_sayfasina_gider(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_kullanici_bilgilerini_gunceller(self):
        self.client.login(username='gulden', password='Test12345!')
        self.client.post(self.url, {
            'first_name': 'Gülden',
            'last_name': 'Budak',
            'email': 'gulden@example.com',
        })
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Gülden')


class ProfileSignalTests(TestCase):
    """Kullanıcı oluşunca profili kendiliğinden açılıyor mu?"""

    def test_yeni_kullaniciya_profil_acilir(self):
        kullanici = User.objects.create_user(username='yeni',
                                             password='Test12345!')

        # Sinyal calistiysa profil zaten vardir; yoksa burasi hata verir.
        profil = Profile.objects.get(user=kullanici)
        self.assertEqual(profil.avatar, 'neseli')
        # İliskinin ters yonu de calismali: kullanici.profile
        self.assertEqual(kullanici.profile, profil)

    def test_tekrar_kaydedince_ikinci_profil_acilmaz(self):
        """Sinyal sadece created=True iken calismali."""
        kullanici = User.objects.create_user(username='yeni',
                                             password='Test12345!')

        kullanici.first_name = 'Gülden'
        kullanici.save()
        kullanici.save()  # bir kez daha: yine yeni profil olmamali

        self.assertEqual(Profile.objects.filter(user=kullanici).count(), 1)


class AvatarViewTests(TestCase):
    """Avatar seçme sayfası."""

    def setUp(self):
        self.user = User.objects.create_user(username='gulden',
                                             password='Test12345!')
        self.url = reverse('avatar')

    def test_giris_yapmayan_login_sayfasina_gider(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_avatar_secilebiliyor(self):
        self.client.login(username='gulden', password='Test12345!')

        self.client.post(self.url, {'avatar': 'sinsi'})

        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.avatar, 'sinsi')

    def test_listede_olmayan_deger_kabul_edilmez(self):
        """choices disindaki bir deger profili degistirmemeli."""
        self.client.login(username='gulden', password='Test12345!')

        response = self.client.post(self.url, {'avatar': 'olmayan'})

        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.avatar, 'neseli')  # degismedi
        self.assertEqual(response.status_code, 200)  # form hatayla geri geldi
        self.assertIn('avatar', response.context['form'].errors)

    def test_sayfada_12_avatar_ve_secili_olan_var(self):
        self.client.login(username='gulden', password='Test12345!')

        response = self.client.get(self.url)
        html = response.content.decode()

        # base.html'deki CSS metninde de 'type="radio"' gectigi icin
        # onu degil, her avatarin kendi etiketini sayiyoruz.
        self.assertEqual(html.count('class="avatar-secim"'), 12)
        self.assertIn('accounts/avatars/neseli.svg', html)
        # 'checked' kelimesi sayfadaki CSS'te de geciyor (input:checked kurali).
        # O yuzden kelimeyi degil, dogru input'un isaretli oldugunu ariyoruz.
        self.assertRegex(html, r'value="neseli"\s+checked')
        self.assertIn('CC BY 4.0', html)  # lisans notu


class PasswordChangeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('gulden', password='EskiSifre123!')
        self.url = reverse('password_change')

    def test_giris_yapmayan_yonlendirilir(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_sifre_degisir_ve_oturum_acik_kalir(self):
        self.client.login(username='gulden', password='EskiSifre123!')
        response = self.client.post(self.url, {
            'old_password': 'EskiSifre123!',
            'new_password1': 'YeniSifre456!',
            'new_password2': 'YeniSifre456!',
        })
        self.assertRedirects(response, reverse('profile'))

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('YeniSifre456!'))

        response = self.client.get(reverse('profile'))
        self.assertEqual(response.status_code, 200)

    def test_yanlis_eski_sifre_ile_degismez(self):
        self.client.login(username='gulden', password='EskiSifre123!')
        self.client.post(self.url, {
            'old_password': 'YanlisSifre!',
            'new_password1': 'YeniSifre456!',
            'new_password2': 'YeniSifre456!',
        })
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('EskiSifre123!'))


class RegisterEmailTests(TestCase):
    def setUp(self):
        User.objects.create_user(username='ayse', email='ayse@example.com',
                                 password='Test12345!')
        self.url = reverse('register')

    def test_ayni_eposta_ile_kayit_olunamaz(self):
        response = self.client.post(self.url, {
            'username': 'yeni',
            'email': 'ayse@example.com',
            'password1': 'GucluSifre123!',
            'password2': 'GucluSifre123!',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='yeni').exists())

    def test_buyuk_harfli_ayni_eposta_da_engellenir(self):
        self.client.post(self.url, {
            'username': 'yeni',
            'email': 'AYSE@EXAMPLE.COM',
            'password1': 'GucluSifre123!',
            'password2': 'GucluSifre123!',
        })
        self.assertEqual(User.objects.count(), 1)

    def test_farkli_eposta_ile_kayit_olunur(self):
        self.client.post(self.url, {
            'username': 'yeni',
            'email': 'yeni@example.com',
            'password1': 'GucluSifre123!',
            'password2': 'GucluSifre123!',
        })
        self.assertTrue(User.objects.filter(username='yeni').exists())


class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ayse', email='ayse@example.com',
                                             password='EskiSifre123!')
        self.url = reverse('password_reset')

    def test_kayitli_epostaya_mail_gider(self):
        response = self.client.post(self.url, {'email': 'ayse@example.com'})
        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/reset/', mail.outbox[0].body)

    def test_kayitsiz_epostaya_mail_gitmez(self):
        response = self.client.post(self.url, {'email': 'kimseyok@example.com'})
        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 0)

    def test_maildeki_linkle_sifre_degisir(self):
        self.client.post(self.url, {'email': 'ayse@example.com'})
        link = re.search(r'/reset/[^/\s]+/[^/\s]+/', mail.outbox[0].body).group()

        response = self.client.get(link, follow=True)
        yeni_sifre_adresi = response.redirect_chain[-1][0]
        self.client.post(yeni_sifre_adresi, {
            'new_password1': 'YeniSifre456!',
            'new_password2': 'YeniSifre456!',
        })

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('YeniSifre456!'))

    def test_bizim_sablonumuz_kullanilir(self):
        response = self.client.get(self.url)
        self.assertTemplateUsed(response, 'registration/password_reset_form.html')
        sablon = response.templates[0]
        self.assertNotIn('contrib/admin', sablon.origin.name)


class TemaContextProcessorTests(TestCase):
    def setUp(self):
        self.request = RequestFactory().get('/')

    @patch('accounts.context_processors.timezone.localdate')
    def test_aralikta_yeni_yil(self, sahte_tarih):
        sahte_tarih.return_value = date(2026, 12, 15)
        self.assertEqual(tema(self.request)['tema'], 'yeni_yil')

    @patch('accounts.context_processors.timezone.localdate')
    def test_ocakta_yeni_yil(self, sahte_tarih):
        sahte_tarih.return_value = date(2027, 1, 10)
        self.assertEqual(tema(self.request)['tema'], 'yeni_yil')

    @patch('accounts.context_processors.timezone.localdate')
    def test_haziranda_tema_yok(self, sahte_tarih):
        sahte_tarih.return_value = date(2026, 6, 15)
        self.assertEqual(tema(self.request)['tema'], '')

    @patch('accounts.context_processors.timezone.localdate')
    def test_aralikta_sayfada_tema_var(self, sahte_tarih):
        sahte_tarih.return_value = date(2026, 12, 15)
        response = self.client.get(reverse('login'))
        self.assertContains(response, 'class="tema-yeni_yil"')

    @patch('accounts.context_processors.timezone.localdate')
    def test_haziranda_sayfada_tema_yok(self, sahte_tarih):
        sahte_tarih.return_value = date(2026, 6, 15)
        response = self.client.get(reverse('login'))
        self.assertNotContains(response, 'class="tema-yeni_yil"')


class HesapSilTests(TestCase):
    def setUp(self):
        self.gulden = User.objects.create_user('gulden', password='Test12345!')
        self.ayse = User.objects.create_user('ayse', password='Test12345!')
        self.url = reverse('hesap_sil')

    def ortak_butce_kur(self):
        """Sahibi Gülden, üyesi Ayşe olan bir ev bütçesi ve Gülden'in bir harcaması."""
        ev = Budget.objects.create(name='Ev', owner=self.gulden, kind=Budget.Kind.HOUSEHOLD)
        Membership.objects.create(user=self.gulden, budget=ev, role=Membership.Role.OWNER)
        Membership.objects.create(user=self.ayse, budget=ev, role=Membership.Role.MEMBER)
        market = Category.objects.create(budget=ev, name='Market')
        islem = Transaction.objects.create(budget=ev, category=market, created_by=self.gulden,
                                           amount=200, date=date(2026, 12, 30))
        return ev, islem

    def test_giris_yapmayan_yonlendirilir(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_yanlis_sifreyle_silinmez(self):
        self.client.login(username='gulden', password='Test12345!')
        self.client.post(self.url, {'sifre': 'YanlisSifre!'})
        self.assertTrue(User.objects.filter(username='gulden').exists())

    def test_dogru_sifreyle_silinir(self):
        kisisel = Budget.objects.create(name='Kişisel', owner=self.gulden)
        Membership.objects.create(user=self.gulden, budget=kisisel, role=Membership.Role.OWNER)
        self.client.login(username='gulden', password='Test12345!')

        response = self.client.post(self.url, {'sifre': 'Test12345!'})

        self.assertRedirects(response, reverse('login'))
        self.assertFalse(User.objects.filter(username='gulden').exists())
        self.assertFalse(Budget.objects.filter(id=kisisel.id).exists())

    def test_ortak_butce_devredilir(self):
        ev, islem = self.ortak_butce_kur()
        self.client.login(username='gulden', password='Test12345!')

        self.client.post(self.url, {'sifre': 'Test12345!', f'devret_{ev.id}': self.ayse.id})

        ev.refresh_from_db()
        self.assertEqual(ev.owner, self.ayse)
        uyelik = Membership.objects.get(user=self.ayse, budget=ev)
        self.assertEqual(uyelik.role, Membership.Role.OWNER)
        islem.refresh_from_db()
        self.assertIsNone(islem.created_by)

    def test_devret_secilmezse_hicbir_sey_silinmez(self):
        ev, islem = self.ortak_butce_kur()
        self.client.login(username='gulden', password='Test12345!')

        self.client.post(self.url, {'sifre': 'Test12345!'})

        self.assertTrue(User.objects.filter(username='gulden').exists())
        self.assertTrue(Budget.objects.filter(id=ev.id).exists())

    def test_baskasinin_butcesindeki_islem_kalir(self):
        ayse_ev = Budget.objects.create(name='Ayşe Ev', owner=self.ayse, kind=Budget.Kind.HOUSEHOLD)
        Membership.objects.create(user=self.ayse, budget=ayse_ev, role=Membership.Role.OWNER)
        Membership.objects.create(user=self.gulden, budget=ayse_ev, role=Membership.Role.MEMBER)
        market = Category.objects.create(budget=ayse_ev, name='Market')
        islem = Transaction.objects.create(budget=ayse_ev, category=market, created_by=self.gulden,
                                           amount=150, date=date(2026, 12, 30))
        self.client.login(username='gulden', password='Test12345!')

        self.client.post(self.url, {'sifre': 'Test12345!'})

        islem.refresh_from_db()
        self.assertIsNone(islem.created_by)


def demo_kur():
    """kur_demo komutunu çalıştırır; çıktıyı ekrana basmasın diye StringIO'ya yazar."""
    call_command('kur_demo', stdout=StringIO())


class KurDemoKomutuTests(TestCase):
    """python manage.py kur_demo --sifre ..."""

    def demo_sayilari(self):
        butceler = Budget.objects.filter(members__username='demo')
        return {
            'kullanici': User.objects.filter(username__in=['demo', 'demo_arkadas']).count(),
            'butce': butceler.count(),
            'islem': Transaction.objects.filter(budget__in=butceler).count(),
            'kural': RecurringTransaction.objects.filter(budget__in=butceler).count(),
            'hedef': SavingsGoal.objects.filter(budget__in=butceler).count(),
            'aktarim': SavingsDeposit.objects.filter(goal__budget__in=butceler).count(),
        }

    def test_demo_verisi_olusur(self):
        demo_kur()

        demo = User.objects.get(username='demo')
        self.assertFalse(demo.has_usable_password())      # sadece butonla girilir
        self.assertEqual(demo.first_name, 'Demo')
        self.assertEqual(demo.email, 'demo@example.com')
        self.assertEqual(demo.profile.avatar, 'mutlu')

        arkadas = User.objects.get(username='demo_arkadas')
        self.assertFalse(arkadas.has_usable_password())     # giriş yapamaz

        ev = Budget.objects.get(owner=demo, kind=Budget.Kind.HOUSEHOLD)
        self.assertTrue(ev.members.filter(pk=arkadas.pk).exists())
        # Ortak bütçede iki kişinin de girdiği işlemler var.
        self.assertTrue(ev.transactions.filter(created_by=demo).exists())
        self.assertTrue(ev.transactions.filter(created_by=arkadas).exists())

        sayilar = self.demo_sayilari()
        self.assertEqual(sayilar['butce'], 2)
        self.assertGreater(sayilar['islem'], 0)
        self.assertGreaterEqual(sayilar['kural'], 1)
        self.assertGreaterEqual(sayilar['hedef'], 1)
        self.assertGreater(sayilar['aktarim'], 0)

    def test_iki_kez_calisinca_veri_katlanmaz(self):
        demo_kur()
        ilk = self.demo_sayilari()
        demo_kur()

        self.assertEqual(self.demo_sayilari(), ilk)

    def test_gercek_kullanicinin_verisine_dokunmaz(self):
        ali = User.objects.create_user(username='ali', password='Test12345!')
        butce = Budget.objects.get(owner=ali)
        islem = Transaction.objects.create(
            budget=butce, category=butce.categories.get(name='Market'), created_by=ali,
            kind=MoneyKind.EXPENSE, amount=Decimal('100'), date=date(2026, 12, 1))

        demo_kur()
        demo_kur()

        self.assertTrue(User.objects.filter(pk=ali.pk).exists())
        self.assertTrue(Budget.objects.filter(pk=butce.pk, owner=ali).exists())
        self.assertTrue(Transaction.objects.filter(pk=islem.pk).exists())

    def test_demo_adini_alan_gercek_kullanici_silinmez(self):
        """'demo' adıyla gerçek biri kayıtlıysa komut hiçbir şey silmeden durmalı."""
        gercek = User.objects.create_user(username='demo', email='biri@gmail.com',
                                          password='Test12345!')

        with self.assertRaises(CommandError):
            demo_kur()

        self.assertTrue(User.objects.filter(pk=gercek.pk).exists())


class DemoKorumaTests(TestCase):
    """Demo hesabında hesap ayarları kapalı; normal kullanıcıda açık."""

    def setUp(self):
        demo_kur()
        self.demo = User.objects.get(username='demo')
        self.normal = User.objects.create_user(username='ali', email='ali@example.com',
                                               password='Test12345!')

    def test_demo_sifre_degistiremez(self):
        self.client.force_login(self.demo)

        response = self.client.post(reverse('password_change'), {
            'old_password': 'herhangi-bir-sifre',
            'new_password1': 'YeniSifre!2027',
            'new_password2': 'YeniSifre!2027',
        }, follow=True)

        self.assertRedirects(response, reverse('profile'))
        self.assertContains(response, 'Demo hesabında bu işlem kapalı.')
        self.demo.refresh_from_db()
        self.assertFalse(self.demo.has_usable_password())   # değişmedi

    def test_demo_hesabini_silemez(self):
        self.client.force_login(self.demo)
        ev = Budget.objects.get(owner=self.demo, kind=Budget.Kind.HOUSEHOLD)

        response = self.client.post(reverse('hesap_sil'), {
            'sifre': 'herhangi-bir-sifre',
            f'devret_{ev.id}': User.objects.get(username='demo_arkadas').id,
        })

        self.assertRedirects(response, reverse('profile'))
        self.assertTrue(User.objects.filter(username='demo').exists())

    def test_demo_eposta_degistiremez_ama_profili_gorur(self):
        self.client.force_login(self.demo)

        self.assertEqual(self.client.get(reverse('profile')).status_code, 200)
        response = self.client.post(reverse('profile'), {
            'first_name': 'Demo', 'last_name': '', 'email': 'kotu@ornek.com',
        })

        self.assertRedirects(response, reverse('profile'))
        self.demo.refresh_from_db()
        self.assertEqual(self.demo.email, 'demo@example.com')

    def test_demoya_sifirlama_maili_gitmez(self):
        response = self.client.post(reverse('password_reset'), {'email': 'demo@example.com'})

        # Sayfa yine aynı: dışarıdan fark anlaşılmaz, ama mail gitmez.
        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 0)

    def test_demo_bandi_sadece_demoda_gorunur(self):
        bant = 'Demo hesabındasın.'
        self.client.force_login(self.demo)
        self.assertContains(self.client.get(reverse('dashboard')), bant)

        self.client.logout()
        self.client.login(username='ali', password='Test12345!')
        self.assertNotContains(self.client.get(reverse('dashboard')), bant)

    def test_normal_kullanici_hesap_ayarlarini_kullanabilir(self):
        self.client.login(username='ali', password='Test12345!')

        self.assertEqual(self.client.get(reverse('password_change')).status_code, 200)
        self.assertEqual(self.client.get(reverse('hesap_sil')).status_code, 200)

        self.client.post(reverse('profile'), {
            'first_name': 'Ali', 'last_name': '', 'email': 'yeni@example.com',
        })
        self.normal.refresh_from_db()
        self.assertEqual(self.normal.email, 'yeni@example.com')

        self.client.post(reverse('password_reset'), {'email': 'yeni@example.com'})
        self.assertEqual(len(mail.outbox), 1)


class DemoGirisTests(TestCase):
    """Giriş sayfasındaki "Demoyu dene" butonu."""

    def setUp(self):
        self.url = reverse('demo_giris')

    def test_post_ile_demo_olarak_giris_yapilir(self):
        demo_kur()

        response = self.client.post(self.url)

        self.assertRedirects(response, reverse('dashboard'))
        # Oturumdaki kullanıcı gerçekten demo mu?
        self.assertEqual(int(self.client.session['_auth_user_id']),
                         User.objects.get(username='demo').pk)

    def test_get_ile_calismaz(self):
        demo_kur()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)       # Method Not Allowed
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_demo_yoksa_mesajla_girise_doner(self):
        response = self.client.post(self.url, follow=True)

        self.assertRedirects(response, reverse('login'))
        self.assertContains(response, 'Demo şu an hazır değil.')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_demo_hesabina_sifreyle_girilemez(self):
        demo_kur()

        # Boş şifre, tahmin edilen şifre... hiçbiri çalışmamalı.
        self.assertFalse(self.client.login(username='demo', password=''))
        self.assertFalse(self.client.login(username='demo', password='demo'))

    def test_giris_yapmis_kullanici_demoya_gecmez(self):
        demo_kur()
        ali = User.objects.create_user(username='ali', password='Test12345!')
        self.client.force_login(ali)

        response = self.client.post(self.url)

        self.assertRedirects(response, reverse('dashboard'))
        self.assertEqual(int(self.client.session['_auth_user_id']), ali.pk)   # hâlâ ali

    def test_giris_sayfasinda_buton_var(self):
        response = self.client.get(reverse('login'))

        self.assertContains(response, f'action="{self.url}"')
        self.assertContains(response, 'Demoyu dene')
        # Şablon yorumu ({# ... #}) sayfaya metin olarak sızmamalı.
        self.assertNotContains(response, '{#')
