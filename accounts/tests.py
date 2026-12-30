import re
from datetime import date
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.test import RequestFactory, TestCase
from django.urls import reverse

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