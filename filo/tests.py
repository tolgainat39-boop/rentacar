from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from .models import Arac, Rezervasyon


class BookingTests(TestCase):
    def setUp(self):
        self.car = Arac.objects.first()
        self.today = timezone.localdate()

    def book(self, start, end):
        response = self.client.post("/", dict(arac=self.car.pk, adres="Test adresi İstanbul",
            baslangic=self.today + timedelta(days=start), bitis=self.today + timedelta(days=end)))
        if response.status_code != 302:
            return response
        return self.client.post("/bilgiler/", dict(isim="Test Kullanıcı", telefon="05551234567", toplam=1), follow=True)

    def test_price_and_overlap(self):
        self.assertContains(self.book(0, 2), "Onay bekliyor")
        self.assertEqual(Rezervasyon.objects.get().toplam, self.car.fiyat * 2)
        self.assertContains(self.book(1, 3), "dolu")
        self.assertContains(self.book(2, 3), "Onay bekliyor")
        self.assertEqual(Rezervasyon.objects.count(), 2)

    def test_invalid_dates_and_inactive(self):
        self.book(-1, 1)
        self.book(1, 1)
        self.car.aktif = False
        self.car.save()
        self.book(1, 2)
        self.assertFalse(Rezervasyon.objects.exists())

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
        path = f"/admin/filo/rezervasyon/{item.pk}/change/"
        self.assertContains(staff.get(path), "etkinleştirin")
        Hesap.objects.create(alici="Test", iban="TEST", aktif=True)
        page = staff.get(path)
        self.assertContains(page, "wa.me/905551234567")
        url = page.context["link"].split("testserver")[1]
        self.assertContains(self.client.get(url), "Havale")
        self.assertEqual(self.client.get(url.replace("odeme/", "odeme/x")).status_code, 404)
        with patch("django.core.signing.time.time", return_value=9999999999):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertContains(self.client.post(url, {"belge": SimpleUploadedFile("x.png", b"bad")}), "Geçerli")
        data = BytesIO()
        Image.new("RGB", (20,20)).save(data, "PNG")
        upload = SimpleUploadedFile("x.png", data.getvalue())
        self.assertContains(self.client.post(url, {"belge": upload}, follow=True), "alındı")
        self.assertEqual(staff.get("/bildirim/").json()["count"], 1)
        self.assertContains(staff.get("/admin/"), "updateAlerts")
        receipt = f"/dekont/{item.pk}/"
        self.assertEqual(self.client.get(receipt).status_code, 302)
        self.assertEqual(staff.get(receipt)["Content-Type"], "image/jpeg")
        self.assertNotContains(self.client.post(url, {}), "Dekontu gönder")
        staff.post("/admin/filo/rezervasyon/", {"action":"onayla", "_selected_action":item.pk})
        self.assertContains(self.client.get(url), "onaylandı")
        self.assertEqual(staff.get("/bildirim/").json()["count"], 0)
