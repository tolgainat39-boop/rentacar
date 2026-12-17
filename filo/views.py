from django import forms
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from .models import Arac, Rezervasyon


class Talep(forms.ModelForm):
    class Meta:
        model = Rezervasyon
        fields = ["arac", "baslangic", "bitis", "isim", "telefon"]
        widgets = {key: forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
                   for key in ["baslangic", "bitis"]}


def home(request):
    cars = Arac.objects.filter(aktif=True).order_by("fiyat")
    form = Talep(request.POST if request.method == "POST" else None)
    form.fields["arac"].queryset = cars
    for key in ("baslangic", "bitis"):
        form.fields[key].widget.attrs["min"] = timezone.localdate().isoformat()
    if request.method == "POST":
        with transaction.atomic():
            if form.is_valid():
                item = form.save(commit=False)
                item.toplam = (item.bitis - item.baslangic).days * item.arac.fiyat
                item.save()
                request.session["receipt"] = f"{item.arac} için rezervasyonunuz kaydedildi. Toplam {item.toplam} ₺"
                return redirect("/")
    return render(request, "home.html", {"cars": cars, "form": form,
                                         "receipt": request.session.pop("receipt", None)})
