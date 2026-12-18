# MRT

Türkçe araç kiralama geliştirme uygulaması. Python 3.12 ve SQLite ile test edildi.

```sh
sh setup.sh
.venv/bin/python manage.py test
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py runserver 127.0.0.1:3000 --insecure --noreload
```

İlk kurulum üç örnek araç oluşturur. Her kayıt tek bir aracı temsil eder.
Yönetici hesabını kendi terminalinizde oluşturun. /admin/ üzerinden araç ekleyebilir,
fiyat değiştirebilir, araçları pasife alabilir ve rezervasyonları telefonla arayabilirsiniz.
İade günü yeni kiralamaya açıktır. Rezervasyon silmek kaydı kalıcı olarak kaldırır.

Geliştirme sunucusu statik dosyaları yerel olarak sunar. Yalnızca deneme verileri kullanın.
Canlı kullanım öncesinde HTTPS, üretim sunucusu, bağımsız gizli anahtar, spam koruması
ve kişisel veri saklama politikası hazırlayın. Banka doğrulaması manueldir.

## Ödeme işlemleri

Araçlar bölümünde fotoğraf, günlük kira ve depozitoyu güncelleyin.
Banka hesaplarında doğru hesap sahibini ve TR IBAN numarasını girip tek hesabı etkinleştirin.
Bekleyen kaydı açın, numarayı kontrol edip WhatsApp mesajını gönderin.
Bağlantı oluşturulduğu andan itibaren 48 saat geçerlidir. Sayfayı yeniden açmak
yeni bağlantı üretir. Eski bağlantılar süreleri dolana kadar geçerlidir.
İptal edilen kaydın bağlantısı kapanır. Bekleyen kayıtlar manuel iptale kadar aracı tutar.

Ödeme tutarı kira ve depozitonun toplamıdır. Yüklenen JPEG/PNG kayıtları
veritabanında tutulur. Panelde üst bildirimden inceleme kuyruğunu açın.
Banka hesabına tutarın geçtiğini kontrol ettikten sonra listeden onay işlemini seçin.
Canlı kullanım için HTTPS alan adını ALLOWED_HOSTS içine ekleyin, ters proxy
üzerinde dosya boyutunu sınırlayın ve ödeme bağlantılarını erişim günlüklerinden çıkarın.
Yerel bağlantılar müşteri cihazlarında çalışmaz.

## MRT operasyon paneli

Kurulum üç personel grubu oluşturur. Mevcut grupların izinlerini değiştirmez.
İlk yönetici için proje klasöründe `.venv/bin/python manage.py createsuperuser`
çalıştırın. /admin/ üzerinden her çalışana ayrı kullanıcı açın, personel durumunu
etkinleştirin ve görevine uygun grubu atayın. Süper kullanıcı tüm izinlere sahiptir.

- Çağrı merkezi müşteri ve rezervasyon arar, WhatsApp bağlantısını açar ve dekont gelmeden talebi iptal edebilir.
- Finans banka hareketini kontrol eder, dekontlu talebi onaylar veya iptal eder. CSV için rezervasyonları seçip mali döküm işlemini kullanır.
- Filo araç kaydeder, bakım tarihini takip eder, onaylı aracı kiralama tarihleri içinde teslim eder ve iadeyi kaydeder.

Takvimde seçilen günün başlangıcında iade edilmesi planlanan araç o gün yeniden
kiralanabilir. Aynı araç fiilen kiradayken ikinci teslim engellenir. Bakım uyarısı
aracı otomatik kapatmaz. Gerektiğinde araç listesinden pasife alın.
Kira özeti alış ayına göre hesaplanır. Bankadan otomatik mutabakat veya para
iadesi yapılmaz. Durum değişiklikleri rezervasyon geçmişinde görünür.
