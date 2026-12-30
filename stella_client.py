#!/usr/bin/env python3
"""Meta Stella Bloks registration and phone confirmation resend client.

Built by comparing captured request/response traces in 1MET4/1 and 1MET4/2.
Requires: pip install httpx zstandard (zstandard optional on Python 3.14+ with compression.zstd)
"""

from __future__ import annotations

import argparse
import datetime as _dt
import gzip
import json
import random
import re
import secrets
import string
import subprocess
import sys
import time
import urllib.parse
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    from curl_cffi import requests as _cffi_requests
except ImportError:
    _cffi_requests = None

import httpx

try:
    from compression import zstd as _pyzstd  # Python 3.14+
except ImportError:
    _pyzstd = None

try:
    import zstandard as _zstd
except ImportError:
    _zstd = None


ENDPOINT = "https://meta.graph.meta.com/graphql?locale=en_US"
OAUTH_TOKEN = "OAuth FRL|388177446008673|083800dd7efbbd42eab18c9886d79c18"
USER_AGENT = (
    "Dalvik/2.1.0 (Linux; U; Android 10; Primo R8 Build/QP1A.190711.020) "
    "[FBAN/StellaForAndroid;FBAV/302.0.0.22.166;FBPN/com.facebook.stella;"
    "FBLC/en_US;FBBV/1131092359;FBCR/Grameenphone;FBMF/WALTON;FBBD/WALTON;"
    "FBDV/Primo R8;FBSV/10;FBCA/armeabi-v7a:armeabi;"
    "FBDM/{density=2.0,width=720,height=1523};FBSN/Android;]"
)

_DEVICE_SPECS = [
    ("samsung", "samsung", "SM-A145{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2408, 3)], (3400, 4400)),
    ("samsung", "samsung", "SM-A155{v}", ["14", "15"], "arm64-v8a:armeabi-v7a:armeabi", [(3.0, 1080, 2340, 3)], (3800, 6200)),
    ("samsung", "samsung", "SM-A256{v}", ["14", "15"], "arm64-v8a:armeabi-v7a:armeabi", [(3.0, 1080, 2340, 3)], (5400, 8192)),
    ("samsung", "samsung", "SM-A346{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(3.0, 1080, 2340, 3)], (5600, 8192)),
    ("samsung", "samsung", "SM-A546{v}", ["13", "14", "15"], "arm64-v8a:armeabi-v7a:armeabi", [(3.0, 1080, 2340, 3)], (5800, 8192)),
    ("samsung", "samsung", "SM-A047{v}", ["12", "13"], "armeabi-v7a:armeabi", [(2.0, 720, 1600, 2)], (2600, 4096)),
    ("samsung", "samsung", "SM-A055{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.0, 720, 1600, 2)], (3400, 4400)),
    ("samsung", "samsung", "SM-M146{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2408, 3)], (3600, 6144)),
    ("samsung", "samsung", "SM-S911{v}", ["13", "14", "15"], "arm64-v8a:armeabi-v7a:armeabi", [(3.0, 1080, 2340, 3)], (7400, 8192)),
    ("Xiaomi", "Redmi", "23021RAA2{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.75, 1080, 2400, 3)], (5400, 8192)),
    ("Xiaomi", "Redmi", "2201117T{v}", ["11", "12", "13"], "arm64-v8a:armeabi-v7a:armeabi", [(2.75, 1080, 2400, 3)], (3800, 6144)),
    ("Xiaomi", "Redmi", "23129RAA4{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.75, 1080, 2400, 3)], (5600, 8192)),
    ("Xiaomi", "Redmi", "23106RN0D{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.0, 720, 1600, 2)], (3400, 4400)),
    ("Xiaomi", "POCO", "23049PCD8{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(3.0, 1080, 2400, 3)], (7400, 12288)),
    ("Xiaomi", "POCO", "2311DRK48{v}", ["14", "15"], "arm64-v8a:armeabi-v7a:armeabi", [(3.0, 1220, 2712, 3)], (7600, 12288)),
    ("TECNO", "TECNO", "BG6{v}", ["13", "14"], "armeabi-v7a:armeabi", [(2.0, 720, 1612, 2)], (2700, 4096)),
    ("TECNO", "TECNO", "KL4{v}", ["14"], "armeabi-v7a:armeabi", [(2.0, 720, 1600, 2)], (2800, 4096)),
    ("TECNO", "TECNO", "CK6{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2460, 3)], (5600, 8192)),
    ("TECNO", "TECNO", "LI7{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2460, 3)], (5600, 8192)),
    ("Infinix", "Infinix", "X6711{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(3.0, 1080, 2460, 3)], (5400, 8192)),
    ("Infinix", "Infinix", "X6525{v}", ["13", "14"], "armeabi-v7a:armeabi", [(2.0, 720, 1612, 2)], (2700, 4096)),
    ("Infinix", "Infinix", "X6831{v}", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2400, 3)], (5600, 8192)),
    ("Google", "google", "Pixel 6a", ["13", "14", "15"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2400, 3)], (5400, 6144)),
    ("Google", "google", "Pixel 7", ["13", "14", "15"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2400, 3)], (7200, 8192)),
    ("Google", "google", "Pixel 7a", ["13", "14", "15"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2400, 3)], (7200, 8192)),
    ("Google", "google", "Pixel 8", ["14", "15"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2400, 3)], (7400, 8192)),
    ("realme", "realme", "RMX3630", ["12", "13"], "arm64-v8a:armeabi-v7a:armeabi", [(2.0, 720, 1600, 2)], (3400, 6144)),
    ("realme", "realme", "RMX3760", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2400, 3)], (5400, 8192)),
    ("realme", "realme", "RMX3834", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.0, 720, 1600, 2)], (3600, 6144)),
    ("OPPO", "OPPO", "CPH2477", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.0, 720, 1612, 2)], (3400, 6144)),
    ("OPPO", "OPPO", "CPH2591", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2400, 3)], (5600, 8192)),
    ("vivo", "vivo", "V2227", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(3.0, 1080, 2400, 3)], (5600, 8192)),
    ("vivo", "vivo", "V2310", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.0, 720, 1612, 2)], (3600, 6144)),
    ("itel", "itel", "A665L", ["13", "14"], "armeabi-v7a:armeabi", [(2.0, 720, 1612, 2)], (2600, 4096)),
    ("itel", "itel", "S666LN", ["13", "14"], "armeabi-v7a:armeabi", [(2.0, 720, 1612, 2)], (3400, 4400)),
    ("motorola", "motorola", "moto g54 5G", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.625, 1080, 2400, 3)], (5600, 8192)),
    ("motorola", "motorola", "moto g24", ["14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.0, 720, 1612, 2)], (3400, 4400)),
    ("OnePlus", "OnePlus", "CPH2449", ["13", "14", "15"], "arm64-v8a:armeabi-v7a:armeabi", [(3.0, 1080, 2412, 3)], (7400, 16384)),
    ("HMD Global", "Nokia", "Nokia G42 5G", ["13", "14"], "arm64-v8a:armeabi-v7a:armeabi", [(2.0, 720, 1612, 2)], (3600, 6144)),
]

_ANDROID_API_MAP = {"10": 29, "11": 30, "12": 31, "13": 33, "14": 34, "15": 35}
_MODEL_VARIANTS = ("F", "B", "E", "U", "G", "Y", "N", "H", "")

_BUILD_PREFIXES = {
    29: ("QP1A", "QKQ1"),
    30: ("RP1A", "RKQ1"),
    31: ("SP1A", "SKQ1"),
    32: ("SQ1A", "TP1A"),
    33: ("TP1A", "TQ3A"),
    34: ("UP1A", "UQ1A"),
    35: ("AP2A", "AP3A", "BP1A"),
}

_CARRIERS = ("Orange SL", "Africell", "QCell", "MTN", "Airtel", "Vodafone", "Singtel", "Grameenphone", "Glo", "Robi")
_TLS_PROFILES = ("chrome131_android", "chrome124", "chrome131", "chrome120", "chrome123", "chrome133a", "chrome116")

_ADJ_POOL = (
    "swift", "bright", "calm", "bold", "keen", "crisp", "pure", "warm", "wild", "wise",
    "fair", "mint", "gold", "jade", "ruby", "blue", "silver", "amber", "coral", "solar",
    "lunar", "nova", "apex", "zen", "echo", "aero", "urban", "royal", "prime", "noble",
    "quiet", "rapid", "vivid", "lucid", "clear", "solid", "fresh", "brave", "lucky", "smart",
    "sleek", "grand", "sharp", "true", "free", "mega", "hyper", "ultra", "cyber", "pixel",
    "frost", "storm", "cloud", "flame", "spark", "drift", "glide", "atlas", "titan", "orion",
)
_NOUN_POOL = (
    "falcon", "tiger", "panther", "eagle", "hawk", "wolf", "fox", "lynx", "otter", "koala",
    "panda", "zebra", "lion", "bear", "deer", "hare", "swan", "crane", "heron", "finch",
    "robin", "wren", "raven", "owl", "kite", "dove", "seal", "whale", "orca", "shark",
    "coral", "pearl", "cedar", "maple", "oak", "pine", "birch", "lotus", "iris", "sage",
    "river", "ocean", "ridge", "peak", "crest", "trail", "orbit", "comet", "star", "pulse",
    "wave", "breeze", "zephyr", "horizon", "beacon", "vertex", "matrix", "prism", "quartz", "onyx",
)


def generate_unique_username() -> str:
    """Generate a high-entropy (>10^13 combinations) valid Meta username."""
    adj = secrets.choice(_ADJ_POOL)
    noun = secrets.choice(_NOUN_POOL)
    num = secrets.randbelow(10_000_000)
    tag = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(4))
    return f"{adj}_{noun}_{num:07d}_{tag}"


