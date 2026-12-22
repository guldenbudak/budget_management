from datetime import date, datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.shortcuts import render, redirect, get_object_or_404
from django.db.transaction import atomic
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import (ListView, CreateView, UpdateView,
                                  DeleteView, View, FormView)
from django.urls import reverse

from .forms import (TransactionForm, BudgetForm, JoinBudgetForm, CategoryForm,
                    RecurringTransactionForm, SavingsGoalForm, SavingsDepositForm,
                    SavingsWithdrawForm)
from .models import Membership, Budget, MoneyKind, SavingsDeposit, SavingsGoal
from .utils import (get_user_budget, get_editable_transaction,
                    get_editable_recurring, get_editable_goal)
from .recurring import process_recurring
from .savings import process_savings, withdraw
from django.db.models import Sum, Q
from django.utils import timezone


class DashboardView(LoginRequiredMixin, ListView):
    template_name = 'finance/dashboard.html'
    context_object_name = 'budgets'

    def get_queryset(self):
        # Ucretsiz sunucuda zamanlanmis gorev yok; otomatik islemleri
        # kullanici sayfayi acinca isliyoruz. Toplamlar HESAPLANMADAN once
        # calismali ki yeni islemler rakamlara dahil olsun.
        # Damga tablosu sayesinde sayfa kac kez acilirsa acilsin
        # ayni ay iki kez islenmez.
        butceler = self.request.user.budgets.all()
        process_recurring(budgets=butceler)
        process_savings(budgets=butceler)

        bu_ay = date.today().replace(day=1)
        budgets = self.request.user.budgets.annotate(
            income=Sum('transactions__amount',
                       filter=Q(transactions__kind=MoneyKind.INCOME, transactions__date__year=bu_ay.year,
                                transactions__date__month=bu_ay.month)),
            expense=Sum('transactions__amount',
                        filter=Q(transactions__kind=MoneyKind.EXPENSE, transactions__date__year=bu_ay.year,
                                 transactions__date__month=bu_ay.month)), )
        # Birikimler ayri bir tabloda duruyor. Yukaridaki annotate'e
        # eklersek iki ayri "coklu" iliski birlesir ve gelir/gider
        # toplamlari katlanir. O yuzden tek bir ayri sorgu atip
        # butce no -> toplam seklinde bir sozluk cikariyoruz.
        birikimler = dict(
            SavingsDeposit.objects
            .filter(goal__budget__members=self.request.user,
                    date__year=bu_ay.year, date__month=bu_ay.month)
            .values_list('goal__budget')
            .annotate(toplam=Sum('amount'))
        )

        for budget in budgets:
            budget.income = budget.income or 0
            budget.expense = budget.expense or 0
            budget.savings = birikimler.get(budget.id, 0)
            # Kalan = gelir - gider - birikime ayrilan
            budget.remaining = budget.income - budget.expense - budget.savings

        return budgets


