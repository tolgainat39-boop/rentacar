from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator, RegexValidator
from django.db import models
from django.utils import timezone


def discounted_price(gross, rate):
    """Round the net rental to the nearest 50 TL, halfway up, without a surcharge."""
    if not rate:
        return gross
    return min(gross, ((gross * (100 - rate) + 2500) // 5000) * 50)


class Arac(models.Model):
    model = models.CharField(max_length=80)
    yil = models.CharField("Model yılı", max_length=12, default="2025")
    kasa = models.CharField("Kasa", max_length=32, blank=True)
    kasko = models.BooleanField("Tam kasko dahil", default=True)
    sinirsiz_km = models.BooleanField("Sınırsız kilometre", default=False)
    min_yas = models.PositiveSmallIntegerField("Minimum sürücü yaşı (kartta gösterilir)", blank=True, null=True, validators=[MinValueValidator(18)])
    koltuk = models.PositiveSmallIntegerField("Koltuk sayısı", null=True, blank=True)
    bagaj = models.PositiveIntegerField("Bagaj (litre)", null=True, blank=True)
    motor = models.CharField("Motor", max_length=64, blank=True)
    guc = models.PositiveSmallIntegerField("Güç (bg)", null=True, blank=True)
    donanim = models.CharField("Donanım", max_length=240, blank=True)
    ornek = models.BooleanField("Örnek katalog verisi", default=False)

    @property
    def yakit(self):
        return self.detay.removesuffix(" · Manuel").removesuffix(" · Otomatik")

    @property
    def sprite(self):
        index = {"Hatchback": self.pk % 4, "Sedan": 4 + self.pk % 4,
                 "SUV": 8 + self.pk % 4, "MPV": 12, "Minibüs": 13,
                 "Station wagon": 15}.get(self.kasa, 14)
        return f"{index % 4 * 100 / 3}% {index // 4 * 100 / 3}%"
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
    manuel_onay_oncesi = models.CharField(max_length=12, blank=True, editable=False)
    iptal_oncesi = models.CharField(max_length=12, blank=True, editable=False)
    link_surum = models.PositiveIntegerField(default=0, editable=False)
    adim_surum = models.PositiveIntegerField(default=0, editable=False)

    surucu_verisi = models.BinaryField(null=True, editable=False)
    vites = models.CharField("Vites tercihi", max_length=8, blank=True, choices=[("Manuel", "Manuel"), ("Otomatik", "Otomatik")])
    yolda = models.BooleanField(default=False, editable=False)

    @property
    def customer_state(self):
        if self.durum == "kirada":
            return "yolda" if self.yolda else "aktif"
        return self.durum

    teslim_plaka = models.CharField("Teslim plakası", max_length=15, blank=True, editable=False)
    onek = models.CharField(max_length=3, default="EYP", editable=False)

    @property
    def referans(self):
        return f"{self.onek}-{self.pk}"

    arac = models.ForeignKey(Arac, on_delete=models.PROTECT, verbose_name="Araç")
    isim = models.CharField("Ad soyad", max_length=90)
    telefon = models.CharField(max_length=13, validators=[
        RegexValidator(r'^(?:\+90|0)?[1-9][0-9]{9}$', "Örnek telefon formatı 05551234567")
    ])
    baslangic = models.DateField("Alış")
    bitis = models.DateField("İade")
    ozel_indirim = models.PositiveBigIntegerField("Özel indirim (₺)", default=0, editable=False)

    @property
    def kira_brut(self):
        return self.toplam + self.indirim + self.ozel_indirim

    indirim = models.PositiveBigIntegerField("Aylık indirim (₺)", default=0, editable=False)
    toplam = models.PositiveBigIntegerField("Toplam (₺)", editable=False)
    adres = models.CharField("Teslimat adresi (il, ilçe ve açık adres)", max_length=350, default="")
    depozito = models.PositiveIntegerField(default=0)
    durum = models.CharField(max_length=12, default="bekliyor", choices=[("bekliyor", "Onay bekliyor"), ("odeme", "Ön onay verildi · Ödeme bekleniyor"), ("dekont", "Dekont geldi"), ("onay", "Onaylandı"), ("kirada", "Kirada"), ("iade", "İade alındı"), ("iptal", "İptal edildi")])
    dekont = models.BinaryField(null=True)
    yuklendi = models.DateTimeField("Dekont zamanı", null=True)

    @property
    def tutar(self):
        return self.toplam + self.depozito

    def __str__(self):
        return f"{self.referans} · {self.arac}"

    class Meta:
        verbose_name_plural = "Rezervasyonlar"
        constraints = [models.UniqueConstraint(
            fields=["teslim_plaka"], condition=models.Q(durum="kirada") & ~models.Q(teslim_plaka=""),
            name="tek_aktif_teslim_plakasi")]
        permissions = [("kabis", "KABİS sürücü bilgilerini görüntüleyebilir"), ("finance", "Dekont inceleme ve banka onayı"), ("dispatch", "Araç teslim ve iade işlemleri")]

    def clean(self):
        if not (self.baslangic and self.bitis and self.arac_id):
            return
        if self.baslangic < timezone.localdate() or self.bitis <= self.baslangic:
            raise ValidationError("Alış bugünden önce olamaz. İade için daha sonraki bir gün seçin.")

    def payment_blocked(self):
        return not self.arac.aktif or self.baslangic < timezone.localdate()


class DekontArsivi(models.Model):
    reservation = models.ForeignKey(Rezervasyon, on_delete=models.CASCADE, related_name="arsiv")
    dekont = models.BinaryField()
    yuklendi = models.DateTimeField(null=True)
    tutar = models.PositiveBigIntegerField()
    tarih = models.DateTimeField(auto_now_add=True)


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


class Mesaj(models.Model):
    metin = models.TextField(
        "WhatsApp mesajı", max_length=1200,
        default=(
            "Merhaba {isim},\n\n"
            "Rezervasyonunuza ön onay verilmiştir.\n\n"
            "Araç: {arac}\nRezervasyon numarası: {rezervasyon}\nToplam tutar: {tutar}\n\n"
            "Rezervasyonunuzu tamamlamak için aşağıdaki size özel bağlantıdan "
            "ödeme bilgilerini inceleyebilir ve dekontunuzu yükleyebilirsiniz.\n\n"
            "{link}\n\n"
            "Ödemeniz doğrulandığında rezervasyonunuz kesinleşecektir.\n\n"
            "EYP Motors"
        ),
        help_text="Kullanılabilir alanlar: {isim}, {rezervasyon}, {arac}, {tutar}, {link}. Linki bir kez ekleyin.",
    )

    class Meta:
        verbose_name = "WhatsApp mesajı"
        verbose_name_plural = "WhatsApp mesajı"

    def __str__(self):
        return "Ödeme mesajı"

    def clean(self):
        import re
        rest = re.sub(r"\{(isim|rezervasyon|arac|tutar|link)\}", "", self.metin)
        if self.metin.count("{link}") != 1 or "{" in rest or "}" in rest:
            raise ValidationError({"metin": "Geçerli alanları kullanın ve {link} alanını bir kez ekleyin."})

    def render(self, item, url):
        return self.metin.format(isim=item.isim, rezervasyon=item.referans,
                                 arac=str(item.arac), tutar=f"{item.tutar:,} ₺".replace(",", "."), link=url)


class Teslimat(models.Model):
    reservation = models.OneToOneField(Rezervasyon, on_delete=models.CASCADE)
    route = models.JSONField()
    started = models.DateTimeField(auto_now_add=True)


class RotaMetni(models.Model):
    UYARILAR = (
        ("standart", "Simülasyon · Canlı konum değildir"),
        ("tahmini", "Tahmini rota · Canlı takip yok"),
        ("gps", "Rota simülasyonu · GPS verisi içermez"),
        ("ornek", "Örnek rota · Gerçek konumu göstermez"),
    )
    buton_uyari = models.CharField("Takip düğmesi uyarısı", max_length=16,
        choices=(("kisa", "Canlı konum değildir."), *UYARILAR), default="kisa")
    sayfa_uyari = models.CharField("Rota açıklaması altındaki uyarı", max_length=16,
        choices=UYARILAR, default="standart")
    harita_uyari = models.CharField("Harita üzerindeki uyarı", max_length=16,
        choices=UYARILAR, default="standart")

    buton = models.CharField("Takip düğmesi başlığı", max_length=48, default="Aracın Konumunu Takip Et")
    alt_yazi = models.CharField("Takip düğmesi alt yazısı", max_length=100, default="Rota simülasyonu")
    baslik = models.CharField("Başlık", max_length=80, default="Teslimatta öngörülen rota")
    aciklama = models.TextField("Açıklama", max_length=400, default="Araç simgesi tahmini sürüş süresine göre ilerler. Gerçek teslimat süresi trafik ve yol koşullarına göre değişebilir.")
    etiket = models.CharField("Harita etiketi", max_length=32, default="Öngörülen rota")
    kalan = models.CharField("Kalan süre başlığı", max_length=45, default="Simülasyonda kalan")
    bitis = models.CharField("Bitiş açıklaması", max_length=180, default="Gerçek teslimat durumu için ekibimizle iletişime geçin.")

    class Meta:
        verbose_name = "Rota metinleri"
        verbose_name_plural = "Rota metinleri"

    def __str__(self):
        return "Teslimat simülasyonu"


class SiteAyari(models.Model):
    aylik_indirim = models.PositiveSmallIntegerField(
        "Aylık indirim (%)", default=0, validators=[MaxValueValidator(100)],
        help_text="30 gün ve üzerindeki kiralamalarda tüm günlere uygulanır. Depozito sabit kalır. Kapatmak için 0 girin.")
    whatsapp_aktif = models.BooleanField("WhatsApp desteğini göster", default=False)
    numara = models.CharField("WhatsApp numarası", max_length=30, blank=True,
                              help_text="Örnek 0555 123 45 67. Yurt dışı için ülke koduyla + işaretini kullanın.")
    karsilama = models.CharField("Karşılama yazısı", max_length=65, default="Size nasıl yardımcı olabiliriz?")

    class Meta:
        verbose_name = "İndirim ve WhatsApp desteği"
        verbose_name_plural = verbose_name

    def __str__(self):
        return self._meta.verbose_name

    def clean(self):
        import re
        number = re.sub(r"[\s()\-]", "", self.numara)
        if not number and not self.whatsapp_aktif:
            return
        if re.fullmatch(r"0?[1-9][0-9]{9}", number):
            number = "90" + number[-10:]
        elif number and not number.startswith(("+", "90")):
            raise ValidationError({"numara": "Türkiye dışındaki numaralara + ve ülke kodu ekleyin."})
        number = number.removeprefix("+")
        if not re.fullmatch(r"[1-9][0-9]{7,14}", number) or (number.startswith("90") and len(number) != 12):
            raise ValidationError({"numara": "Ülke koduyla geçerli bir WhatsApp numarası girin."})
        self.numara = "+" + number
