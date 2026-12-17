from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from .models import Arac, Rezervasyon


class BookingTests(TestCase):
    def setUp(self):
        self.car = Arac.objects.first()
        self.today = timezone.localdate()

    def book(self, start, end):
        return self.client.post("/", dict(arac=self.car.pk, isim="Test Kullanıcı",
            telefon="05551234567", baslangic=self.today + timedelta(days=start),
            bitis=self.today + timedelta(days=end), toplam=1), follow=True)

    def test_price_and_overlap(self):
        self.assertContains(self.book(0, 2), "kaydedildi")
        self.assertEqual(Rezervasyon.objects.get().toplam, self.car.fiyat * 2)
        self.assertContains(self.book(1, 3), "dolu")
        self.assertContains(self.book(2, 3), "kaydedildi")
        self.assertEqual(Rezervasyon.objects.count(), 2)

    def test_invalid_dates_and_inactive(self):
        self.book(-1, 1)
        self.book(1, 1)
        self.car.aktif = False
        self.car.save()
        self.book(1, 2)
        self.assertFalse(Rezervasyon.objects.exists())
