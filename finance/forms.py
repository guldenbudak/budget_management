from django import forms
from django.utils import timezone

from .fields import TutarField
from .models import (Transaction, Budget, Category, RecurringTransaction,
                     SavingsGoal, SavingsDeposit, MoneyKind)


def kategori_secimini_sadelestir(alan):
    """Kategori listesini sadelestirir (islem, otomatik islem, para cekme formlari).

    Category.__str__ "Ev, Market, Gider" donuyor; listede butce ve tur
    tekrar etmesin, sadece kategori adi gorunsun. Bos satir da Turkce olsun.
    """
    alan.label_from_instance = lambda kategori: kategori.name
    alan.empty_label = 'Kategori seç'


class CategorySelect(forms.Select):
    """Kategori listesindeki her secenege data-kind ekler.

    Odev gereksinimi: islem formunda sadece SECILEN TURE uygun kategoriler
    cikmali. Hangi secenegin gelir hangisinin gider oldugunu tarayicinin
    bilmesi gerekiyor; o bilgiyi her <option>'a bir etiket olarak yaziyoruz.
    Suzme isini transaction_form.html icindeki JavaScript yapiyor.
    """

    def create_option(self, name, value, label, selected, index,
                      subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected,
                                       index, subindex, attrs)
        # Listenin basindaki bos "---------" satirinin value'su bos olur;
        # onu her turde gorunur birakiyoruz.
        if value:
            option['attrs']['data-kind'] = value.instance.kind
        return option


class TransactionForm(forms.ModelForm):
    # Turkce yazimi okuyan ortak tutar alani (1.200,50)
    amount = TutarField(label='Tutar')

    class Meta:
        model = Transaction
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'category': CategorySelect(),
        }
        fields = ['kind', 'category', 'amount', 'date', 'description']
        labels = {
            'kind': 'Tür',
            'category': 'Kategori',
            'date': 'Tarih',
            'description': 'Açıklama',
        }

    def __init__(self, *args, budget=None, **kwargs):
        super().__init__(*args, **kwargs)
        if budget:
            self.fields['category'].queryset = budget.categories.all()
        kategori_secimini_sadelestir(self.fields['category'])

    def clean_amount(self):
        amount = self.cleaned_data['amount']
        if amount <= 0:
            raise forms.ValidationError('Tutar 0 veya negatif olamaz.')
        return amount

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get('kind')
        category = cleaned.get('category')
        if kind and category and category.kind != kind:
            raise forms.ValidationError('Seçilen kategori işlem türüyle uyuşmuyor.')
        return cleaned


class BudgetForm(forms.ModelForm):
    class Meta:
        model = Budget
        fields = ['name']
        labels = {'name': 'Bütçe adı'}


class JoinBudgetForm(forms.Form):
    invite_code = forms.CharField(max_length=8, label='Davet kodu')

    def clean_invite_code(self):
        # token_hex kucuk harf uretiyor; kullanici buyuk yazsa da eslessin.
        code = self.cleaned_data['invite_code'].lower()
        budget = Budget.objects.filter(invite_code=code).first()
        if budget is None:
            raise forms.ValidationError('Böyle bir davet kodu yok.')
        if budget.kind != Budget.Kind.HOUSEHOLD:
            raise forms.ValidationError('Bu kod kişisel bir bütçeye ait. Kişisel bütçelere katılamazsın.')
        # Kodu degil, o kodun isaret ettigi butceyi donduruyoruz:
        # view tekrar aramak zorunda kalmasin.
        return budget


