from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from .models import Budget, RecurringTransaction, SavingsGoal, Transaction


def get_user_budget(user, budget_id):
    """kullanıcının üyesi olduğu bütçeyi döner değilse 404."""
    return get_object_or_404(Budget, pk=budget_id, members=user)


def get_editable_transaction(user, transaction_id):
    """Kullanicinin duzenleyebilecegi islemi doner.

    Uyesi olmadigi butcedeki islem icin 404, uye ama yetkisi yoksa 403 verir.
    select_related('budget') sayesinde can_edit icindeki butce erisimi
    ayri bir sorgu atmaz.
    """
    transaction = get_object_or_404(
        Transaction.objects.select_related('budget'),
        pk=transaction_id,
        budget__members=user,
    )
    if not transaction.can_edit(user):
        raise PermissionDenied
    return transaction


def get_editable_recurring(user, recurring_id):
    """Kullanicinin duzenleyebilecegi otomatik islem kuralini doner.

    get_editable_transaction ile ayni mantik: uyesi olmadigi butcenin
    kurali icin 404, uye ama yetkisi yoksa 403.
    """
    recurring = get_object_or_404(
        RecurringTransaction.objects.select_related('budget'),
        pk=recurring_id,
        budget__members=user,
    )
    if not recurring.can_edit(user):
        raise PermissionDenied
    return recurring


def get_editable_goal(user, goal_id):
    """Kullanicinin duzenleyebilecegi birikim hedefini doner.

    get_editable_transaction ile ayni mantik: uyesi olmadigi butcenin
    hedefi icin 404, uye ama yetkisi yoksa 403.
    """
    goal = get_object_or_404(
        SavingsGoal.objects.select_related('budget'),
        pk=goal_id,
        budget__members=user,
    )
    if not goal.can_edit(user):
        raise PermissionDenied
    return goal
