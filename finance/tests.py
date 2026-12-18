from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Budget, Membership, MoneyKind, Transaction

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
