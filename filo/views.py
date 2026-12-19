import json
from pathlib import Path
from io import BytesIO

from PIL import Image, ImageOps
from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.core import signing
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache

from django.views.decorators.debug import sensitive_post_parameters
from . import tracking
from .driver import encrypt_driver
from .models import Arac, Hesap, Rezervasyon, SiteAyari, discounted_price


ADRESLER = json.loads(Path(__file__).with_name("data").joinpath("adres.json").read_text(encoding="utf-8"))


def adresler(request):
    return JsonResponse(ADRESLER.get(request.GET.get("il"), {}))


class Secim(forms.ModelForm):
    class Meta:
        model = Rezervasyon
        fields = ["arac", "vites", "baslangic", "bitis"]
        labels = {"baslangic": "Alış tarihi", "bitis": "İade tarihi"}
        widgets = {key: forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
                   for key in ["baslangic", "bitis"]}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["arac"].queryset = Arac.objects.filter(aktif=True).order_by("fiyat")
        self.fields["arac"].empty_label = "Araç seçin"
        self.fields["vites"].required = True
        self.fields["vites"].choices = [("", "Vites seçin"), *Rezervasyon._meta.get_field("vites").choices]
        for key in ("baslangic", "bitis"):
            self.fields[key].widget.attrs["min"] = timezone.localdate().isoformat()


class Kisi(forms.ModelForm):
    dogum = forms.DateField(label="Doğum tarihi", widget=forms.DateInput(
        format="%Y-%m-%d", attrs={"type":"date", "autocomplete":"bday"}))
    ehliyet_seri = forms.RegexField(label="Ehliyet seri no", regex=r"^[A-Za-z0-9]+$",
        max_length=12, error_messages={"invalid": "Yalnızca harf ve rakam girin."})
    ehliyet_sira = forms.RegexField(label="Ehliyet sıra no", regex=r"^[0-9]+$",
        max_length=16, widget=forms.TextInput(attrs={"inputmode":"numeric"}),
        error_messages={"invalid": "Sıra numarasını rakamlarla girin."})

    il = forms.ChoiceField(label="İl")
    ilce = forms.ChoiceField(label="İlçe")
    mahalle = forms.ChoiceField(label="Mahalle")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["adres"].widget.attrs["placeholder"] = "Sokak, bina ve daire no"
        districts = ADRESLER.get(self["il"].value(), {})
        areas = districts.get(self["ilce"].value(), [])
        for key, names in (("il", ADRESLER), ("ilce", districts), ("mahalle", areas)):
            field = self.fields[key]
            field.choices = [("", field.label + " seçin")] + [(n, n) for n in names]

    def clean_adres(self):
        values = self.cleaned_data
        return ", ".join(values[k] for k in ("il", "ilce", "mahalle", "adres") if k in values)


    def clean_dogum(self):
        birth = self.cleaned_data["dogum"]
        if birth >= timezone.localdate():
            raise forms.ValidationError("Geçerli bir doğum tarihi girin.")
        return birth


    class Meta:
        model = Rezervasyon
        fields = ["isim", "telefon", "dogum", "ehliyet_seri", "ehliyet_sira", "il", "ilce", "mahalle", "adres"]
        labels = {"adres": "Açık adres", "telefon": "WhatsApp numarası"}
        widgets = {"telefon": forms.TextInput(attrs={"placeholder": "05551234567"})}


def rental_price(item):
    days = (item.bitis - item.baslangic).days
    rate = SiteAyari.objects.get(pk=1).aylik_indirim if days >= 30 else 0
    gross = days * item.arac.fiyat
    item.toplam = discounted_price(gross, rate)
    item.indirim = gross - item.toplam
    item.depozito = item.arac.depozito
    return [item.arac.fiyat, item.depozito, rate]


@never_cache
def home(request):
    form = Secim(request.POST if request.method == "POST" else None,
                 initial=request.session.get("secim"))
    if form.is_valid():
        request.session.pop("last_booking", None)
        request.session["secim"] = {k: request.POST[k] for k in form.fields}
        request.session["fiyat"] = rental_price(form.instance)
        return redirect("kisi")
    return render(request, "home.html", {"cars": form.fields["arac"].queryset, "form": form,
                                         "receipt": request.session.pop("receipt", None)})


