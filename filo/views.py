from io import BytesIO

from PIL import Image, ImageOps
from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.core import signing
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from .models import Arac, Hesap, Rezervasyon


class Secim(forms.ModelForm):
    class Meta:
        model = Rezervasyon
        fields = ["arac", "baslangic", "bitis", "adres"]
        labels = {"adres": "Teslimat adresi", "baslangic": "Alış tarihi", "bitis": "İade tarihi"}
        widgets = {key: forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
                   for key in ["baslangic", "bitis"]}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["arac"].queryset = Arac.objects.filter(aktif=True).order_by("fiyat")
        self.fields["arac"].empty_label = "Araç seçin"
        self.fields["adres"].widget.attrs["placeholder"] = "İl, ilçe ve açık adres"
        for key in ("baslangic", "bitis"):
            self.fields[key].widget.attrs["min"] = timezone.localdate().isoformat()


class Kisi(forms.ModelForm):
    class Meta:
        model = Rezervasyon
        fields = ["isim", "telefon"]
        labels = {"telefon": "WhatsApp numarası"}
        widgets = {"telefon": forms.TextInput(attrs={"placeholder": "05551234567"})}


@never_cache
def home(request):
    form = Secim(request.POST if request.method == "POST" else None,
                 initial=request.session.get("secim"))
    if form.is_valid():
        car = form.instance.arac
        request.session["secim"] = {k: request.POST[k] for k in form.fields}
        request.session["fiyat"] = [car.fiyat, car.depozito]
        return redirect("kisi")
    return render(request, "home.html", {"cars": form.fields["arac"].queryset, "form": form,
                                         "receipt": request.session.pop("receipt", None)})


@never_cache
def kisi(request):
    if "secim" not in request.session:
        return redirect("/")
    with transaction.atomic():
        selection = Secim(request.session["secim"])
        if not selection.is_valid():
            return render(request, "home.html", {"cars": selection.fields["arac"].queryset,
                                                  "form": selection})
        item = selection.instance
        car = item.arac
        if request.session["fiyat"] != [car.fiyat, car.depozito]:
            request.session["receipt"] = "Fiyat değişti. Lütfen yeniden seçim yapın."
            return redirect("/")
        item.toplam = (item.bitis - item.baslangic).days * car.fiyat
        item.depozito = car.depozito
        form = Kisi(request.POST if request.method == "POST" else None, instance=item)
        if form.is_valid():
            form.save()
            del request.session["secim"]
            request.session["receipt"] = f"MRT-{item.pk} · Onay bekliyor. Çağrı merkezimiz ödeme bağlantınızı WhatsApp üzerinden gönderecek."
            return redirect("/")
    return render(request, "detail.html", {"item": item, "form": form})


class Dekont(forms.Form):
    belge = forms.FileField(label="Dekont (JPEG veya PNG, en fazla 5 MB)")

    def clean_belge(self):
        file = self.cleaned_data["belge"]
        if file.size > 5 * 1024**2:
            raise forms.ValidationError("Dosya 5 MB sınırını aşıyor.")
        try:
            with Image.open(file, formats=["JPEG", "PNG"]) as image:
                if image.width * image.height > 16000000:
                    raise forms.ValidationError("En fazla 16 megapiksel yükleyin.")
                output = BytesIO()
                ImageOps.exif_transpose(image).convert("RGB").save(output, "JPEG", quality=92)
                return output.getvalue()
        except (OSError, ValueError, Image.DecompressionBombError):
            raise forms.ValidationError("Geçerli bir JPEG veya PNG yükleyin.")


@never_cache
def payment(request, token):
    try:
        pk = signing.loads(token, salt="mrt-payment", max_age=48*3600)
    except signing.BadSignature:
        raise Http404
    item = get_object_or_404(Rezervasyon.objects.exclude(durum="iptal"), pk=pk)
    account = Hesap.objects.filter(aktif=True).first()
    form = None
    if item.durum == "bekliyor" and account:
        form = Dekont(request.POST, request.FILES) if request.method == "POST" else Dekont()
        if form.is_valid():
            Rezervasyon.objects.filter(pk=pk, durum="bekliyor").update(
                durum="dekont", dekont=form.cleaned_data["belge"], yuklendi=timezone.now())
            return redirect("payment", token=token)
    return render(request, "detail.html", {"payment": True, "item": item,
                                           "account": account, "form": form})


def photo(request, pk):
    car = get_object_or_404(Arac, pk=pk)
    if not car.fotograf:
        raise Http404
    return FileResponse(car.fotograf.open())


@never_cache
@staff_member_required
def receipts(request, pk=None):
    if not request.user.has_perms(["filo.view_rezervasyon", "filo.finance"]):
        raise Http404
    if pk:
        item = get_object_or_404(Rezervasyon, pk=pk, dekont__isnull=False)
        return HttpResponse(item.dekont, content_type="image/jpeg")
    return JsonResponse({"count": Rezervasyon.objects.filter(durum="dekont").count()})
