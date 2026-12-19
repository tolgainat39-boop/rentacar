from datetime import date, timedelta
from django import template
from django.db.models import Count, Sum, Q
from django.utils import timezone
from filo.models import Arac, Rezervasyon, Hesap, SiteAyari, discounted_price

register = template.Library()


@register.simple_tag
def operations(request):
    user = request.user
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get("gun", ""))
        if day.year not in range(2000, 2101):
            day = today
    except ValueError:
        day = today
    data = dict(day=day, today=today, prev=day-timedelta(days=1), next=day+timedelta(days=1))
    cars = Arac.objects.filter(aktif=True)
    if user.has_perm("filo.view_arac"):
        data.update(active=cars.count(), service=Arac.objects.filter(
            bakim__lte=today+timedelta(days=14)).order_by("bakim")[:8])
    if not user.has_perm("filo.view_rezervasyon"):
        return data
    orders = Rezervasyon.objects.select_related("arac").defer("dekont")
    counts = dict(orders.values_list("durum").annotate(n=Count("pk")))
    data["cards"] = [(key, "Ödeme bekliyor" if key == "odeme" else title, counts.get(key, 0)) for key, title in
                     Rezervasyon._meta.get_field("durum").choices if key != "iptal"]
    if user.has_perm("filo.change_rezervasyon"):
        data["bank_ready"] = Hesap.objects.filter(aktif=True).exists()
    data["latest"] = orders.order_by("-pk")[:8]
    data["events"] = orders.filter(durum__in=["onay", "kirada"]).filter(
        Q(baslangic=day) | Q(bitis=day)).order_by("baslangic", "pk")
    data["late"] = orders.filter(durum="kirada", bitis__lt=today).order_by("bitis")
    if user.has_perm("filo.view_arac"):
        data["free"] = cars.order_by("model")
    if user.has_perm("filo.finance"):
        paid = orders.filter(durum__in=["onay", "kirada", "iade"],
                             baslangic__month=day.month, baslangic__year=day.year)
        data.update(paid.aggregate(rent=Sum("toplam", default=0), deposits=Sum("depozito", default=0)))
    return data


@register.simple_tag
def site_options():
    return SiteAyari.objects.get(pk=1)


@register.simple_tag
def monthly_offer(daily, rate):
    gross = daily * 30
    return {"gross": gross, "net": discounted_price(gross, rate)}
