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


class OperationsTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User, Group
        from django.core.management import call_command
        call_command("mrt_roles")
        self.staff = {}
        for name in ("Finans", "Filo", "Çağrı merkezi"):
            user = User.objects.create(username=name, is_staff=True)
            user.groups.add(Group.objects.get(name="MRT · " + name))
            self.staff[name] = user
        today = timezone.localdate()
        self.r = Rezervasyon.objects.create(arac=Arac.objects.first(), isim="Örnek",
            baslangic=today, bitis=today+timedelta(days=2), toplam=2500,
            durum="dekont", dekont=b"test", yuklendi=timezone.now())
        self.path = f"/admin/filo/rezervasyon/{self.r.pk}/change/"

    def test_roles_and_lifecycle(self):
        from django.contrib.admin.models import LogEntry
        self.client.force_login(self.staff["Çağrı merkezi"])
        self.assertNotContains(self.client.get("/admin/"), "Onaylı kiralamalar")
        self.assertNotContains(self.client.get(self.path), "Görüntüle")
        self.assertEqual(self.client.get(f"/dekont/{self.r.pk}/").status_code, 404)
        self.assertEqual(self.client.post(self.path, {"step":"onayla"}).status_code, 403)
        for role, step, status in [("Finans","onayla","onay"), ("Filo","teslim","kirada"), ("Filo","iade","iade")]:
            self.client.force_login(self.staff[role])
            self.assertContains(self.client.get(self.path), f'value="{step}"')
            self.assertEqual(self.client.post(self.path, {"step":step}).status_code, 302)
            self.r.refresh_from_db()
            self.assertEqual(self.r.durum, status)
            self.assertEqual(self.client.post(self.path, {"step":step}).status_code, 403)
        self.assertEqual(LogEntry.objects.count(), 3)
        self.client.force_login(self.staff["Finans"])
        self.assertContains(self.client.get("/admin/?gun=invalid"), "2500 ₺")
        result = self.client.post("/admin/filo/rezervasyon/",
            {"action":"rapor", "_selected_action":self.r.pk})
        self.assertIn(b"2500", result.content)
        self.assertNotIn(self.r.isim.encode(), result.content)
