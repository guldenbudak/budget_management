from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (Budget, Membership, MoneyKind, RecurringRun,
                     RecurringTransaction, SavingsDeposit, SavingsGoal,
                     SavingsRun, Transaction)
from .recurring import process_recurring
from .savings import process_savings, withdraw
from .fields import TutarField
from .forms import (RecurringTransactionForm, SavingsDepositForm,
                    SavingsGoalForm, SavingsWithdrawForm, TransactionForm)

SIFRE = 'Test12345!'


class LoginRequiredTests(TestCase):
    """Dashboard'a kimler girebilir?"""

    def test_anonymous_user_redirected_to_login(self):
        # reverse('dashboard') -> '/' adresini uretir.
        # Giris yapmadigimiz icin @login_required bizi login'e yollamali.
        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.status_code, 302)  # 302 = yonlendirme
        self.assertIn('/login/', response['Location'])  # nereye yonlendirdi?


class SignupSignalTests(TestCase):
    """Kayıt olan kullanıcıya otomatik kişisel bütçe açılır."""

    def test_new_user_gets_personal_budget(self):
        user = User.objects.create_user(username='ali', password=SIFRE)

        budget = Budget.objects.get(owner=user)
        self.assertEqual(budget.name, 'Kişisel Bütçem')
        self.assertEqual(budget.kind, Budget.Kind.PERSONAL)
        self.assertTrue(
            Membership.objects.filter(
                user=user, budget=budget, role=Membership.Role.OWNER
            ).exists()
        )
        self.assertEqual(budget.categories.count(), 9)


class BudgetAccessTests(TestCase):
    """Kullanıcı üyesi olmadığı bütçeyi göremez."""

    def test_non_member_cannot_see_budget(self):
        ali = User.objects.create_user(username='ali', password=SIFRE)
        User.objects.create_user(username='ayse', password=SIFRE)
        ali_budget = Budget.objects.get(owner=ali)

        self.client.login(username='ayse', password=SIFRE)
        response = self.client.get(reverse('budget_detail', args=[ali_budget.id]))

        # Uye olmadigi icin "boyle bir sey yok" diyoruz, "yasak" demiyoruz.
        self.assertEqual(response.status_code, 404)


class TransactionPermissionTests(TestCase):
    """Üye, başkasının işlemini silemez."""

    def test_member_cannot_delete_others_transaction(self):
        ali = User.objects.create_user(username='ali', password=SIFRE)
        ayse = User.objects.create_user(username='ayse', password=SIFRE)

        # Tek bir ev butcesi, ikisi de uye.
        # Ayse UYE oldugu icin 404 degil 403 bekliyoruz.
        ev = Budget.objects.create(name='Ev', owner=ali, kind=Budget.Kind.HOUSEHOLD)
        Membership.objects.create(user=ali, budget=ev, role=Membership.Role.OWNER)
        Membership.objects.create(user=ayse, budget=ev, role=Membership.Role.MEMBER)

        islem = Transaction.objects.create(
            budget=ev,
            category=ev.categories.get(name='Market'),
            created_by=ali,
            kind=MoneyKind.EXPENSE,
            amount=Decimal('250'),
            date=date.today(),
        )

        self.client.login(username='ayse', password=SIFRE)
        response = self.client.post(reverse('transaction_delete', args=[islem.id]))

        self.assertEqual(response.status_code, 403)
        # Silinmemis olmali.
        self.assertTrue(Transaction.objects.filter(pk=islem.id).exists())


class JoinBudgetTests(TestCase):
    """Geçerli davet koduyla katılınca üyelik oluşur."""

    def test_valid_invite_code_creates_membership(self):
        ali = User.objects.create_user(username='ali', password=SIFRE)
        ayse = User.objects.create_user(username='ayse', password=SIFRE)

        ev = Budget.objects.create(name='Ev', owner=ali, kind=Budget.Kind.HOUSEHOLD)
        Membership.objects.create(user=ali, budget=ev, role=Membership.Role.OWNER)

        self.client.login(username='ayse', password=SIFRE)
        self.client.post(reverse('budget_join'), {'invite_code': ev.invite_code})

        self.assertTrue(
            Membership.objects.filter(
                user=ayse, budget=ev, role=Membership.Role.MEMBER
            ).exists()
        )


class MonthlyTotalsTests(TestCase):
    """Aylık toplam gelir ve gider doğru hesaplanır."""

    def test_totals_only_count_selected_month(self):
        ali = User.objects.create_user(username='ali', password=SIFRE)
        butce = Budget.objects.get(owner=ali)

        bugun = date.today()
        gecen_ay = bugun.replace(day=1) - timedelta(days=1)

        def islem_ekle(kategori, tur, tutar, tarih):
            Transaction.objects.create(
                budget=butce,
                category=butce.categories.get(name=kategori),
                created_by=ali,
                kind=tur,
                amount=Decimal(tutar),
                date=tarih,
            )

        islem_ekle('Maaş', MoneyKind.INCOME, '32000', bugun)
        islem_ekle('Market', MoneyKind.EXPENSE, '250', bugun)
        islem_ekle('Kira', MoneyKind.EXPENSE, '8000', bugun)
        # Gecen ayin islemi bu ayin toplamina GIRMEMELI.
        islem_ekle('Kira', MoneyKind.EXPENSE, '9999', gecen_ay)

        self.client.login(username='ali', password=SIFRE)
        response = self.client.get(reverse('budget_detail', args=[butce.id]))

        self.assertEqual(response.context['income'], Decimal('32000'))
        self.assertEqual(response.context['expense'], Decimal('8250'))
        self.assertEqual(response.context['remaining'], Decimal('23750'))


