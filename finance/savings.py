"""Birikim hedeflerini aylik aktarimlara ceviren is mantigi.

`recurring.py` ile ayni iskelet: ortak tarih hesabi `schedule.py`'de,
"bu ay islendi mi" bilgisi ayri bir damga tablosunda (SavingsRun).
"""

from django.db import transaction as db_transaction
from django.utils import timezone

from .models import (MoneyKind, SavingsDeposit, SavingsGoal, SavingsRun,
                     Transaction)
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
        # Tamamlanmis hedefe artik para aktarilmaz.
        if hedef.is_completed():
            continue

        for period, tarih in islenecek_aylar(hedef, today):
            # Hedef tarihi gectiyse aktarim durur.
            if hedef.target_date and tarih > hedef.target_date:
                break

            aktarim = _ayi_isle(hedef, period, tarih)
            if aktarim is not None:
                olusanlar.append(aktarim)

            # Son aktarimla hedefe ulasildiysa daha ileri gitme.
            if hedef.is_completed():
                break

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

        # O gun aktarilacak tutari hedef kendisi hesapliyor:
        # sabit tutar ya da "kalan / kalan ay sayisi". Hedefi asmaz.
        tutar = hedef.amount_for(tarih)
        if tutar is None or tutar <= 0:
            # Aktarilacak bir sey yok ama ay islenmis sayilir (damga kaldi).
            return None

        aktarim = SavingsDeposit.objects.create(
            goal=hedef,
            created_by=hedef.created_by,
            amount=tutar,
            # Sayfanin acildigi gun degil, hedefteki gun.
            date=tarih,
            is_automatic=True,
        )
        damga.deposit = aktarim
        damga.save(update_fields=['deposit'])

        # Hedefe ulasildiysa isaretle; bundan sonra aktarim yapilmaz.
        kalan = hedef.remaining_amount()
        if kalan is not None and kalan <= 0:
            hedef.completed_at = tarih
            hedef.save(update_fields=['completed_at'])

    return aktarim


def withdraw(goal, user, amount, category, date=None, description=None):
    """Birikimden para ceker ve butceye GIDER olarak yazar.

    Iki kayit birden olusur: birikimde eksi bir hareket, butcede bir gider.
    `atomic` sayesinde ya ikisi de olur ya hicbiri — yarim kalmaz.

    Biriken tutardan fazlasi cekilemez; denenirse ValueError atar.
    """
    date = date or timezone.localdate()
    birikmis = goal.total_saved()
    if amount > birikmis:
        raise ValueError('Birikimde bu kadar para yok.')

    if description is None:
        description = f'{goal.title} birikiminden'

    with db_transaction.atomic():
        gider = Transaction.objects.create(
            budget=goal.budget,
            category=category,
            created_by=user,
            kind=MoneyKind.EXPENSE,
            amount=amount,
            date=date,
            description=description,
        )
        cekim = SavingsDeposit.objects.create(
            goal=goal,
            created_by=user,
            amount=-amount,          # eksi: birikimden dusuyor
            date=date,
            is_automatic=False,
            transaction=gider,
        )

        # Para cekilince hedef artik tamamlanmis sayilmayabilir.
        kalan = goal.remaining_amount()
        if goal.completed_at and kalan is not None and kalan > 0:
            goal.completed_at = None
            goal.save(update_fields=['completed_at'])

    return cekim