def generate_unique_password(length: int = 15) -> str:
    """Generate a cryptographically random strong password per account."""
    uppers = string.ascii_uppercase
    lowers = string.ascii_lowercase
    digits = string.digits
    syms = "!@#$%&*"
    all_chars = uppers + lowers + digits + syms
    chars = [
        secrets.choice(uppers),
        secrets.choice(uppers),
        secrets.choice(lowers),
        secrets.choice(lowers),
        secrets.choice(digits),
        secrets.choice(digits),
        secrets.choice(syms),
    ]
    chars.extend(secrets.choice(all_chars) for _ in range(max(4, length - len(chars))))
    # Cryptographic Fisher-Yates shuffle
    for i in range(len(chars) - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        chars[i], chars[j] = chars[j], chars[i]
    return "".join(chars)


@dataclass
class DeviceProfile:
    manufacturer: str
    brand: str
    model: str
    build_id: str
    android_version: str
    api_level: int
    arch: str
    density: float
    width: int
    height: int
    pixel_ratio: int
    gpu_memory_mb: int
    carrier: str
    impersonate: str

    @property
    def user_agent(self) -> str:
        d_str = f"{self.density:g}" if self.density % 1 else f"{self.density:.1f}"
        return (
            f"Dalvik/2.1.0 (Linux; U; Android {self.android_version}; {self.model} Build/{self.build_id}) "
            f"[FBAN/StellaForAndroid;FBAV/302.0.0.22.166;FBPN/com.facebook.stella;"
            f"FBLC/en_US;FBBV/1131092359;FBCR/{self.carrier};FBMF/{self.manufacturer};"
            f"FBBD/{self.brand};FBDV/{self.model};FBSV/{self.android_version};FBCA/{self.arch};"
            f"FBDM/{{density={d_str},width={self.width},height={self.height}}};FBSN/Android;]"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "manufacturer": self.manufacturer,
            "brand": self.brand,
            "model": self.model,
            "build_id": self.build_id,
            "android_version": self.android_version,
            "api_level": self.api_level,
            "arch": self.arch,
            "density": self.density,
            "width": self.width,
            "height": self.height,
            "pixel_ratio": self.pixel_ratio,
            "gpu_memory_mb": self.gpu_memory_mb,
            "carrier": self.carrier,
            "impersonate": self.impersonate,
            "user_agent": self.user_agent,
        }


def default_device_profile() -> DeviceProfile:
    return DeviceProfile(
        manufacturer="WALTON",
        brand="WALTON",
        model="Primo R8",
        build_id="QP1A.190711.020",
        android_version="10",
        api_level=29,
        arch="armeabi-v7a:armeabi",
        density=2.0,
        width=720,
        height=1523,
        pixel_ratio=3,
        gpu_memory_mb=3831,
        carrier="Grameenphone",
        impersonate="chrome124",
    )


def random_device_profile() -> DeviceProfile:
    mf, br, model_tpl, av_list, arch, disp_list, gpu_rng = secrets.choice(_DEVICE_SPECS)
    var = secrets.choice(_MODEL_VARIANTS)
    model = model_tpl.format(v=var) if "{v}" in model_tpl else model_tpl
    av = secrets.choice(av_list)
    api = _ANDROID_API_MAP[av]
    dens, w, h, px = secrets.choice(disp_list)
    pfx = secrets.choice(_BUILD_PREFIXES.get(api, ("TP1A",)))
    yr = 20 + secrets.randbelow(6)
    mo = 1 + secrets.randbelow(12)
    dy = 1 + secrets.randbelow(28)
    patch = 1 + secrets.randbelow(999)
    build_id = f"{pfx}.{yr:02d}{mo:02d}{dy:02d}.{patch:03d}"
    gpu = gpu_rng[0] + secrets.randbelow(max(1, gpu_rng[1] - gpu_rng[0] + 1))
    return DeviceProfile(
        manufacturer=mf,
        brand=br,
        model=model,
        build_id=build_id,
        android_version=av,
        api_level=api,
        arch=arch,
        density=dens,
        width=w,
        height=h,
        pixel_ratio=px,
        gpu_memory_mb=gpu,
        carrier=secrets.choice(_CARRIERS),
        impersonate=secrets.choice(_TLS_PROFILES),
    )


def random_birthday() -> str:
    year = 1989 + secrets.randbelow(15)
    month = 1 + secrets.randbelow(12)
    day = 1 + secrets.randbelow(28)
    return f"{year:04d}-{month:02d}-{day:02d}"
ANALYTICS_TAGS = (
    '{"network_tags":{"product":"830547164036012","request_category":"graphql",'
    '"purpose":"none","retry_attempt":"0"}}'
)
ANALYTICS_TAGS_FETCH = (
    '{"network_tags":{"product":"830547164036012","request_category":"api",'
    '"purpose":"fetch","retry_attempt":"0"}}'
)

AR_GENAI_ENDPOINT = "https://ar-genai.graph.meta.com/graphql"
PWD_KEY_FETCH_ENDPOINT = "https://ar-genai.graph.meta.com/pwd_key_fetch"
AR_OAUTH_TOKEN = "OAuth AR|306760944872162|a919421a55a8ea18080ab2f10f57f1be"
DOC_ID_ATTESTATION = "2501628034685063553450394583"

# Captured hardware key-attestation proof from device session 2 ([11508])
DEFAULT_AKA_BUNDLE = {
    "signature": "MEYCIQDKrvHqeCAODKTd3jNz6AEgfBsyLshawXfz96kYHXif3wIhALQzdLtotEde70XdS2s9yCu0_3awS5scTx6RwleZfrKP",
    "data": "eyJ0aW1lIjoiMTc5Njk3ODgxMTUyNiIsImhhc2giOiJfVmdWTjAzLTM2UGJBRUxuN0lsVG10akFyc0Q1SF9PMHU5RVc2YmhXckl3IiwiYXBwX2lkIjoiODMwNTQ3MTY0MDM2MDEyIn0",
    "certificate_chain": (
        "-----BEGIN CERTIFICATE-----\n"
        "MIIC0DCCAnWgAwIBAgIBATAKBggqhkjOPQQDAjA5MQwwCgYDVQQKEwNURUUxKTAnBgNVBAMTIDky\n"
        "ZjFmNWE3NWU2Y2MyOWVmZDc5YWY2NjgyYmRiYmE3MB4XDTcwMDEwMTAwMDAwMFoXDTk5MTIzMTIz\n"
        "NTk1OVowHzEdMBsGA1UEAwwUQW5kcm9pZCBLZXlzdG9yZSBLZXkwWTATBgcqhkjOPQIBBggqhkjO\n"
        "PQMBBwNCAARfp+3jQrsIqQ70cN8/vFX90DXmYqykM0llRG7+E0MTInqcraS7ci2qJEZO6N3T420v\n"
        "sHqhCv+xEUT8Ft5pd8rno4IBhjCCAYIwCwYDVR0PBAQDAgCAMIIBcQYKKwYBBAHWeQIBEQSCAWEw\n"
        "ggFdAgEDCgEBAgEECgEBBE17InRpbWUiOiIxNzk2OTc4ODExNTI2IiwiaGFzaCI6Il9WZ1ZOMDMt\n"
        "MzZQYkFFTG43SWxUbXRqQXJzRDVIX08wdTlFVzZiaFdySXcifQQAMFe/hT0IAgYBomRIoHi/hUVH\n"
        "BEUwQzEdMBsEE2NvbS5mYWNlYm9vay5zdGVsbGECBDnUHWgxIgQggbBIh+jriiCfLl5AQq3PaWv3\n"
        "Uemavb2hMrZhZ/3KlDEwgaShCDEGAgECAgEDogMCAQOjBAICAQClBTEDAgEEqgMCAQG/g3cCBQC/\n"
        "hT4DAgEAv4VATDBKBCDqravE5hU8+dUyZair9hmUIc8jBO2aPNK7B6RIcmqO1gEB/woBAAQgPdiB\n"
        "cdNmtt58FAdLvv6Nf0Z/AEqfRqA89+VK74/tYu6/hUEFAgMBhqC/hUIFAgMDF3O/hU4GAgQBNSjx\n"
        "v4VPBgIEATUo8TAKBggqhkjOPQQDAgNJADBGAiEAiU+xyAG0juYNwS5nqX+Wbou5giZWs2ae8jaC\n"
        "M3LvZ1sCIQDExzApf5d7B3touyYY4I0P9Lwn/0rDte6TPa+0mqquTA==\n"
        "-----END CERTIFICATE-----\n"
        "-----BEGIN CERTIFICATE-----\n"
        "MIICOTCCAd6gAwIBAgIRAJLx9adebMKe/XmvZoK9u6cwCgYIKoZIzj0EAwIwKTETMBEGA1UEChMK\n"
        "R29vZ2xlIExMQzESMBAGA1UEAxMJRHJvaWQgQ0EzMB4XDTI2MTIwMTAzNDUwNFoXDTI2MTIxMzE2\n"
        "MjUzMlowOTEMMAoGA1UEChMDVEVFMSkwJwYDVQQDEyA5MmYxZjVhNzVlNmNjMjllZmQ3OWFmNjY4\n"
        "MmJkYmJhNzBZMBMGByqGSM49AgEGCCqGSM49AwEHA0IABJStjd8GDalax8Hbwe0Ll8IjdVx2M+52\n"
        "v6qdP0aizvaKLk2xqivx0mjeHwCEgceF41o+nMwslLjrRmhKhCIaOySjgdYwgdMwHQYDVR0OBBYE\n"
        "FCpiosQx1w4i4H671qfPNqUyNLTTMB8GA1UdIwQYMBaAFHOAnaYN8JYceMUsv9OCnsvqa8hhMA8G\n"
        "A1UdEwEB/wQFMAMBAf8wDgYDVR0PAQH/BAQDAgIEMHAGCisGAQQB1nkCAR4EYqMBAQNnT25lUGx1\n"
        "cwWjAWhBUFBST1ZFRAJ4QDQ3ZWY1ZTI3MmJjMTBkZTEyNDk0Y2NiYzYzY2Q5YTM0OTNhZDViYWE0\n"
        "N2UwZTMzZjJmY2VhOThhYTM4NmYwZjcGZVBIT05FMAoGCCqGSM49BAMCA0kAMEYCIQC5Ze+IfY7S\n"
        "8jHyoyEHAAvxYboTmtRYMnJP3yAi091rlwIhAPDtghlY96QDszaRbnkHreP3eNS3lbMMrE3cdRss\n"
        "jqO6\n"
        "-----END CERTIFICATE-----\n"
        "-----BEGIN CERTIFICATE-----\n"
        "MIIC8DCCAnWgAwIBAgITLqDSvKJeH/EprmWTUZ0cL9M/bzAKBggqhkjOPQQDAzApMRMwEQYDVQQK\n"
        "EwpHb29nbGUgTExDMRIwEAYDVQQDEwlEcm9pZCBDQTIwHhcNMjYxMjAyMTk1MzExWhcNMjcwMjEw\n"
        "MTk1MzEwWjApMRMwEQYDVQQKEwpHb29nbGUgTExDMRIwEAYDVQQDEwlEcm9pZCBDQTMwWTATBgcq\n"
        "hkjOPQIBBggqhkjOPQMBBwNCAAQ0m8QWRE2Ogj35RoGUR4EuAJNUr0vei7pCDZG3R5HJakk/697Y\n"
        "6Evq+AeYOtCwyY47Nj4uW8f38okOeVf1FQdRo4IBejCCAXYwDgYDVR0PAQH/BAQDAgIEMA8GA1Ud\n"
        "EwEB/wQFMAMBAf8wHQYDVR0OBBYEFHOAnaYN8JYceMUsv9OCnsvqa8hhMB8GA1UdIwQYMBaAFEUg\n"
        "Mj4fpvmPHNXDRy7UelD+O6jgMIGNBggrBgEFBQcBAQSBgDB+MHwGCCsGAQUFBzAChnBodHRwOi8v\n"
        "cHJpdmF0ZWNhLWNvbnRlbnQtNjliMjM5YWYtMDAwMC0yNjNiLWI4MjktMTRjMTRlZjY1NmY4LnN0\n"
        "b3JhZ2UuZ29vZ2xlYXBpcy5jb20vNmU5NWE0ODg0M2NkZjI2NTZjOTMvY2EuY3J0MIGCBgNVHR8E\n"
        "ezB5MHegdaBzhnFodHRwOi8vcHJpdmF0ZWNhLWNvbnRlbnQtNjliMjM5YWYtMDAwMC0yNjNiLWI4\n"
        "MjktMTRjMTRlZjY1NmY4LnN0b3JhZ2UuZ29vZ2xlYXBpcy5jb20vNmU5NWE0ODg0M2NkZjI2NTZj\n"
        "OTMvY3JsLmNybDAKBggqhkjOPQQDAwNpADBmAjEA5SUs039rniqj+bfQt6/4xJuXD2kYqsxlWMJy\n"
        "hqUB8NJ0px5ZeM0KfTmbTdmFFj98AjEAvVkX4HrSddBMC72zGZQ17n1cDS8HG8pcIgDyMsFp+gY+\n"
        "U8dWWiUIgCSYVIkodSQq\n"
        "-----END CERTIFICATE-----\n"
        "-----BEGIN CERTIFICATE-----\n"
        "MIICZTCCAeugAwIBAgIRALGEywXsUP3JhfDsUyl8+CMwCgYIKoZIzj0EAwMwUjEcMBoGA1UEAwwT\n"
        "S2V5IEF0dGVzdGF0aW9uIENBMTEQMA4GA1UECwwHQW5kcm9pZDETMBEGA1UECgwKR29vZ2xlIExM\n"
        "QzELMAkGA1UEBhMCVVMwHhcNMjYwMjA5MTk1NzEwWhcNMjkwMjA4MTk1NzEwWjApMRMwEQYDVQQK\n"
        "EwpHb29nbGUgTExDMRIwEAYDVQQDEwlEcm9pZCBDQTIwdjAQBgcqhkjOPQIBBgUrgQQAIgNiAAT1\n"
        "9+tRAlmwuauVyRrgHqykkymaEkOS1IYSoXAQyBRvUNEnY5FGqmi44dOWcqMxu0uIbB3in5TD3GsR\n"
        "1NBmi3f//mI0aiARbBtdP3YaIff8yy076NY9dPMnBiCMIwjRR2Cjga0wgaowRwYDVR0fBEAwPjA8\n"
        "oDqgOIY2aHR0cHM6Ly9hbmRyb2lkLmdvb2dsZWFwaXMuY29tL2F0dGVzdGF0aW9uL2tleV9jYTEu\n"
        "Y3JsMB0GA1UdDgQWBBRFIDI+H6b5jxzVw0cu1HpQ/juo4DAOBgNVHQ8BAf8EBAMCAQYwDwYDVR0T\n"
        "AQH/BAUwAwEB/zAfBgNVHSMEGDAWgBRSMrss+0ZDm9zWgakOZWbgNEHqQDAKBggqhkjOPQQDAwNo\n"
        "ADBlAjBfOXmY1+SCcT/oWL17AuVS7uoxMXssLksjChHT+VhTMpWu9J42x3G20hHVGTj+3ZICMQDB\n"
        "YZjd7+vfuyLVCZkTX7wlvjcRJjvrEWyxvkZE5vlq8c3lwH9JyNBP3OeTd3o8IJs=\n"
        "-----END CERTIFICATE-----\n"
        "-----BEGIN CERTIFICATE-----\n"
        "MIICIjCCAaigAwIBAgIRAISp0Cl7DrWK5/8OgN52BgUwCgYIKoZIzj0EAwMwUjEcMBoGA1UEAwwT\n"
        "S2V5IEF0dGVzdGF0aW9uIENBMTEQMA4GA1UECwwHQW5kcm9pZDETMBEGA1UECgwKR29vZ2xlIExM\n"
        "QzELMAkGA1UEBhMCVVMwHhcNMjUwNzE3MjIzMjE4WhcNMzUwNzE1MjIzMjE4WjBSMRwwGgYDVQQD\n"
        "DBNLZXkgQXR0ZXN0YXRpb24gQ0ExMRAwDgYDVQQLDAdBbmRyb2lkMRMwEQYDVQQKDApHb29nbGUg\n"
        "TExDMQswCQYDVQQGEwJVUzB2MBAGByqGSM49AgEGBSuBBAAiA2IABCPaI3FO3z5bBQo8cuiEas4H\n"
        "jqCtG/mLFfRT0MsIssPBEEU5Cfbt6sH5yOAxqEi5QagpU1yX4HwnGb7OtBYpDTB57uH5Eczm34A5\n"
        "FNijV3s0/f0UPl7zbJcTx6xwqMIRq6NCMEAwDwYDVR0TAQH/BAUwAwEB/zAOBgNVHQ8BAf8EBAMC\n"
        "AQYwHQYDVR0OBBYEFFIyuyz7RkOb3NaBqQ5lZuA0QepAMAoGCCqGSM49BAMDA2gAMGUCMETfjPO/\n"
        "HwqReR2CS7p0ZWoD/LHs6hDi422opifHEUaYLxwGlT9SLdjkVpz0UUOR5wIxAIoGyxGKRHVTpqpG\n"
        "RFiJtQEOOTp/+s1GcxeYuR2zh/80lQyu9vAFCj6E4AXc+osmRg==\n"
        "-----END CERTIFICATE-----"
    ),
}

BLOKS_VERSIONING_ID = "12982bb25dfcadd254ef90b225b5642ac3eabd46c99fa877a6c7ebbce0963939"
DOC_ID_ACTION = "25388939413601934797287790300"
DOC_ID_ROOT = "6165507603411378493763367459"
DOC_ID_COMPONENT = "26656874278801481548161588323"
QPL_MARKER_ID = 36707139

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_INIT_PROXY_FILE = BASE_DIR / "init_proxy.txt"
DEFAULT_LAST_PROXY_FILE = BASE_DIR / "last_proxy.txt"

COUNTRY_TO_ISO2: dict[str, str] = {
    "afghanistan": "AF", "albania": "AL", "algeria": "DZ", "angola": "AO", "argentina": "AR",
    "armenia": "AM", "australia": "AU", "austria": "AT", "azerbaijan": "AZ", "bahrain": "BH",
    "bangladesh": "BD", "belarus": "BY", "belgium": "BE", "benin": "BJ", "bolivia": "BO",
    "bosnia and herzegovina": "BA", "botswana": "BW", "brazil": "BR", "bulgaria": "BG",
    "burkina faso": "BF", "burundi": "BI", "cambodia": "KH", "cameroon": "CM", "canada": "CA",
    "central african republic": "CF", "chad": "TD", "chile": "CL", "china": "CN", "colombia": "CO",
    "congo": "CG", "costa rica": "CR", "croatia": "HR", "cuba": "CU", "czech republic": "CZ",
    "denmark": "DK", "dominican republic": "DO", "ecuador": "EC", "egypt": "EG", "el salvador": "SV",
    "ethiopia": "ET", "finland": "FI", "france": "FR", "gabon": "GA", "gambia": "GM",
    "georgia": "GE", "germany": "DE", "ghana": "GH", "greece": "GR", "guatemala": "GT",
    "guinea": "GN", "guinea bissau": "GW", "guinea-bissau": "GW", "haiti": "HT", "honduras": "HN",
    "hong kong": "HK", "hungary": "HU", "india": "IN", "indonesia": "ID", "iran": "IR",
    "iraq": "IQ", "ireland": "IE", "israel": "IL", "italy": "IT", "ivory coast": "CI",
    "cote d'ivoire": "CI", "jamaica": "JM", "japan": "JP", "jordan": "JO", "kazakhstan": "KZ",
    "kenya": "KE", "kosovo": "XK", "kuwait": "KW", "kyrgyzstan": "KG", "laos": "LA",
    "latvia": "LV", "lebanon": "LB", "liberia": "LR", "libya": "LY", "lithuania": "LT",
    "madagascar": "MG", "malawi": "MW", "malaysia": "MY", "mali": "ML", "mauritania": "MR",
    "mexico": "MX", "moldova": "MD", "mongolia": "MN", "morocco": "MA", "mozambique": "MZ",
    "myanmar": "MM", "namibia": "NA", "nepal": "NP", "netherlands": "NL", "new zealand": "NZ",
    "nicaragua": "NI", "niger": "NE", "nigeria": "NG", "north macedonia": "MK", "norway": "NO",
    "oman": "OM", "pakistan": "PK", "palestine": "PS", "panama": "PA", "paraguay": "PY",
    "peru": "PE", "philippines": "PH", "poland": "PL", "portugal": "PT", "qatar": "QA",
    "romania": "RO", "russia": "RU", "rwanda": "RW", "saudi arabia": "SA", "senegal": "SN",
    "serbia": "RS", "sierra leone": "SL", "singapore": "SG", "slovakia": "SK", "slovenia": "SI",
    "somalia": "SO", "south africa": "ZA", "south korea": "KR", "south sudan": "SS", "spain": "ES",
    "sri lanka": "LK", "sudan": "SD", "sweden": "SE", "switzerland": "CH", "syria": "SY",
    "taiwan": "TW", "tajikistan": "TJ", "tanzania": "TZ", "thailand": "TH", "togo": "TG",
    "trinidad and tobago": "TT", "tunisia": "TN", "turkey": "TR", "turkmenistan": "TM",
    "uganda": "UG", "ukraine": "UA", "united arab emirates": "AE", "united kingdom": "GB",
    "united states": "US", "usa": "US", "uruguay": "UY", "uzbekistan": "UZ", "venezuela": "VE",
    "vietnam": "VN", "yemen": "YE", "zambia": "ZM", "zimbabwe": "ZW",
}

PHONE_PREFIX_TO_ISO2: dict[str, str] = {
    "1868": "TT", "1809": "DO", "1829": "DO", "1849": "DO",
    "998": "UZ", "995": "GE", "994": "AZ", "992": "TJ", "977": "NP", "976": "MN",
    "968": "OM", "967": "YE", "964": "IQ", "880": "BD", "855": "KH", "593": "EC",
    "591": "BO", "509": "HT", "508": "PM", "507": "PA", "504": "HN", "502": "GT",
    "387": "BA", "386": "SI", "383": "XK", "380": "UA", "373": "MD", "359": "BG",
    "265": "MW", "263": "ZW", "261": "MG", "260": "ZM", "256": "UG", "255": "TZ",
    "251": "ET", "249": "SD", "245": "GW", "244": "AO", "241": "GA", "237": "CM",
    "236": "CF", "234": "NG", "233": "GH", "232": "SL", "231": "LR", "228": "TG",
    "226": "BF", "225": "CI", "221": "SN", "218": "LY", "213": "DZ", "212": "MA",
    "98": "IR", "95": "MM", "94": "LK", "93": "AF", "92": "PK", "91": "IN", "90": "TR",
    "84": "VN", "66": "TH", "65": "SG", "64": "NZ", "63": "PH", "62": "ID", "60": "MY",
    "54": "AR", "53": "CU", "51": "PE", "49": "DE", "44": "GB", "31": "NL", "20": "EG",
    "77": "KZ", "7": "RU", "1": "US",
}


def resolve_country_iso2(phone_or_range: str | None = None, country_name: str | None = None) -> str | None:
    """Resolve 2-letter country code from country name or E.164 phone/range prefix."""
    if country_name:
        key = country_name.strip().lower()
        if key in COUNTRY_TO_ISO2:
            return COUNTRY_TO_ISO2[key]
    if phone_or_range:
        digits = re.sub(r"\D", "", phone_or_range)
        for length in (4, 3, 2, 1):
            pref = digits[:length]
            if pref in PHONE_PREFIX_TO_ISO2:
                return PHONE_PREFIX_TO_ISO2[pref]
    return None


def rewrite_proxy_country(proxy_url: str | None, iso2: str | None) -> str | None:
    """Rewrite -country-XX- and generate a fresh -ssid- in niceproxy-style URLs."""
    if not proxy_url or not iso2:
        return proxy_url
    code = iso2.strip().upper()
    out = re.sub(r"([_-]country-)[A-Za-z]{2,4}([_-])", rf"\g<1>{code}\g<2>", proxy_url)
    ssid = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(10))
    out = re.sub(r"([_-]ssid-)[A-Za-z0-9]+([_-])", rf"\g<1>{ssid}\g<2>", out)
    return out


