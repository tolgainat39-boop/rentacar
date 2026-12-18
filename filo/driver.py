import base64
import json

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings


def cipher():
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
               info=b"eyp-driver-v1").derive(settings.SECRET_KEY.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_driver(data):
    fields = {key: data[key] for key in ("ehliyet_seri", "ehliyet_sira")}
    fields["dogum"] = data["dogum"].strftime("%d.%m.%Y")
    return cipher().encrypt(json.dumps(fields).encode())


def decrypt_driver(value):
    return json.loads(cipher().decrypt(bytes(value)))
