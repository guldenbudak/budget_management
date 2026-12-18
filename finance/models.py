import calendar
import secrets
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Sum

User = settings.AUTH_USER_MODEL


class MoneyKind(models.TextChoices):
    INCOME = 'income', 'Gelir'
    EXPENSE = 'expense', 'Gider'


class Budget(models.Model):
    """Bir butce: ya bireysel ya da ev (ortak)."""

    class Kind(models.TextChoices):
        PERSONAL = 'personal', 'Bireysel'
        HOUSEHOLD = 'household', 'Ev'

    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.PERSONAL)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='owned_budgets')
    members = models.ManyToManyField(User, through='Membership', related_name='budgets')
    invite_code = models.CharField(max_length=8, unique=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        # Kaydetmeden once davet kodu yoksa uret.
        if not self.invite_code:
            self.invite_code = secrets.token_hex(4)  # orn: 'a3f9c21b'
        super().save(*args, **kwargs)

    def is_owner(self, user):
        return self.owner_id == user.id

    def __str__(self):
        return self.name


class Membership(models.Model):
    """Kim hangi butcenin uyesi, orada rolu ne?"""

    class Role(models.TextChoices):
        MEMBER = 'member', 'Üye'
        OWNER = 'owner', 'Sahip'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='memberships')
    budget = models.ForeignKey(Budget, on_delete=models.CASCADE, related_name='memberships')
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "budget"], name='unique_user_per_budget'),
        ]

    def __str__(self):
        return f'{self.user}, {self.budget}, {self.get_role_display()}'


class Category(models.Model):
    budget = models.ForeignKey(Budget, on_delete=models.CASCADE, related_name='categories')
    name = models.CharField(max_length=50)
    kind = models.CharField(max_length=10, choices=MoneyKind.choices, default=MoneyKind.EXPENSE)

    class Meta:
        verbose_name = 'kategori'
        verbose_name_plural = 'kategoriler'

    def __str__(self):
        return f'{self.budget}, {self.name}, {self.get_kind_display()}'


class Transaction(models.Model):
    # Once "bu kayit neye/kime ait" alanlari
    budget = models.ForeignKey(Budget, on_delete=models.CASCADE, related_name='transactions')
    # RESTRICT: kategori tek basina silinemez, ama butce silinirken
    # islemler de ayni anda gittigi icin o silmeye izin verir.
    category = models.ForeignKey(Category, on_delete=models.RESTRICT, related_name='transactions')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, related_name='created_transactions', null=True)

    # Sonra kaydin kendi degerleri
    kind = models.CharField(max_length=10, choices=MoneyKind.choices, default=MoneyKind.EXPENSE)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField()
    description = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # --- Otomatik (tekrarlayan) islemler icin ---
    # Bu islem bir kuraldan mi dogdu? Elle eklenenlerde bos kalir.
    # Kural silinse bile gecmis islem silinmesin diye SET_NULL.
    recurring = models.ForeignKey(
        'RecurringTransaction', on_delete=models.SET_NULL,
        related_name='transactions', null=True, blank=True,
    )
    # Hangi AY icin uretildi? Her zaman ayin 1'i (orn. 2026-12-01).
    recurring_period = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['-date', '-created_at']
        constraints = [
            # Ayni kural ayni ay icin IKINCI bir islem olusturamaz.
            # Elle eklenen islemlerde iki alan da NULL; veritabani NULL'lari
            # birbirine esit saymadigi icin onlari kisitlamaz.
            models.UniqueConstraint(
                fields=['recurring', 'recurring_period'],
                name='unique_recurring_transaction_per_period',
            ),
        ]

    def __str__(self):
        return f'{self.amount}, {self.date}, {self.category}'

    def can_edit(self, user):
        return self.created_by_id == user.id or self.budget.owner_id == user.id


class MonthlySchedule(models.Model):
    """Her ay belli bir gunde tekrar eden kurallarin ortak iskeleti.

    Hem `RecurringTransaction` (otomatik gelir/gider) hem `SavingsGoal`
    (birikim hedefi) bunu kullaniyor. "abstract = True" demek: bu modelin
    kendi tablosu YOK, sadece alanlarini ve metotlarini miras veriyor.
    """

    # Ayin kacinda islesin? 31 secilip ay 30 cekerse ayin son gunune kayar.
    day_of_month = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
        verbose_name='Ayın günü',
    )
    # Pasif kural isletilmez; silmeden duraklatmak icin.
    is_active = models.BooleanField(default=True, verbose_name='Aktif')
    # Kural duraklatilip TEKRAR baslatildiginda bugunun tarihi yazilir.
    # Boylece duraklatilan aylar geriye donuk islenmez.
    resumed_on = models.DateField(null=True, blank=True,
                                  verbose_name='Yeniden başlatıldığı tarih')
    # Bu tarihten once islem uretilmez.
    start_date = models.DateField(verbose_name='Başlangıç tarihi')

    class Meta:
        abstract = True

    def effective_start(self):
        """Islemlerin baslamasi gereken gercek tarih.

        Kural hic duraklatilmadiysa start_date. Duraklatilip tekrar
        baslatildiysa, ikisinden HANGISI DAHA GEC ise o.
        """
        if self.resumed_on and self.resumed_on > self.start_date:
            return self.resumed_on
        return self.start_date

    def date_for_period(self, period):
        """Verilen ay icin islem tarihini doner. `period` ayin 1'i olmali.

        Ayin 31'i secilmis ama ay 30 (ya da Subat'ta 28/29) cekiyorsa
        o ayin SON gunune cekilir.
        """
        son_gun = calendar.monthrange(period.year, period.month)[1]
        return period.replace(day=min(self.day_of_month, son_gun))


