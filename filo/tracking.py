import json
import math
from pathlib import Path
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.core import signing
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import Rezervasyon, Teslimat, RotaMetni


ORIGINS = json.loads((Path(__file__).parent / "data" / "origins.json").read_text(encoding="utf-8"))


def default_origin(address):
    city = address.partition(",")[0].strip().replace("İ", "i").replace("I", "ı").lower()
    return next((entry for name, entry in ORIGINS.items()
                 if name.replace("İ", "i").replace("I", "ı").lower() == city), None)


def point(value):
    lat, lon = map(float, value.split(","))
    if not (35 <= lat <= 43 and 25 <= lon <= 45):
        raise ValueError
    return f"{lon:.4f},{lat:.4f}"


@never_cache
@staff_member_required
@require_POST
def preview(request, pk):
    if not request.user.has_perms(["filo.dispatch", "filo.view_rezervasyon"]):
        return JsonResponse({}, status=403)
    item = get_object_or_404(Rezervasyon, pk=pk, durum="onay")
    origin = default_origin(item.adres) if request.POST.get("automatic") == "1" else None
    try:
        start = point(",".join(map(str, origin["point"])) if origin else request.POST.get("origin", ""))
        end = point(request.POST.get("destination", ""))
    except ValueError:
        return JsonResponse({"error": "Türkiye içinde iki nokta seçin."}, status=400)
    url = f"{settings.ROUTING_URL}/route/v1/driving/{start};{end}?overview=simplified&geometries=geojson"
    try:
        with urlopen(Request(url, headers={"User-Agent": "EYP-Motors/1.0 (uygunotocar.com)"}), timeout=7) as response:
            data = json.loads(response.read(1500000))
        route = data["routes"][0]
        line = [[lat, lon] for lon, lat in route["geometry"]["coordinates"]]
        if (len(line) < 2 or not 0 < route["duration"] < 172800 or not route["distance"] > 0
                or any(not math.isfinite(v) for pair in line for v in pair)
                or data["waypoints"][0]["distance"] > (3000 if origin else 1000)
                or data["waypoints"][-1]["distance"] > 1000):
            raise ValueError
        plan = dict(line=line, seconds=route["duration"], meters=route["distance"])
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return JsonResponse({"error": "Rota alınamadı. Yola yakın iki nokta seçip tekrar deneyin."}, status=422)
    return JsonResponse({"route": plan, "signature": signing.dumps(plan, salt=f"route-{pk}", compress=True)})


def create_trip(item, data):
    route = signing.loads(data.get("plan", ""), salt=f"route-{item.pk}", max_age=3600)
    Teslimat.objects.create(reservation=item, route=route)


def progress(trip, now):
    # At each adjustment anchor the marker to its current fraction of the route.
    clock = trip.route.get("clock", {})
    anchor = clock.get("anchor", trip.started.timestamp())
    duration = clock.get("duration", trip.route["seconds"])
    paused = clock.get("paused", False)
    elapsed = 0 if paused else max(0, now - anchor)
    remaining = max(0, duration - elapsed)
    fraction = 1 - (1 - clock.get("fraction", 0)) * remaining / duration
    return fraction, remaining, paused


def adjust(trip, action, minutes):
    now = timezone.now().timestamp()
    fraction, remaining, paused = progress(trip, now)
    if not remaining:
        raise ValueError("Simülasyon sona erdi.")
    if action in ("pause", "resume"):
        paused = action == "pause"
    elif action in ("add", "subtract"):
        if not minutes.isdecimal() or len(minutes) > 3 or not 1 <= int(minutes) <= 720:
            raise ValueError("1 ile 720 arasında dakika girin.")
        remaining += int(minutes) * (60 if action == "add" else -60)
        if remaining <= 0 or remaining > 172800:
            raise ValueError("Kalan süre sıfırdan büyük ve en fazla 48 saat olmalı.")
    else:
        raise ValueError("Geçersiz işlem.")
    trip.route["clock"] = dict(anchor=now, fraction=fraction, duration=remaining, paused=paused)
    trip.save(update_fields=["route"])


def status(item):
    result = {"state": item.customer_state}
    if item.durum == "kirada" and hasattr(item, "teslimat"):
        trip = item.teslimat
        fraction, remaining, paused = progress(trip, timezone.now().timestamp())
        result.update(route=trip.route, plate=item.teslim_plaka, fraction=fraction,
                      remaining=remaining, paused=paused,
                      revision=trip.route.get("clock", {}).get("anchor", 0))
    return result


@never_cache
@staff_member_required
@require_POST
def destination(request, pk):
    from .destination import locate
    if not request.user.has_perms(["filo.dispatch", "filo.view_rezervasyon"]):
        return JsonResponse({}, status=403)
    item = get_object_or_404(Rezervasyon, pk=pk, durum="onay")
    try:
        result = locate(item.adres)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return JsonResponse({}, status=503)
    return JsonResponse(result or {})