class TransactionDateDefaultTests(TestCase):
    """Yeni işlem formunda tarih bugünle dolu gelir."""

    def test_create_form_date_defaults_to_today(self):
        ali = User.objects.create_user(username='ali', password=SIFRE)
        butce = Budget.objects.get(owner=ali)

        self.client.login(username='ali', password=SIFRE)
        response = self.client.get(reverse('transaction_create', args=[butce.id]))

        # initial = formun "kutulara onceden yazilmis" degerleri.
        bugun = timezone.localdate()
        self.assertEqual(response.context['form'].initial['date'], bugun)
        # Tarayicidaki <input type="date"> sadece YYYY-AA-GG bicimini kabul eder.
        # Bicim yanlis olursa kutu bos gorunur, o yuzden ciktiyi da kontrol ediyoruz.
        self.assertContains(response, f'value="{bugun.isoformat()}"')

    def test_edit_form_keeps_transactions_own_date(self):
        ali = User.objects.create_user(username='ali', password=SIFRE)
        butce = Budget.objects.get(owner=ali)
        gecmis = timezone.localdate() - timedelta(days=10)

        islem = Transaction.objects.create(
            budget=butce,
            category=butce.categories.get(name='Market'),
            created_by=ali,
            kind=MoneyKind.EXPENSE,
            amount=Decimal('250'),
            date=gecmis,
        )

        self.client.login(username='ali', password=SIFRE)
        response = self.client.get(reverse('transaction_edit', args=[islem.id]))

        # Duzenlemede bugun DEGIL, islemin kendi tarihi gelmeli.
        self.assertEqual(response.context['form'].initial['date'], gecmis)
        self.assertContains(response, f'value="{gecmis.isoformat()}"')


class RecurringTransactionTests(TestCase):
    """Otomatik (tekrarlayan) işlemler."""

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)
        self.maas = self.butce.categories.get(name='Maaş')

    def _kural(self, **degisiklikler):
        varsayilan = {
            'budget': self.butce,
            'category': self.maas,
            'created_by': self.ali,
            'kind': MoneyKind.INCOME,
            'amount': Decimal('32000'),
            'description': 'Maaş',
            'day_of_month': 5,
            'start_date': date(2026, 1, 1),
        }
        varsayilan.update(degisiklikler)
        return RecurringTransaction.objects.create(**varsayilan)

    def test_islem_olusur(self):
        """Zamanı gelmiş kural için işlem oluşur."""
        kural = self._kural()

        process_recurring(today=date(2026, 1, 10))

        islem = Transaction.objects.get(recurring=kural)
        self.assertEqual(islem.date, date(2026, 1, 5))
        self.assertEqual(islem.amount, Decimal('32000'))
        self.assertEqual(islem.kind, MoneyKind.INCOME)
        # Olusan islemin sahibi, kurali ekleyen kisi olmali.
        self.assertEqual(islem.created_by, self.ali)

    def test_iki_kez_calistirinca_tekrar_olusmaz(self):
        """Komut kaç kez çalışırsa çalışsın aynı ay için tek işlem olur."""
        self._kural()

        process_recurring(today=date(2026, 1, 10))
        process_recurring(today=date(2026, 1, 10))
        process_recurring(today=date(2026, 1, 20))

        self.assertEqual(Transaction.objects.count(), 1)

    def test_pasif_kural_islem_olusturmaz(self):
        """is_active=False olan kural atlanır."""
        self._kural(is_active=False)

        process_recurring(today=date(2026, 1, 10))

        self.assertEqual(Transaction.objects.count(), 0)

    def test_ay_sonu_kaymasi(self):
        """Ayın 31'i seçilmişse kısa aylarda son güne kayar."""
        self._kural(day_of_month=31, start_date=date(2026, 1, 1))

        process_recurring(today=date(2026, 4, 30))

        tarihler = list(Transaction.objects.order_by('date').values_list('date', flat=True))
        self.assertEqual(tarihler, [
            date(2026, 1, 31),   # Ocak 31 cekiyor
            date(2026, 2, 28),   # Subat 28 -> son gun
            date(2026, 3, 31),
            date(2026, 4, 30),   # Nisan 30 -> son gun
        ])

    def test_gelecekteki_gun_icin_islem_olusmaz(self):
        """Ayın 5'i gelmeden işlem oluşmamalı."""
        self._kural(day_of_month=5, start_date=date(2026, 1, 1))

        process_recurring(today=date(2026, 1, 3))

        self.assertEqual(Transaction.objects.count(), 0)

    def test_liste_kisisel_butcede_de_gorunur(self):
        """Otomatik işlemler bölümü ev bütçesine özel değil."""
        kural = self._kural()

        self.client.login(username='ali', password=SIFRE)
        response = self.client.get(reverse('budget_detail', args=[self.butce.id]))

        self.assertContains(response, 'Otomatik işlemler')
        self.assertIn(kural, response.context['recurrings'])

    def test_uye_olmayan_kurali_goremez_ve_duzenleyemez(self):
        """Başka bütçenin kuralına erişen kullanıcı 404 alır."""
        User.objects.create_user(username='ayse', password=SIFRE)
        kural = self._kural()

        self.client.login(username='ayse', password=SIFRE)

        self.assertEqual(
            self.client.get(reverse('recurring_edit', args=[kural.id])).status_code, 404)
        self.assertEqual(
            self.client.get(reverse('recurring_delete', args=[kural.id])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse('recurring_toggle', args=[kural.id])).status_code, 404)

    def test_uye_baskasinin_kuralini_duzenleyemez(self):
        """Bütçeye üye ama kuralı o eklememiş: 403 (Transaction ile aynı kural)."""
        ayse = User.objects.create_user(username='ayse', password=SIFRE)
        ev = Budget.objects.create(name='Ev', owner=self.ali, kind=Budget.Kind.HOUSEHOLD)
        Membership.objects.create(user=self.ali, budget=ev, role=Membership.Role.OWNER)
        Membership.objects.create(user=ayse, budget=ev, role=Membership.Role.MEMBER)

        kural = self._kural(budget=ev, category=ev.categories.get(name='Kira'),
                            kind=MoneyKind.EXPENSE, created_by=self.ali)

        self.client.login(username='ayse', password=SIFRE)

        self.assertEqual(
            self.client.get(reverse('recurring_edit', args=[kural.id])).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('recurring_toggle', args=[kural.id])).status_code, 403)

        # Ama listede gorebilmeli.
        response = self.client.get(reverse('budget_detail', args=[ev.id]))
        self.assertContains(response, 'Otomatik işlemler')
        self.assertIn(kural, response.context['recurrings'])


