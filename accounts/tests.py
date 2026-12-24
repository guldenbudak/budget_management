from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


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
