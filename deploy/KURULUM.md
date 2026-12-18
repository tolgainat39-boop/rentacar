# uygunotocar.com | AlmaLinux 9 ve Plesk

Bu paket ilk kurulum içindir. Mevcut bir kurulumda tekrar çalıştırmayın.
Yalnızca uygunotocar.com aboneliğinde işlem yapın. platiniumcars.com sunucu adıdır.
Uygulama SQLite kullanır. Diğer sitelerin PHP, MariaDB ve web sunucusu dosyalarını değiştirmez.

## 1. Plesk hazırlığı

- Plesk'te uygunotocar.com alan adının barındırması etkin olmalı. Mevcut site varsa önce Plesk Yedekleme Yöneticisi ile yedek alın ve eski ayarları kaydedin. Proxy ayarı mevcut siteyi ziyaretçilerden gizleyecektir.
- Alan adının A kaydını sunucunun doğru genel IP adresine yönlendirin. www için kök alan adına CNAME ekleyin. Çalışmayan IPv6 kaydı bırakmayın.
- Plesk SSL It! ile uygunotocar.com ve kullanılıyorsa www için geçerli sertifika alın. HTTP'den HTTPS'ye kalıcı yönlendirmeyi açın. Alan adı için PHP desteği gerekmez.
- Yeni kurulumda /opt/eyp, /var/lib/eyp ve eypweb kullanıcı adı boş olmalı. HTTPS gelmeden müşteri verisi almayın.

## 2. SSH kurulumu

İndirilen paketin bulunduğu bilgisayardan aşağıdaki komutları çalıştırın. Parmak izini sunucu sağlayıcınızla doğrulayın. Özel SSH portu varsa scp için -P, ssh için -p kullanın.

```bash
scp eyp-uygunotocar-v2.tar.gz root@SUNUCU_IP:/root/
ssh root@SUNUCU_IP
```

Sunucuda root oturumunda çalıştırın.

```bash
mkdir /opt/eyp && tar -xzf /root/eyp-uygunotocar-v2.tar.gz --no-same-owner -C /opt/eyp && cd /opt/eyp && bash deploy/install.sh
```

Betiğin sonunda eypadmin için e-posta ve yeni parola girin. Girerken parola görünmez. Geliştirme hesabı taşınmaz. Kesinti olursa betiği baştan çalıştırmak yerine hatayı inceleyin. Yalnızca hesap oluşturma kaldıysa aşağıdaki komutu çalıştırın.

```bash
cd /opt/eyp
runuser -u eypweb -- env EYP_LIVE=1 EYP_DATA=/var/lib/eyp .venv/bin/python manage.py createsuperuser --username eypadmin
```

## 3. Yalnızca bu alan adını uygulamaya bağlayın

Plesk → Web Siteleri ve Alan Adları → uygunotocar.com → Apache ve nginx Ayarları bölümüne girin.
Proxy modu açık olmalı. Akıllı statik dosya işleme ve statik dosyaları doğrudan nginx ile sunma seçeneklerini kapatın. Statik dosyaları WhiteNoise sunar.
Ek Apache yönergeleri altında yalnızca HTTPS kutusuna şu satırları ekleyin. Mevcut ProxyPass varsa üzerine yazmadan önce çakışmayı çözün.

```apache
ProxyPreserveHost On
RequestHeader set X-Forwarded-Proto "https"
ProxyPass / http://127.0.0.1:18761/ connectiontimeout=5 timeout=65
ProxyPassReverse / http://127.0.0.1:18761/
```

Aynı metin deploy/plesk-https.conf içinde bulunur. Plesk'te uygula düğmesini kullanın.
18761 dışarı açılmamalıdır. Apache modülleri proxy, proxy_http ve headers gereklidir.
Gerekirse Plesk nginx istek boyutu sınırını bu alan adı için 10 MB yapın. Dekont limiti uygulamada 5 MB.

## 4. Kontrol

```bash
systemctl status eyp --no-pager
curl -fsS https://uygunotocar.com/login/admin/login | grep id_username
curl -fsS https://uygunotocar.com/static/eyp/logo.svg | head -1
curl -fsS https://uygunotocar.com/ | grep 'Araç kirala'
```

Giriş adresi https://uygunotocar.com/login/admin/login
Araçlar bölümünde 72 taslak bulunur. Her kaydın yıl, donanım, teknik değer, bagaj, koltuk, gerçek fotoğraf, vites, yakıt, günlük ücret ve depozitosunu kontrol edin. Örnek katalog verisi işaretini kaldırıp Aktif seçin. Vites seçimi müşteri tercihidir. Modelin üretim seçeneklerini ve gerçek stok durumunu ödeme bağlantısı göndermeden önce teyit edin.
Finans yetkisini sınırlayın. Yalnızca doğrulanmış banka hesaplarını ve doğru alıcı unvanını kullanın. Müşteriye görünen ödeme metnini ve hesap sahibini kontrol edin. Kiralama koşulları ve KVKK aydınlatma metni için hukuki kontrol yapın.
Gerçek ödeme almadan örnek rezervasyon ve dekontla uçtan uca deneme yapın. Ödeme bağlantılarının gizliliği için Plesk, nginx ve Apache erişim günlüklerinde /odeme/ yolunu maskeleyin veya alan adı için erişim kaydını kapatın. Giriş ve rezervasyon yollarına istek sınırı uygulayın.

## 5. İşletim

Hata için journalctl -u eyp -n 60 --no-pager komutunu ve Plesk alan adı günlüklerini kontrol edin. 502/503 durumunda iç servisi denetleyin.

```bash
curl -fsS -H 'Host: uygunotocar.com' -H 'X-Forwarded-Proto: https' http://127.0.0.1:18761/login/admin/login | grep id_username
httpd -M | grep -E 'proxy_module|proxy_http_module|headers_module'
getenforce
```

İç servis çalışırken Apache erişimi reddediliyorsa SELinux denetim kayıtlarını kontrol edin. SELinux'u kapatmayın. Paylaşımlı sunucuda erişim iznini sunucu yöneticisiyle sınırlandırın.
Plesk yedekleri /var/lib/eyp dizinini içermeyebilir. Bu dizinde .secret, db.sqlite3, yüklenen araç fotoğrafları ve veritabanı içinde dekontlar vardır. Servisi kısa süre durdurup bu dizini ayrı, şifreli ve erişimi sınırlı bir yedeğe alın. Yedeği web köküne koymayın.
Geri dönüş için bu alan adına eklenen dört Apache satırını kaldırın, önceki Plesk ayarlarını geri yükleyin ve systemctl disable --now eyp çalıştırın. Verileri silmeyin.