class RecurringPauseTests(TestCase):
    """Duraklatma / yeniden başlatma davranışı."""

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)
        self.kural = RecurringTransaction.objects.create(
            budget=self.butce,
            category=self.butce.categories.get(name='Maaş'),
            created_by=self.ali,
            kind=MoneyKind.INCOME,
            amount=Decimal('32000'),
            description='Maaş',
            day_of_month=5,
            start_date=date(2026, 1, 1),
        )

    def _tarihler(self):
        return list(Transaction.objects.order_by('date').values_list('date', flat=True))

    def test_duraklatilan_aylar_geriye_donuk_olusmaz(self):
        """Şubat'ta durdurulup Mayıs'ta başlatılan kural, aradaki ayları atlar."""
        # Ocak islemi olustu.
        process_recurring(today=date(2026, 1, 10))
        self.assertEqual(self._tarihler(), [date(2026, 1, 5)])

        # Subat'ta durduruldu; Mart ve Nisan'da hicbir sey olusmamali.
        self.kural.is_active = False
        self.kural.save()
        process_recurring(today=date(2026, 4, 10))
        self.assertEqual(self._tarihler(), [date(2026, 1, 5)])

        # Mayis'in 3'unde tekrar baslatildi.
        self.kural.is_active = True
        self.kural.resumed_on = date(2026, 5, 3)
        self.kural.save()
        process_recurring(today=date(2026, 5, 20))

        # Sadece Mayis eklendi; Subat/Mart/Nisan yok.
        self.assertEqual(self._tarihler(), [date(2026, 1, 5), date(2026, 5, 5)])

    def test_baslatilan_ayin_gunu_gectiyse_o_ay_atlanir(self):
        """Ayın 5'iyse ve ayın 10'unda başlatıldıysa o ay işlenmez."""
        self.kural.resumed_on = date(2026, 5, 10)
        self.kural.save()

        process_recurring(today=date(2026, 5, 20))
        self.assertEqual(self._tarihler(), [])   # Mayis 5 gecti, atlandi

        process_recurring(today=date(2026, 6, 20))
        self.assertEqual(self._tarihler(), [date(2026, 6, 5)])   # Haziran'dan devam

    def test_silinen_islem_geri_gelmez(self):
        """Kullanıcı otomatik işlemi silerse komut onu tekrar oluşturmaz."""
        process_recurring(today=date(2026, 1, 10))
        islem = Transaction.objects.get()

        islem.delete()
        self.assertEqual(Transaction.objects.count(), 0)

        process_recurring(today=date(2026, 1, 20))
        process_recurring(today=date(2026, 1, 25))

        self.assertEqual(Transaction.objects.count(), 0)
        # Damga duruyor: "bu ay islendi" bilgisi islemden bagimsiz.
        self.assertEqual(RecurringRun.objects.filter(recurring=self.kural).count(), 1)

    def test_yeniden_baslatinca_resumed_on_bugun_olur(self):
        """Durdur/başlat düğmesi resumed_on alanını bugüne çeker."""
        self.kural.is_active = False
        self.kural.save()

        self.client.login(username='ali', password=SIFRE)
        self.client.post(reverse('recurring_toggle', args=[self.kural.id]))

        self.kural.refresh_from_db()
        self.assertTrue(self.kural.is_active)
        self.assertEqual(self.kural.resumed_on, timezone.localdate())

    def test_formdan_tekrar_aktif_yapinca_resumed_on_yazilir(self):
        """Düzenle formundaki kutucuk da resumed_on yazmalı.

        Durdur/başlat düğmesi değil, düzenleme sayfasındaki "Aktif"
        kutucuğu üzerinden pasif/aktif yapınca da duraklatılan aylar
        geriye dönük oluşmamalı.
        """
        bugun = timezone.localdate()
        # Kuralin gunu bugunun gunune esit olmasin; esit olsaydi
        # yeniden baslatilan ayin islemi de olusurdu ve test gune bagli olurdu.
        self.kural.day_of_month = 5 if bugun.day != 5 else 6
        self.kural.save()

        # Ocak islemi olustu.
        process_recurring(today=date(2026, 1, 10))
        self.assertEqual(len(self._tarihler()), 1)

        self.client.login(username='ali', password=SIFRE)
        url = reverse('recurring_edit', args=[self.kural.id])
        veri = {
            'kind': MoneyKind.INCOME,
            'category': self.kural.category_id,
            'amount': '32000',
            'day_of_month': self.kural.day_of_month,
            'start_date': '2026-01-01',
            'description': 'Maaş',
        }

        # 1) Formdan pasif yap (isaretsiz kutucuk hic gonderilmez).
        self.client.post(url, veri)
        self.kural.refresh_from_db()
        self.assertFalse(self.kural.is_active)
        self.assertIsNone(self.kural.resumed_on)

        # 2) Formdan tekrar aktif yap.
        self.client.post(url, {**veri, 'is_active': 'on'})
        self.kural.refresh_from_db()
        self.assertTrue(self.kural.is_active)
        self.assertEqual(self.kural.resumed_on, bugun)

        # 3) Aradaki aylar geriye donuk olusmamali.
        process_recurring(today=bugun)
        self.assertEqual(len(self._tarihler()), 1)

    def test_formda_is_active_degismezse_resumed_on_yazilmaz(self):
        """Sadece tutarı değiştirmek resumed_on'a dokunmamalı."""
        self.client.login(username='ali', password=SIFRE)
        self.client.post(reverse('recurring_edit', args=[self.kural.id]), {
            'kind': MoneyKind.INCOME,
            'category': self.kural.category_id,
            'amount': '35000',          # sadece tutar degisti
            'day_of_month': 5,
            'start_date': '2026-01-01',
            'description': 'Maaş',
            'is_active': 'on',
        })

        self.kural.refresh_from_db()
        self.assertEqual(self.kural.amount, Decimal('35000'))
        self.assertIsNone(self.kural.resumed_on)

    def test_durdurunca_resumed_on_degismez(self):
        """Durdurma işlemi resumed_on'a dokunmaz."""
        self.kural.resumed_on = date(2026, 5, 3)
        self.kural.save()

        self.client.login(username='ali', password=SIFRE)
        self.client.post(reverse('recurring_toggle', args=[self.kural.id]))

        self.kural.refresh_from_db()
        self.assertFalse(self.kural.is_active)
        self.assertEqual(self.kural.resumed_on, date(2026, 5, 3))