@sensitive_post_parameters()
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
        if request.session.get("fiyat") != rental_price(item):
            request.session["receipt"] = "Fiyat değişti. Lütfen yeniden seçim yapın."
            return redirect("/")
        form = Kisi(request.POST if request.method == "POST" else None, instance=item)
        if form.is_valid():
            item.surucu_verisi = encrypt_driver(form.cleaned_data)
            form.save()
            del request.session["secim"]
            request.session["last_booking"] = item.pk
            return redirect("confirmation")
    return render(request, "detail.html", {"item": item, "form": form})


@never_cache
def confirmation(request):
    item = Rezervasyon.objects.filter(pk=request.session.get("last_booking")).first()
    if not item:
        return redirect("/")
    name = item.isim.split()[0]
    first_name = name[0].replace("i", "İ").upper() + name[1:]
    return render(request, "confirmation.html", {"first_name": first_name, "reference": item.referans})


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


def payment_revision(item, account, copy, options):
    car = item.arac
    trip = getattr(item, "teslimat", None)
    values = [
        item.referans, item.customer_state, item.adim_surum, item.isim, item.telefon[-4:],
        item.baslangic, item.bitis, item.vites, item.teslim_plaka, item.payment_blocked(),
        item.indirim, item.ozel_indirim, item.toplam, item.depozito,
        car.pk, car.model, car.yil, car.kasa, car.fotograf.name,
        (account.pk, account.alici, account.iban) if account else None,
        (trip.pk, trip.started, trip.route.get("clock")) if trip else None,
        [field.value_from_object(copy) for field in copy._meta.fields] if copy else None,
        options.whatsapp_aktif, options.numara, options.karsilama,
    ]
    return salted_hmac("payment-screen", json.dumps(values, default=str), algorithm="sha256").hexdigest()


@never_cache
def payment(request, token):
    try:
        payload = signing.loads(token, salt="mrt-payment", max_age=48*3600)
        summary = isinstance(payload, dict)
        if summary:
            pk, version = payload["summary"], payload["version"]
        else:
            pk, version = (payload, 0) if isinstance(payload, int) else payload
    except signing.BadSignature:
        raise Http404
    item = get_object_or_404(Rezervasyon.objects.select_related("arac", "teslimat").defer("dekont", "surucu_verisi").exclude(durum="iptal"), pk=pk, link_surum=version)
    if request.GET.get("tracking") == "1":
        state = tracking.status(item)
        return JsonResponse({"state": item.customer_state, "revision": state.get("revision")})
    account = Hesap.objects.filter(aktif=True).first() if not summary and item.durum in ("bekliyor", "odeme") else None
    copy = tracking.RotaMetni.objects.get(pk=1) if item.durum == "kirada" and hasattr(item, "teslimat") else None
    options = SiteAyari.objects.get(pk=1)
    revision = payment_revision(item, account, copy, options)
    if request.method == "GET" and request.headers.get("X-Payment-Version") == revision:
        return HttpResponse(status=204)
    if request.GET.get("rota") == "1":
        simulation = tracking.status(item)
        if not simulation.get("route"):
            return redirect("payment", token=token)
        return render(request, "journey.html", {"simulation": simulation, "payment": True,
                      "item": item, "copy": copy, "revision": revision, "options": options})
    form = None
    # Previously issued 48-hour links can still belong to pending requests.
    payable = ("bekliyor", "odeme") if version == 0 else ("odeme",)
    if not summary and item.durum in payable and account and not item.payment_blocked():
        form = Dekont(request.POST, request.FILES) if request.method == "POST" else Dekont()
        if form.is_valid():
            Rezervasyon.objects.filter(pk=pk, durum=item.durum, link_surum=version, adim_surum=item.adim_surum).update(
                durum="dekont", dekont=form.cleaned_data["belge"], yuklendi=timezone.now())
            return redirect("payment", token=token)
    return render(request, "detail.html", {
        "payment": True, "item": item, "route_text": copy, "revision": revision,
        "account": account, "form": form, "summary": summary, "options": options,
    })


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
        if "arsiv" in request.GET:
            from .models import DekontArsivi
            key = request.GET["arsiv"]
            if not key.isascii() or not key.isdigit() or len(key) > 18:
                raise Http404
            archived = get_object_or_404(DekontArsivi, reservation_id=pk, pk=key)
            return HttpResponse(archived.dekont, content_type="image/jpeg")
        item = get_object_or_404(Rezervasyon, pk=pk, dekont__isnull=False)
        return HttpResponse(item.dekont, content_type="image/jpeg")
    return JsonResponse({"count": Rezervasyon.objects.filter(durum="dekont").count()})