class CategoryForm(forms.ModelForm):
    """Kullanicinin kendi kategorisini eklemesi icin."""

    class Meta:
        model = Category
        fields = ['name', 'kind']
        labels = {'name': 'Kategori adı', 'kind': 'Türü'}

    def __init__(self, *args, budget=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Ayni isim kontrolunu yapabilmek icin hangi butcede oldugumuzu saklıyoruz.
        self.budget = budget

    @staticmethod
    def _sadelestir(metin):
        """Karsilastirma icin metni Turkce'ye uygun kucuk harfe cevirir.

        Python'un lower()'i 'I' harfini 'i' yapar, ama Turkce'de 'I'nin
        kucugu 'ı'dir. Bu yuzden "kredi KARTI" ile "Kredi kartı" ayni
        sayilmiyordu. Iki harfi elle duzeltip sonra lower() cagiriyoruz.
        """
        return metin.replace('I', 'ı').replace('İ', 'i').strip().lower()

    def clean(self):
        cleaned = super().clean()
        name = cleaned.get('name')
        kind = cleaned.get('kind')
        # Ayni butcede ayni isim + ayni tur iki kez olmasin.
        # "Diger" hem gelir hem gider olarak durabilir, o yuzden tur de sart.
        if self.budget and name and kind:
            yeni_ad = self._sadelestir(name)
            mevcut = self.budget.categories.filter(kind=kind).values_list('name', flat=True)
            if any(self._sadelestir(ad) == yeni_ad for ad in mevcut):
                raise forms.ValidationError(
                    'Bu bütçede aynı türde "%(ad)s" kategorisi zaten var.',
                    params={'ad': name},
                )
        return cleaned


class RecurringTransactionForm(forms.ModelForm):
    """Otomatik islem kurali formu.

    TransactionForm'a cok benziyor; farki "tarih" yerine "ayin kacinda"
    sorusu olmasi. Kategori suzme mantigi aynen ayni.
    """

    amount = TutarField(label='Tutar')

    class Meta:
        model = RecurringTransaction
        widgets = {
            'category': CategorySelect(),
            'start_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'day_of_month': forms.NumberInput(attrs={'min': 1, 'max': 31}),
        }
        fields = ['kind', 'category', 'amount', 'day_of_month',
                  'start_date', 'description', 'is_active']
        labels = {
            'kind': 'Tür',
            'category': 'Kategori',
            'day_of_month': 'Ayın günü',
            'start_date': 'Başlangıç tarihi',
            'description': 'Açıklama',
            'is_active': 'Aktif',
        }
        help_texts = {
            'day_of_month': '31 yazarsan 30 ve 28 çeken aylarda ayın son gününde işlenir.',
            'is_active': 'İşareti kaldırırsan kural silinmeden durdurulur.',
        }

    def __init__(self, *args, budget=None, **kwargs):
        super().__init__(*args, **kwargs)
        if budget:
            self.fields['category'].queryset = budget.categories.all()
        kategori_secimini_sadelestir(self.fields['category'])

    def clean_amount(self):
        amount = self.cleaned_data['amount']
        if amount <= 0:
            raise forms.ValidationError('Tutar 0 veya negatif olamaz.')
        return amount

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get('kind')
        category = cleaned.get('category')
        if kind and category and category.kind != kind:
            raise forms.ValidationError('Seçilen kategori işlem türüyle uyuşmuyor.')
        return cleaned


class SavingsGoalForm(forms.ModelForm):
    """Birikim hedefi formu.

    Hedef iki sekilde kurulabilir:
      a) Hedef tutar + hedef tarih  -> aylik tutari sistem hesaplar
      b) Aylik tutar                -> her ay sabit tutar aktarilir
    """

    monthly_amount = TutarField(label='Aylık tutar', required=False)
    target_amount = TutarField(label='Hedef tutar', required=False)

    class Meta:
        model = SavingsGoal
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'target_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'day_of_month': forms.NumberInput(attrs={'min': 1, 'max': 31}),
        }
        fields = ['title', 'target_amount', 'target_date', 'monthly_amount',
                  'day_of_month', 'start_date', 'is_active']
        labels = {
            'title': 'Hedef adı',
            'target_date': 'Hedef tarih',
            'day_of_month': 'Ayın günü',
            'start_date': 'Başlangıç tarihi',
            'is_active': 'Aktif',
        }
        help_texts = {
            'title': 'Örneğin "İtalya tatili".',
            'target_amount': 'Toplamda ne kadar biriktirmek istiyorsun?',
            'target_date': 'Bu tarihe kadar biriktirmek istiyorsan yaz. '
                           'Aylık tutarı sistem hesaplar.',
            'monthly_amount': 'Her ay sabit bir tutar ayırmak istiyorsan yaz. '
                              'Hedef tarih verdiysen boş bırakabilirsin.',
            'day_of_month': '31 yazarsan 30 ve 28 çeken aylarda ayın son gününde aktarılır.',
            'is_active': 'İşareti kaldırırsan hedef silinmeden durdurulur.',
        }

    def clean_monthly_amount(self):
        tutar = self.cleaned_data.get('monthly_amount')
        if tutar is not None and tutar <= 0:
            raise forms.ValidationError('Aylık tutar 0 veya negatif olamaz.')
        return tutar

    def clean_target_amount(self):
        tutar = self.cleaned_data.get('target_amount')
        if tutar is not None and tutar <= 0:
            raise forms.ValidationError('Hedef tutar 0 veya negatif olamaz.')
        return tutar

    def clean_target_date(self):
        tarih = self.cleaned_data.get('target_date')
        if tarih and tarih < timezone.localdate():
            raise forms.ValidationError('Hedef tarih geçmişte olamaz.')
        return tarih

    def clean(self):
        cleaned = super().clean()
        aylik = cleaned.get('monthly_amount')
        hedef_tutar = cleaned.get('target_amount')
        hedef_tarih = cleaned.get('target_date')

        if hedef_tarih and not hedef_tutar:
            raise forms.ValidationError(
                'Hedef tarih yazdıysan hedef tutarı da yazmalısın: '
                'ayda ne ayıracağını başka türlü hesaplayamayız.')

        if not aylik and not (hedef_tutar and hedef_tarih):
            raise forms.ValidationError(
                'İki yoldan birini seç: ya aylık tutar yaz, '
                'ya da hedef tutar ile hedef tarihi birlikte yaz.')

        return cleaned