class RecurringOnPageVisitTests(TestCase):
    """Otomatik işlemler sayfa açılınca işleniyor mu?

    Ücretsiz sunucuda zamanlanmış görev yok; işi sayfa ziyareti tetikliyor.
    """

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)
        # Gunu AYIN 1'i: bugun ayin kacinda olursak olalim zamani gelmis olur.
        self.kural = RecurringTransaction.objects.create(
            budget=self.butce,
            category=self.butce.categories.get(name='Maaş'),
            created_by=self.ali,
            kind=MoneyKind.INCOME,
            amount=Decimal('32000'),
            description='Maaş',
            day_of_month=1,
            start_date=timezone.localdate().replace(day=1),
        )

    def test_butce_sayfasi_acilinca_islem_olusur(self):
        self.client.login(username='ali', password=SIFRE)
        self.assertEqual(Transaction.objects.count(), 0)

        response = self.client.get(reverse('budget_detail', args=[self.butce.id]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Transaction.objects.count(), 1)
        # Yeni islem toplamlara da girmis olmali (hesaplamadan once islendi).
        self.assertEqual(response.context['income'], Decimal('32000'))

    def test_panel_acilinca_islem_olusur(self):
        self.client.login(username='ali', password=SIFRE)

        self.client.get(reverse('dashboard'))

        self.assertEqual(Transaction.objects.count(), 1)

    def test_sayfa_iki_kez_acilinca_tekrar_olusmaz(self):
        self.client.login(username='ali', password=SIFRE)

        self.client.get(reverse('budget_detail', args=[self.butce.id]))
        self.client.get(reverse('budget_detail', args=[self.butce.id]))
        self.client.get(reverse('dashboard'))

        self.assertEqual(Transaction.objects.count(), 1)
        self.assertEqual(RecurringRun.objects.count(), 1)

    def test_baskasinin_kurali_tetiklenmez(self):
        """Ayşe kendi sayfasını açınca Ali'nin kuralı işlenmemeli."""
        User.objects.create_user(username='ayse', password=SIFRE)

        self.client.login(username='ayse', password=SIFRE)
        self.client.get(reverse('dashboard'))

        self.assertEqual(Transaction.objects.filter(recurring=self.kural).count(), 0)

        # Ali girince kendi kurali islenir.
        self.client.login(username='ali', password=SIFRE)
        self.client.get(reverse('dashboard'))

        self.assertEqual(Transaction.objects.filter(recurring=self.kural).count(), 1)


class SavingsGoalTests(TestCase):
    """Birikim hedefleri: aylık otomatik aktarım."""

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)
        self.hedef = SavingsGoal.objects.create(
            budget=self.butce,
            created_by=self.ali,
            title='İtalya tatili',
            monthly_amount=Decimal('4000'),
            target_amount=Decimal('48000'),
            day_of_month=5,
            start_date=date(2026, 1, 1),
        )

    def _tarihler(self):
        return list(SavingsDeposit.objects.order_by('date').values_list('date', flat=True))

    def test_aylik_aktarim_olusur(self):
        process_savings(today=date(2026, 1, 10))

        aktarim = SavingsDeposit.objects.get()
        self.assertEqual(aktarim.amount, Decimal('4000'))
        # Sayfanin acildigi gun degil, hedefteki gun.
        self.assertEqual(aktarim.date, date(2026, 1, 5))
        self.assertTrue(aktarim.is_automatic)
        self.assertEqual(aktarim.created_by, self.ali)

    def test_iki_kez_calistirinca_tekrar_aktarilmaz(self):
        process_savings(today=date(2026, 1, 10))
        process_savings(today=date(2026, 1, 10))
        process_savings(today=date(2026, 1, 25))

        self.assertEqual(SavingsDeposit.objects.count(), 1)

    def test_silinen_aktarim_geri_gelmez(self):
        process_savings(today=date(2026, 1, 10))
        SavingsDeposit.objects.get().delete()

        process_savings(today=date(2026, 1, 20))

        self.assertEqual(SavingsDeposit.objects.count(), 0)
        # Damga duruyor: "bu ay aktarildi" bilgisi aktarimdan bagimsiz.
        self.assertEqual(SavingsRun.objects.count(), 1)

    def test_ay_sonu_kaymasi(self):
        self.hedef.day_of_month = 31
        self.hedef.save()

        process_savings(today=date(2026, 3, 31))

        self.assertEqual(self._tarihler(),
                         [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)])

    def test_duraklatilan_aylar_geriye_donuk_aktarilmaz(self):
        """Şubat'ta durdurulup Mayıs'ta başlatılan hedef aradaki ayları atlar."""
        process_savings(today=date(2026, 1, 10))
        self.assertEqual(self._tarihler(), [date(2026, 1, 5)])

        self.hedef.is_active = False
        self.hedef.save()
        process_savings(today=date(2026, 4, 10))
        self.assertEqual(self._tarihler(), [date(2026, 1, 5)])

        self.hedef.is_active = True
        self.hedef.resumed_on = date(2026, 5, 3)
        self.hedef.save()
        process_savings(today=date(2026, 5, 20))

        self.assertEqual(self._tarihler(), [date(2026, 1, 5), date(2026, 5, 5)])

    def test_dugmeyle_baslatinca_resumed_on_bugun_olur(self):
        self.hedef.is_active = False
        self.hedef.save()

        self.client.login(username='ali', password=SIFRE)
        self.client.post(reverse('savings_toggle', args=[self.hedef.id]))

        self.hedef.refresh_from_db()
        self.assertTrue(self.hedef.is_active)
        self.assertEqual(self.hedef.resumed_on, timezone.localdate())

    def test_formdan_tekrar_aktif_yapinca_aradaki_aylar_aktarilmaz(self):
        """Düzenleme formundaki kutucuk da resumed_on yazmalı."""
        bugun = timezone.localdate()
        # Hedefin gunu bugunun gunune esit olmasin ki test gune bagli olmasin.
        self.hedef.day_of_month = 5 if bugun.day != 5 else 6
        self.hedef.save()

        process_savings(today=date(2026, 1, 10))
        self.assertEqual(SavingsDeposit.objects.count(), 1)

        self.client.login(username='ali', password=SIFRE)
        url = reverse('savings_edit', args=[self.hedef.id])
        veri = {
            'title': 'İtalya tatili',
            'monthly_amount': '4000',
            'target_amount': '48000',
            'day_of_month': self.hedef.day_of_month,
            'start_date': '2026-01-01',
        }

        # Formdan pasif yap (isaretsiz kutucuk hic gonderilmez).
        self.client.post(url, veri)
        self.hedef.refresh_from_db()
        self.assertFalse(self.hedef.is_active)
        self.assertIsNone(self.hedef.resumed_on)

        # Formdan tekrar aktif yap.
        self.client.post(url, {**veri, 'is_active': 'on'})
        self.hedef.refresh_from_db()
        self.assertTrue(self.hedef.is_active)
        self.assertEqual(self.hedef.resumed_on, bugun)

        # Aradaki aylar aktarilmamali.
        process_savings(today=bugun)
        self.assertEqual(SavingsDeposit.objects.count(), 1)

    def test_ilerleme_yuzdesi(self):
        # 12.000 / 48.000 = %25
        SavingsDeposit.objects.create(goal=self.hedef, amount=Decimal('12000'),
                                      date=date(2026, 1, 5), created_by=self.ali)
        self.assertEqual(self.hedef.total_saved(), Decimal('12000'))
        self.assertEqual(self.hedef.progress_percent(), 25)

        # Hedefi asarsa %100'de durur.
        SavingsDeposit.objects.create(goal=self.hedef, amount=Decimal('50000'),
                                      date=date(2026, 2, 5), created_by=self.ali)
        self.assertEqual(self.hedef.progress_percent(), 100)

    def test_hedef_tutar_yoksa_yuzde_yok(self):
        self.hedef.target_amount = None
        self.hedef.save()
        self.assertIsNone(self.hedef.progress_percent())


