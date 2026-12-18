from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = "Eksik MRT personel gruplarını oluşturur, mevcut rolleri değiştirmez."

    @transaction.atomic
    def handle(self, **options):
        for name, extra in {
            "Çağrı merkezi": ["change_rezervasyon"],
            "Finans": ["finance"],
            "Filo": ["dispatch", "add_arac", "change_arac"],
        }.items():
            group, created = Group.objects.get_or_create(name="MRT · " + name)
            if created:
                for code in ["view_rezervasyon", "view_arac", *extra]:
                    group.permissions.add(Permission.objects.get(
                        content_type__app_label="filo", codename=code))
