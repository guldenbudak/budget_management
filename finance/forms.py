from django import forms
from .models import Transaction, Budget


class TransactionForm(forms.ModelForm):
    class Meta:
        model = Transaction
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
        }
        fields = ['kind', 'category', 'amount', 'date', 'description']

    def __init__(self, *args, budget=None, **kwargs):
        super().__init__(*args, **kwargs)
        if budget:
            self.fields['category'].queryset = budget.categories.all()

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
