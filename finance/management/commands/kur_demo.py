"""Demo hesabini ornek verilerle SIFIRDAN kurar.

Kullanim:
    python manage.py kur_demo

Demo hesabinin sifresi KULLANILAMAZ: bu hesaba sadece giris sayfasindaki
"Demoyu dene" butonuyla (accounts.views.demo_giris) girilebilir.

Her calistiginda demo kullanicilari (ve onlarin butceleri, islemleri,
hedefleri) silinip bastan olusturulur; iki kez calistirmak veriyi
ikiye katlamaz. Sadece DEMO kullanici adlarina dokunur.
"""

from datetime import date
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from finance.models import (Budget, Membership, MoneyKind, RecurringTransaction,
                            SavingsDeposit, SavingsGoal, Transaction)
from finance.recurring import process_recurring
from finance.savings import process_savings

DEMO_EPOSTA = 'demo@example.com'
ARKADAS_EPOSTA = 'demo_arkadas@example.com'


def ay_ekle(gun, kac_ay):
    """Verilen tarihin ayina kac_ay ekleyip o ayin 1'ini doner (eksi de olur)."""
    yil, ay = divmod(gun.month - 1 + kac_ay, 12)
    return date(gun.year + yil, ay + 1, 1)


class Command(BaseCommand):
    help = 'Demo hesabini ornek verilerle sifirdan kurar.'

    def handle(self, *args, **options):
        demo_adi = settings.DEMO_USERNAME
        arkadas_adi = f'{demo_adi}_arkadas'

        # Guvenlik: bu adlarla GERCEK biri kayitliysa hicbir sey silme.
        # Demo kullanicilarini e-postalarindan taniyoruz (example.com
        # gercek bir adres olamaz, internette ornekler icin ayrilmis).
        for ad, eposta in [(demo_adi, DEMO_EPOSTA), (arkadas_adi, ARKADAS_EPOSTA)]:
            mevcut = User.objects.filter(username=ad).first()
            if mevcut and mevcut.email != eposta:
                raise CommandError(
                    f'"{ad}" kullanici adi demo olmayan bir hesaba ait görünüyor '
                    f'(e-postası {eposta} değil). Hiçbir şey silinmedi.')

        self.bugun = timezone.localdate()
        # Son 3 ay: iki ay once, gecen ay, bu ay (her biri ayin 1'i).
        self.aylar = [ay_ekle(self.bugun, -2), ay_ekle(self.bugun, -1), ay_ekle(self.bugun, 0)]

        # Hepsi tek islem: yarida hata olursa eski demo oldugu gibi kalir.
        with transaction.atomic():
            # Kullaniciyi silmek; sahibi oldugu butceleri, islemleri, hedefleri
            # de siler (on_delete=CASCADE). Baska kimseye dokunmaz.
            User.objects.filter(username__in=[demo_adi, arkadas_adi]).delete()

            demo = User.objects.create_user(demo_adi, email=DEMO_EPOSTA, first_name='Demo')
            # Sifreyle giris kapali; sadece "Demoyu dene" butonu.
            demo.set_unusable_password()
            demo.save()
            demo.profile.avatar = 'mutlu'
            demo.profile.save()

            # password=None -> kullanilamaz sifre: bu hesapla giris yapilamaz.
            arkadas = User.objects.create_user(arkadas_adi, email=ARKADAS_EPOSTA,
                                               password=None, first_name='Elif')

            # Kisisel butce ve kategorileri kullanici olusunca sinyalle aciliyor.
            kisisel = Budget.objects.get(owner=demo)
            ev = self.ev_butcesi_kur(demo, arkadas)

            self.kisisel_islemler(kisisel, demo)
            self.ev_islemleri(ev, demo, arkadas)
            self.otomatik_islemler(kisisel, ev, demo)
            self.birikim_hedefleri(kisisel, demo)

        self.ozet_yazdir(demo)

    # ---- Yardimcilar ----

    def islem(self, butce, kim, kategori, tutar, ay, gun, aciklama=''):
        """Tek bir islem ekler. Gelecek tarihli islem olusturmaz."""
        tarih = ay.replace(day=gun)
        if tarih > self.bugun:
            return
        kategori = butce.categories.get(name=kategori[0], kind=kategori[1])
        Transaction.objects.create(budget=butce, category=kategori, created_by=kim,
                                   kind=kategori.kind, amount=Decimal(tutar),
                                   date=tarih, description=aciklama)

    def ev_butcesi_kur(self, demo, arkadas):
        ev = Budget.objects.create(name='Ev', kind=Budget.Kind.HOUSEHOLD, owner=demo)
        Membership.objects.create(user=demo, budget=ev, role=Membership.Role.OWNER)
        Membership.objects.create(user=arkadas, budget=ev, role=Membership.Role.MEMBER)
        return ev

    def kisisel_islemler(self, butce, demo):
        GIDER, GELIR = MoneyKind.EXPENSE, MoneyKind.INCOME
        # Her ay biraz farkli tutarlar: (ay sirasi, tutar)
        for i, ay in enumerate(self.aylar):
            self.islem(butce, demo, ('Market', GIDER), ['1240.50', '1385.90', '1162.75'][i], ay, 4, 'Haftalık market')
            self.islem(butce, demo, ('Market', GIDER), ['865.90', '742.30', '918.40'][i], ay, 18, 'Manav ve fırın')
            self.islem(butce, demo, ('Ulaşım', GIDER), '1350', ay, 3, 'Aylık toplu taşıma')
            self.islem(butce, demo, ('Faturalar', GIDER), '449', ay, 10, 'Telefon faturası')
            self.islem(butce, demo, ('Eğlence', GIDER), ['480', '620', '355'][i], ay, 15, 'Sinema ve yemek')
        self.islem(butce, demo, ('Ek Gelir', GELIR), '4500', self.aylar[1], 20, 'Serbest çeviri işi')

    def ev_islemleri(self, ev, demo, arkadas):
        GIDER, GELIR = MoneyKind.EXPENSE, MoneyKind.INCOME
        for i, ay in enumerate(self.aylar):
            # Iki kisi de ev butcesine pay koyuyor ve harcama giriyor.
            self.islem(ev, demo, ('Diğer', GELIR), '17000', ay, 1, 'Demo\'nun ev payı')
            self.islem(ev, arkadas, ('Diğer', GELIR), '17000', ay, 1, 'Elif\'in ev payı')
            self.islem(ev, demo, ('Market', GIDER), ['2140.60', '2385.20', '1960.00'][i], ay, 6, 'Büyük market alışverişi')
            self.islem(ev, arkadas, ('Market', GIDER), ['1675.40', '1820.75', '1540.30'][i], ay, 21, 'Market')
            self.islem(ev, arkadas, ('Faturalar', GIDER), ['980', '1140', '1265'][i], ay, 12, 'Elektrik')
            self.islem(ev, demo, ('Faturalar', GIDER), ['1450', '2380', '2910'][i], ay, 14, 'Doğalgaz')
            self.islem(ev, arkadas, ('Faturalar', GIDER), '499', ay, 8, 'İnternet')
            self.islem(ev, arkadas, ('Diğer', GIDER), ['385', '240', '310'][i], ay, 17, 'Temizlik malzemeleri')

    def otomatik_islemler(self, kisisel, ev, demo):
        """Tekrarlayan kurallar; gecmis aylarin islemlerini de hemen uretiyoruz."""
        RecurringTransaction.objects.create(
            budget=ev, category=ev.categories.get(name='Kira'), created_by=demo,
            kind=MoneyKind.EXPENSE, amount=Decimal('24000'), description='Kira',
            day_of_month=1, start_date=self.aylar[0])
        RecurringTransaction.objects.create(
            budget=kisisel, category=kisisel.categories.get(name='Maaş'), created_by=demo,
            kind=MoneyKind.INCOME, amount=Decimal('38500'), description='Maaş',
            day_of_month=1, start_date=self.aylar[0])
        process_recurring(today=self.bugun, budgets=[kisisel, ev])

    def birikim_hedefleri(self, kisisel, demo):
        # Tarihli hedef: aylik tutari sistem hesapliyor (kalan / kalan ay).
        tatil = SavingsGoal.objects.create(
            budget=kisisel, created_by=demo, title='Tatil',
            target_amount=Decimal('60000'), target_date=ay_ekle(self.bugun, 8).replace(day=5),
            day_of_month=5, start_date=self.aylar[0])
        # Sabit tutarli hedef.
        SavingsGoal.objects.create(
            budget=kisisel, created_by=demo, title='Acil durum fonu',
            monthly_amount=Decimal('1500'), target_amount=Decimal('30000'),
            day_of_month=5, start_date=self.aylar[0])
        # Gecmis aylarin otomatik aktarimlari + bir elle eklenen.
        process_savings(today=self.bugun, budgets=[kisisel])
        SavingsDeposit.objects.create(goal=tatil, created_by=demo, amount=Decimal('2500'),
                                      date=self.aylar[1].replace(day=22), is_automatic=False)

    def ozet_yazdir(self, demo):
        butceler = demo.budgets.all()
        self.stdout.write(self.style.SUCCESS('Demo hesabı kuruldu.'))
        self.stdout.write(f'  Kullanıcı     : {demo.username}')
        self.stdout.write(f'  Bütçe         : {butceler.count()}')
        self.stdout.write(f'  İşlem         : {Transaction.objects.filter(budget__in=butceler).count()}')
        self.stdout.write(f'  Otomatik kural: {RecurringTransaction.objects.filter(budget__in=butceler).count()}')
        self.stdout.write(f'  Birikim hedefi: {SavingsGoal.objects.filter(budget__in=butceler).count()}')
        self.stdout.write(f'  Aktarım       : {SavingsDeposit.objects.filter(goal__budget__in=butceler).count()}')
