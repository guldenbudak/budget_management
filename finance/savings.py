"""Birikim hedeflerini aylik aktarimlara ceviren is mantigi.

`recurring.py` ile ayni iskelet: ortak tarih hesabi `schedule.py`'de,
"bu ay islendi mi" bilgisi ayri bir damga tablosunda (SavingsRun).
"""

from django.db import transaction as db_transaction
from django.utils import timezone

from .models import SavingsDeposit, SavingsGoal, SavingsRun
from .schedule import islenecek_aylar


def process_savings(today=None, budgets=None):
    """Zamani gelmis ama henuz aktarilmamis aylar icin birikim ekler.

    `budgets` verilirse sadece o butcelerin hedefleri islenir.

    Iki garanti (otomatik islemlerdekiyle ayni):

    1. Ayni ay iki kez aktarilmaz. "Aktarildi" bilgisi aktarimin kendisinde
       degil, SavingsRun damgasinda durur; kullanici aktarimi silse bile
       o ay tekrar aktarilmaz.
    2. Duraklatilmis aylar geriye donuk aktarilmaz (`resumed_on`).

    Olusturulan aktarimlarin listesini doner.
    """
    if today is None:
        today = timezone.localdate()

    olusanlar = []
    hedefler = (SavingsGoal.objects
                .filter(is_active=True)
                .select_related('budget'))

    if budgets is not None:
        hedefler = hedefler.filter(budget__in=budgets)

    for hedef in hedefler:
        for period, tarih in islenecek_aylar(hedef, today):
            aktarim = _ayi_isle(hedef, period, tarih)
            if aktarim is not None:
                olusanlar.append(aktarim)

    return olusanlar


def _ayi_isle(hedef, period, tarih):
    """Tek bir ayi isler. Zaten aktarilmissa None doner.

    Damgayi once olusturuyoruz: veritabanindaki benzersiz kisit sayesinde
    ikinci bir deneme buraya giremez.
    """
    with db_transaction.atomic():
        damga, yeni_mi = SavingsRun.objects.get_or_create(goal=hedef, period=period)
        if not yeni_mi:
            return None   # bu ay daha once aktarilmis

        aktarim = SavingsDeposit.objects.create(
            goal=hedef,
            created_by=hedef.created_by,
            amount=hedef.monthly_amount,
            # Sayfanin acildigi gun degil, hedefteki gun.
            date=tarih,
            is_automatic=True,
        )
        damga.deposit = aktarim
        damga.save(update_fields=['deposit'])

    return aktarim
