import csv
from django.db import transaction
from django.http import HttpResponse, HttpResponseRedirect, HttpResponseForbidden
from django.utils import timezone
from urllib.parse import urlencode

from django.contrib import admin, messages
from django.core import signing
from django.urls import reverse
from django.template.response import TemplateResponse
from django.utils.html import format_html

from . import tracking
from .driver import decrypt_driver
from .models import Arac, Hesap, Rezervasyon, Mesaj, SiteAyari, discounted_price

admin.site.site_header = "EYP Motors • Operasyon"
admin.site.site_title = "EYP Motors"


@admin.register(Hesap)
class HesapAdmin(admin.ModelAdmin):
    list_display = ("alici", "aktif")


@admin.register(Arac)
class AracAdmin(admin.ModelAdmin):
    fieldsets = (
        ("Araç", {"fields": ("model", "detay", "fotograf", "aktif")}),
        ("Fiyatlandırma", {"fields": ("fiyat", "depozito")}),
        ("Kartta gösterilecek koşullar", {"fields": ("kasko", "sinirsiz_km", "min_yas")}),
        ("Özellikler", {"fields": ("yil", "kasa", "motor", "koltuk", "bagaj", "donanim")}),
        ("Filo ve bakım", {"fields": ("plaka", "kilometre", "bakim", "ornek")}),
    )
    list_display = ("model", "plaka", "kilometre", "bakim", "fiyat", "depozito", "aktif")
    search_fields = ("model", "plaka", "detay")
    list_filter = ("aktif", "ornek", "kasa", "yil", "bakim")
    list_editable = ("fiyat", "depozito", "aktif")
    actions = ["etkinlestir", "pasife_al"]

    @admin.action(description="Seçilen araçları etkinleştir", permissions=["change"])
    def etkinlestir(self, request, queryset):
        return self.set_active(request, queryset, True)

    @admin.action(description="Seçilen araçları pasife al", permissions=["change"])
    def pasife_al(self, request, queryset):
        return self.set_active(request, queryset, False)

    def set_active(self, request, queryset, active):
        targets = queryset.filter(aktif=not active)
        if request.POST.get("confirm") != "yes":
            items = list(targets.only("pk", "ornek"))
            if not items:
                self.message_user(request, "Seçilen araçlar zaten bu durumda.", messages.INFO)
                return
            return TemplateResponse(request, "admin/filo/arac/confirm.html", {
                **self.admin_site.each_context(request),
                "title": "Araçları etkinleştir" if active else "Araçları pasife al",
                "items": items,
                "active": active,
                "examples": sum(item.ornek for item in items),
                "action": "etkinlestir" if active else "pasife_al",
            })
        with transaction.atomic():
            cars = list(targets.select_for_update())
            count = targets.filter(pk__in=[car.pk for car in cars]).update(aktif=active)
            status = "etkinleştirildi" if active else "pasife alındı"
            for car in cars:
                self.log_change(request, car, f"Toplu işlemle {status}.")
        self.message_user(request, f"{count} araç {status}.")


