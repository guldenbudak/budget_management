"""Aylik tekrar eden kurallarin ortak tarih mantigi.

Hem otomatik islemler (`recurring.py`) hem birikim hedefleri (`savings.py`)
buradaki iki yardimciyi kullaniyor. Kural tek yerde dursun diye ayri dosya.
"""

from datetime import timedelta


def sonraki_ay(period):
    """Ayin 1'ini alir, SONRAKI ayin 1'ini doner.

    32 gun ekleyince en kisa ayda (Subat) bile kesin sonraki aya geceriz,
    sonra ayin 1'ine cekiyoruz.
    """
    return (period + timedelta(days=32)).replace(day=1)


def islenecek_aylar(kural, today):
    """Bir kural icin islenmesi gereken (ay, tarih) ciftlerini uretir.

    `kural` MonthlySchedule'dan miras alan herhangi bir nesne olabilir.
    Uretilen her cift: (period = ayin 1'i, tarih = o ay islenecek gun).

    Iki seyi eler:
    - Baslangictan (effective_start) onceki gunler. Duraklatilip tekrar
      baslatilan kurallarda gecmis aylar boylece atlanir.
    - Henuz gelmemis gunler.
    """
    baslangic = kural.effective_start()
    period = baslangic.replace(day=1)   # ilk islenecek ayin 1'i
    son_period = today.replace(day=1)   # icinde bulundugumuz ayin 1'i

    while period <= son_period:
        tarih = kural.date_for_period(period)
        if baslangic <= tarih <= today:
            yield period, tarih
        period = sonraki_ay(period)