class SavingsWithdrawForm(forms.Form):
    """Birikimden para cekme formu.

    ModelForm degil, cunku tek bir modele denk gelmiyor: hem birikimden
    dusuyor hem butceye gider yaziyor.
    """

    amount = TutarField(label='Tutar')
    category = forms.ModelChoiceField(queryset=Category.objects.none(),
                                      label='Gider kategorisi')
    date = forms.DateField(
        label='Tarih',
        widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))
    description = forms.CharField(max_length=200, required=False,
                                  label='Açıklama')

    def __init__(self, *args, goal=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.goal = goal
        if goal:
            # Cekilen para gider olarak yazilacak: sadece gider kategorileri.
            self.fields['category'].queryset = goal.budget.categories.filter(
                kind=MoneyKind.EXPENSE)
            self.fields['description'].initial = f'{goal.title} birikiminden'
        kategori_secimini_sadelestir(self.fields['category'])

    def clean_amount(self):
        tutar = self.cleaned_data['amount']
        if tutar <= 0:
            raise forms.ValidationError('Tutar 0 veya negatif olamaz.')
        if self.goal and tutar > self.goal.total_saved():
            raise forms.ValidationError(
                'Bu hedefte sadece %(var)s ₺ var; daha fazlasını çekemezsin.',
                params={'var': self.goal.total_saved()})
        return tutar


class SavingsDepositForm(forms.ModelForm):
    """Elle para ekleme formu."""

    amount = TutarField(label='Tutar')

    class Meta:
        model = SavingsDeposit
        widgets = {'date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}
        fields = ['amount', 'date']
        labels = {'date': 'Tarih'}

    def clean_amount(self):
        tutar = self.cleaned_data['amount']
        if tutar <= 0:
            raise forms.ValidationError('Tutar 0 veya negatif olamaz.')
        return tutar
