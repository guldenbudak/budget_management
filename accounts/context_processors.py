from django.utils import timezone


def tema(request):
    bugun = timezone.localdate()

    if bugun.month == 12 or bugun.month == 1:
        return {'tema': 'yeni_yil'}

    return {'tema': ''}