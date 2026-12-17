from urllib.parse import urlencode

from django.contrib import admin, messages
from django.core import signing
from django.urls import reverse
from django.utils.html import format_html

from .models import Arac, Hesap, Rezervasyon

admin.site.site_header = "MRT • Operasyon"
admin.site.site_title = "MRT"


@admin.register(Hesap)
class HesapAdmin(admin.ModelAdmin):
    list_display = ("alici", "aktif")


@admin.register(Arac)
class AracAdmin(admin.ModelAdmin):
    list_display = ("model", "detay", "fiyat", "depozito", "aktif")
    list_editable = ("fiyat", "depozito", "aktif")


@admin.register(Rezervasyon)
class RezervasyonAdmin(admin.ModelAdmin):
    list_display = ("id", "isim", "telefon", "arac", "baslangic", "bitis", "tutar", "durum", "belge")
    list_filter = ("durum",)
    ordering = ("-yuklendi", "-pk")
    search_fields = ("isim", "telefon", "adres")
    readonly_fields = fields = ("isim", "telefon", "adres", "arac", "baslangic", "bitis",
                                "toplam", "depozito", "tutar", "durum", "yuklendi", "belge")
    actions = ["onayla", "iptal"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("arac").defer("dekont")

    def has_add_permission(self, request):
        return False

    def change_view(self, request, object_id, form_url="", extra_context=None):
        if request.method == "POST":
            from django.http import HttpResponseNotAllowed
            return HttpResponseNotAllowed(["GET"])
        item = self.get_object(request, object_id)
        context = {"show_save": False, "show_save_and_continue": False}
        if item and item.durum == "bekliyor" and self.has_change_permission(request, item):
            token = signing.dumps(item.pk, salt="mrt-payment")
            url = request.build_absolute_uri(reverse("payment", args=[token]))
            text = f"Merhaba, MRT-{item.pk} rezervasyonunuz için 48 saat geçerli özel ödeme bağlantınız {url}"
            context["link"] = url
            context["wa"] = "https://wa.me/90" + item.telefon[-10:] + "?" + urlencode({"text": text})
            context["ready"] = Hesap.objects.filter(aktif=True).exists()
        return super().change_view(request, object_id, form_url, context)

    @admin.display(description="Dekont")
    def belge(self, item):
        if item.yuklendi:
            return format_html('<a href="/dekont/{}/" target="_blank" rel="noopener">Görüntüle</a>', item.pk)
        return "—"

    @admin.action(description="Banka hareketini doğruladım, dekontlu rezervasyonları onayla", permissions=["change"])
    def onayla(self, request, queryset):
        count = queryset.filter(durum="dekont").update(durum="onay")
        self.message_user(request, f"{count} rezervasyon onaylandı.")

    @admin.action(description="Bekleyen rezervasyonları iptal et", permissions=["change"])
    def iptal(self, request, queryset):
        count = queryset.filter(durum__in=["bekliyor", "dekont"]).update(durum="iptal")
        self.message_user(request, f"{count} rezervasyon iptal edildi.", messages.WARNING)