def parse_proxy_line(raw: str) -> str:
    """Convert host:port:user:pass, host:port, or URL proxy lines into an httpx proxy URL."""
    s = raw.strip()
    if not s or s.startswith("#"):
        raise ValueError("Empty or comment proxy line")
    if "://" in s:
        return s
    parts = s.split(":")
    if len(parts) == 2:
        host, port = parts
        return f"http://{host}:{port}"
    if len(parts) == 4:
        host, port, user, password = parts
        u = urllib.parse.quote(user, safe="")
        p = urllib.parse.quote(password, safe="")
        return f"http://{u}:{p}@{host}:{port}"
    raise ValueError(f"Unsupported proxy format: {s}")


def load_proxies(path: str | Path) -> list[str]:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Proxy file not found: {p}")
    proxies: list[str] = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        proxies.append(parse_proxy_line(s))
    if not proxies:
        raise ValueError(f"No valid proxies found in {p}")
    return proxies


def pick_proxy(path: str | Path, index: int | None = None) -> str:
    proxies = load_proxies(path)
    if index is not None:
        return proxies[index % len(proxies)]
    return random.choice(proxies)


def _proxy_label(proxy_url: str | None) -> str:
    if not proxy_url:
        return "DIRECT (no proxy)"
    parsed = urllib.parse.urlsplit(proxy_url)
    user_info = f"{parsed.username}@" if parsed.username else ""
    return f"{parsed.scheme}://{user_info}{parsed.hostname}:{parsed.port}"