class RecurringTransaction(MonthlySchedule):
    """Tekrarlayan islem kurali: "her ayin 5'inde maas" gibi.

    Kendisi bir islem DEGIL, islem uretme tarifi. Gercek islemleri
    `process_recurring` komutu bu tarife bakarak olusturur.
    """

    budget = models.ForeignKey(Budget, on_delete=models.CASCADE, related_name='recurrings')
    category = models.ForeignKey(Category, on_delete=models.RESTRICT, related_name='recurrings')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL,
                                   related_name='created_recurrings', null=True)

    kind = models.CharField(max_length=10, choices=MoneyKind.choices, default=MoneyKind.EXPENSE)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    description = models.CharField(max_length=200, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['day_of_month', 'id']
        verbose_name = 'otomatik işlem'
        verbose_name_plural = 'otomatik işlemler'

    def __str__(self):
        return f'Her ayın {self.day_of_month}. günü, {self.amount}, {self.category}'

    def can_edit(self, user):
        # Transaction.can_edit ile ayni kural: ekleyen kisi ya da butce sahibi.
        return self.created_by_id == user.id or self.budget.owner_id == user.id


class RecurringRun(models.Model):
    """Bir kuralin bir ay icin ISLENDIGINI soyleyen damga.

    Neden islemin kendisine bakmiyoruz? Cunku kullanici otomatik olusan
    islemi silebilir; islem yoksa komut ertesi gun onu tekrar olustururdu.
    Damga ayri bir tabloda durdugu icin silinen islem geri gelmiyor.
    """

    recurring = models.ForeignKey(RecurringTransaction, on_delete=models.CASCADE,
                                  related_name='runs')
    # Hangi ay icin islendi? Her zaman ayin 1'i.
    period = models.DateField()
    # Olusturulan islem. Kullanici silerse NULL olur, damga kalir.
    transaction = models.ForeignKey(Transaction, on_delete=models.SET_NULL,
                                    related_name='runs', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-period']
        constraints = [
            models.UniqueConstraint(fields=['recurring', 'period'],
                                    name='unique_recurring_run_per_period'),
        ]

    def __str__(self):
        return f'{self.recurring_id}, {self.period}'


class SavingsGoal(MonthlySchedule):
    """Birikim hedefi: "Italya tatili, ayda 4.000 TL" gibi.

    Her ay `monthly_amount` kadar para butceden birige aktarilir.
    Aktarmayi `process_savings` yapar; kurallari MonthlySchedule'dan geliyor.
    """

    budget = models.ForeignKey(Budget, on_delete=models.CASCADE, related_name='savings_goals')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL,
                                   related_name='created_savings_goals', null=True)

    title = models.CharField(max_length=100, verbose_name='Hedef')
    monthly_amount = models.DecimalField(max_digits=12, decimal_places=2,
                                         verbose_name='Aylık tutar')
    # Istege bagli: "toplam 48.000 TL biriktirmek istiyorum".
    target_amount = models.DecimalField(max_digits=12, decimal_places=2,
                                        null=True, blank=True,
                                        verbose_name='Hedef tutar')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-is_active', 'day_of_month', 'id']
        verbose_name = 'birikim hedefi'
        verbose_name_plural = 'birikim hedefleri'

    def __str__(self):
        return f'{self.title}, ayda {self.monthly_amount}'

    def can_edit(self, user):
        # Transaction.can_edit ile ayni kural: ekleyen kisi ya da butce sahibi.
        return self.created_by_id == user.id or self.budget.owner_id == user.id

    def total_saved(self):
        """Bugune kadar bu hedefte biriken toplam."""
        return self.deposits.aggregate(toplam=Sum('amount'))['toplam'] or Decimal('0')

    def progress_percent(self):
        """Hedefin yuzde kaci tamamlandi? Hedef tutar yoksa None."""
        if not self.target_amount:
            return None
        yuzde = self.total_saved() / self.target_amount * 100
        return min(100, int(yuzde))


class SavingsDeposit(models.Model):
    """Birikime konan para. Otomatik de olabilir, elle de."""

    goal = models.ForeignKey(SavingsGoal, on_delete=models.CASCADE, related_name='deposits')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL,
                                   related_name='created_deposits', null=True)

    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Tutar')
    date = models.DateField(verbose_name='Tarih')
    # Her ay kendiliginden mi eklendi, kullanici mi elle koydu?
    is_automatic = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f'{self.amount}, {self.date}, {self.goal.title}'


class SavingsRun(models.Model):
    """Bir hedefin bir ay icin AKTARILDIGINI soyleyen damga.

    RecurringRun ile birebir ayni mantik: kullanici otomatik aktarimi
    silse bile damga kaldigi icin o ay tekrar aktarilmaz.
    """

    goal = models.ForeignKey(SavingsGoal, on_delete=models.CASCADE, related_name='runs')
    period = models.DateField()   # her zaman ayin 1'i
    deposit = models.ForeignKey(SavingsDeposit, on_delete=models.SET_NULL,
                                related_name='runs', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-period']
        constraints = [
            models.UniqueConstraint(fields=['goal', 'period'],
                                    name='unique_savings_run_per_period'),
        ]

    def __str__(self):
        return f'{self.goal_id}, {self.period}'
