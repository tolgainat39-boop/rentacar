from django.contrib import admin
from .models import Arac, Rezervasyon


@admin.register(Arac)
class AracAdmin(admin.ModelAdmin):
    list_display = ("model", "detay", "fiyat", "aktif")
    list_editable = ("fiyat", "aktif")


@admin.register(Rezervasyon)
class RezervasyonAdmin(admin.ModelAdmin):
    list_display = ("isim", "telefon", "arac", "baslangic", "bitis", "toplam")
    search_fields = ("isim", "telefon")
    readonly_fields = list_display

    def has_add_permission(self, request):
        return False
