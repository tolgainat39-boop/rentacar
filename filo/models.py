from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone


class Arac(models.Model):
    model = models.CharField(max_length=80)
    detay = models.CharField(max_length=100)
    fiyat = models.PositiveIntegerField("Günlük ücret (₺)", validators=[MinValueValidator(1)])
    aktif = models.BooleanField(default=True)

    class Meta:
        verbose_name = "araç"
        verbose_name_plural = "Araçlar"

    def __str__(self):
        return self.model


class Rezervasyon(models.Model):
    arac = models.ForeignKey(Arac, on_delete=models.PROTECT, verbose_name="Araç")
    isim = models.CharField("Ad soyad", max_length=90)
    telefon = models.CharField(max_length=13, validators=[
        RegexValidator(r'^(?:\+90|0)?[1-9][0-9]{9}$', "Örnek telefon formatı 05551234567")
    ])
    baslangic = models.DateField("Alış")
    bitis = models.DateField("İade")
    toplam = models.PositiveBigIntegerField("Toplam (₺)", editable=False)

    class Meta:
        verbose_name_plural = "Rezervasyonlar"

    def clean(self):
        if not (self.baslangic and self.bitis and self.arac_id):
            return
        if self.baslangic < timezone.localdate() or self.bitis <= self.baslangic:
            raise ValidationError("Alış bugünden önce olamaz. İade için daha sonraki bir gün seçin.")
        if Rezervasyon.objects.filter(arac_id=self.arac_id, baslangic__lt=self.bitis,
                                     bitis__gt=self.baslangic).exclude(pk=self.pk).exists():
            raise ValidationError("Bu araç seçtiğiniz tarihlerde dolu.")