class SavingsTotalsTests(TestCase):
    """Kalan = gelir − gider − birikim."""

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)
        bugun = timezone.localdate()

        def islem(kategori, tur, tutar):
            Transaction.objects.create(
                budget=self.butce,
                category=self.butce.categories.get(name=kategori),
                created_by=self.ali, kind=tur,
                amount=Decimal(tutar), date=bugun,
            )

        islem('Maaş', MoneyKind.INCOME, '30000')
        islem('Market', MoneyKind.EXPENSE, '8000')

        # Hedefi PASIF birakip parayi elle koyuyoruz ki sayfa acilisinda
        # fazladan otomatik aktarim olusmasin; test net kalsin.
        self.hedef = SavingsGoal.objects.create(
            budget=self.butce, created_by=self.ali, title='Tatil',
            monthly_amount=Decimal('4000'), day_of_month=1,
            start_date=bugun, is_active=False,
        )
        SavingsDeposit.objects.create(goal=self.hedef, amount=Decimal('5000'),
                                      date=bugun, created_by=self.ali)

        self.client.login(username='ali', password=SIFRE)

    def test_butce_detayinda_kalan_birikimi_duser(self):
        response = self.client.get(reverse('budget_detail', args=[self.butce.id]))

        self.assertEqual(response.context['income'], Decimal('30000'))
        self.assertEqual(response.context['expense'], Decimal('8000'))
        self.assertEqual(response.context['savings'], Decimal('5000'))
        self.assertEqual(response.context['remaining'], Decimal('17000'))

    def test_panelde_kalan_birikimi_duser(self):
        response = self.client.get(reverse('dashboard'))

        butce = next(b for b in response.context['budgets'] if b.id == self.butce.id)
        self.assertEqual(butce.income, Decimal('30000'))
        self.assertEqual(butce.expense, Decimal('8000'))
        self.assertEqual(butce.savings, Decimal('5000'))
        self.assertEqual(butce.remaining, Decimal('17000'))


