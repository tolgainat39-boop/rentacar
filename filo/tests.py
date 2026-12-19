from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from .models import Arac, Rezervasyon


ADDRESS = dict(il="Adana", ilce="Seyhan", mahalle="Akkapı Mah", adres="Test Sokak 1")
DRIVER = dict(dogum="1991-03-24", ehliyet_seri="ZX99", ehliyet_sira="00123456")


class BookingTests(TestCase):
    def setUp(self):
        self.car = Arac.objects.first()
        self.today = timezone.localdate()

    def book(self, start, end):
        response = self.client.post("/", dict(arac=self.car.pk, vites="Manuel",
            baslangic=self.today + timedelta(days=start), bitis=self.today + timedelta(days=end)))
        if response.status_code != 302:
            return response
        return self.client.post("/bilgiler/", dict(isim="Test Kullanıcı", telefon="05551234567", toplam=1, **ADDRESS, **DRIVER), follow=True)

    def test_card_terms_and_route_menu(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        page = self.client.get("/")
        self.assertNotContains(page, "Temsili görsel")
        self.assertFalse(Arac.objects.exclude(yil="2025", kasko=True).exists())
        self.assertContains(page, "Tam Kasko Dahil", count=Arac.objects.filter(aktif=True).count())
        self.car.kasko, self.car.sinirsiz_km, self.car.min_yas = False, True, 21
        self.car.save()
        page = self.client.get("/")
        self.assertContains(page, "Tam Kasko Dahil", count=Arac.objects.filter(aktif=True).count() - 1)
        for term in ("Sınırsız KM", "21+ Yaş"):
            self.assertContains(page, term, count=1)
        self.client.force_login(get_user_model().objects.create_superuser(username="menu"))
        page = self.client.get(reverse("admin:filo_arac_changelist"))
        self.assertContains(page, ">Rota metinleri</a>", count=1)
        self.assertContains(page, reverse("admin:filo_rotametni_change", args=[1]))

    def test_dashboard_shortcuts(self):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Permission
        from django.urls import reverse
        self.client.force_login(get_user_model().objects.create_superuser(username="dashboard"))
        page = self.client.get(reverse("admin:index"))
        self.assertContains(page, "İndirim ve WhatsApp desteği", count=2)
        for name in ("siteayari", "rotametni", "mesaj"):
            self.assertContains(page, reverse(f"admin:filo_{name}_change", args=[1]), count=2)
            self.assertNotContains(page, 'href="' + reverse(f"admin:filo_{name}_changelist") + '"')
        staff = get_user_model().objects.create_user(username="viewer", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="view_siteayari"))
        self.client.force_login(staff)
        page = self.client.get(reverse("admin:index"))
        self.assertContains(page, reverse("admin:filo_siteayari_changelist"), count=2)
        self.assertNotContains(page, reverse("admin:filo_siteayari_change", args=[1]))
        self.assertNotContains(page, "Rota metinleri")

    def test_monthly_discount(self):
        from .models import SiteAyari
        SiteAyari.objects.update(aylik_indirim=15)
        for days in (29, 30, 45):
            self.book(1, days+1)
            item = Rezervasyon.objects.latest("pk")
            gross = self.car.fiyat * days
            saving = gross - ((gross * 85 + 2500) // 5000) * 50 if days >= 30 else 0
            self.assertEqual(item.indirim, saving)
            self.assertEqual(item.tutar, gross - saving + self.car.depozito)
        SiteAyari.objects.update(aylik_indirim=0)
        item.refresh_from_db()
        self.assertEqual(item.indirim, saving)

    def test_offer_and_manual_discount(self):
        from django.contrib.auth import get_user_model
        from .models import SiteAyari, discounted_price
        self.car.fiyat = 1000
        self.car.save()
        SiteAyari.objects.update(aylik_indirim=15)
        self.assertContains(self.client.get("/"), "25.500 TL")
        self.assertEqual(discounted_price(1500, 15), 1300)
        self.assertEqual(discounted_price(1300, 15), 1100)
        self.book(1, 31)
        item = Rezervasyon.objects.get()
        self.assertEqual(item.toplam, 25500)
        self.client.force_login(get_user_model().objects.create_superuser(username="finance"))
        url = f"/login/admin/filo/rezervasyon/{item.pk}/change/"
        for unit, amount, expected in [("percent",10,22950),("tl",750,24750),("tl",30000,24750),("tl",0,25500)]:
            self.client.post(url, {"step":"discount","amount":amount,"unit":unit})
            item.refresh_from_db()
            self.assertEqual(item.tutar, expected + self.car.depozito)
            self.assertEqual(item.kira_brut, 30000)
        item.durum = "dekont"
        item.save()
        self.assertEqual(self.client.post(url, {"step":"discount","amount":99,"unit":"percent"}).status_code, 403)

    def test_discount_change_requires_review(self):
        from .models import SiteAyari
        self.client.post("/", dict(arac=self.car.pk, vites="Manuel", baslangic=self.today,
                                   bitis=self.today + timedelta(days=30)))
        SiteAyari.objects.update(aylik_indirim=10)
        self.assertRedirects(self.client.post("/bilgiler/", {**ADDRESS, **DRIVER}), "/")
        self.assertFalse(Rezervasyon.objects.exists())

    def test_support_settings(self):
        from django.contrib.auth import get_user_model
        self.client.force_login(get_user_model().objects.create_superuser(username="support"))
        path = "/login/admin/filo/siteayari/1/change/"
        self.assertNotContains(self.client.get("/"), "wa.me/")
        data = dict(aylik_indirim=10, whatsapp_aktif="on", karsilama="Size nasıl yardımcı olabiliriz?")
        self.assertContains(self.client.post(path, data), "geçerli bir WhatsApp")
        self.assertEqual(self.client.post(path, dict(data, numara="0555 123 45 67")).status_code, 302)
        self.assertContains(self.client.get("/"), "wa.me/905551234567")
        self.assertContains(self.client.get("/"), "%10 indirim")
        data.pop("whatsapp_aktif")
        self.client.post(path, dict(data, numara="+905551234567"))
        self.assertNotContains(self.client.get("/sss/"), "wa.me/")

    def test_confirmation(self):
        from django.test import Client
        response = self.book(1, 3)
        url = "/talebiniz-alindi/"
        self.assertRedirects(response, url)
        self.assertContains(response, "Merhaba Test!")
        self.assertNotContains(response, "Test Kullanıcı")
        self.assertContains(self.client.get(url), Rezervasyon.objects.get().referans)
        self.assertEqual(Rezervasyon.objects.count(), 1)
        self.assertRedirects(Client().get(url), "/")

    def test_transmission(self):
        data = dict(arac=self.car.pk, baslangic=self.today, bitis=self.today+timedelta(days=2))
        for invalid in ("", "Geçersiz"):
            self.assertIn("vites", self.client.post("/", dict(data, vites=invalid)).context["form"].errors)
        for choice in ("Manuel", "Otomatik"):
            self.client.post("/", dict(data, vites=choice))
            self.assertContains(self.client.get("/bilgiler/"), choice)
            self.client.post("/bilgiler/", {"isim":"Deneme", "telefon":"05551234567", **ADDRESS, **DRIVER})
            self.assertEqual(Rezervasyon.objects.latest("pk").vites, choice)

    def test_address(self):
        districts = self.client.get("/adresler/", {"il": "Adana"}).json()
        self.assertIn("Akkapı Mah", districts["Seyhan"])
        self.assertNotContains(self.client.get("/"), 'id="id_il"')
        self.client.post("/", dict(arac=self.car.pk, vites="Manuel", baslangic=self.today,
                                   bitis=self.today + timedelta(days=1)))
        self.assertContains(self.client.get("/bilgiler/"), 'id="id_il"')
        data = dict(isim="Deneme", telefon="05551234567", **DRIVER, **ADDRESS)
        for key, bad in (("ilce", {"il": "Ankara"}), ("mahalle", {"mahalle": "X"}), ("adres", {"adres": ""})):
            self.assertIn(key, self.client.post("/bilgiler/", {**data, **bad}).context["form"].errors)
        self.assertFalse(Rezervasyon.objects.exists())
        self.book(0, 2)
        self.assertEqual(Rezervasyon.objects.get().adres, "Adana, Seyhan, Akkapı Mah, Test Sokak 1")

    def test_price_and_overlap(self):
        self.assertContains(self.book(0, 2), "Onay bekliyor")
        self.assertEqual(Rezervasyon.objects.get().toplam, self.car.fiyat * 2)
        self.assertContains(self.book(1, 3), "Onay bekliyor")
        self.assertContains(self.book(2, 3), "Onay bekliyor")
        self.assertEqual(Rezervasyon.objects.count(), 3)
        first, second, third = Rezervasyon.objects.order_by("pk")
        self.assertFalse(first.payment_blocked())
        self.assertFalse(second.payment_blocked())
        second.durum = "iptal"
        second.save()
        self.assertFalse(third.payment_blocked())

    def test_overlapping_payment_page(self):
        from django.core import signing
        from .models import Hesap
        Hesap.objects.create(alici="Test", iban="TEST-IBAN", aktif=True)
        self.book(0, 2)
        self.book(0, 2)
        first, second = Rezervasyon.objects.order_by("pk")
        token = signing.dumps(second.pk, salt="mrt-payment")
        url = f"/odeme/{token}/"
        self.assertContains(self.client.get(url), "TEST-IBAN")
        first.durum = "kirada"
        first.save()
        self.assertContains(self.client.get(url), "TEST-IBAN")

    def test_invalid_dates_and_inactive(self):
        self.book(-1, 1)
        self.book(1, 1)
        self.car.aktif = False
        self.car.save()
        self.book(1, 2)
        self.assertFalse(Rezervasyon.objects.exists())

    def test_cancel_before_payment(self):
        from django.contrib.auth import get_user_model
        from .models import Hesap
        from urllib.parse import parse_qs, urlsplit

        self.book(1, 2)
        item = Rezervasyon.objects.get()
        self.client.force_login(get_user_model().objects.create_superuser(username="staff"))
        path = f"/login/admin/filo/rezervasyon/{item.pk}/change/"
        self.assertEqual(self.client.post(path, {"step": "on_onay"}).status_code, 403)
        Hesap.objects.create(alici="Test", iban="TEST", aktif=True)
        page = self.client.post(path, {"step": "on_onay"}, follow=True)
        link = page.context["link"]
        message = parse_qs(urlsplit(page.context["wa"]).query)["text"][0]
        self.assertIn(link, message)
        self.assertIn("Rezervasyonunuza ön onay verilmiştir.", message)
        self.assertIn(f"Araç: {item.arac}\nRezervasyon numarası: {item.referans}\nToplam tutar:", message)
        self.assertEqual(message.count(link), 1)
        self.assertNotRegex(message, "[🚗📋💳�]")
        self.assertEqual(message, page.context["wa_message"])
        self.assertEqual(self.client.post(path, {"step": "onayla"}).status_code, 403)
        self.client.post(path, {"step": "iptal"})
        self.assertEqual(self.client.get(urlsplit(link).path).status_code, 404)

    def test_message_template(self):
        from django.contrib.auth import get_user_model
        from urllib.parse import parse_qs, urlsplit
        from .models import Hesap, Mesaj

        self.book(1, 3)
        item = Rezervasyon.objects.get()
        Hesap.objects.create(alici="Test", iban="TEST", aktif=True)
        self.client.force_login(get_user_model().objects.create_superuser(username="editor"))
        edit = "/login/admin/filo/mesaj/1/change/"
        self.assertContains(self.client.get("/login/admin/"), edit)
        for bad in ("Eksik", "{link} {link}", "{isim.pk} {link}"):
            self.assertEqual(self.client.post(edit, {"metin": bad}).status_code, 200)
        text = "İyi günler {isim} & EYP\n{rezervasyon} {arac} {tutar} {link}"
        self.assertEqual(self.client.post(edit, {"metin": text}).status_code, 302)
        self.assertEqual(Mesaj.objects.get().metin, text)
        path = f"/login/admin/filo/rezervasyon/{item.pk}/change/"
        page = self.client.post(path, {"step": "on_onay"}, follow=True)
        message = parse_qs(urlsplit(page.context["wa"]).query)["text"][0]
        self.assertEqual(message, page.context["wa_message"])
        self.assertIn("İyi günler Test Kullanıcı & EYP", message)
        self.assertIn(item.referans, message)
        self.assertIn(page.context["link"], message)

    def test_payment_refresh(self):
        from django.core import signing
        from .models import Hesap
        self.book(0, 2)
        item = Rezervasyon.objects.get()
        account = Hesap.objects.create(alici="Test", iban="TEST1", aktif=True)
        token = signing.dumps([item.pk, 0], salt="mrt-payment")
        url = f"/odeme/{token}/"
        page = self.client.get(url)
        self.assertContains(page, "payment.js")
        for obj, field, value in [
            (account, "iban", "TEST2"), (account, "alici", "Yeni alıcı"),
            (item, "toplam", 1234), (account, "aktif", False),
            (account, "aktif", True), (item.arac, "model", "Yeni model"),
            (item, "durum", "onay"), (item, "durum", "kirada"),
            (item, "yolda", True), (item, "durum", "iade"), (item, "durum", "kirada")
        ]:
            headers = {"X-Payment-Version": page.context["revision"]}
            self.assertEqual(self.client.get(url, headers=headers).status_code, 204)
            setattr(obj, field, value)
            obj.save(update_fields=[field])
            page = self.client.get(url, headers=headers)
            self.assertEqual(page.status_code, 200)
            self.assertNotEqual(page.context["revision"], headers["X-Payment-Version"])
            self.assertIn("no-store", page["Cache-Control"])
        Rezervasyon.objects.update(durum="iptal")
        self.assertEqual(self.client.get(url, headers=headers).status_code, 404)

    def test_payment(self):
        from django.contrib.auth import get_user_model
        from django.test import Client
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import Hesap
        from PIL import Image
        from io import BytesIO
        from unittest.mock import patch

        self.book(0, 2)
        item = Rezervasyon.objects.get()
        self.assertEqual(item.tutar, self.car.fiyat * 2 + self.car.depozito)
        staff = Client()
        staff.force_login(get_user_model().objects.create_superuser(username="demo"))
        path = f"/login/admin/filo/rezervasyon/{item.pk}/change/"
        self.assertContains(staff.get(path), "etkinleştirin")
        self.assertContains(staff.get("/login/admin/"), "Banka hesaplarını aç")
        Hesap.objects.create(alici="Test", iban="TEST", aktif=True)
        pending = staff.get(path)
        self.assertContains(pending, "wa.me/")
        summary = pending.context["link"]
        self.assertIsNone(self.client.get(summary).context["form"])
        dashboard = staff.get("/login/admin/")
        self.assertContains(dashboard, "Ödeme bağlantısı oluştur")
        self.assertContains(staff.get("/login/admin/filo/rezervasyon/"), "Ödeme bağlantısı oluştur")
        self.assertContains(staff.get(path), "Ödeme bağlantısı oluştur")
        self.assertContains(dashboard, f'action="{path}"')
        page = staff.post(path, {"step": "on_onay"}, follow=True)
        item.refresh_from_db()
        self.assertEqual(item.durum, "odeme")
        self.assertContains(page, "Linki kopyala")
        self.assertIsNone(self.client.get(summary).context["form"])
        self.assertContains(staff.get("/login/admin/"), "Ödeme bağlantısı →")
        self.assertContains(staff.get("/login/admin/filo/rezervasyon/"), "Ödeme bağlantısı")
        self.assertContains(page, "wa.me/905551234567")
        url = page.context["link"].split("testserver")[1]
        self.assertContains(self.client.get(url), "Havale")
        payment = self.client.get(url)
        self.assertContains(payment, "noindex, nofollow, noarchive")
        self.assertNotContains(payment, "og:url")
        self.assertContains(payment, f"EYP-{item.pk}")
        self.assertContains(payment, "0383096813000001")
        self.assertContains(payment, "3830968130")
        self.assertContains(payment, "1028957")
        self.assertContains(payment, "Manuel")
        self.assertContains(payment, "Kiralayan bilgileri")
        self.assertContains(payment, "Test Kullanıcı")
        self.assertContains(payment, "+90 ••• ••• 4567")
        self.assertNotContains(payment, item.telefon)
        self.assertNotContains(payment, " bg")
        self.assertContains(payment, "Finans Direktörü · Ad soyad</small><b>Test</b>")
        self.assertContains(payment, ">Kopyala</button>", count=4)
        self.assertEqual(self.client.get(url.replace("odeme/", "odeme/x")).status_code, 404)
        with patch("django.core.signing.time.time", return_value=9999999999):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertContains(self.client.post(url, {"belge": SimpleUploadedFile("x.png", b"bad")}), "Geçerli")
        data = BytesIO()
        Image.new("RGB", (20,20)).save(data, "PNG")
        upload = SimpleUploadedFile("x.png", data.getvalue())
        self.assertContains(self.client.post(url, {"belge": upload}, follow=True), "alındı")
        self.assertEqual(staff.get("/bildirim/").json()["count"], 1)
        self.assertContains(staff.get("/login/admin/"), "updateAlerts")
        receipt = f"/dekont/{item.pk}/"
        self.assertEqual(self.client.get(receipt).status_code, 302)
        self.assertEqual(staff.get(receipt)["Content-Type"], "image/jpeg")
        self.assertNotContains(self.client.post(url, {}), "Dekontu gönder")
        staff.post("/login/admin/filo/rezervasyon/", {"action":"onayla", "_selected_action":item.pk})
        self.assertContains(self.client.get(url), "onaylandı")
        self.assertEqual(staff.get("/bildirim/").json()["count"], 0)


class OperationsTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User, Group
        from django.core.management import call_command
        call_command("mrt_roles")
        self.staff = {}
        for name in ("Finans", "Filo", "Çağrı merkezi"):
            user = User.objects.create(username=name, is_staff=True)
            user.groups.add(Group.objects.get(name="EYP · " + name))
            self.staff[name] = user
        today = timezone.localdate()
        self.r = Rezervasyon.objects.create(arac=Arac.objects.first(), isim="Örnek",
            baslangic=today, bitis=today+timedelta(days=2), toplam=2500,
            durum="dekont", dekont=b"test", yuklendi=timezone.now())
        self.path = f"/login/admin/filo/rezervasyon/{self.r.pk}/change/"

    def undo(self, expected):
        page = self.client.get(self.path)
        self.assertContains(page, 'form="undo-step"')
        payload = {"undo": page.context["undo"]["key"]}
        self.assertRedirects(self.client.post(self.path, payload), self.path)
        self.r.refresh_from_db()
        self.assertEqual(self.r.durum, expected)
        self.assertEqual(self.client.post(self.path, payload).status_code, 403)

    def test_auto_destination(self):
        from unittest.mock import patch
        from django.urls import reverse
        self.r.durum = "onay"
        self.r.adres = "Adana, Seyhan, Kurtuluş Mah, Atatürk Cd. No: 12 Kat 4 Daire 5"
        self.r.save()
        endpoint = reverse("route_destination", args=[self.r.pk])
        self.client.force_login(self.staff["Çağrı merkezi"])
        self.assertEqual(self.client.post(endpoint).status_code, 403)
        self.client.force_login(self.staff["Filo"])
        self.assertContains(self.client.get(self.path), endpoint)
        self.assertEqual(self.client.get(endpoint).status_code, 405)

        def feature(n, lon, city="Seyhan"):
            return dict(properties=dict(countrycode="TR", state="Adana", city=city,
                        district="Kurtuluş", street="Atatürk Caddesi", housenumber=n),
                        geometry=dict(coordinates=[lon, 37]))
        with patch("filo.destination.search") as search:
            search.return_value = [feature("12", 33, "Başka"), feature("8", 34), feature("12", 35)]
            self.assertEqual(self.client.post(endpoint).json()["point"], [37, 35])
            search.assert_called_once_with("Atatürk Caddesi 12 Kurtuluş Seyhan Adana")
            search.return_value = [feature("5", 34), feature("14", 35)]
            result = self.client.post(endpoint).json()
            self.assertEqual(result["point"], [37, 35])
            self.assertIn("Aynı sokak", result["label"])
            area = feature("", 35)
            area["properties"].update(osm_key="place", name="Kurtuluş")
            search.side_effect = [[], [], [area]]
            self.assertIn("Mahalle", self.client.post(endpoint).json()["label"])
            search.side_effect = [[], [], [], []]
            self.assertEqual(self.client.post(endpoint).json(), {})
            search.side_effect = TimeoutError()
            self.assertEqual(self.client.post(endpoint).status_code, 503)

    def test_late_approval_and_rejection(self):
        self.r.durum = "odeme"
        self.r.dekont = self.r.yuklendi = None
        self.r.baslangic = timezone.localdate() - timedelta(days=1)
        self.r.save()
        self.client.force_login(self.staff["Finans"])
        page = self.client.get(self.path)
        verified = page.context["manual_key"]
        page = self.client.post(self.path, {"step": "manual", "verified": verified}, follow=True)
        self.assertIn("Rezervasyonunuz onaylandı", page.context["wa_message"])
        link = page.context["link"]
        self.assertIn(link, page.context["wa_message"])
        self.assertIsNone(self.client.get(link).context["form"])
        reject = {"reject": page.context["reject_key"]}
        self.client.force_login(self.staff["Filo"])
        self.assertContains(self.client.get(self.path), 'id="simulate"')
        self.assertEqual(self.client.post(self.path, reject).status_code, 403)
        self.client.force_login(self.staff["Finans"])
        self.client.post(self.path, reject)
        self.assertEqual(self.client.get(link).status_code, 404)
        self.undo("onay")
        self.assertEqual(self.client.get(link).status_code, 404)
        self.undo("odeme")
        self.r.bitis = timezone.localdate()
        self.r.save()
        self.assertNotContains(self.client.get(self.path), 'id="verify-payment"')

    def test_manual_approval(self):
        from django.contrib.admin.models import LogEntry
        for state in ("bekliyor", "odeme"):
            self.r.durum = state
            self.r.dekont = self.r.yuklendi = None
            self.r.save()
            self.client.force_login(self.staff["Finans"])
            page = self.client.get(self.path)
            self.assertContains(page, "Rezervasyonu manuel onayla")
            self.assertEqual(self.client.post(self.path, {"step": "manual"}).status_code, 403)
            data = {"step": "manual", "verified": page.context["manual_key"]}
            self.client.force_login(self.staff["Çağrı merkezi"])
            self.assertNotContains(self.client.get(self.path), "Rezervasyonu manuel onayla")
            self.assertEqual(self.client.post(self.path, data).status_code, 403)
            self.client.force_login(self.staff["Finans"])
            self.assertRedirects(self.client.post(self.path, data), self.path)
            self.r.refresh_from_db()
            self.assertEqual(self.r.durum, "onay")
            self.assertIsNone(self.r.dekont)
            self.assertIn("Manuel onay", LogEntry.objects.latest("pk").change_message)
            self.undo(state)
            self.assertEqual(self.client.post(self.path, data).status_code, 403)

    def test_undo_lifecycle(self):
        from .models import Hesap
        Hesap.objects.create(alici="Test", iban="TEST", aktif=True)
        self.client.force_login(self.staff["Finans"])
        self.client.post(self.path, {"step": "onayla"})
        self.client.force_login(self.staff["Filo"])
        self.client.post(self.path, {"step": "teslim", "plaka": "34ABC123"})
        self.client.post(self.path, {"step": "iade"})
        self.undo("kirada")
        self.undo("onay")
        self.assertEqual(self.r.teslim_plaka, "")
        self.assertEqual(self.client.post(self.path, {"undo": f"{self.r.pk}:onay:5"}).status_code, 403)
        self.client.force_login(self.staff["Finans"])
        self.undo("dekont")
        self.assertEqual(self.r.dekont, b"test")
        self.undo("odeme")
        self.assertIsNone(self.r.dekont)
        archive = f"/dekont/{self.r.pk}/?arsiv={self.r.arsiv.get().pk}"
        self.assertEqual(self.client.get(archive).content, b"test")
        self.client.force_login(self.staff["Çağrı merkezi"])
        self.assertEqual(self.client.get(archive).status_code, 404)
        url = self.client.get(self.path).context["link"]
        self.undo("bekliyor")
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.post(self.path, {"step": "on_onay"})
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(self.client.get(self.path).context["link"]).status_code, 200)
        self.client.post(self.path, {"step": "iptal"})
        self.undo("odeme")

    def test_undo_cancel_receipt(self):
        self.client.force_login(self.staff["Finans"])
        self.client.post(self.path, {"step": "reddet"})
        self.undo("dekont")
        self.assertEqual(self.r.dekont, b"test")

    def test_undo_return_busy_plate(self):
        self.client.force_login(self.staff["Filo"])
        self.r.durum = "iade"
        self.r.teslim_plaka = "34ABC123"
        self.r.save()
        Rezervasyon.objects.create(arac=self.r.arac, baslangic=self.r.baslangic,
            bitis=self.r.bitis, toplam=1000, durum="kirada", teslim_plaka="34ABC123")
        key = self.client.get(self.path).context["undo"]["key"]
        self.assertContains(self.client.post(self.path, {"undo": key}, follow=True), "başka bir kiralamada")
        self.r.refresh_from_db()
        self.assertEqual(self.r.durum, "iade")

    def test_roles_and_lifecycle(self):
        from django.contrib.admin.models import LogEntry
        self.client.force_login(self.staff["Çağrı merkezi"])
        self.assertNotContains(self.client.get("/login/admin/"), "Onaylı kiralamalar")
        self.assertEqual(self.client.get("/login/admin/filo/mesaj/1/change/").status_code, 403)
        self.assertNotContains(self.client.get(self.path), "Görüntüle")
        self.assertEqual(self.client.get(f"/dekont/{self.r.pk}/").status_code, 404)
        self.assertEqual(self.client.post(self.path, {"step":"onayla"}).status_code, 403)
        for role, step, status in [("Finans","onayla","onay"), ("Filo","teslim","kirada"), ("Filo","iade","iade")]:
            self.client.force_login(self.staff[role])
            self.assertContains(self.client.get(self.path), f'value="{step}"')
            self.assertEqual(self.client.post(self.path, {"step":step, "plaka":"34 ABC 123"}).status_code, 302)
            self.r.refresh_from_db()
            self.assertEqual(self.r.durum, status)
            self.assertEqual(self.client.post(self.path, {"step":step, "plaka":"34 ABC 123"}).status_code, 403)
        self.assertEqual(LogEntry.objects.count(), 3)
        self.client.force_login(self.staff["Finans"])
        self.assertContains(self.client.get("/login/admin/?gun=invalid"), "2500 ₺")
        result = self.client.post("/login/admin/filo/rezervasyon/",
            {"action":"rapor", "_selected_action":self.r.pk})
        self.assertIn(b"2500", result.content)
        self.assertNotIn(self.r.isim.encode(), result.content)

    def test_early_delivery(self):
        self.client.force_login(self.staff["Filo"])
        self.r.durum = "onay"
        self.r.baslangic += timedelta(days=1)
        self.r.save()
        data = {"step": "teslim", "plaka": "34 ABC 123"}
        self.assertContains(self.client.post(self.path, data, follow=True), "erken teslimi onaylayın")
        self.r.refresh_from_db()
        self.assertEqual(self.r.durum, "onay")
        self.client.post(self.path, dict(data, early=self.r.pk))
        self.r.refresh_from_db()
        self.assertEqual(self.r.durum, "kirada")

    def test_delivery_errors(self):
        self.client.force_login(self.staff["Filo"])
        self.r.durum = "onay"
        self.r.save()
        data = {"step": "teslim", "plaka": ""}
        self.assertContains(self.client.post(self.path, data, follow=True), "geçerli bir plaka")
        self.r.bitis = timezone.localdate()
        self.r.save()
        self.assertContains(self.client.get(self.path), "iade tarihi bugünden sonra")
        self.assertNotContains(self.client.get(self.path), 'value="teslim"')

    def test_city_origins(self):
        from .tracking import ORIGINS, default_origin, point
        from .views import ADRESLER
        self.assertEqual(set(ORIGINS), set(ADRESLER))
        for city in ADRESLER:
            origin = default_origin(f"{city}, Merkez, Test")
            point(",".join(map(str, origin["point"])))
        self.assertIn("Havalimanı", default_origin("İSTANBUL, Fatih")["name"])
        self.assertEqual(default_origin("Bolu, Merkez")["name"], "Bolu Otogarı")
        self.assertIsNone(default_origin("Bilinmeyen"))
        self.r.durum = "onay"
        self.r.adres = "Bolu, Merkez"
        self.r.save()
        self.client.force_login(self.staff["Filo"])
        self.assertContains(self.client.get(self.path), "default-origin")

    def test_customer_dispatch(self):
        from django.core import signing
        self.r.durum = "onay"
        self.r.save()
        self.client.force_login(self.staff["Filo"])
        self.client.post(self.path, {"step": "teslim", "plaka": "34 ABC 123", "dispatch_confirmed": self.r.pk})
        url = "/odeme/" + signing.dumps(self.r.pk, salt="mrt-payment") + "/"
        page = self.client.get(url)
        self.assertNotContains(page, "Kirada")
        self.assertContains(page, "Aracınız teslim edilmek üzere yola çıkmıştır.")
        self.client.post(self.path, {"step": "ulasti"})
        self.assertNotContains(self.client.get(url), "yola çıkmıştır")

    def test_simulation_controls(self):
        from .models import Teslimat, RotaMetni
        from .tracking import status
        self.r.durum = "kirada"
        self.r.save()
        trip = Teslimat.objects.create(reservation=self.r, route={"seconds": 1200, "meters": 9000,
            "line": [[41,29], [41.1,29.1]]})
        Teslimat.objects.filter(pk=trip.pk).update(started=timezone.now()-timedelta(seconds=300))
        self.client.force_login(self.staff["Çağrı merkezi"])
        self.assertEqual(self.client.post(self.path, {"clock":"pause"}).status_code, 403)
        self.client.force_login(self.staff["Filo"])
        def update(action, minutes=0):
            self.client.post(self.path, {"clock": action, "minutes": minutes})
            return status(Rezervasyon.objects.get(pk=self.r.pk))
        paused = update("pause")
        self.assertTrue(paused["paused"])
        self.assertAlmostEqual(paused["fraction"], .25, places=2)
        self.assertContains(self.client.get(self.path), "Devam ettir")
        longer = update("add", 5)
        self.assertAlmostEqual(longer["remaining"], paused["remaining"]+300)
        self.assertAlmostEqual(longer["fraction"], paused["fraction"])
        self.assertEqual(update("subtract", 30)["remaining"], longer["remaining"])
        self.assertAlmostEqual(update("subtract", 5)["remaining"], paused["remaining"])
        self.assertFalse(update("resume")["paused"])
        self.assertTrue(RotaMetni.objects.filter(pk=1).exists())

    def test_route_simulation(self):
        import json
        from unittest.mock import patch
        from django.core import signing
        from .models import Teslimat

        self.r.durum = "onay"
        self.r.save()
        self.r.adres = "İstanbul, Fatih"
        self.r.save()
        endpoint = f"/teslimat/{self.r.pk}/"
        self.client.force_login(self.staff["Çağrı merkezi"])
        self.assertEqual(self.client.post(endpoint).status_code, 403)
        self.client.force_login(self.staff["Filo"])
        self.assertEqual(self.client.post(endpoint, {"origin": "nan,4"}).status_code, 400)
        route = {"geometry": {"coordinates": [[29, 41], [29.1, 41.1]]},
                 "duration": 1200, "distance": 16000}
        with patch("filo.tracking.urlopen") as fetch:
            fetch.return_value.__enter__.return_value.read.return_value = json.dumps({
                "routes": [route], "waypoints": [{"distance": 2}, {"distance": 8}]})
            response = self.client.post(endpoint, {"automatic": "1", "destination": "41.1,29.1"})
            self.assertIn("28.7321,41.2749;29.1000,41.1000", fetch.call_args.args[0].full_url)
        data = {"step": "teslim", "plaka": "34 ABC 123", "simulate": "on", "plan": "invalid"}
        self.client.post(self.path, data)
        self.assertFalse(Teslimat.objects.exists())
        data["plan"] = response.json()["signature"]
        self.client.post(self.path, data)
        trip = Teslimat.objects.get()
        self.assertEqual(trip.route["line"][0], [41, 29])
        url = "/odeme/" + signing.dumps(self.r.pk, salt="mrt-payment") + "/"
        self.assertNotContains(self.client.get(url), "delivery-map")
        self.assertContains(self.client.get(url), "Aracın Konumunu Takip Et")
        from .models import RotaMetni
        RotaMetni.objects.update(buton="Rotayı aç", alt_yazi="Öngörülen güzergâh")
        page = self.client.get(url)
        self.assertContains(page, "Rotayı aç")
        self.assertContains(page, "Öngörülen güzergâh · Canlı konum değildir.")
        RotaMetni.objects.update(buton_uyari="tahmini", sayfa_uyari="gps", harita_uyari="ornek")
        self.assertContains(self.client.get(url), "Öngörülen güzergâh · Tahmini rota · Canlı takip yok")
        url += "?rota=1"
        page = self.client.get(url)
        self.assertContains(page, "Rota simülasyonu · GPS verisi içermez")
        self.assertContains(page, "Örnek rota · Gerçek konumu göstermez")
        self.assertNotContains(page, "Simülasyon · Canlı konum değildir")
        self.assertEqual(self.client.get(url).context["simulation"]["plate"], "34ABC123")
        self.assertNotContains(self.client.get(url), "yola çıkmıştır")
        self.assertNotContains(self.client.get(url), "Kirada")
        self.client.post(self.path, {"step": "iade"})
        self.assertFalse(Teslimat.objects.exists())
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_two_rentals_same_model(self):
        other = Rezervasyon.objects.get(pk=self.r.pk)
        other.pk = None
        other.save()
        path = f"/login/admin/filo/rezervasyon/{other.pk}/change/"
        self.client.force_login(self.staff["Finans"])
        for url in (self.path, path):
            self.client.post(url, {"step": "onayla"})
        self.client.force_login(self.staff["Filo"])
        self.client.post(self.path, {"step": "teslim", "plaka": "34 ABC 123"})
        self.client.post(path, {"step": "teslim", "plaka": "34-abc-123"})
        self.assertEqual(Rezervasyon.objects.filter(durum="kirada").count(), 1)
        self.client.post(path, {"step": "teslim", "plaka": "34 ABC 124"})
        self.assertEqual(Rezervasyon.objects.filter(durum="kirada").count(), 2)


