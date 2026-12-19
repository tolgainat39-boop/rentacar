"""Resolve Turkish delivery addresses without forwarding free-form customer notes."""
import json
import re
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache
from django.utils.crypto import salted_hmac


def normal(value):
    text = unicodedata.normalize("NFKD", (value or "").lower().replace("ı", "i"))
    return " ".join(re.findall("[a-z0-9]+", text))


STREET = re.compile(
    r"^([\w .'-]{1,75}?)\s*(?<![a-zçğıöşü])(sokak|sokağı|sok|sk|caddesi|cadde|cad|cd|bulvarı|bulvar|blv|bulv)\b"
    r"[.,\s]*(?:(?:no|numara|bina no|kapı no)\s*[:.]?\s*)?(\d{1,4}[a-z]?)?(?!\d)", re.I)


def search(query):
    key = "destination:" + salted_hmac("street", query).hexdigest()
    result = cache.get(key)
    if result is None:
        url = settings.GEOCODER_URL + "?" + urlencode({"q": query, "limit": 12})
        req = Request(url, headers={"User-Agent": "EYP-Motors/1.0 (uygunotocar.com)"})
        with urlopen(req, timeout=3) as response:
            result = json.loads(response.read(250000))["features"]
        cache.set(key, result, 3600 if result else 300)
    return result


def locate(address):
    parts = [part.strip() for part in address.split(",", 3)]
    if len(parts) != 4 or not all(parts[:3]):
        return None
    city, district, area, detail = parts
    area = re.split(r"\s+mah(?:allesi)?\b|\s*\(", area, flags=re.I)[0]
    match = STREET.match(detail)
    queries = []
    number = street = ""
    if match and not re.search(r"\b(?:daire|kat|tel|telefon|d)\b|\d{7,}", match[1], re.I):
        name, kind, number = match.groups()
        suffix = {"s": "Sokak", "c": "Caddesi", "b": "Bulvarı"}[kind[0].lower()]
        street = f"{name.strip()} {suffix}"
        queries.append((f"{street} {number or ''} {area}", "street"))
        if number:
            queries.append((f"{street} {area}", "street"))
    queries.extend([(area, "area"), ("", "district")])
    for prefix, level in queries:
        query = " ".join(f"{prefix} {district} {city}".split())
        candidates = []
        for feature in search(query):
            p = feature["properties"]
            if p.get("countrycode") != "TR" or normal(p.get("state")) != normal(city):
                continue
            places = {normal(p.get(k)) for k in ("city", "county", "district", "locality")}
            place = p.get("osm_key") in ("place", "boundary")
            if place:
                places.add(normal(p.get("name")))
            if normal(district) not in places:
                continue
            lon, lat = feature["geometry"]["coordinates"]
            if not (35 <= lat <= 43 and 25 <= lon <= 45):
                continue
            point = [lat, lon]
            if level == "district":
                if place and normal(p.get("name")) in (normal(city), normal(district)):
                    return dict(point=point, label="Yaklaşık · İlçe merkezi")
                continue
            if normal(area) not in places:
                continue
            if level == "area":
                if place and normal(p.get("name")) == normal(area):
                    return dict(point=point, label="Yaklaşık · Mahalle merkezi")
                continue
            road = p.get("street") or (p.get("name") if p.get("osm_key") == "highway" else "")
            if normal(road) != normal(street):
                continue
            house = str(p.get("housenumber", ""))
            if number and normal(house) == normal(number):
                return dict(point=point, label="Sokak ve bina numarası eşleşti")
            distance = 100000
            if number and re.match(r"^\d{1,5}\b", house):
                distance = abs(int(re.match(r"\d+", number)[0]) - int(re.match(r"\d+", house)[0]))
            candidates.append((distance, point))
        if candidates:
            return dict(point=min(candidates, key=lambda row: row[0])[1], label="Yaklaşık · Aynı sokak")
    return None
