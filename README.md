# Rota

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
ve kişisel veri saklama politikası hazırlayın. Ödeme ve SMS entegrasyonu yoktur.