class SavingsPermissionTests(TestCase):
    """Birikim hedeflerinde yetki."""

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)
        self.hedef = SavingsGoal.objects.create(
            budget=self.butce, created_by=self.ali, title='Tatil',
            monthly_amount=Decimal('4000'), day_of_month=1,
            start_date=timezone.localdate().replace(day=1),
        )

    def test_uye_olmayan_404_alir(self):
        User.objects.create_user(username='ayse', password=SIFRE)
        self.client.login(username='ayse', password=SIFRE)

        for ad in ('savings_edit', 'savings_delete'):
            self.assertEqual(
                self.client.get(reverse(ad, args=[self.hedef.id])).status_code, 404, ad)
        self.assertEqual(
            self.client.post(reverse('savings_toggle', args=[self.hedef.id])).status_code, 404)
        self.assertEqual(
            self.client.get(reverse('savings_list', args=[self.butce.id])).status_code, 404)

    def test_uye_ama_yetkisiz_403_alir(self):
        ayse = User.objects.create_user(username='ayse', password=SIFRE)
        ev = Budget.objects.create(name='Ev', owner=self.ali, kind=Budget.Kind.HOUSEHOLD)
        Membership.objects.create(user=self.ali, budget=ev, role=Membership.Role.OWNER)
        Membership.objects.create(user=ayse, budget=ev, role=Membership.Role.MEMBER)

        hedef = SavingsGoal.objects.create(
            budget=ev, created_by=self.ali, title='Ortak tatil',
            monthly_amount=Decimal('2000'), day_of_month=1,
            start_date=timezone.localdate().replace(day=1),
        )

        self.client.login(username='ayse', password=SIFRE)

        self.assertEqual(
            self.client.get(reverse('savings_edit', args=[hedef.id])).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('savings_toggle', args=[hedef.id])).status_code, 403)

        # Ama listede gorebilmeli ve para ekleyebilmeli.
        response = self.client.get(reverse('savings_list', args=[ev.id]))
        self.assertEqual(response.status_code, 200)
        self.assertIn(hedef, response.context['goals'])
        self.assertEqual(
            self.client.get(reverse('savings_deposit', args=[hedef.id])).status_code, 200)

    def test_baskasinin_hedefi_tetiklenmez(self):
        """Ayşe kendi panelini açınca Ali'nin hedefi aktarılmamalı."""
        User.objects.create_user(username='ayse', password=SIFRE)

        self.client.login(username='ayse', password=SIFRE)
        self.client.get(reverse('dashboard'))
        self.assertEqual(SavingsDeposit.objects.filter(goal=self.hedef).count(), 0)

        self.client.login(username='ali', password=SIFRE)
        self.client.get(reverse('dashboard'))
        self.assertEqual(SavingsDeposit.objects.filter(goal=self.hedef).count(), 1)

    def test_sayfa_birkac_kez_acilinca_tekrar_aktarilmaz(self):
        self.client.login(username='ali', password=SIFRE)

        self.client.get(reverse('dashboard'))
        self.client.get(reverse('budget_detail', args=[self.butce.id]))
        self.client.get(reverse('savings_list', args=[self.butce.id]))

        self.assertEqual(SavingsDeposit.objects.count(), 1)
        self.assertEqual(SavingsRun.objects.count(), 1)


class SavingsTargetDateTests(TestCase):
    """Tarihli hedefler: aylık tutarı sistem hesaplıyor."""

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)

    def _hedef(self, **degisiklikler):
        varsayilan = {
            'budget': self.butce, 'created_by': self.ali,
            'title': 'İtalya tatili',
            'target_amount': Decimal('10000'),
            'target_date': date(2026, 3, 5),
            'monthly_amount': None,
            'day_of_month': 5,
            'start_date': date(2026, 1, 1),
        }
        varsayilan.update(degisiklikler)
        return SavingsGoal.objects.create(**varsayilan)

    def test_aylik_tutar_hesaplanir_ve_yukari_yuvarlanir(self):
        """10.000 / 3 ay = 3333,33 -> 3334 (yukarı yuvarlanır)."""
        hedef = self._hedef()

        self.assertEqual(len(hedef.transfer_dates()), 3)
        self.assertEqual(hedef.required_monthly(date(2026, 1, 5)), Decimal('3334'))

        process_savings(today=date(2026, 1, 10))

        aktarim = SavingsDeposit.objects.get()
        self.assertEqual(aktarim.amount, Decimal('3334'))

    def test_elle_ekleme_sonraki_aylik_tutari_dusurur(self):
        hedef = self._hedef()
        process_savings(today=date(2026, 1, 10))   # 3334 aktarildi

        # Kullanici elden 2.000 koyuyor.
        SavingsDeposit.objects.create(goal=hedef, amount=Decimal('2000'),
                                      date=date(2026, 1, 20), created_by=self.ali)

        # Kalan 10000 - 5334 = 4666, iki aktarim kaldi -> 2333
        self.assertEqual(hedef.required_monthly(date(2026, 2, 5)), Decimal('2333'))

        process_savings(today=date(2026, 2, 10))
        subat = SavingsDeposit.objects.filter(date=date(2026, 2, 5)).get()
        self.assertEqual(subat.amount, Decimal('2333'))

    def test_son_aktarim_sadece_kalan_kadar_ve_hedef_tamamlanir(self):
        """Sabit 4.000 ₺ ile 10.000 ₺ hedefi: son ay 4.000 değil 2.000 aktarılır."""
        hedef = self._hedef(monthly_amount=Decimal('4000'), target_date=None)

        process_savings(today=date(2026, 3, 10))

        tutarlar = list(SavingsDeposit.objects.order_by('date')
                        .values_list('amount', flat=True))
        self.assertEqual(tutarlar, [Decimal('4000'), Decimal('4000'), Decimal('2000')])

        hedef.refresh_from_db()
        self.assertEqual(hedef.total_saved(), Decimal('10000'))
        self.assertTrue(hedef.is_completed())
        self.assertEqual(hedef.completed_at, date(2026, 3, 5))

        # Tamamlandiktan sonra aktarim durur.
        process_savings(today=date(2026, 6, 10))
        self.assertEqual(SavingsDeposit.objects.count(), 3)

    def test_hedef_tarih_gecince_aktarim_durur(self):
        """Ulaşılamadan süre dolarsa aktarım durur.

        Tarihli hedefte tutar her ay yeniden hesaplandigi icin hedefe
        normalde yetisilir. Yetisememek icin SABIT (ve yetersiz) bir
        aylik tutar veriyoruz: ayda 1.000 ile 100.000'e ulasilmaz.
        """
        hedef = self._hedef(target_amount=Decimal('100000'),
                            monthly_amount=Decimal('1000'))

        process_savings(today=date(2026, 6, 10))

        tarihler = list(SavingsDeposit.objects.order_by('date')
                        .values_list('date', flat=True))
        # Sadece hedef tarihe kadarki uc aktarim.
        self.assertEqual(tarihler,
                         [date(2026, 1, 5), date(2026, 2, 5), date(2026, 3, 5)])

        hedef.refresh_from_db()
        self.assertTrue(hedef.is_expired(today=date(2026, 6, 10)))
        self.assertFalse(hedef.is_completed())
        self.assertGreater(hedef.remaining_amount(), 0)

    def test_plan_durumu(self):
        hedef = self._hedef()
        process_savings(today=date(2026, 1, 10))

        # Ocak aktarimi yapildi: plana gore 10000/3 = 3333 olmali, 3334 var.
        self.assertEqual(hedef.behind_by(today=date(2026, 1, 10)), Decimal('0'))

        # Subat geldi ama aktarim yapilmadi -> geride kaldik.
        self.assertGreater(hedef.behind_by(today=date(2026, 2, 10)), 0)

    def test_sabit_tutarli_hedefte_tahmini_bitis(self):
        hedef = self._hedef(monthly_amount=Decimal('4000'), target_date=None)
        # 10.000 icin 3 aktarim gerekir: Ocak, Subat, Mart.
        self.assertEqual(hedef.estimated_finish(today=date(2026, 1, 1)),
                         date(2026, 3, 5))


