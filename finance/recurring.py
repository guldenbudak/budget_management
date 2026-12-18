"""Tekrarlayan islem kurallarini gercek islemlere ceviren is mantigi.

Burasi bilerek view'lardan ve komuttan ayri: boylece testler istedikleri
tarihi verip "sanki bugun 5 Mart" diyebiliyor.
"""

from datetime import timedelta

from django.db import transaction as db_transaction
from django.utils import timezone

from .models import RecurringTransaction, Transaction


def sonraki_ay(period):
    """Ayin 1'ini alir, SONRAKI ayin 1'ini doner.

    32 gun ekleyince en kisa ayda (Subat) bile kesin sonraki aya geceriz,
    sonra ayin 1'ine cekiyoruz.
    """
    return (period + timedelta(days=32)).replace(day=1)


def process_recurring(today=None):
    """Zamani gelmis ama henuz olusturulmamis islemleri olusturur.

    Kac kez calistirilirsa calistirilsin ayni islemi tekrar olusturmaz:
    her islem (kural + ay) ciftiyle isaretleniyor ve veritabaninda bu cift
    benzersiz (unique_recurring_transaction_per_period).

    Olusturulan islemlerin listesini doner.
    """
    if today is None:
        today = timezone.localdate()

    olusanlar = []
    kurallar = (RecurringTransaction.objects
                .filter(is_active=True)
                .select_related('budget', 'category'))

    for kural in kurallar:
        period = kural.start_date.replace(day=1)   # ilk ayin 1'i
        son_period = today.replace(day=1)          # icinde bulundugumuz ayin 1'i

        while period <= son_period:
            tarih = kural.date_for_period(period)

            # Baslangictan onceki ve henuz gelmemis gunleri atla.
            if kural.start_date <= tarih <= today:
                with db_transaction.atomic():
                    islem, yeni_mi = Transaction.objects.get_or_create(
                        recurring=kural,
                        recurring_period=period,
                        defaults={
                            'budget': kural.budget,
                            'category': kural.category,
                            'created_by': kural.created_by,
                            'kind': kural.kind,
                            'amount': kural.amount,
                            'date': tarih,
                            'description': kural.description,
                        },
                    )
                if yeni_mi:
                    olusanlar.append(islem)

            period = sonraki_ay(period)

    return olusanlar