def _decompress_zstd(raw: bytes) -> bytes:
    if _pyzstd is not None:
        return _pyzstd.decompress(raw)
    if _zstd is not None:
        dctx = _zstd.ZstdDecompressor()
        try:
            return dctx.decompress(raw, max_output_size=10_000_000)
        except _zstd.ZstdError:
            with dctx.stream_reader(raw) as reader:
                return reader.read()
    raise RuntimeError("No zstd decompressor available; install 'zstandard' or use Python 3.14+")


# ---------------------------------------------------------------------------
# Bloks Payload & Lispy S-expression Extractor
# ---------------------------------------------------------------------------

def extract_bloks_payloads(obj: Any) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k in (
                    "bloks_bundle_action",
                    "bloks_bundle_tree",
                    "bloks_bundle_component_query",
                    "payload",
                ) and isinstance(v, str):
                    try:
                        walk(json.loads(v))
                    except Exception:
                        pass
                elif k == "bloks_payload" and isinstance(v, dict):
                    payloads.append(v)
                else:
                    walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(obj)
    return payloads


def _tokenize_lispy(s: str) -> list[Any]:
    tokens: list[Any] = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c in " \t\r\n,":
            i += 1
        elif c in "()":
            tokens.append(c)
            i += 1
        elif c == '"':
            j = i + 1
            buf: list[str] = []
            while j < n:
                ch = s[j]
                if ch == "\\" and j + 1 < n:
                    nxt = s[j + 1]
                    if nxt == "n":
                        buf.append("\n")
                    elif nxt == "t":
                        buf.append("\t")
                    elif nxt == "r":
                        buf.append("\r")
                    else:
                        buf.append(nxt)
                    j += 2
                elif ch == '"':
                    break
                else:
                    buf.append(ch)
                    j += 1
            tokens.append(("STR", "".join(buf)))
            i = j + 1
        else:
            j = i
            while j < n and s[j] not in ' \t\r\n(),"':
                j += 1
            tok = s[i:j]
            if tok == "true":
                tokens.append(True)
            elif tok == "false":
                tokens.append(False)
            elif tok == "null":
                tokens.append(None)
            elif re.fullmatch(r"-?\d+", tok):
                tokens.append(int(tok))
            else:
                tokens.append(("SYM", tok))
            i = j
    return tokens


def _parse_sexp(tokens: list[Any]) -> list[Any]:
    stack: list[list[Any]] = [[]]
    for tok in tokens:
        if tok == "(":
            lst: list[Any] = []
            stack[-1].append(lst)
            stack.append(lst)
        elif tok == ")":
            if len(stack) > 1:
                stack.pop()
        else:
            stack[-1].append(tok)
    return stack[0]


def _eval_node(node: Any) -> Any:
    if isinstance(node, tuple) and node[0] in ("STR", "SYM"):
        return node[1]
    if not isinstance(node, list) or not node:
        return node
    head = node[0]
    if head == ("SYM", "eud") and len(node) >= 2:
        return _eval_node(node[1])
    if head == ("SYM", "dkc"):
        return [_eval_node(x) for x in node[1:]]
    if head == ("SYM", "f6m") and len(node) >= 2:
        out: dict[Any, Any] = {}
        items = node[2:]
        for k, v in zip(items[0::2], items[1::2]):
            kk = _eval_node(k)
            if isinstance(kk, (str, int, float, bool)):
                out[kk] = _eval_node(v)
        return out
    if head == ("SYM", "f4i") and len(node) >= 3:
        ks = _eval_node(node[1])
        vs = _eval_node(node[2])
        if isinstance(ks, list) and isinstance(vs, list):
            return dict(zip(ks, vs))
    return [_eval_node(x) for x in node]


@dataclass
class BloksExtract:
    dicts: list[dict[str, Any]] = field(default_factory=list)
    calls: list[tuple[str, list[Any]]] = field(default_factory=list)
    global_state: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_response(cls, resp_json: dict[str, Any]) -> "BloksExtract":
        inst = cls()
        for bp in extract_bloks_payloads(resp_json):
            for item in bp.get("data") or []:
                if isinstance(item, dict) and item.get("type") == "gs":
                    d = item.get("data") or {}
                    if "key" in d and "initial" in d:
                        inst.global_state[d["key"]] = d["initial"]

            def walk_str(x: Any) -> None:
                if isinstance(x, str) and "(" in x:
                    ast = _parse_sexp(_tokenize_lispy(x))

                    def walk_ast(n: Any) -> None:
                        if isinstance(n, list):
                            if n and n[0] in (("SYM", "f6m"), ("SYM", "f4i")):
                                ev = _eval_node(n)
                                if isinstance(ev, dict):
                                    inst.dicts.append(ev)
                            for el in n:
                                if (
                                    isinstance(el, tuple)
                                    and el[0] == "STR"
                                    and el[1].startswith("com.bloks.www.")
                                ):
                                    ev_call = _eval_node(n)
                                    if isinstance(ev_call, list):
                                        inst.calls.append((el[1], ev_call))
                                    break
                            for el in n:
                                walk_ast(el)

                    walk_ast(ast)
                elif isinstance(x, dict):
                    for v in x.values():
                        walk_str(v)
                elif isinstance(x, list):
                    for v in x:
                        walk_str(v)

            walk_str(bp)
        return inst

    def find_call(self, app_id: str) -> tuple[int | None, dict[str, Any]]:
        for call_app, args in self.calls:
            if call_app != app_id:
                continue
            qid = next((x for x in args if isinstance(x, int) and x > 100_000_000), None)
            merged: dict[str, Any] = {}
            for x in args:
                if isinstance(x, dict):
                    merged.update(x)
            if "context_data" in merged or qid is not None:
                return qid, merged
        raise RuntimeError(f"Could not extract Bloks call parameters for {app_id}")

    def find_dict(self, **required_kv: Any) -> dict[str, Any]:
        for d in self.dicts:
            if all(d.get(k) == v for k, v in required_kv.items()) and "context_data" in d:
                return d
        raise RuntimeError(f"Could not find Bloks dict matching {required_kv}")

    def events(self) -> list[dict[str, Any]]:
        return [d for d in self.dicts if "event" in d or "state" in d]


# ---------------------------------------------------------------------------
# HTTP Client
# ---------------------------------------------------------------------------