class SavingsWithdrawTests(TestCase):
    """Birikimden para çekme."""

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)
        self.kategori = self.butce.categories.get(name='Diğer', kind=MoneyKind.EXPENSE)
        self.hedef = SavingsGoal.objects.create(
            budget=self.butce, created_by=self.ali, title='İtalya tatili',
            monthly_amount=Decimal('4000'), day_of_month=1,
            start_date=timezone.localdate(), is_active=False,
        )
        SavingsDeposit.objects.create(goal=self.hedef, amount=Decimal('5000'),
                                      date=timezone.localdate(), created_by=self.ali)

    def test_cekilen_para_birikimden_duser_ve_gider_olur(self):
        withdraw(goal=self.hedef, user=self.ali, amount=Decimal('1200'),
                 category=self.kategori, date=timezone.localdate())

        self.assertEqual(self.hedef.total_saved(), Decimal('3800'))

        gider = Transaction.objects.get()
        self.assertEqual(gider.kind, MoneyKind.EXPENSE)
        self.assertEqual(gider.amount, Decimal('1200'))
        self.assertEqual(gider.description, 'İtalya tatili birikiminden')
        self.assertEqual(gider.budget, self.butce)

        # Cekim kaydi eksi tutarla duruyor ve gidere bagli.
        cekim = SavingsDeposit.objects.get(amount__lt=0)
        self.assertTrue(cekim.is_withdrawal())
        self.assertEqual(cekim.transaction, gider)

    def test_birikenden_fazlasi_cekilemez(self):
        with self.assertRaises(ValueError):
            withdraw(goal=self.hedef, user=self.ali, amount=Decimal('9000'),
                     category=self.kategori)

        # Hicbir sey olusmamali (atomic).
        self.assertEqual(self.hedef.total_saved(), Decimal('5000'))
        self.assertEqual(Transaction.objects.count(), 0)

    def test_formdan_fazla_cekme_hata_verir(self):
        self.client.login(username='ali', password=SIFRE)
        response = self.client.post(reverse('savings_withdraw', args=[self.hedef.id]), {
            'amount': '9000', 'category': self.kategori.id,
            'date': timezone.localdate().isoformat(), 'description': '',
        })

        self.assertEqual(response.status_code, 200)   # form tekrar gosterildi
        self.assertIn('amount', response.context['form'].errors)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_cekme_butce_toplamlarina_yansir(self):
        """Çekilen para gider olur, birikim azalır; 'Kalan' değişmez."""
        self.client.login(username='ali', password=SIFRE)

        withdraw(goal=self.hedef, user=self.ali, amount=Decimal('1000'),
                 category=self.kategori, date=timezone.localdate())

        response = self.client.get(reverse('budget_detail', args=[self.butce.id]))
        self.assertEqual(response.context['expense'], Decimal('1000'))
        self.assertEqual(response.context['savings'], Decimal('4000'))
        # 0 - 1000 - 4000
        self.assertEqual(response.context['remaining'], Decimal('-5000'))


class FormDefaultsTests(TestCase):
    """Yeni kayıt formlarında "ayın kaçında" bugünün günüyle gelir."""

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)
        self.client.login(username='ali', password=SIFRE)

    def test_yeni_birikim_hedefinde_bugunun_gunu(self):
        response = self.client.get(reverse('savings_create', args=[self.butce.id]))
        initial = response.context['form'].initial
        self.assertEqual(initial['day_of_month'], timezone.localdate().day)
        self.assertEqual(initial['start_date'], timezone.localdate())

    def test_yeni_otomatik_islemde_bugunun_gunu(self):
        response = self.client.get(reverse('transaction_create', args=[self.butce.id]))
        self.assertEqual(response.context['form'].initial['date'], timezone.localdate())

        response = self.client.get(reverse('recurring_create', args=[self.butce.id]))
        initial = response.context['form'].initial
        self.assertEqual(initial['day_of_month'], timezone.localdate().day)
        self.assertEqual(initial['start_date'], timezone.localdate())

    def test_duzenlemede_kaydin_kendi_gunu_kalir(self):
        hedef = SavingsGoal.objects.create(
            budget=self.butce, created_by=self.ali, title='Tatil',
            monthly_amount=Decimal('1000'), day_of_month=17,
            start_date=date(2026, 1, 1), is_active=False,
        )
        response = self.client.get(reverse('savings_edit', args=[hedef.id]))
        self.assertEqual(response.context['form'].initial['day_of_month'], 17)

        kural = RecurringTransaction.objects.create(
            budget=self.butce, category=self.butce.categories.get(name='Maaş'),
            created_by=self.ali, kind=MoneyKind.INCOME, amount=Decimal('100'),
            day_of_month=23, start_date=date(2026, 1, 1), is_active=False,
        )
        response = self.client.get(reverse('recurring_edit', args=[kural.id]))
        self.assertEqual(response.context['form'].initial['day_of_month'], 23)


