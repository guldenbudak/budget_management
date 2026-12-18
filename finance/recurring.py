"""Tekrarlayan islem kurallarini gercek islemlere ceviren is mantigi.

Burasi bilerek view'lardan ve komuttan ayri: boylece testler istedikleri
tarihi verip "sanki bugun 5 Mart" diyebiliyor.
"""

from datetime import timedelta

from django.db import transaction as db_transaction
from django.utils import timezone

from .models import RecurringRun, RecurringTransaction, Transaction


def sonraki_ay(period):
    """Ayin 1'ini alir, SONRAKI ayin 1'ini doner.

    32 gun ekleyince en kisa ayda (Subat) bile kesin sonraki aya geceriz,
    sonra ayin 1'ine cekiyoruz.
    """
    return (period + timedelta(days=32)).replace(day=1)


def process_recurring(today=None, budgets=None):
    """Zamani gelmis ama henuz islenmemis aylar icin islem olusturur.

    `budgets` verilirse SADECE o butcelerin kurallari islenir. Sayfa
    acilisinda kullaniciyi ilgilendirmeyen butun kurallari taramamak icin.
    Verilmezse (komut boyle cagiriyor) butun kurallar islenir.

    Iki seyi garanti eder:

    1. Ayni ay iki kez islenmez. "Islendi" bilgisi islemin kendisinde
       degil, ayri bir damga tablosunda (RecurringRun) durur. Bu yuzden
       kullanici olusan islemi silse bile o ay tekrar islenmez.
    2. Duraklatilmis aylar geriye donuk islenmez. Kural tekrar
       baslatildiginda `resumed_on` yazilir; o tarihten onceki gunler atlanir.

    Olusturulan islemlerin listesini doner.
    """
    if today is None:
        today = timezone.localdate()

    olusanlar = []
    kurallar = (RecurringTransaction.objects
                .filter(is_active=True)
                .select_related('budget', 'category'))

    if budgets is not None:
        kurallar = kurallar.filter(budget__in=budgets)

    for kural in kurallar:
        baslangic = kural.effective_start()   # start_date ya da resumed_on
        period = baslangic.replace(day=1)     # ilk islenecek ayin 1'i
        son_period = today.replace(day=1)     # icinde bulundugumuz ayin 1'i

        while period <= son_period:
            tarih = kural.date_for_period(period)

            # Baslangictan onceki ve henuz gelmemis gunleri atla.
            # Tekrar baslatilan ayin gunu gectiyse bu kosul onu da eler.
            if baslangic <= tarih <= today:
                islem = _ayi_isle(kural, period, tarih)
                if islem is not None:
                    olusanlar.append(islem)

            period = sonraki_ay(period)

    return olusanlar


def _ayi_isle(kural, period, tarih):
    """Tek bir ayi isler. Zaten islenmisse None doner.

    Damgayi once olusturuyoruz: veritabanindaki benzersiz kisit sayesinde
    ikinci bir deneme buraya giremez.
    """
    with db_transaction.atomic():
        damga, yeni_mi = RecurringRun.objects.get_or_create(
            recurring=kural, period=period,
        )
        if not yeni_mi:
            return None   # bu ay daha once islenmis

        islem = Transaction.objects.create(
            budget=kural.budget,
            category=kural.category,
            created_by=kural.created_by,
            kind=kural.kind,
            amount=kural.amount,
            date=tarih,
            description=kural.description,
            recurring=kural,
            recurring_period=period,
        )
        damga.transaction = islem
        damga.save(update_fields=['transaction'])

    return islem
