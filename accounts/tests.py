from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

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
        self.assertEqual(self.user.first_name,'Gülden')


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
        kullanici.save()       # bir kez daha: yine yeni profil olmamali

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
        self.assertEqual(self.user.profile.avatar, 'neseli')   # degismedi
        self.assertEqual(response.status_code, 200)            # form hatayla geri geldi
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
        self.assertIn('CC BY 4.0', html)        # lisans notu


class PasswordChangeTests(TestCase):
    """Şifre değiştirme sayfası."""

    def setUp(self):
        self.user = User.objects.create_user(username='gulden',
                                             password='Test12345!')
        self.url = reverse('password_change')

    def test_giris_yapmayan_login_sayfasina_gider(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_dogru_eski_sifreyle_sifre_degisir(self):
        self.client.login(username='gulden', password='Test12345!')

        response = self.client.post(self.url, {
            'old_password': 'Test12345!',
            'new_password1': 'YeniSifre!2026',
            'new_password2': 'YeniSifre!2026',
        })

        # Veritabanindaki guncel hali al, yoksa eski kopyaya bakariz.
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('YeniSifre!2026'))
        self.assertRedirects(response, reverse('profile'))

        # Sifre degisince Django oturumu kapatmamali (update_session_auth_hash).
        response = self.client.get(reverse('profile'))
        self.assertEqual(response.status_code, 200)

    def test_yanlis_eski_sifreyle_sifre_degismez(self):
        self.client.login(username='gulden', password='Test12345!')

        response = self.client.post(self.url, {
            'old_password': 'YanlisSifre!',
            'new_password1': 'YeniSifre!2026',
            'new_password2': 'YeniSifre!2026',
        })

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Test12345!'))   # eskisi gecerli
        self.assertEqual(response.status_code, 200)               # form hatayla geri geldi
        self.assertIn('old_password', response.context['form'].errors)