class SavingsGoalFormValidationTests(TestCase):
    """Hedef formunun doğrulama kuralları."""

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)
        self.client.login(username='ali', password=SIFRE)
        self.url = reverse('savings_create', args=[self.butce.id])
        self.temel = {
            'title': 'Tatil', 'day_of_month': '5',
            'start_date': timezone.localdate().isoformat(), 'is_active': 'on',
        }

    def _gonder(self, **ek):
        return self.client.post(self.url, {**self.temel, **ek})

    def test_ikisinden_biri_zorunlu(self):
        response = self._gonder(monthly_amount='', target_amount='', target_date='')

        self.assertEqual(SavingsGoal.objects.count(), 0)
        self.assertIn('İki yoldan birini seç',
                      ' '.join(response.context['form'].non_field_errors()))

    def test_hedef_tarih_varsa_hedef_tutar_zorunlu(self):
        response = self._gonder(monthly_amount='', target_amount='',
                                target_date='2027-01-01')

        self.assertEqual(SavingsGoal.objects.count(), 0)
        self.assertIn('hedef tutarı da yazmalısın',
                      ' '.join(response.context['form'].non_field_errors()))

    def test_hedef_tarih_gecmiste_olamaz(self):
        response = self._gonder(monthly_amount='', target_amount='10000',
                                target_date='2020-01-01')

        self.assertEqual(SavingsGoal.objects.count(), 0)
        self.assertIn('geçmişte olamaz',
                      ' '.join(response.context['form'].errors['target_date']))

    def test_sadece_aylik_tutar_yeterli(self):
        self._gonder(monthly_amount='1500', target_amount='', target_date='')

        hedef = SavingsGoal.objects.get()
        self.assertEqual(hedef.monthly_amount, Decimal('1500'))
        self.assertIsNone(hedef.target_date)


class TurkishNumberFormatTests(TestCase):
    """Tutarlar Türkçe yazımla okunup Türkçe yazımla gösteriliyor mu?"""

    def setUp(self):
        self.ali = User.objects.create_user(username='ali', password=SIFRE)
        self.butce = Budget.objects.get(owner=self.ali)
        self.kategori = self.butce.categories.get(name='Diğer',
                                                  kind=MoneyKind.EXPENSE)
        self.client.login(username='ali', password=SIFRE)

    def _islem_ekle(self, yazilan):
        return self.client.post(
            reverse('transaction_create', args=[self.butce.id]),
            {'kind': MoneyKind.EXPENSE, 'category': self.kategori.id,
             'amount': yazilan, 'date': timezone.localdate().isoformat(),
             'description': 'Market'},
        )

    def test_turkce_yazim_dogru_okunuyor(self):
        """1.200,50 -> Decimal('1200.50')"""
        self._islem_ekle('1.200,50')

        self.assertEqual(Transaction.objects.get().amount, Decimal('1200.50'))

    def test_farkli_yazimlar_ayni_sonucu_verir(self):
        for yazilan, beklenen in [('1200', Decimal('1200')),
                                  ('1.200', Decimal('1200')),
                                  ('1200,5', Decimal('1200.5')),
                                  ('1.200,50', Decimal('1200.50'))]:
            with self.subTest(yazilan=yazilan):
                Transaction.objects.all().delete()
                self._islem_ekle(yazilan)
                self.assertEqual(Transaction.objects.get().amount, beklenen)

    def test_yanlis_girisler_reddediliyor(self):
        for yazilan in ['abc', '1,2,3', '12,00 lira']:
            with self.subTest(yazilan=yazilan):
                response = self._islem_ekle(yazilan)

                self.assertEqual(Transaction.objects.count(), 0)
                self.assertIn('amount', response.context['form'].errors)
                self.assertIn('1.200,50',
                              ' '.join(response.context['form'].errors['amount']))

    def test_sayfada_turkce_bicimde_gorunuyor(self):
        self._islem_ekle('1.200,50')

        response = self.client.get(reverse('budget_detail', args=[self.butce.id]))

        self.assertContains(response, '1.200,50 ₺')
        self.assertNotContains(response, '1200.50')

    def test_kurus_sifirsa_gosterilmiyor(self):
        self._islem_ekle('1.200')

        response = self.client.get(reverse('budget_detail', args=[self.butce.id]))

        self.assertContains(response, '1.200 ₺')
        self.assertNotContains(response, '1.200,00 ₺')

    def test_duzenleme_kutusunda_bicimli_geliyor(self):
        self._islem_ekle('1.200,50')
        islem = Transaction.objects.get()

        response = self.client.get(reverse('transaction_edit', args=[islem.id]))
        html = response.content.decode()

        self.assertIn('value="1.200,50"', html)
        self.assertIn('type="text"', html)        # type="number" olsa kabul etmezdi
        self.assertIn('inputmode="decimal"', html)
        self.assertIn('tutar-girdi', html)        # JavaScript'in tutunacagi sinif

    def test_butun_tutar_alanlari_ayni_yardimciyi_kullaniyor(self):
        """DRY: her formda ayrı ayrı değil, tek bir TutarField."""
        alanlar = [
            (TransactionForm(), 'amount'),
            (RecurringTransactionForm(budget=self.butce), 'amount'),
            (SavingsGoalForm(), 'monthly_amount'),
            (SavingsGoalForm(), 'target_amount'),
            (SavingsDepositForm(), 'amount'),
            (SavingsWithdrawForm(goal=SavingsGoal(budget=self.butce)), 'amount'),
        ]
        for form, ad in alanlar:
            with self.subTest(form=type(form).__name__, alan=ad):
                self.assertIsInstance(form.fields[ad], TutarField)
