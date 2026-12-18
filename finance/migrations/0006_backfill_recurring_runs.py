"""Mevcut otomatik islemler icin RecurringRun damgalarini olusturur.

Bu bir "data migration": tabloyu degil, tablonun ICINI duzenler.
Olmazsa, bu degisiklikten once olusmus otomatik islemlerin damgasi
olmazdi ve komut onlari bir kez daha olustururdu.
"""

from django.db import migrations


def damgalari_olustur(apps, schema_editor):
    # Migration icinde modelleri dogrudan import ETMIYORUZ; o anki
    # surumlerini apps.get_model ile aliyoruz.
    Transaction = apps.get_model('finance', 'Transaction')
    RecurringRun = apps.get_model('finance', 'RecurringRun')

    islemler = Transaction.objects.filter(
        recurring__isnull=False,
        recurring_period__isnull=False,
    )

    RecurringRun.objects.bulk_create(
        [
            RecurringRun(
                recurring_id=islem.recurring_id,
                period=islem.recurring_period,
                transaction_id=islem.id,
            )
            for islem in islemler
        ],
        ignore_conflicts=True,   # ayni damga varsa sessizce atla
    )


def damgalari_sil(apps, schema_editor):
    RecurringRun = apps.get_model('finance', 'RecurringRun')
    RecurringRun.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0005_recurringtransaction_resumed_on_recurringrun'),
    ]

    operations = [
        migrations.RunPython(damgalari_olustur, damgalari_sil),
    ]
