from django.db import models
from django.contrib.auth.models import User

AVATARLAR = [
    ('neseli', 'Neşeli'),
    ('sasirmis', 'Şaşırmış'),
    ('cilgin', 'Çılgın'),
    ('opucuk', 'Öpücük'),
    ('sinsi', 'Sinsi'),
    ('kahkaha', 'Kahkaha'),
    ('heyecanli', 'Heyecanlı'),
    ('utangac', 'Utangaç'),
    ('havali', 'Havalı'),
    ('mutlu', 'Mutlu'),
    ('saskin', 'Şaşkın'),
    ('kurnaz', 'Kurnaz'),
]


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    avatar = models.CharField(max_length=20, choices=AVATARLAR, default='neseli')
    birth_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return f'{self.user.username} profili'

    @property
    def avatar_yolu(self):
        return f'accounts/avatars/{self.avatar}.svg'