class LoginTests(TestCase):
    def test_private_entry(self):
        from django.urls import reverse
        url = "/login/admin/login"
        self.assertEqual(reverse("admin:login"), url)
        self.assertContains(self.client.get(url), 'id="id_username"')
        for path in ("/admin/", "/admin/login/"):
            self.assertEqual(self.client.get(path).status_code, 404)
        for path in ("/", "/sss/", "/hakkimizda/"):
            self.assertNotContains(self.client.get(path), "/admin/")
        self.assertTrue(self.client.get("/login/admin/").url.startswith(url + "?"))


class CatalogTests(TestCase):
    def test_catalog_is_private_by_default(self):
        from django.core.management import call_command
        call_command("katalog")
        call_command("katalog")
        self.assertEqual(Arac.objects.count(), 72)
        self.assertFalse(Arac.objects.filter(aktif=True).exists())
        car = Arac.objects.get(model="Peugeot 5008")
        car.aktif = True
        car.save()
        page = self.client.get("/")
        self.assertContains(page, "7 koltuk")
        self.assertContains(page, "166 L bagaj")
        self.assertNotContains(page, "Renault Clio")


class FleetActionsTests(TestCase):
    def test_bulk(self):
        from django.contrib.auth.models import User
        url = "/login/admin/filo/arac/"
        cars = Arac.objects.all()
        cars.update(aktif=False, ornek=True)
        ids = list(cars.values_list("pk", flat=True))
        payload = {"action": "etkinlestir", "_selected_action": ids, "index": "0"}
        self.client.force_login(User.objects.create(username="staff", is_staff=True))
        self.assertEqual(self.client.post(url, payload).status_code, 403)
        self.client.force_login(User.objects.create_superuser(username="manager"))
        self.assertContains(self.client.get(url), "Tüm araçları seç")
        self.assertContains(self.client.post(url, payload), "örnek katalog")
        self.assertFalse(cars.filter(aktif=True).exists())
        payload["confirm"] = "yes"
        self.client.post(url+"?q=Clio", payload)
        self.assertEqual(cars.filter(aktif=True).count(), 1)
        self.client.post(url, payload)
        self.assertEqual(cars.filter(aktif=True).count(), len(ids))
        self.client.post(url, dict(payload, action="pasife_al", _selected_action=ids[:1]))
        self.assertEqual(cars.filter(aktif=False).count(), 1)