class TransactionCreateView(LoginRequiredMixin, CreateView):
    form_class = TransactionForm
    template_name = 'finance/transaction_form.html'

    def get_initial(self):
        # Yeni islem formu acilinca tarih kutusu bugunle dolu gelsin.
        # Kullanici isterse degistirebilir. Duzenleme sayfasini etkilemez.
        initial = super().get_initial()
        initial['date'] = timezone.localdate()
        return initial

    def get_budget(self):
        # Butceyi ilk cagrida bul, sonra hatirla (tekrar tekrar sorgu atmasin)
        if not hasattr(self, 'budget'):
            self.budget = get_user_budget(self.request.user, self.kwargs['budget_id'])
        return self.budget

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['budget'] = self.get_budget()
        return kwargs

    def form_valid(self, form):
        form.instance.budget = self.get_budget()
        form.instance.created_by = self.request.user
        messages.success(self.request, 'İşlem eklendi.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('budget_detail', args=[self.kwargs['budget_id']])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['budget'] = self.get_budget()
        return context


@login_required
def budget_detail(request, budget_id):
    budget = get_user_budget(request.user, budget_id)

    # Bu butcenin otomatik islemlerini ve birikim aktarimlarini,
    # toplamlar hesaplanmadan ONCE isle. get_user_budget zaten uyelik
    # kontrolunu yapti: kullanici sadece kendi butcesini tetikleyebilir.
    process_recurring(budgets=[budget])
    process_savings(budgets=[budget])

    # Adresteki ?month=2026-10 degerini oku.
    # Yoksa ya da bicimi bozuksa strptime ValueError atar, bu aya doneriz.
    try:
        selected_month = datetime.strptime(request.GET.get('month', ''), '%Y-%m').date()
    except ValueError:
        selected_month = date.today().replace(day=1)

    # işlemi getirirken kategorisini ekleyeni ve bütçesini de aynı sorguda getir.
    tx_qs = (budget.transactions
             .filter(date__year=selected_month.year, date__month=selected_month.month)
             .select_related('category', 'created_by', 'budget'))
    selected_kind = request.GET.get('kind', '', )
    shown = tx_qs
    if selected_kind in (MoneyKind.EXPENSE, MoneyKind.INCOME):
        shown = tx_qs.filter(kind=selected_kind)

    # Sekmelerin yanindaki sayilar. Hepsi shown degil tx_qs uzerinden:
    # "Gelir" sekmesindeyken bile "Gider (3)" yazmasi gerekiyor.
    count_all = tx_qs.count()
    count_income = tx_qs.filter(kind=MoneyKind.INCOME).count()
    count_expense = tx_qs.filter(kind=MoneyKind.EXPENSE).count()

    # Sayfa basina 20 islem. get_page bozuk ya da asiri sayfa numarasini
    # kendisi duzeltir: 'abc' gelirse 1. sayfa, 999 gelirse son sayfa.
    page_obj = Paginator(shown, 20).get_page(request.GET.get('page'))

    # Template'ten can_edit(user) cagrilamiyor (parametre gonderilemiyor),
    # o yuzden sonucu burada hesaplayip her islemin uzerine yaziyoruz.
    # Kural yine tek yerde duruyor: Transaction.can_edit
    for t in page_obj:
        t.editable = t.can_edit(request.user)
    memberships = budget.memberships.select_related('user')

    # Otomatik islem kurallari. Listeyi butun uyeler gorur ama
    # duzenleme/silme hakki yine can_edit'e bagli.
    recurrings = budget.recurrings.select_related('category', 'created_by')
    for r in recurrings:
        r.editable = r.can_edit(request.user)
    is_owner = budget.is_owner(request.user)
    income = tx_qs.filter(kind=MoneyKind.INCOME).aggregate(total=Sum('amount'))['total'] or 0
    expense = tx_qs.filter(kind=MoneyKind.EXPENSE).aggregate(total=Sum('amount'))['total'] or 0
    # Bu ay birikime aktarilan toplam.
    savings = (SavingsDeposit.objects
               .filter(goal__budget=budget,
                       date__year=selected_month.year,
                       date__month=selected_month.month)
               .aggregate(total=Sum('amount'))['total'] or 0)
    remaining = income - expense - savings
    by_category = (tx_qs.filter(kind=MoneyKind.EXPENSE)
                   .values('category__name')
                   .annotate(total=Sum('amount'))
                   .order_by('-total'))
    by_member = (tx_qs.filter(kind=MoneyKind.EXPENSE)
                 .values('created_by__username')
                 .annotate(total=Sum('amount'))
                 .order_by('-total'))

    # selected_month her zaman ayin 1'i.
    # Bir gun geri gidince onceki ayin son gunu, tekrar 1'ine cekiyoruz.
    # 32 gun ileri gidince kesin sonraki ay (Subat bile olsa), yine 1'ine cekiyoruz.
    prev_month = (selected_month - timedelta(days=1)).replace(day=1)
    next_month = (selected_month + timedelta(days=32)).replace(day=1)

    return render(request, 'finance/budget_detail.html',
                  {'budget': budget,
                   'recurrings': recurrings,
                   'page_obj': page_obj,
                   'memberships': memberships,
                   'is_owner': is_owner,
                   'income': income,
                   'expense': expense,
                   'savings': savings,
                   'remaining': remaining,
                   'by_category': by_category,
                   'by_member': by_member,
                   'selected_kind': selected_kind,
                   'count_all': count_all,
                   'count_income': count_income,
                   'count_expense': count_expense,
                   'selected_month': selected_month,
                   'prev_month': prev_month,
                   'next_month': next_month, }
                  )


class TransactionUpdateView(LoginRequiredMixin, UpdateView):
    form_class = TransactionForm
    template_name = 'finance/transaction_form.html'

    def get_object(self, queryset=None):
        return get_editable_transaction(self.request.user, self.kwargs['transaction_id'])

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['budget'] = self.object.budget
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, 'İşlem güncellendi.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('budget_detail', args=[self.object.budget_id])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['budget'] = self.object.budget
        return context


class TransactionDeleteView(LoginRequiredMixin, DeleteView):
    template_name = 'finance/transaction_confirm_delete.html'
    context_object_name = 'transaction'

    def get_object(self, queryset=None):
        return get_editable_transaction(self.request.user, self.kwargs['transaction_id'])

    def form_valid(self, form):
        messages.success(self.request, 'İşlem silindi.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('budget_detail', args=[self.object.budget_id])


# --------------------------------------------------------------------------
# Otomatik (tekrarlayan) islemler
# --------------------------------------------------------------------------

class RecurringCreateView(LoginRequiredMixin, CreateView):
    """Yeni kural: "her ayin 5'inde maas" gibi."""

    form_class = RecurringTransactionForm
    template_name = 'finance/recurring_form.html'

    def get_budget(self):
        if not hasattr(self, 'budget'):
            self.budget = get_user_budget(self.request.user, self.kwargs['budget_id'])
        return self.budget

    def get_initial(self):
        # Yeni kuralda "ayin kacinda" kutusu bugunun gunuyle dolu gelsin.
        bugun = timezone.localdate()
        initial = super().get_initial()
        initial['start_date'] = bugun
        initial['day_of_month'] = bugun.day
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['budget'] = self.get_budget()
        return kwargs

    def form_valid(self, form):
        form.instance.budget = self.get_budget()
        form.instance.created_by = self.request.user
        messages.success(self.request, 'Otomatik işlem eklendi.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('budget_detail', args=[self.kwargs['budget_id']])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['budget'] = self.get_budget()
        return context


class RecurringUpdateView(LoginRequiredMixin, UpdateView):
    form_class = RecurringTransactionForm
    template_name = 'finance/recurring_form.html'

    def get_object(self, queryset=None):
        return get_editable_recurring(self.request.user, self.kwargs['recurring_id'])

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['budget'] = self.object.budget
        return kwargs

    def form_valid(self, form):
        # Formdaki kutucuk da kurali yeniden baslatabiliyor.
        # Durdur/baslat dugmesiyle ayni davranis: duraklatilan aylar
        # geriye donuk islenmesin diye bugunu isaretliyoruz.
        # changed_data = formda GERCEKTEN degisen alanlarin listesi.
        if 'is_active' in form.changed_data and form.instance.is_active:
            form.instance.resumed_on = timezone.localdate()

        messages.success(self.request, 'Otomatik işlem güncellendi.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('budget_detail', args=[self.object.budget_id])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['budget'] = self.object.budget
        return context


class RecurringDeleteView(LoginRequiredMixin, DeleteView):
    template_name = 'finance/recurring_confirm_delete.html'
    context_object_name = 'recurring'

    def get_object(self, queryset=None):
        return get_editable_recurring(self.request.user, self.kwargs['recurring_id'])

    def form_valid(self, form):
        messages.success(self.request, 'Otomatik işlem silindi.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('budget_detail', args=[self.object.budget_id])


class RecurringToggleView(LoginRequiredMixin, View):
    """Kurali duraklatir ya da tekrar baslatir.

    Sadece POST: durum degistiren bir islem oldugu icin GET ile calismaz.
    """

    def post(self, request, recurring_id):
        recurring = get_editable_recurring(request.user, recurring_id)
        recurring.is_active = not recurring.is_active

        if recurring.is_active:
            # Yeniden baslatiyoruz: bugunu isaretle ki duraklatilan aylar
            # geriye donuk islenmesin.
            recurring.resumed_on = timezone.localdate()
            recurring.save(update_fields=['is_active', 'resumed_on'])
            messages.success(request, 'Otomatik işlem yeniden başlatıldı.')
        else:
            recurring.save(update_fields=['is_active'])
            messages.success(request, 'Otomatik işlem durduruldu.')

        return redirect('budget_detail', recurring.budget_id)


# --------------------------------------------------------------------------
# Birikim hedefleri
# --------------------------------------------------------------------------

class BudgetScopedMixin(LoginRequiredMixin):
    """Adresteki budget_id'yi bir kez bulup hatirlayan ortak parca.

    Uyelik kontrolunu get_user_budget yapiyor: uye degilsen 404.
    """

    def get_budget(self):
        if not hasattr(self, 'budget'):
            self.budget = get_user_budget(self.request.user, self.kwargs['budget_id'])
        return self.budget

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['budget'] = self.get_budget()
        return context

    def get_success_url(self):
        return reverse('savings_list', args=[self.kwargs['budget_id']])


class SavingsGoalListView(BudgetScopedMixin, ListView):
    """Bir butcenin birikim hedefleri."""

    template_name = 'finance/savings_list.html'
    context_object_name = 'goals'

    def get_queryset(self):
        butce = self.get_budget()
        # Sayfa acilisinda aktarimlar islensin (zamanlanmis gorev yok).
        process_savings(budgets=[butce])

        goals = butce.savings_goals.select_related('created_by')
        for goal in goals:
            goal.editable = goal.can_edit(self.request.user)
        return goals

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        goals = context['goals']
        context['total_saved'] = sum(g.total_saved() for g in goals)
        # Tamamlananlar listede ayri bir baslik altinda gorunsun.
        context['active_goals'] = [g for g in goals if not g.is_completed()]
        context['completed_goals'] = [g for g in goals if g.is_completed()]
        return context


class SavingsGoalCreateView(BudgetScopedMixin, CreateView):
    form_class = SavingsGoalForm
    template_name = 'finance/savings_form.html'

    def get_initial(self):
        bugun = timezone.localdate()
        initial = super().get_initial()
        initial['start_date'] = bugun
        initial['day_of_month'] = bugun.day
        return initial

    def form_valid(self, form):
        form.instance.budget = self.get_budget()
        form.instance.created_by = self.request.user
        messages.success(self.request, 'Birikim hedefi eklendi.')
        return super().form_valid(form)


class SavingsGoalUpdateView(LoginRequiredMixin, UpdateView):
    form_class = SavingsGoalForm
    template_name = 'finance/savings_form.html'

    def get_object(self, queryset=None):
        return get_editable_goal(self.request.user, self.kwargs['goal_id'])

    def form_valid(self, form):
        # Formdaki kutucuk da hedefi yeniden baslatabiliyor; durdur/baslat
        # dugmesiyle ayni davranis. changed_data = gercekten degisen alanlar.
        if 'is_active' in form.changed_data and form.instance.is_active:
            form.instance.resumed_on = timezone.localdate()

        messages.success(self.request, 'Birikim hedefi güncellendi.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('savings_list', args=[self.object.budget_id])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['budget'] = self.object.budget
        return context


class SavingsGoalDeleteView(LoginRequiredMixin, DeleteView):
    template_name = 'finance/savings_confirm_delete.html'
    context_object_name = 'goal'

    def get_object(self, queryset=None):
        return get_editable_goal(self.request.user, self.kwargs['goal_id'])

    def form_valid(self, form):
        messages.success(self.request, 'Birikim hedefi silindi.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('savings_list', args=[self.object.budget_id])


class SavingsGoalToggleView(LoginRequiredMixin, View):
    """Hedefi duraklatir ya da tekrar baslatir. Sadece POST."""

    def post(self, request, goal_id):
        goal = get_editable_goal(request.user, goal_id)
        goal.is_active = not goal.is_active

        if goal.is_active:
            # Duraklatilan aylar geriye donuk aktarilmasin.
            goal.resumed_on = timezone.localdate()
            goal.save(update_fields=['is_active', 'resumed_on'])
            messages.success(request, 'Birikim hedefi yeniden başlatıldı.')
        else:
            goal.save(update_fields=['is_active'])
            messages.success(request, 'Birikim hedefi durduruldu.')

        return redirect('savings_list', goal.budget_id)


class SavingsDepositCreateView(LoginRequiredMixin, CreateView):
    """Hedefe elle para ekleme."""

    form_class = SavingsDepositForm
    template_name = 'finance/savings_deposit_form.html'

    def get_goal(self):
        if not hasattr(self, 'goal'):
            # Para eklemek icin butce UYESI olmak yeterli; hedefi
            # degistirmiyoruz, sadece ustune ekliyoruz.
            self.goal = get_object_or_404(
                SavingsGoal.objects.select_related('budget'),
                pk=self.kwargs['goal_id'],
                budget__members=self.request.user,
            )
        return self.goal

    def get_initial(self):
        bugun = timezone.localdate()
        initial = super().get_initial()
        initial['date'] = bugun
        return initial

    def form_valid(self, form):
        form.instance.goal = self.get_goal()
        form.instance.created_by = self.request.user
        form.instance.is_automatic = False
        messages.success(self.request, 'Birikime eklendi.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('savings_list', args=[self.get_goal().budget_id])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['goal'] = self.get_goal()
        context['budget'] = self.get_goal().budget
        return context


class SavingsWithdrawView(LoginRequiredMixin, FormView):
    """Birikimden para cekme.

    Tek bir modele denk gelmedigi icin FormView; kaydetme isini
    savings.withdraw() yapiyor (atomic).
    """

    form_class = SavingsWithdrawForm
    template_name = 'finance/savings_withdraw_form.html'

    def get_goal(self):
        if not hasattr(self, 'goal'):
            self.goal = get_object_or_404(
                SavingsGoal.objects.select_related('budget'),
                pk=self.kwargs['goal_id'],
                budget__members=self.request.user,
            )
        return self.goal

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['goal'] = self.get_goal()
        return kwargs

    def get_initial(self):
        initial = super().get_initial()
        initial['date'] = timezone.localdate()
        return initial

    def form_valid(self, form):
        withdraw(
            goal=self.get_goal(),
            user=self.request.user,
            amount=form.cleaned_data['amount'],
            category=form.cleaned_data['category'],
            date=form.cleaned_data['date'],
            description=form.cleaned_data['description'] or None,
        )
        messages.success(self.request, 'Birikimden para çekildi.')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('savings_list', args=[self.get_goal().budget_id])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['goal'] = self.get_goal()
        context['budget'] = self.get_goal().budget
        return context


@login_required
def category_create(request, budget_id):
    """Kullanici kendi kategorisini ekler (orn. "Kredi kartı")."""
    budget = get_user_budget(request.user, budget_id)
    if request.method == 'POST':
        form = CategoryForm(request.POST, budget=budget)
        if form.is_valid():
            category = form.save(commit=False)
            category.budget = budget
            category.save()
            messages.success(request, f'"{category.name}" kategorisi eklendi.')
            return redirect('transaction_create', budget.id)
    else:
        form = CategoryForm(budget=budget)
    return render(request, 'finance/category_form.html',
                  {'form': form, 'budget': budget})


@login_required
def budget_create(request):
    if request.method == 'POST':
        form = BudgetForm(request.POST)
        if form.is_valid():
            budget = form.save(commit=False)
            budget.owner = request.user
            budget.kind = Budget.Kind.HOUSEHOLD
            with atomic():
                budget.save()
                Membership.objects.create(
                    user=request.user,
                    budget=budget,
                    role=Membership.Role.OWNER,
                )
            messages.success(request, 'Ev bütçesi oluşturuldu. Davet kodunu paylaşarak başkalarını ekleyebilirsin.')
            return redirect('budget_detail', budget.id)
    else:
        form = BudgetForm()
    return render(request, 'finance/budget_form.html', {'form': form})


@login_required
def budget_join(request):
    if request.method == 'POST':
        form = JoinBudgetForm(request.POST)
        if form.is_valid():
            # Form kodu degil, kodun isaret ettigi butceyi dondurdu.
            budget = form.cleaned_data['invite_code']
            # defaults icindekiler sadece YENI kayit olustururken yazilir.
            # Ustteki ikisi arama olcutu: "bu kisi bu butcede var mi?"
            membership, created = Membership.objects.get_or_create(
                user=request.user,
                budget=budget,
                defaults={'role': Membership.Role.MEMBER},
            )
            if created:
                messages.success(request, 'Bütçeye katıldın.')
            else:
                messages.info(request, 'Bu bütçeye zaten üyesin.')
            return redirect('budget_detail', budget.id)
    else:
        form = JoinBudgetForm()
    return render(request, 'finance/budget_join.html', {'form': form})


@login_required
def budget_leave(request, budget_id):
    budget = get_user_budget(request.user, budget_id)
    if budget.is_owner(request.user):
        raise PermissionDenied
    if request.method == 'POST':
        Membership.objects.filter(user=request.user, budget=budget).delete()
        messages.success(request, 'Ev bütçesinden ayrıldın.')
        return redirect('dashboard')
    return redirect('budget_detail', budget_id)


@login_required
def budget_remove(request, budget_id, user_id):
    budget = get_user_budget(request.user, budget_id)
    if not budget.is_owner(request.user):
        raise PermissionDenied
    if request.user.id == user_id:
        raise PermissionDenied
    if request.method == 'POST':
        Membership.objects.filter(user_id=user_id, budget=budget).delete()
        messages.success(request, "Üye bütçeden çıkarıldı.")
    return redirect('budget_detail', budget_id)
