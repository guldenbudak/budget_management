"""Tutar alanlari icin ortak form parcasi.

Turkce yazim: binlik ayirici NOKTA, kurus ayirici VIRGUL -> 1.200,50

Okuma isini Django'nun kendi yerellestirmesi yapiyor: `localize=True`
verilen bir alanda Django, gelen metni once `sanitize_separators()`
ile temizliyor ve aktif dilin (LANGUAGE_CODE = 'tr') ayiricilarina gore
Decimal'e ceviriyor. Ayni ayar, duzenleme sayfasinda mevcut tutarin da
1.200,50 seklinde basilmasini sagliyor.
"""

from django import forms


class TutarWidget(forms.TextInput):
    """Tutar kutusu.

    type="number" DEGIL: tarayici "1.200,50" yazimini kabul etmez.
    type="text" + inputmode="decimal" -> telefonda yine rakam klavyesi acilir.
    `tutar-girdi` sinifi, yazarken bicimlendiren JavaScript'in tutunacagi yer.
    """

    def __init__(self, attrs=None):
        varsayilan = {
            'type': 'text',
            'inputmode': 'decimal',
            'autocomplete': 'off',
            'class': 'tutar-girdi',
            'placeholder': '0,00',
        }
        if attrs:
            varsayilan.update(attrs)
        super().__init__(varsayilan)


class TutarField(forms.DecimalField):
    """Turkce yazimi okuyan tutar alani.

    "1200", "1.200", "1200,5" ve "1.200,50" -> hepsi dogru okunur.
    """

    widget = TutarWidget

    def __init__(self, **kwargs):
        kwargs.setdefault('localize', True)       # Turkce ayiricilari kullan
        kwargs.setdefault('max_digits', 12)
        kwargs.setdefault('decimal_places', 2)
        kwargs.setdefault('error_messages', {})
        kwargs['error_messages'].setdefault(
            'invalid',
            'Tutarı sayı olarak yaz. Örnek: 1.200,50 (binlik için nokta, '
            'kuruş için virgül).',
        )
        super().__init__(**kwargs)
