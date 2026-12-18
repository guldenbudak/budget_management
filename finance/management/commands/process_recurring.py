"""python manage.py process_recurring

Tekrarlayan islem kurallarina bakip zamani gelmis islemleri olusturur.
PythonAnywhere'de gunde bir kez calisacak sekilde zamanlanir.
"""

from django.core.management.base import BaseCommand

from finance.recurring import process_recurring


class Command(BaseCommand):
    help = 'Zamani gelmis otomatik (tekrarlayan) islemleri olusturur.'

    def handle(self, *args, **options):
        olusanlar = process_recurring()

        if not olusanlar:
            self.stdout.write('Olusturulacak yeni islem yok.')
            return

        for islem in olusanlar:
            self.stdout.write(f'  + {islem.date}  {islem.amount}  {islem.category}')
        self.stdout.write(self.style.SUCCESS(f'{len(olusanlar)} islem olusturuldu.'))
