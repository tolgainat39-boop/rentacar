from django.db import migrations


def seed(apps, schema_editor):
    car = apps.get_model("filo", "Arac")
    for model, detay, fiyat in [
        ("Renault Clio", "Benzin · Manuel", 1450),
        ("Toyota Corolla", "Hibrit · Otomatik", 1950),
        ("Dacia Duster", "Dizel · Otomatik", 2450),
    ]:
        car.objects.create(model=model, detay=detay, fiyat=fiyat)


class Migration(migrations.Migration):
    dependencies = [("filo", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
