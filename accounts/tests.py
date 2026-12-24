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