class DriverPrivacyTests(TestCase):
    def test_driver_access(self):
        from django.contrib.auth.models import Permission, User
        from django.core import signing
        from .views import Kisi
        today = timezone.localdate()
        contact = dict(isim="Deneme", telefon="05551234567")
        self.assertFalse(Kisi(contact).is_valid())
        self.assertIn("dogum", Kisi({**contact, **ADDRESS, **DRIVER, "dogum":today}).errors)
        self.client.post("/", dict(arac=Arac.objects.first().pk, vites="Manuel",
            baslangic=today, bitis=today+timedelta(days=1)))
        self.client.post("/bilgiler/", {**contact, **ADDRESS, **DRIVER})
        item = Rezervasyon.objects.get()
        self.assertNotIn(b"00123456", item.surucu_verisi)
        item.durum = "onay"
        item.save()
        token = signing.dumps(item.pk, salt="mrt-payment")
        self.assertNotContains(self.client.get(f"/odeme/{token}/"), "00123456")
        path = f"/login/admin/filo/rezervasyon/{item.pk}/change/"
        user = User.objects.create(username="operator", is_staff=True)
        user.user_permissions.add(Permission.objects.get(codename="view_rezervasyon"))
        self.client.force_login(user)
        self.assertNotContains(self.client.get(path), "00123456")
        user.user_permissions.add(Permission.objects.get(codename="kabis"))
        page = self.client.get(path)
        for value in ("00123456", "ZX99", "24.03.1991"):
            self.assertContains(page, value)
        item.durum = "iade"
        item.save()
        self.assertNotContains(self.client.get(path), "00123456")


class SocialPreviewTests(TestCase):
    def test_public_pages(self):
        for path in ("/", "/sss/", "/hakkimizda/"):
            response = self.client.get(path + "?ref=share")
            self.assertContains(response, 'property="og:image" content="https://uygunotocar.com/static/eyp/eyp-motors.png"')
            self.assertContains(response, f'property="og:url" content="https://uygunotocar.com{path}"')
