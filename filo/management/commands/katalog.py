import csv
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from filo.models import Arac


class Command(BaseCommand):
    help = "Örnek kataloğu ilk kurulumda yükler."

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true")

    @transaction.atomic
    def handle(self, **options):
        cars = Arac.objects.order_by("pk")
        if cars.filter(ornek=True).exists():
            self.stdout.write("Örnek katalog zaten mevcut.")
            return
        initial = list(cars.values_list("model", "fiyat", "detay", "plaka", "depozito", "aktif", "fotograf"))
        expected = [
            ("Renault Clio", 1450, "Benzin · Manuel", None, 3000, True, ""),
            ("Toyota Corolla", 1950, "Hibrit · Otomatik", None, 3000, True, ""),
            ("Dacia Duster", 2450, "Dizel · Otomatik", None, 3000, True, ""),
        ]
        if initial != expected or cars.filter(rezervasyon__isnull=False).exists():
            raise CommandError("Yalnızca yeni kurulumda çalıştırın.")
        source = Path(__file__).resolve().parents[2] / "data" / "katalog.csv"
        seed = list(cars)
        with source.open(encoding="utf-8") as stream:
            for i, row in enumerate(csv.DictReader(stream, delimiter=";")):
                car = seed[i] if i < len(seed) else Arac()
                car.detay = row.pop("yakit") + " · " + row.pop("vites")
                for field, value in row.items():
                    setattr(car, field, value)
                car.yil = "2025–2026"
                car.ornek = True
                car.aktif = options["demo"]
                car.full_clean()
                car.save()
        self.stdout.write(f"{Arac.objects.count()} model")