@admin.register(Rezervasyon)
class RezervasyonAdmin(admin.ModelAdmin):
    list_display = ("customer", "operation", "arac", "baslangic", "bitis", "tutar", "durum", "belge")
    list_filter = ("durum", "vites", "arac", "baslangic", "bitis")
    ordering = ("-pk",)
    list_per_page = 25

    @admin.display(description="Rezervasyon / Müşteri", ordering="id")
    def customer(self, item):
        return format_html("{} · {}<br>{}", item.referans, item.isim, item.telefon)

    @admin.display(description="İşlem")
    def operation(self, item):
        label = {"bekliyor": "Ödeme bağlantısı oluştur", "odeme": "Ödeme bağlantısı",
                 "dekont": "Dekont durumu"}.get(item.durum, "Detay")
        return format_html('<a class="eyp-action" href="{}">{}</a>',
                           reverse("admin:filo_rezervasyon_change", args=[item.pk]), label)

    search_fields = ("isim", "telefon", "adres", "teslim_plaka", "arac__plaka", "arac__model", "=id")
    readonly_fields = fields = ("isim", "telefon", "adres", "arac", "vites", "teslim_plaka", "baslangic", "bitis",
                                "indirim", "ozel_indirim", "toplam", "depozito", "tutar", "durum", "yuklendi", "belge")
    actions = ["on_onay", "onayla", "iptal", "reddet", "teslim", "iade", "rapor"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("arac").defer("dekont")

    def has_add_permission(self, request):
        return False

    def has_finance_permission(self, request):
        return request.user.has_perms(["filo.finance", "filo.view_rezervasyon"])

    def has_dispatch_permission(self, request):
        return request.user.has_perms(["filo.dispatch", "filo.view_rezervasyon"])

    def get_list_display(self, request):
        return self.list_display if self.has_finance_permission(request) else self.list_display[:-1]

    def get_fields(self, request, obj=None):
        return self.fields if self.has_finance_permission(request) else self.fields[:-1]

    def get_fieldsets(self, request, obj=None):
        payment = ["indirim", "ozel_indirim", "toplam", "depozito", "tutar"]
        if self.has_finance_permission(request):
            payment.extend(["yuklendi", "belge"])
        return [
            ("Müşteri", {"fields": ("isim", "telefon", "adres")}),
            ("Kiralama", {"fields": ("arac", "vites", "teslim_plaka", "baslangic", "bitis")}),
            ("Ödeme", {"fields": payment}),
        ]

    @transaction.atomic
    def apply_discount(self, request, pk):
        item = Rezervasyon.objects.select_for_update().get(pk=pk)
        if not self.has_finance_permission(request) or item.durum not in ("bekliyor", "odeme"):
            return HttpResponseForbidden()
        raw = request.POST.get("amount", "").strip()
        unit = request.POST.get("unit")
        base = item.toplam + item.ozel_indirim
        limit = 100 if unit == "percent" else base
        if unit not in ("percent", "tl") or not raw.isdecimal() or len(raw) > 15 or int(raw) > limit:
            self.message_user(request, f"0 ile {limit} arasında tam sayı girin.", messages.ERROR)
        else:
            old = item.ozel_indirim
            item.toplam = discounted_price(base, int(raw)) if unit == "percent" else base - int(raw)
            item.ozel_indirim = base - item.toplam
            item.save(update_fields=["ozel_indirim", "toplam"])
            self.log_change(request, item, f"Özel indirim {old} → {item.ozel_indirim} TL")
            self.message_user(request, f"Yeni toplam {item.tutar} ₺. Açık ödeme sayfası yenilendiğinde güncellenir.")
        return HttpResponseRedirect(request.path)

    def undo_option(self, request, item):
        if not self.has_view_permission(request, item):
            return None
        state = item.durum
        if state == "iptal":
            target = item.iptal_oncesi or ("dekont" if item.yuklendi else "bekliyor")
            if target not in ("bekliyor", "odeme", "dekont", "onay"):
                return None
        else:
            target = {"odeme": "bekliyor", "dekont": "odeme", "onay": item.manuel_onay_oncesi or "dekont",
                      "kirada": "onay", "iade": "kirada"}.get(state)
        if not target:
            return None
        if state in ("kirada", "iade"):
            allowed = self.has_dispatch_permission(request)
        elif state in ("dekont", "onay") or target in ("dekont", "onay"):
            allowed = self.has_finance_permission(request)
        else:
            allowed = self.has_change_permission(request, item)
        if not allowed:
            return None
        return {"target": target, "label": dict(Rezervasyon._meta.get_field("durum").choices)[target],
                "key": f"{item.pk}:{state}:{item.adim_surum}"}

    @transaction.atomic
    def undo_step(self, request, pk):
        item = Rezervasyon.objects.select_for_update().get(pk=pk)
        option = self.undo_option(request, item)
        if not option or request.POST.get("undo") != option["key"]:
            return HttpResponseForbidden("İşlem yetkinizi kontrol edin ve sayfayı yenileyin.")
        previous = item.get_durum_display()
        if item.durum == "iade":
            if not item.teslim_plaka or Rezervasyon.objects.filter(
                    durum="kirada", teslim_plaka=item.teslim_plaka).exists():
                self.message_user(request, "Plaka eksik veya başka bir kiralamada kullanılıyor.", messages.ERROR)
                return HttpResponseRedirect(request.path)
        elif item.durum == "kirada":
            tracking.Teslimat.objects.filter(reservation=item).delete()
            item.teslim_plaka = ""
        elif item.durum == "dekont":
            if item.dekont is not None:
                item.arsiv.create(dekont=item.dekont, yuklendi=item.yuklendi, tutar=item.tutar)
            item.dekont = item.yuklendi = None
        elif item.durum == "odeme" or (item.durum == "iptal" and not item.iptal_oncesi):
            item.link_surum += 1
        if item.durum == "onay":
            item.manuel_onay_oncesi = ""
        item.iptal_oncesi = ""
        item.durum = option["target"]
        item.yolda = False
        item.adim_surum += 1
        item.save(update_fields=["durum", "manuel_onay_oncesi", "adim_surum", "link_surum", "iptal_oncesi",
                                 "teslim_plaka", "yolda", "dekont", "yuklendi"])
        self.log_change(request, item, f"Geri alındı · {previous} → {option['label']}")
        self.message_user(request, f"Rezervasyon geri alındı · {option['label']}")
        return HttpResponseRedirect(request.path)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        item = self.get_object(request, object_id)
        context = {"show_save": False, "show_save_and_continue": False}
        if item:
            if request.method == "POST" and "undo" in request.POST:
                return self.undo_step(request, item.pk)
            context["undo"] = self.undo_option(request, item)
            if self.has_finance_permission(request):
                context["archive"] = item.arsiv.defer("dekont").order_by("-pk")
        if item and self.has_finance_permission(request) and item.durum in ("bekliyor", "odeme"):
            if item.arac.aktif and item.bitis > timezone.localdate() and not item.yuklendi:
                context["manual_key"] = f"{item.pk}:{item.durum}:{item.adim_surum}:{item.tutar}"
                if request.method == "POST" and request.POST.get("step") == "manual":
                    if request.POST.get("verified") != context["manual_key"]:
                        return HttpResponseForbidden("Tutarı kontrol edin ve banka doğrulamasını işaretleyin.")
                    selected = Rezervasyon.objects.filter(
                        pk=item.pk, adim_surum=item.adim_surum, toplam=item.toplam,
                        depozito=item.depozito, dekont__isnull=True, yuklendi__isnull=True)
                    self.transition(request, selected, [item.durum], "onay", manual=True)
                    return HttpResponseRedirect(request.path)
            context["discount_base"] = item.toplam + item.ozel_indirim
            if request.method == "POST" and request.POST.get("step") == "discount":
                return self.apply_discount(request, item.pk)
        available = self.get_actions(request)
        steps = {"bekliyor": ["on_onay", "iptal"], "odeme": ["iptal"], "dekont": ["onayla", "reddet"],
                 "onay": ["teslim"], "kirada": ["iade"]}
        buttons = {key: available[key][2] for key in steps.get(item.durum, [])
                   if key in available} if item and self.has_view_permission(request, item) else {}
        if "iade" in buttons:
            if item.yolda:
                buttons["ulasti"] = "Müşteriye teslim edildi"
            else:
                buttons["yola_cikti"] = "Aracın yola çıktığını doğrula"
        if item and item.durum in ("bekliyor", "odeme", "onay") and self.has_finance_permission(request):
            if item.durum == "onay" or "iptal" not in buttons:
                context["reject_key"] = f"{item.pk}:{item.durum}:{item.adim_surum}"
                if request.method == "POST" and request.POST.get("reject") == context["reject_key"]:
                    self.transition(request, Rezervasyon.objects.filter(pk=item.pk, adim_surum=item.adim_surum),
                                    [item.durum], "iptal")
                    return HttpResponseRedirect(request.path)
        context["steps"] = buttons
        if "iade" in buttons and hasattr(item, "teslimat"):
            if request.method == "POST" and "clock" in request.POST:
                action = request.POST["clock"]
                with transaction.atomic():
                    trip = tracking.Teslimat.objects.select_for_update().filter(reservation=item).first()
                    if not trip:
                        return HttpResponseForbidden()
                    minutes = request.POST.get("minutes", "")
                    try:
                        tracking.adjust(trip, action, minutes)
                    except ValueError as error:
                        self.message_user(request, str(error), messages.ERROR)
                    else:
                        self.log_change(request, item, f"Simülasyon · {action} {minutes if action in ('add', 'subtract') else ''}")
                        self.message_user(request, "Simülasyon güncellendi.")
                return HttpResponseRedirect(request.path)
            context["trip"] = tracking.status(item)
            context["copy"] = tracking.RotaMetni.objects.get(pk=1)

        if "teslim" in buttons:
            context["delivery_error"] = self.delivery_error(item)
            context["default_origin"] = tracking.default_origin(item.adres)
            context["early"] = item.baslangic > timezone.localdate()
        if (item and item.surucu_verisi and item.durum in ("onay", "kirada")
                and self.has_view_permission(request, item) and request.user.has_perm("filo.kabis")):
            context["driver"] = decrypt_driver(item.surucu_verisi)
        can_share = item and (self.has_change_permission(request, item) or self.has_finance_permission(request)
                              or ("iade" in buttons or "teslim" in buttons))
        if can_share and item.durum in ("bekliyor", "odeme"):
            context["blocked"] = item.payment_blocked()
            context["ready"] = Hesap.objects.filter(aktif=True).exists()
            if context["blocked"] or not context["ready"]:
                buttons.pop("on_onay", None)
        if request.method == "POST":
            key = request.POST.get("step")
            if key not in buttons:
                return HttpResponseForbidden()
            if key in ("yola_cikti", "ulasti"):
                underway = key == "yola_cikti"
                with transaction.atomic():
                    changed = Rezervasyon.objects.filter(pk=item.pk, durum="kirada", yolda=not underway).update(yolda=underway)
                    if changed:
                        if not underway:
                            tracking.Teslimat.objects.filter(reservation=item).delete()
                        self.log_change(request, item, buttons[key])
                        self.message_user(request, "Müşteri ekranı güncellendi.")
            else:
                getattr(self, key)(request, self.get_queryset(request).filter(pk=item.pk))
            return HttpResponseRedirect(request.path)
        if can_share and item.durum != "iptal":
            payable = item.durum == "odeme" and context["ready"] and not context["blocked"]
            context["payment_open"] = payable
            payload = [item.pk, item.link_surum] if payable else {"summary": item.pk, "version": item.link_surum}
            token = signing.dumps(payload, salt="mrt-payment")
            url = request.build_absolute_uri(reverse("payment", args=[token]))
            if payable:
                text = Mesaj.objects.get(pk=1).render(item, url)
            else:
                status = {"bekliyor": "Rezervasyon talebiniz alınmıştır.",
                          "odeme": "Rezervasyon bilgileriniz aşağıdaki bağlantıdadır.",
                          "dekont": "Dekontunuz alındı. Ödemeniz inceleniyor.",
                          "onay": "Rezervasyonunuz onaylandı.",
                          "kirada": "Kiralamanız aktif.",
                          "iade": "Araç iadeniz kaydedildi."}[item.durum]
                text = (f"Merhaba {item.isim},\n\n{status}\n\nAraç: {item.arac}\n"
                        f"Rezervasyon: {item.referans}\n\nRezervasyon detaylarınız:\n{url}\n\nEYP Motors")
            context["wa_message"] = text
            context["link"] = url
            context["wa"] = "https://wa.me/90" + item.telefon[-10:] + "?" + urlencode({"text": text})
        return super().change_view(request, object_id, form_url, context)

    @admin.display(description="Dekont")
    def belge(self, item):
        if item.yuklendi:
            return format_html('<a href="/dekont/{}/" target="_blank" rel="noopener">Görüntüle</a>', item.pk)
        return "—"

    @staticmethod
    def delivery_error(item):
        if item.durum != "onay":
            return f"Durum “{item.get_durum_display()}”. Yalnızca onaylanmış rezervasyonlar teslim edilebilir."
        if timezone.localdate() >= item.bitis:
            return f"İade tarihi {item.bitis:%d.%m.%Y}. Teslim için iade tarihi bugünden sonra olmalı."
        if not item.arac.aktif:
            return "Araç pasif. Filo kaydını kontrol edin."
        return ""

    @transaction.atomic
    def transition(self, request, queryset, before, after, *, manual=False):
        count = 0
        if after != "kirada":
            queryset = queryset.filter(durum__in=before)
        for item in queryset.select_for_update():
            note = ""
            if after == "kirada":
                error = self.delivery_error(item)
                if not error and item.baslangic > timezone.localdate():
                    if request.POST.get("early") != str(item.pk):
                        error = f"Alış tarihi {item.baslangic:%d.%m.%Y}. Rezervasyon detayında erken teslimi onaylayın."
                    else:
                        note = f" · Erken teslim (planlanan alış {item.baslangic:%d.%m.%Y})"
                raw = request.POST.get("plaka", item.arac.plaka or "")
                plate = "".join(raw.upper().split()).replace("-", "")
                if not error:
                    if not plate.isalnum() or not 4 <= len(plate) <= 15:
                        error = "Rezervasyon detayında geçerli bir plaka girin."
                    elif Rezervasyon.objects.filter(teslim_plaka=plate, durum="kirada").exists():
                        error = f"{plate} hâlâ kirada. Başka bir plaka girin."
                if error:
                    self.message_user(request, f"{item.referans} · {error}", messages.ERROR)
                    continue
                if request.POST.get("simulate"):
                    try:
                        tracking.create_trip(item, request.POST)
                    except signing.BadSignature:
                        self.message_user(request, "Simülasyon için rotayı yeniden hesaplayın.", messages.ERROR)
                        continue
                item.teslim_plaka = plate
            elif after == "onay" and (not item.arac.aktif or item.bitis <= timezone.localdate()):
                self.message_user(request, "Araç pasif veya iade tarihi geçmiş.", messages.ERROR)
                continue
            elif after == "odeme" and item.payment_blocked():
                reason = "Araç pasif." if not item.arac.aktif else "Alış tarihi geçmiş."
                self.message_user(request, f"{item.referans} · {reason}", messages.WARNING)
                continue
            if after == "onay":
                item.manuel_onay_oncesi = item.durum if manual else ""
                if manual:
                    note = f" · Manuel onay · Siteye dekont yüklenmedi · Banka hareketi doğrulandı ({item.tutar} ₺)"
            if after == "iade":
                tracking.Teslimat.objects.filter(reservation=item).delete()
            previous = item.get_durum_display()
            if after == "iptal":
                item.iptal_oncesi = item.durum
                item.link_surum += 1
            item.adim_surum += 1
            item.durum = after
            item.yolda = after == "kirada" and request.POST.get("dispatch_confirmed") == str(item.pk)
            if item.yolda:
                note += " · Fiilî çıkış doğrulandı"
            item.save(update_fields=["durum", "manuel_onay_oncesi", "teslim_plaka", "yolda", "iptal_oncesi", "link_surum", "adim_surum"])
            self.log_change(request, item, f"{previous} → {item.get_durum_display()}{note}")
            count += 1
        if count:
            self.message_user(request, f"{count} kayıt güncellendi.")
        elif not queryset.exists():
            self.message_user(request, "İşleme uygun kayıt bulunamadı.", messages.WARNING)

    @admin.action(description="Ödeme bağlantısı oluştur", permissions=["change"])
    def on_onay(self, request, queryset):
        if not Hesap.objects.filter(aktif=True).exists():
            self.message_user(request, "Önce bir banka hesabı etkinleştirin.", messages.ERROR)
            return
        self.transition(request, queryset, ["bekliyor"], "odeme")

    @admin.action(description="Banka hareketini doğruladım, onayla", permissions=["finance"])
    def onayla(self, request, queryset):
        self.transition(request, queryset.filter(dekont__isnull=False), ["dekont"], "onay")

    @admin.action(description="Rezervasyonu iptal et", permissions=["change"])
    def iptal(self, request, queryset):
        self.transition(request, queryset, ["bekliyor", "odeme"], "iptal")

    @admin.action(description="Dekontlu talebi iptal et", permissions=["finance"])
    def reddet(self, request, queryset):
        self.transition(request, queryset, ["dekont"], "iptal")

    @admin.action(description="Aracı teslim et", permissions=["dispatch"])
    def teslim(self, request, queryset):
        if request.POST.get("step") != "teslim" and queryset.count() == 1:
            item = queryset.get()
            if item.durum == "onay":
                return HttpResponseRedirect(reverse("admin:filo_rezervasyon_change", args=[item.pk]))
        self.transition(request, queryset, ["onay"], "kirada")

    @admin.action(description="İadeyi kaydet", permissions=["dispatch"])
    def iade(self, request, queryset):
        self.transition(request, queryset, ["kirada"], "iade")

    @admin.action(description="Seçilen kayıtların mali dökümünü indir (CSV)", permissions=["finance"])
    def rapor(self, request, queryset):
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="eyp.csv"'
        response.write("\ufeff")
        rows = csv.writer(response, delimiter=";")
        rows.writerow(["No", "Araç ID", "Alış", "İade", "Kira", "Depozito", "Toplam", "Durum"])
        for r in queryset:
            rows.writerow([r.pk, r.arac_id, r.baslangic, r.bitis, r.toplam, r.depozito,
                           r.tutar, r.get_durum_display()])
        return response


@admin.register(Mesaj)
class MesajAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(tracking.RotaMetni, MesajAdmin)


@admin.register(SiteAyari)
class SiteAyariAdmin(MesajAdmin):
    fieldsets = (
        ("Aylık kiralama", {"fields": ("aylik_indirim",)}),
        ("WhatsApp desteği", {"fields": ("whatsapp_aktif", "numara", "karsilama")}),
    )
