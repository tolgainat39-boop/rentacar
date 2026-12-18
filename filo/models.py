from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone


class Arac(models.Model):
    model = models.CharField(max_length=80)
    plaka = models.CharField(max_length=15, blank=True, null=True, unique=True)
    kilometre = models.PositiveIntegerField(default=0)
    bakim = models.DateField("Sonraki bakım", blank=True, null=True)

    def clean(self):
        self.plaka = "".join((self.plaka or "").upper().split()) or None
    detay = models.CharField(max_length=100)
    fiyat = models.PositiveIntegerField("Günlük ücret (₺)", validators=[MinValueValidator(1)])
    depozito = models.PositiveIntegerField("Depozito (₺)", default=3000)
    fotograf = models.ImageField("Araç fotoğrafı", upload_to="arac/", blank=True)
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
    adres = models.CharField("Teslimat adresi (il, ilçe ve açık adres)", max_length=350, default="")
    depozito = models.PositiveIntegerField(default=0)
    durum = models.CharField(max_length=12, default="bekliyor", choices=[("bekliyor", "Onay bekliyor"), ("dekont", "Dekont geldi"), ("onay", "Onaylandı"), ("kirada", "Kirada"), ("iade", "İade alındı"), ("iptal", "İptal edildi")])
    dekont = models.BinaryField(null=True)
    yuklendi = models.DateTimeField("Dekont zamanı", null=True)

    @property
    def tutar(self):
        return self.toplam + self.depozito

    def __str__(self):
        return f"MRT-{self.pk} · {self.arac}"

    class Meta:
        verbose_name_plural = "Rezervasyonlar"
        permissions = [("finance", "Dekont inceleme ve banka onayı"), ("dispatch", "Araç teslim ve iade işlemleri")]

    def clean(self):
        if not (self.baslangic and self.bitis and self.arac_id):
            return
        if self.baslangic < timezone.localdate() or self.bitis <= self.baslangic:
            raise ValidationError("Alış bugünden önce olamaz. İade için daha sonraki bir gün seçin.")
        if Rezervasyon.objects.filter(arac_id=self.arac_id, baslangic__lt=self.bitis,
                                     bitis__gt=self.baslangic).exclude(durum__in=["iptal", "iade"]).exclude(pk=self.pk).exists():
            raise ValidationError("Bu araç seçtiğiniz tarihlerde dolu.")


class Hesap(models.Model):
    alici = models.CharField("Hesap sahibi", max_length=120)
    iban = models.CharField("IBAN", max_length=40, unique=True)
    aktif = models.BooleanField(default=False, unique=False)

    class Meta:
        verbose_name_plural = "Banka hesapları"
        constraints = [models.UniqueConstraint(fields=["aktif"], condition=models.Q(aktif=True),
                                               name="tek_aktif_hesap")]

    def clean(self):
        import re
        self.iban = "".join(self.iban.upper().split())
        if not re.fullmatch(r"TR[0-9]{24}", self.iban) or int(self.iban[4:] + "2927" + self.iban[2:4]) % 97 != 1:
            raise ValidationError("Geçerli bir Türkiye IBAN numarası girin.")

    def __str__(self):
        return self.alici