class StellaBloksClient:
    def __init__(
        self,
        *,
        device_id: str | None = None,
        conn_uuid: str | None = None,
        zca2: str | None = None,
        auto_zca2: bool = True,
        adb_serial: str | None = None,
        device_profile: DeviceProfile | dict[str, Any] | None = None,
        random_device: bool = True,
        proxy: str | None = None,
        fallback_proxy: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        if isinstance(device_profile, DeviceProfile):
            self.device_profile = device_profile
        elif isinstance(device_profile, dict):
            fields = {k: v for k, v in device_profile.items() if k != "user_agent"}
            self.device_profile = DeviceProfile(**fields)
        else:
            self.device_profile = random_device_profile() if random_device else default_device_profile()
        raw_did = device_id or str(uuid.uuid4())
        self.device_id = raw_did.upper() if (not device_id and random.random() < 0.5) else raw_did
        self.family_device_id = self.device_id
        self.logging_session_id = str(uuid.uuid4())
        self.waterfall_id_1 = str(uuid.uuid4())
        self.waterfall_id_2 = str(uuid.uuid4())
        self.oidc_state = str(uuid.uuid4())
        self.conn_uuid = conn_uuid or uuid.uuid4().hex
        self.zca2 = zca2
        self.auto_zca2 = auto_zca2
        self.adb_serial = adb_serial
        self.timeout = timeout
        self.proxy = proxy
        self.fallback_proxy = fallback_proxy
        self._client = self._new_http_client(proxy)

    def _new_http_client(self, proxy: str | None) -> Any:
        if _cffi_requests is not None:
            return _cffi_requests.Session(
                impersonate=self.device_profile.impersonate,
                proxy=proxy,
                timeout=self.timeout,
            )
        return httpx.Client(http2=True, proxy=proxy, timeout=self.timeout)

    def set_proxy(self, proxy: str | None) -> None:
        """Switch the active proxy mid-session while keeping device/session identifiers."""
        if proxy == self.proxy:
            return
        self._client.close()
        self.proxy = proxy
        self._client = self._new_http_client(proxy)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "StellaBloksClient":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    @property
    def next_url(self) -> str:
        return (
            "https://accounts.meta.com/oidc/?app_id=934401142814369&scope=openid"
            "&response_type=code&redirect_uri=https%3A%2F%2Faccounts.meta.com%2F"
            f"native%2Foidc%2Fredirect%2Fmetaai&state={self.oidc_state}"
        )

    def _headers(self, friendly_name: str, root_field: str) -> dict[str, str]:
        h = {
            "accept-language": "",
            "authorization": OAUTH_TOKEN,
            "content-type": "application/x-www-form-urlencoded",
            "priority": "u=3, i",
            "user-agent": self.device_profile.user_agent,
            "x-fb-client-ip": "True",
            "x-fb-friendly-name": friendly_name,
            "x-fb-request-analytics-tags": ANALYTICS_TAGS,
            "x-fb-server-cluster": "True",
            "x-root-field-name": root_field,
            "x-tigon-is-retry": "False",
            "accept-encoding": "zstd",
            "x-fb-conn-uuid-client": self.conn_uuid,
            "x-fb-http-engine": "Tigon/MNS/TCP",
            "x-graphql-client-library": "pando",
        }
        if self.zca2:
            h["x-meta-zca2"] = self.zca2
        return h

    def _decode_body(self, resp: Any) -> bytes:
        raw = resp.content
        if raw[:4] == b"\x28\xb5\x2f\xfd":
            raw = _decompress_zstd(raw)
        return raw

    def mint_zca2(self, *, force: bool = False) -> str:
        """Mint an x-meta-zca2 attestation receipt for self.device_id via MwaAttestationReceiptGeneration."""
        if self.zca2 and not force:
            return self.zca2
        form = {
            "method": "post",
            "format": "json",
            "server_timestamps": "true",
            "locale": "en_US",
            "fb_api_req_friendly_name": "MwaAttestationReceiptGeneration",
            "client_doc_id": DOC_ID_ATTESTATION,
            "enable_canonical_naming": "true",
            "enable_canonical_variable_overrides": "true",
            "enable_canonical_naming_ambiguous_type_prefixing": "true",
            "variables": json.dumps(
                {
                    "input": {
                        "device_id": self.device_id,
                        "client_mutation_id": None,
                        "aka": DEFAULT_AKA_BUNDLE,
                    }
                }
            ),
        }
        headers = {
            "accept-language": "en-US",
            "authorization": AR_OAUTH_TOKEN,
            "content-type": "application/x-www-form-urlencoded",
            "priority": "u=3, i",
            "user-agent": self.device_profile.user_agent,
            "x-fb-client-ip": "True",
            "x-fb-friendly-name": "MwaAttestationReceiptGeneration",
            "x-fb-request-analytics-tags": ANALYTICS_TAGS,
            "x-fb-server-cluster": "True",
            "accept-encoding": "zstd",
            "x-fb-conn-uuid-client": self.conn_uuid,
            "x-fb-http-engine": "Tigon/MNS/TCP",
        }
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                resp = self._client.post(AR_GENAI_ENDPOINT, headers=headers, data=form)
                raw = self._decode_body(resp)
                if resp.status_code == 200:
                    data = json.loads(raw.decode("utf-8"))
                    rec = data.get("data") or {}
                    for val in rec.values():
                        if isinstance(val, str) and val.startswith("AkO"):
                            self.zca2 = val
                            return val
            except Exception as exc:
                last_err = exc
                if attempt < 2:
                    if attempt >= 1 and self.fallback_proxy and self.fallback_proxy != self.proxy:
                        self.proxy = self.fallback_proxy
                    try:
                        self._client.close()
                    except Exception:
                        pass
                    self._client = self._new_http_client(self.proxy)
                    time.sleep(1.0)
                    continue
        if self.adb_serial:
            return self.load_adb_zca2(self.adb_serial)
        if last_err:
            raise last_err
        raise RuntimeError("Failed to mint x-meta-zca2 receipt")

    def load_adb_zca2(self, serial: str | None = None) -> str:
        """Read cached zca_receipt_token & matching device_id from a connected rooted ADB phone."""
        cmd = ["adb"]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend([
            "shell",
            "su -c 'cat /data/data/com.facebook.stella/app_light_prefs/com.facebook.stella/mwa_zca; "
            "echo ---SPLIT---; "
            "cat /data/data/com.facebook.stella/app_light_prefs/com.facebook.stella/cold_start_prefs'",
        ])
        out = subprocess.check_output(cmd, timeout=15).decode("latin-1", "replace")
        m_tok = re.search(r"AkO[A-Za-z0-9_-]{80,}", out)
        m_did = re.search(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", out)
        if not m_tok:
            raise RuntimeError("Could not locate zca_receipt_token in mwa_zca on ADB device")
        self.zca2 = m_tok.group(0)
        if m_did:
            self.device_id = m_did.group(0)
            self.family_device_id = self.device_id
        return self.zca2

    def pwd_key_fetch(self) -> None:
        """Call /pwd_key_fetch right after combined_registration (matches phone [11548])."""
        body = gzip.compress(
            f"flow=CONTROLLER_INITIALIZATION&device_id={self.device_id.lower()}&version=2&method=GET".encode("utf-8")
        )
        headers = {
            "authorization": AR_OAUTH_TOKEN,
            "content-encoding": "gzip",
            "content-type": "application/x-www-form-urlencoded",
            "priority": "u=3, i",
            "user-agent": self.device_profile.user_agent,
            "x-fb-client-ip": "True",
            "x-fb-friendly-name": "pwdKeyFetch",
            "x-fb-request-analytics-tags": ANALYTICS_TAGS_FETCH,
            "x-fb-server-cluster": "True",
            "x-tigon-is-retry": "False",
            "accept-encoding": "zstd",
            "x-fb-conn-uuid-client": self.conn_uuid,
            "x-fb-http-engine": "Tigon/MNS/TCP",
        }
        if self.zca2:
            headers["x-meta-zca2"] = self.zca2
        try:
            self._client.post(PWD_KEY_FETCH_ENDPOINT, headers=headers, data=body)
        except Exception:
            pass

    def _bk_context(self, pixel_ratio: int | None) -> dict[str, Any]:
        return {
            "use_cached_templates": None,
            "ttrc_marker_id": None,
            "theme_params": [],
            "pixel_ratio": pixel_ratio,
            "bloks_version": None,
            "perf_debug_overlay_enabled": None,
            "debug_tooling_metadata_token": None,
            "js_cache_contents": [],
            "is_push_on": None,
            "is_flipper_enabled": False,
            "is_e2e_test": None,
            "fblite_unity_properties": [],
            "in_free_mode": None,
            "surface": None,
            "ios_gpu_family": None,
            "extra_data": None,
            "using_white_navbar": None,
            "cached_templates_version": None,
            "blacklisted_styles": [],
            "gpu_memory_mb": self.device_profile.gpu_memory_mb,
            "styles": [],
            "ttrc_join_id": None,
            "debug_overlay_enabled": None,
            "is_data_savings_mode_active": None,
            "styles_id": None,
            "android_device_performance_class": None,
            "android_os_api_level": self.device_profile.api_level,
        }

    def post_bloks(
        self,
        app_id: str,
        inner_params: dict[str, Any],
        *,
        kind: str = "action",
    ) -> dict[str, Any]:
        if kind == "root":
            friendly = f"FrlBloksAppRootQuery-{app_id}"
            doc_id = DOC_ID_ROOT
            root_field = "bloks_app"
            pixel_ratio = self.device_profile.pixel_ratio
        elif kind == "component":
            friendly = f"FrlBloksAsyncComponentQuery-{app_id}"
            doc_id = DOC_ID_COMPONENT
            root_field = "bloks_component_query"
            pixel_ratio = None
        else:
            friendly = f"FrlBloksAsyncActionQuery-{app_id}"
            doc_id = DOC_ID_ACTION
            root_field = "bloks_action"
            pixel_ratio = None

        variables = {
            "params": {
                "params": json.dumps(inner_params),
                "bloks_versioning_id": BLOKS_VERSIONING_ID,
                "app_id": app_id,
            },
            "bk_context": self._bk_context(pixel_ratio),
        }
        form = {
            "method": "post",
            "format": "json",
            "server_timestamps": "true",
            "locale": "en_US",
            "fb_api_req_friendly_name": friendly,
            "client_doc_id": doc_id,
            "enable_canonical_naming": "true",
            "enable_canonical_variable_overrides": "true",
            "enable_canonical_naming_ambiguous_type_prefixing": "true",
            "variables": json.dumps(variables),
        }
        last_err: Exception | None = None
        for attempt in range(3):
            headers = self._headers(friendly, root_field)
            if attempt > 0:
                headers["x-tigon-is-retry"] = "True"
                headers["x-fb-request-analytics-tags"] = ANALYTICS_TAGS.replace(
                    '"retry_attempt":"0"', f'"retry_attempt":"{attempt}"'
                )
            try:
                resp = self._client.post(ENDPOINT, headers=headers, data=form)
                raw = self._decode_body(resp)
                if resp.status_code != 200:
                    raise RuntimeError(f"{app_id} HTTP {resp.status_code}: {raw.decode('utf-8', 'replace')[:400]}")
                data = json.loads(raw.decode("utf-8"))
                if data.get("errors"):
                    raise RuntimeError(f"{app_id} GraphQL error: {data['errors']}")
                return data
            except (RuntimeError, ValueError):
                raise
            except Exception as exc:
                last_err = exc
                if attempt >= 2:
                    raise
                if attempt >= 1 and self.fallback_proxy and self.fallback_proxy != self.proxy:
                    self.proxy = self.fallback_proxy
                try:
                    self._client.close()
                except Exception:
                    pass
                self._client = self._new_http_client(self.proxy)
                time.sleep(1.0)
        raise last_err or RuntimeError(f"{app_id} failed")

    # -----------------------------------------------------------------------
    # Flow steps
    # -----------------------------------------------------------------------

    def open_registration_screen(self, phone: str) -> dict[str, Any]:
        """Runs Steps 1..6 (aymh -> mint zca2 -> landing -> cp_lookup -> router -> reg_screen)."""
        # 1. aymh_init
        j1 = self.post_bloks(
            "com.bloks.www.meta.access.aymh_with_nta_fallback.async",
            {
                "logging_session_id": self.logging_session_id,
                "logging_user_intent": "meta_ai",
                "spi_profile_pic_url": None,
                "spi_frl_email": None,
                "spi_name": None,
                "id_for_aymh": None,
                "should_show_explicit_oxygen_preload_tos": False,
                "is_from_logout": False,
                "waterfall_id": self.waterfall_id_1,
                "next": self.next_url,
                "c50_entry_trigger": "landing_skip",
            },
        )
        ex1 = BloksExtract.from_response(j1)
        qid1, _ = ex1.find_call("com.bloks.www.meta.access.aymh_with_nta_fallback.async")
        ctx1 = ex1.find_dict()["context_data"]

        # 1b. Mint x-meta-zca2 hardware attestation receipt for self.device_id
        if self.auto_zca2 and not self.zca2:
            self.mint_zca2()

        # 2. aymh_2
        j2 = self.post_bloks(
            "com.bloks.www.meta.access.aymh_with_nta_fallback.async",
            {
                "params": json.dumps(
                    {
                        "client_input_params": {
                            "family_device_id": self.family_device_id,
                            "device_id": self.device_id,
                            "native_auth_data": [],
                        },
                        "server_params": {
                            "next": self.next_url,
                            "c50_entry_trigger": "landing_skip",
                            "waterfall_id": self.waterfall_id_2,
                            "should_open_or_push_sync_screen": 0,
                            "should_show_explicit_oxygen_preload_tos": 0,
                            "INTERNAL__latency_qpl_instance_id": qid1,
                            "is_otp_shortcut": 0,
                            "is_from_logout": 0,
                            "is_from_reauth": 0,
                            "should_push_screen": 0,
                            "logging_session_id": self.logging_session_id,
                            "context_data": ctx1,
                            "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                            "logging_user_intent": "meta_ai",
                            "is_from_twilight_bridge": 0,
                            "nav_bar_action": "CLOSE",
                            "c50_entry_campaign": "none",
                            "is_native_token_fetch_done": 1,
                        },
                    }
                )
            },
        )
        ex2 = BloksExtract.from_response(j2)
        land_d = ex2.find_dict(INTERNAL_INFRA_screen_id="feta_rl_access_login_landing_screen")

        # 3. landing
        j3 = self.post_bloks(
            "com.bloks.www.bloks.feta.login.landing",
            {
                "params": json.dumps(
                    {
                        "server_params": {
                            "c50_auto_login": 0,
                            "context_data": land_d["context_data"],
                            "INTERNAL_INFRA_screen_id": "feta_rl_access_login_landing_screen",
                            "account_data": [],
                            "is_b2mv_flow": 0,
                            "nav_bar_action": "NONE",
                        }
                    }
                )
            },
            kind="root",
        )
        ex3 = BloksExtract.from_response(j3)
        try:
            gcm_qid, gcm_params = ex3.find_call("com.bloks.www.bloks.rl_access.google_credential_manager.async")
            if gcm_params.get("context_data"):
                self.post_bloks(
                    "com.bloks.www.bloks.rl_access.google_credential_manager.async",
                    {
                        "params": json.dumps(
                            {
                                "client_input_params": {"credential_token": ""},
                                "server_params": {
                                    "context_data": gcm_params["context_data"],
                                    "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                                    "INTERNAL__latency_qpl_instance_id": gcm_qid,
                                },
                            }
                        )
                    },
                )
        except Exception:
            pass
        cp_qid, cp_params = ex3.find_call("com.bloks.www.bloks.feta.rl_access.cp_lookup")

        # 4. cp_lookup
        j4 = self.post_bloks(
            "com.bloks.www.bloks.feta.rl_access.cp_lookup",
            {
                "params": json.dumps(
                    {
                        "client_input_params": {"contact_point": phone},
                        "server_params": {
                            "context_data": cp_params["context_data"],
                            "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                            "INTERNAL__latency_qpl_instance_id": cp_qid,
                        },
                    }
                )
            },
        )
        ex4 = BloksExtract.from_response(j4)
        r1_qid, r1_params = ex4.find_call("com.bloks.www.rl.account_access.router.async")

        # 5. router_1
        j5 = self.post_bloks(
            "com.bloks.www.rl.account_access.router.async",
            {
                "params": json.dumps(
                    {
                        "client_input_params": {},
                        "server_params": {
                            "context_data": r1_params["context_data"],
                            "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                            "INTERNAL__latency_qpl_instance_id": r1_qid,
                        },
                    }
                )
            },
        )
        ex5 = BloksExtract.from_response(j5)
        try:
            reg_d = ex5.find_dict(__infra__app_id="com.bloks.www.rl_access.feta.combined_registration.screen_query")
            # 6. reg_screen + reg_navbar
            j6 = self.post_bloks(
                "com.bloks.www.async.components.BloksFetaRLAccessCombinedRegistrationScreenComponentQuery",
                {"params": json.dumps({"context_data": reg_d["context_data"]})},
                kind="component",
            )
            try:
                self.post_bloks(
                    "com.bloks.www.async.components.BloksFetaRLAccessCombinedRegistrationNavbarComponentQuery",
                    {"params": json.dumps({"context_data": reg_d["context_data"]})},
                    kind="component",
                )
            except Exception:
                pass
            ex6 = BloksExtract.from_response(j6)
            comb_qid, comb_params = ex6.find_call("com.bloks.www.bloks.feta.rl_access.async.combined_registration")
            return {"mode": "combined", "qid": comb_qid, "context_data": comb_params["context_data"]}
        except RuntimeError:
            pass

        # Alternate New-To-Meta multi-screen flow (ntm_intro -> enter_name -> enter_birthday -> create_password)
        ntm_call = next((a for a, _ in ex5.calls if a == "com.bloks.www.bloks.feta.rl_access.ntm_intro"), None)
        ntm_dict = next((d for d in ex5.dicts if "INTERNAL_INFRA_screen_id" in d and "context_data" in d), None)
        if ntm_call and ntm_dict:
            return {
                "mode": "ntm_intro",
                "screen_id": ntm_dict["INTERNAL_INFRA_screen_id"],
                "context_data": ntm_dict["context_data"],
            }

        apps = [d.get("__infra__app_id") for d in ex5.dicts if "__infra__app_id" in d]
        calls = [a for a, _ in ex5.calls if a != "com.bloks.www.rl.account_access.router.async"]
        routed = apps or calls
        raise RuntimeError(f"Phone {phone} did not route to registration (routed to: {routed})")

    def _run_ntm_intro_flow(
        self,
        ntm_info: dict[str, Any],
        birthday_ts: int,
        chosen_password: str,
    ) -> tuple[int | None, dict[str, Any]]:
        """Handle ntm_intro -> enter_name -> enter_birthday -> create_password -> router_2."""
        j_ntm = self.post_bloks(
            "com.bloks.www.bloks.feta.rl_access.ntm_intro",
            {"params": json.dumps({"server_params": {"context_data": ntm_info["context_data"], "INTERNAL_INFRA_screen_id": ntm_info["screen_id"]}})},
            kind="root",
        )
        rq, rsp = BloksExtract.from_response(j_ntm).find_call("com.bloks.www.rl.account_access.router.async")
        j_rn = self.post_bloks(
            "com.bloks.www.rl.account_access.router.async",
            {"params": json.dumps({"client_input_params": {}, "server_params": {"context_data": rsp["context_data"], "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID, "INTERNAL__latency_qpl_instance_id": rq}})},
        )
        en_d = BloksExtract.from_response(j_rn).find_dict(__infra__app_id="com.bloks.www.rl_access.feta.enter_name.screen_query")
        j_en = self.post_bloks(
            "com.bloks.www.async.components.BloksFetaRLAccessEnterNameScreenComponentQuery",
            {"params": json.dumps({"context_data": en_d["context_data"]})},
            kind="component",
        )
        nv_qid, nv_sp = BloksExtract.from_response(j_en).find_call("com.bloks.www.bloks.feta.rl_access.async.name_validation")
        first = secrets.choice(_ADJ_POOL).capitalize()
        last = secrets.choice(_NOUN_POOL).capitalize()
        j_nv = self.post_bloks(
            "com.bloks.www.bloks.feta.rl_access.async.name_validation",
            {"params": json.dumps({"client_input_params": {"first_name": first, "last_name": last}, "server_params": {"context_data": nv_sp["context_data"], "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID, "INTERNAL__latency_qpl_instance_id": nv_qid}})},
        )
        rb_qid, rb_sp = BloksExtract.from_response(j_nv).find_call("com.bloks.www.rl.account_access.router.async")
        j_rb = self.post_bloks(
            "com.bloks.www.rl.account_access.router.async",
            {"params": json.dumps({"client_input_params": {}, "server_params": {"context_data": rb_sp["context_data"], "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID, "INTERNAL__latency_qpl_instance_id": rb_qid}})},
        )
        eb_d = BloksExtract.from_response(j_rb).find_dict(__infra__app_id="com.bloks.www.rl_access.feta.enter_birthday.screen_query")
        j_eb = self.post_bloks(
            "com.bloks.www.async.components.BloksFetaRLAccessEnterBirthdayScreenComponentQuery",
            {"params": json.dumps({"context_data": eb_d["context_data"]})},
            kind="component",
        )
        bv_qid, bv_sp = BloksExtract.from_response(j_eb).find_call("com.bloks.www.bloks.feta.rl_access.async.birthday_validation")
        j_bv = self.post_bloks(
            "com.bloks.www.bloks.feta.rl_access.async.birthday_validation",
            {"params": json.dumps({"client_input_params": {"birthday_timestamp": birthday_ts, "invalid-birthday-count": 0, "os-age-range": ""}, "server_params": {"context_data": bv_sp["context_data"], "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID, "INTERNAL__latency_qpl_instance_id": bv_qid}})},
        )
        rp_qid, rp_sp = BloksExtract.from_response(j_bv).find_call("com.bloks.www.rl.account_access.router.async")
        j_rp = self.post_bloks(
            "com.bloks.www.rl.account_access.router.async",
            {"params": json.dumps({"client_input_params": {}, "server_params": {"context_data": rp_sp["context_data"], "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID, "INTERNAL__latency_qpl_instance_id": rp_qid}})},
        )
        pw_d = BloksExtract.from_response(j_rp).find_dict(__infra__app_id="com.bloks.www.rl_access.feta.create_password.screen_query")
        j_pw = self.post_bloks(
            "com.bloks.www.async.components.BloksFetaRLAccessCreatePasswordScreenComponentQuery",
            {"params": json.dumps({"context_data": pw_d["context_data"]})},
            kind="component",
        )
        pw_qid, pw_sp = BloksExtract.from_response(j_pw).find_call("com.bloks.www.bloks.feta.rl_access.async.create_password_validation")
        j_pwv = self.post_bloks(
            "com.bloks.www.bloks.feta.rl_access.async.create_password_validation",
            {"params": json.dumps({"client_input_params": {"password": f"#PWD_ENC:0:{int(time.time())}:{chosen_password}", "save_login_info": 1}, "server_params": {"context_data": pw_sp["context_data"], "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID, "INTERNAL__latency_qpl_instance_id": pw_qid}})},
        )
        self.pwd_key_fetch()
        ex_pwv = BloksExtract.from_response(j_pwv)
        return ex_pwv.find_call("com.bloks.www.rl.account_access.router.async")

    def create_account(
        self,
        phone: str,
        password: str | None = None,
        *,
        birthday: str | None = None,
        username: str | None = None,
    ) -> dict[str, Any]:
        """Creates a new Meta account & lands on phone_confirmation ready to resend OTP."""
        chosen_bday = birthday or random_birthday()
        chosen_password = password or generate_unique_password()
        dt = _dt.datetime.strptime(chosen_bday, "%Y-%m-%d").replace(hour=12, tzinfo=_dt.timezone.utc)
        birthday_ts = int(dt.timestamp())

        reg = self.open_registration_screen(phone)

        if reg.get("mode") == "ntm_intro":
            r2_qid, r2_params = self._run_ntm_intro_flow(reg, birthday_ts, chosen_password)
        else:
            # 7. combined_registration
            j7 = self.post_bloks(
                "com.bloks.www.bloks.feta.rl_access.async.combined_registration",
                {
                    "params": json.dumps(
                        {
                            "client_input_params": {
                                "os-age-range": "",
                                "password": f"#PWD_ENC:0:{int(time.time())}:{chosen_password}",
                                "save_login_info": 1,
                                "birthday_timestamp": birthday_ts,
                                "invalid_birthday_count": 0,
                            },
                            "server_params": {
                                "context_data": reg["context_data"],
                                "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                                "INTERNAL__latency_qpl_instance_id": reg["qid"],
                            },
                        }
                    )
                },
            )
            ex7 = BloksExtract.from_response(j7)
            try:
                save_qid, save_params = ex7.find_call(
                    "com.bloks.www.bloks.feta.rl_access.async.registration.save_login_info"
                )
            except RuntimeError:
                errs = [e.get("client_error_message") or e.get("state") for e in ex7.events()]
                raise RuntimeError(f"combined_registration failed; events={errs}")

            # 7b. pwd_key_fetch (matches [11548])
            self.pwd_key_fetch()

            # 8. save_login_info
            j8 = self.post_bloks(
                "com.bloks.www.bloks.feta.rl_access.async.registration.save_login_info",
                {
                    "params": json.dumps(
                        {
                            "client_input_params": {},
                            "server_params": {
                                "context_data": save_params["context_data"],
                                "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                                "INTERNAL__latency_qpl_instance_id": save_qid,
                                "is_chained": 1 if save_params.get("is_chained", True) else 0,
                                "should_save_login_info": 1 if save_params.get("should_save_login_info", True) else 0,
                            },
                        }
                    )
                },
            )
            ex8 = BloksExtract.from_response(j8)
            r2_qid, r2_params = ex8.find_call("com.bloks.www.rl.account_access.router.async")

        # 9. router_2
        j9 = self.post_bloks(
            "com.bloks.www.rl.account_access.router.async",
            {
                "params": json.dumps(
                    {
                        "client_input_params": {},
                        "server_params": {
                            "context_data": r2_params["context_data"],
                            "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                            "INTERNAL__latency_qpl_instance_id": r2_qid,
                        },
                    }
                )
            },
        )
        ex9 = BloksExtract.from_response(j9)
        if any(a == "com.bloks.www.bloks.feta.rl_access.save_login_info" for a, _ in ex9.calls):
            sl_d = next(d for d in ex9.dicts if "INTERNAL_INFRA_screen_id" in d and "context_data" in d)
            j_sl = self.post_bloks(
                "com.bloks.www.bloks.feta.rl_access.save_login_info",
                {
                    "params": json.dumps(
                        {
                            "server_params": {
                                "context_data": sl_d["context_data"],
                                "INTERNAL_INFRA_screen_id": sl_d["INTERNAL_INFRA_screen_id"],
                                "use_case": sl_d.get("use_case", "REGISTRATION"),
                            }
                        }
                    )
                },
                kind="root",
            )
            ex_sl = BloksExtract.from_response(j_sl)
            sl_qid, sl_sp = ex_sl.find_call("com.bloks.www.bloks.feta.rl_access.async.registration.save_login_info")
            j_sl2 = self.post_bloks(
                "com.bloks.www.bloks.feta.rl_access.async.registration.save_login_info",
                {
                    "params": json.dumps(
                        {
                            "client_input_params": {},
                            "server_params": {
                                "context_data": sl_sp["context_data"],
                                "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                                "INTERNAL__latency_qpl_instance_id": sl_qid,
                                "is_chained": 1 if sl_sp.get("is_chained", True) else 0,
                                "should_save_login_info": 1 if sl_sp.get("should_save_login_info", True) else 0,
                            },
                        }
                    )
                },
            )
            r_ab_qid, r_ab_sp = BloksExtract.from_response(j_sl2).find_call("com.bloks.www.rl.account_access.router.async")
            j9 = self.post_bloks(
                "com.bloks.www.rl.account_access.router.async",
                {
                    "params": json.dumps(
                        {
                            "client_input_params": {},
                            "server_params": {
                                "context_data": r_ab_sp["context_data"],
                                "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                                "INTERNAL__latency_qpl_instance_id": r_ab_qid,
                            },
                        }
                    )
                },
            )
            ex9 = BloksExtract.from_response(j9)

        tos_d = next((d for d in ex9.dicts if d.get("__infra__app_id") == "com.bloks.www.rl_access.feta.tos.screen_query" and "context_data" in d), None)
        if tos_d is not None:
            j_tos = self.post_bloks(
                "com.bloks.www.async.components.BloksFetaRLAccessToSScreenComponentQuery",
                {"params": json.dumps({"context_data": tos_d["context_data"]})},
                kind="component",
            )
            try:
                self.post_bloks(
                    "com.bloks.www.async.components.BloksFetaRLAccessToSNavbarComponentQuery",
                    {"params": json.dumps({"context_data": tos_d["context_data"], "is_directly_after_pc_flow": bool(tos_d.get("is_directly_after_pc_flow", False))})},
                    kind="component",
                )
            except Exception:
                pass
            ex_tos = BloksExtract.from_response(j_tos)
            tos_qid, tos_sp = ex_tos.find_call("com.bloks.www.rl.account.registration.async")
            j11 = self.post_bloks(
                "com.bloks.www.rl.account.registration.async",
                {
                    "params": json.dumps(
                        {
                            "client_input_params": {
                                "opt_into_marketing": 1,
                                "dbl_data": f"java.lang.Object@{uuid.uuid4().hex[:7]}",
                            },
                            "server_params": {
                                "aymh_device_id": tos_sp["aymh_device_id"],
                                "context_data": tos_sp["context_data"],
                                "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                                "INTERNAL__latency_qpl_instance_id": tos_qid,
                            },
                        }
                    )
                },
            )
            ex11 = BloksExtract.from_response(j11)
            created_userid = next((e.get("created_userid") for e in ex11.events() if e.get("created_userid")), None)
            chosen_username = username or f"meta_{created_userid}" if created_userid else ""
            try:
                r3_qid, r3_sp = ex11.find_call("com.bloks.www.rl.account_access.router.async")
            except RuntimeError:
                errs = [e for e in ex11.events()]
                raise RuntimeError(f"ToS registration failed; events={errs}")
        else:
            abra_d = ex9.find_dict(nav_bar_action="BACK")

            # 10. abra_profile_creation
            j10 = self.post_bloks(
                "com.bloks.www.bloks.rl_access.abra_profile_creation",
                {
                    "params": json.dumps(
                        {
                            "server_params": {
                                "is_directly_after_pc_flow": 1 if abra_d.get("is_directly_after_pc_flow") else 0,
                                "context_data": abra_d["context_data"],
                                "INTERNAL_INFRA_screen_id": abra_d["INTERNAL_INFRA_screen_id"],
                                "is_mux_flow": 1 if abra_d.get("is_mux_flow") else 0,
                                "nav_bar_action": abra_d.get("nav_bar_action", "BACK"),
                            }
                        }
                    )
                },
                kind="root",
            )
            ex10 = BloksExtract.from_response(j10)
            reg_abra_qid, reg_abra_sp = ex10.find_call("com.bloks.www.rl.account.register.with.abra.profile.async")
            prefill_username = ex10.global_state.get("RL_ACCOUNT_ACCESS_ABRA_PROFILE_CREATION_PREFILL:username")
            chosen_username = generate_unique_username() if username == "auto" else (username or generate_unique_username())
            client_ctx = ex10.global_state.get("RL_ACCOUNT_ACCESS_ABRA_PROFILE_CREATION:serialized_context_data")
            if not chosen_username or not client_ctx:
                raise RuntimeError("Missing prefill username or serialized_context_data from abra_screen")

            # 11. register.with.abra.profile.async
            def _do_register_abra(uname: str) -> tuple[BloksExtract, Any, tuple[Any, Any]]:
                j_reg = self.post_bloks(
                    "com.bloks.www.rl.account.register.with.abra.profile.async",
                    {
                        "params": json.dumps(
                            {
                                "client_input_params": {
                                    "context_data": client_ctx,
                                    "is_verified_from_foa_import": 0,
                                    "dbl_data": f"java.lang.Object@{uuid.uuid4().hex[:7]}",
                                    "foa_import_source": None,
                                    "picture_source": "CLEAR",
                                    "client_consent_timestamp": int(time.time()),
                                    "foa_import_source_obid": None,
                                    "display_name": "",
                                    "profile_pic_url": "",
                                    "opt_into_marketing": 1,
                                    "username": uname,
                                },
                                "server_params": {
                                    "tos_cms_id": reg_abra_sp["tos_cms_id"],
                                    "context_data": reg_abra_sp["context_data"],
                                    "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                                    "INTERNAL__latency_qpl_instance_id": reg_abra_qid,
                                    "aymh_device_id": reg_abra_sp["aymh_device_id"],
                                    "nta_disclosers_summary_cms_id": reg_abra_sp["nta_disclosers_summary_cms_id"],
                                },
                            }
                        )
                    },
                )
                ex_reg = BloksExtract.from_response(j_reg)
                uid = next((e.get("created_userid") for e in ex_reg.events() if e.get("created_userid")), None)
                r3 = ex_reg.find_call("com.bloks.www.rl.account_access.router.async")
                return ex_reg, uid, r3

            try:
                ex11, created_userid, (r3_qid, r3_sp) = _do_register_abra(chosen_username)
            except RuntimeError:
                if username is None and prefill_username and prefill_username != chosen_username:
                    chosen_username = prefill_username
                    try:
                        ex11, created_userid, (r3_qid, r3_sp) = _do_register_abra(chosen_username)
                    except RuntimeError as exc2:
                        raise RuntimeError(f"Account registration failed even with prefill username: {exc2}") from exc2
                else:
                    raise

        # 12. router_3
        j12 = self.post_bloks(
            "com.bloks.www.rl.account_access.router.async",
            {
                "params": json.dumps(
                    {
                        "client_input_params": {},
                        "server_params": {
                            "context_data": r3_sp["context_data"],
                            "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                            "INTERNAL__latency_qpl_instance_id": r3_qid,
                        },
                    }
                )
            },
        )
        ex12 = BloksExtract.from_response(j12)
        pc_d = next(
            (
                d
                for d in ex12.dicts
                if "contact_point" in d and "INTERNAL_INFRA_screen_id" in d and "context_data" in d
            ),
            None,
        )
        if not pc_d:
            raise RuntimeError("Missing phone_confirmation params in router_3 response")

        # 13. phone_confirmation
        j13 = self.post_bloks(
            "com.bloks.www.bloks.feta.rl_access.phone_confirmation",
            {
                "params": json.dumps(
                    {
                        "server_params": {
                            "context_data": pc_d["context_data"],
                            "INTERNAL_INFRA_screen_id": pc_d["INTERNAL_INFRA_screen_id"],
                            "contact_point": pc_d["contact_point"],
                        }
                    }
                )
            },
            kind="root",
        )
        ex13 = BloksExtract.from_response(j13)
        res_qid, res_sp = ex13.find_call("com.bloks.www.rl.account.resend.email.confirmation.code.async")
        reg_jur = next(
            (e.get("regulation_jurisdiction") for e in ex11.events() if e.get("regulation_jurisdiction")),
            None,
        )
        www_req = next(
            (e.get("www_request_id") for e in ex11.events() if e.get("www_request_id")),
            None,
        )

        return {
            "created_userid": created_userid,
            "username": chosen_username,
            "password": chosen_password,
            "contact_point": pc_d["contact_point"],
            "birthday": chosen_bday,
            "device_id": self.device_id,
            "conn_uuid": self.conn_uuid,
            "zca2": self.zca2,
            "device_profile": self.device_profile.to_dict(),
            "regulation_jurisdiction": reg_jur,
            "www_request_id": www_req,
            "init_proxy": self.proxy,
            "resend_qid": res_qid,
            "resend_context_data": res_sp["context_data"],
        }

    def resend_code(self, resend_qid: int, resend_context_data: str) -> dict[str, Any]:
        """Calls resend.email.confirmation.code.async (works for phone OTP resend)."""
        j = self.post_bloks(
            "com.bloks.www.rl.account.resend.email.confirmation.code.async",
            {
                "params": json.dumps(
                    {
                        "client_input_params": {},
                        "server_params": {
                            "context_data": resend_context_data,
                            "INTERNAL__latency_qpl_marker_id": QPL_MARKER_ID,
                            "INTERNAL__latency_qpl_instance_id": resend_qid,
                        },
                    }
                )
            },
        )
        ex = BloksExtract.from_response(j)
        evts = ex.events()
        states = [e.get("state") for e in evts if e.get("state")]
        errors = [e.get("client_error_message") for e in evts if e.get("client_error_message")]
        reg_jur = next((e.get("regulation_jurisdiction") for e in evts if e.get("regulation_jurisdiction")), None)
        www_req = next((e.get("www_request_id") for e in evts if e.get("www_request_id")), None)
        return {
            "success": "confirmation_code_resend_success" in states and not errors,
            "states": states,
            "errors": errors,
            "regulation_jurisdiction": reg_jur,
            "www_request_id": www_req,
        }


def _resolve_initial_proxy(args: argparse.Namespace, fallback_proxy: str | None = None) -> str | None:
    if getattr(args, "no_proxy", False):
        return None
    if getattr(args, "proxy", None):
        return parse_proxy_line(args.proxy)
    if fallback_proxy:
        return fallback_proxy
    return pick_proxy(args.init_proxy_file, args.proxy_index)


def _run_resends(
    cli: StellaBloksClient,
    session: dict[str, Any],
    *,
    total_count: int,
    init_resends: int,
    delay: float,
    init_proxy: str | None,
    last_proxy_file: str | Path,
    proxy_index: int | None,
    no_proxy: bool,
    force_proxy: str | None,
) -> None:
    last_proxy: str | None = None
    for i in range(total_count):
        if i > 0 and delay > 0:
            time.sleep(delay)
        if no_proxy:
            stage = "direct"
            target_proxy = None
        elif force_proxy:
            stage = "override"
            target_proxy = parse_proxy_line(force_proxy)
        elif i < init_resends:
            stage = "init_proxy"
            target_proxy = init_proxy
        else:
            stage = "last_proxy"
            if last_proxy is None:
                last_proxy = pick_proxy(last_proxy_file, proxy_index)
                session["last_proxy"] = last_proxy
            target_proxy = last_proxy
        cli.set_proxy(target_proxy)
        r = cli.resend_code(session["resend_qid"], session["resend_context_data"])
        print(f"[+] Resend #{i + 1}/{total_count} [{stage}: {_proxy_label(target_proxy)}]: {r}")


def _add_proxy_args(parser: argparse.ArgumentParser, *, with_last: bool = False) -> None:
    parser.add_argument(
        "--init-proxy-file",
        default=str(DEFAULT_INIT_PROXY_FILE),
        help="Path to init proxy list (default: init_proxy.txt)",
    )
    if with_last:
        parser.add_argument(
            "--last-proxy-file",
            default=str(DEFAULT_LAST_PROXY_FILE),
            help="Path to last proxy list for resends 3-4 (default: last_proxy.txt)",
        )
        parser.add_argument(
            "--init-resends",
            type=int,
            default=2,
            help="How many initial resends keep init_proxy before switching to last_proxy (default: 2)",
        )
    parser.add_argument(
        "--proxy-index",
        type=int,
        default=None,
        help="0-based index to pick deterministically from proxy files (default: random)",
    )
    parser.add_argument("--proxy", default=None, help="Manual single proxy override (host:port[:user:pass] or URL)")
    parser.add_argument("--no-proxy", action="store_true", help="Disable proxy files and connect directly")


def main() -> int:
    ap = argparse.ArgumentParser(description="Meta Stella registration & code resend CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_create = sub.add_parser("create", help="Create account and run 4 resends (2 init_proxy + 2 last_proxy)")
    p_create.add_argument("--phone", required=True, help="Phone in E.164 format, e.g. +23276991679")
    p_create.add_argument("--password", default=None, help="Account password (default: unique generated)")
    p_create.add_argument("--birthday", default=None, help="YYYY-MM-DD (default: random 1991-2003)")
    p_create.add_argument("--username", default=None, help="Optional custom username (else server prefill)")
    p_create.add_argument("--resend-count", type=int, default=4, help="Total OTP resends after creation (default: 4)")
    p_create.add_argument("--resend-delay", type=float, default=3.0, help="Seconds between resends (default: 3.0)")
    p_create.add_argument("--state-out", default="last_session.json", help="Path to save resend session state")
    p_create.add_argument("--zca2", default=None, help="Optional x-meta-zca2 attestation header")
    p_create.add_argument("--no-auto-zca2", action="store_true", help="Disable auto MwaAttestationReceiptGeneration")
    p_create.add_argument("--adb-serial", default=None, help="Optional ADB serial for zca2 fallback")
    p_create.add_argument("--static-device", action="store_true", help="Use fixed Walton Primo R8 device profile")
    _add_proxy_args(p_create, with_last=True)

    p_resend = sub.add_parser("resend", help="Resend confirmation code using saved state JSON")
    p_resend.add_argument("--state", default="last_session.json", help="Saved session JSON from create")
    p_resend.add_argument("--count", type=int, default=4, help="Total number of resends (default: 4)")
    p_resend.add_argument("--delay", type=float, default=3.0, help="Seconds between resends (default: 3.0)")
    _add_proxy_args(p_resend, with_last=True)

    p_check = sub.add_parser("check-number", help="Read-only cp_lookup check up to registration screen")
    p_check.add_argument("--phone", required=True, help="Phone in E.164 format")
    _add_proxy_args(p_check, with_last=False)

    args = ap.parse_args()

    if args.cmd == "check-number":
        init_proxy = _resolve_initial_proxy(args)
        print(f"[*] Using proxy: {_proxy_label(init_proxy)}")
        with StellaBloksClient(proxy=init_proxy) as cli:
            res = cli.open_registration_screen(args.phone)
            print(json.dumps({"ok": True, "phone": args.phone, "reg_qid": res["qid"]}, indent=2))
        return 0

    if args.cmd == "create":
        init_proxy = _resolve_initial_proxy(args)
        print(f"[*] Using init_proxy for registration flow: {_proxy_label(init_proxy)}")
        with StellaBloksClient(
            zca2=args.zca2,
            auto_zca2=not args.no_auto_zca2,
            adb_serial=args.adb_serial,
            random_device=not args.static_device,
            proxy=init_proxy,
        ) as cli:
            print(
                f"[*] Device: {cli.device_profile.manufacturer} {cli.device_profile.model} "
                f"(Android {cli.device_profile.android_version}/API {cli.device_profile.api_level}, "
                f"GPU {cli.device_profile.gpu_memory_mb}MB, TLS={cli.device_profile.impersonate}, "
                f"carrier={cli.device_profile.carrier}, device_id={cli.device_id})"
            )
            session = cli.create_account(
                args.phone,
                args.password,
                birthday=args.birthday,
                username=args.username,
            )
            print("[+] Account created & initial OTP sent:")
            print(
                json.dumps(
                    {k: v for k, v in session.items() if k not in ("resend_context_data", "init_proxy")},
                    indent=2,
                )
            )
            if args.resend_count > 0:
                time.sleep(args.resend_delay)
                _run_resends(
                    cli,
                    session,
                    total_count=args.resend_count,
                    init_resends=args.init_resends,
                    delay=args.resend_delay,
                    init_proxy=init_proxy,
                    last_proxy_file=args.last_proxy_file,
                    proxy_index=args.proxy_index,
                    no_proxy=args.no_proxy,
                    force_proxy=args.proxy,
                )
            Path(args.state_out).write_text(json.dumps(session, indent=2), encoding="utf-8")
            print(f"[+] Saved resend state to {args.state_out}")
        return 0

    if args.cmd == "resend":
        session = json.loads(Path(args.state).read_text(encoding="utf-8"))
        init_proxy = _resolve_initial_proxy(args, fallback_proxy=session.get("init_proxy"))
        with StellaBloksClient(
            device_id=session.get("device_id"),
            conn_uuid=session.get("conn_uuid"),
            zca2=session.get("zca2"),
            device_profile=session.get("device_profile"),
            proxy=init_proxy,
        ) as cli:
            _run_resends(
                cli,
                session,
                total_count=args.count,
                init_resends=args.init_resends,
                delay=args.delay,
                init_proxy=init_proxy,
                last_proxy_file=args.last_proxy_file,
                proxy_index=args.proxy_index,
                no_proxy=args.no_proxy,
                force_proxy=args.proxy,
            )
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
