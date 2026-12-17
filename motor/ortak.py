# -*- coding: utf-8 -*-
"""Ortak yardımcılar: dizinler, HTTP indirme, RSS/Atom ayrıştırma, tarih ve metin işlemleri.

Yalnızca Python standart kütüphanesi kullanılır (macOS'taki /usr/bin/python3 ile çalışır).
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import html
import json
import os
import re
import ssl
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

# ---------------------------------------------------------------- dizinler
KOK = Path(__file__).resolve().parent.parent
VERI = KOK / "veri"
RAPOR = KOK / "rapor"
ARSIV = RAPOR / "arsiv"
KAYNAK_DIZIN = KOK / "kaynaklar"
SABLON = KOK / "sablon"
KAYIT = KOK / "kayit"
for _d in (VERI, RAPOR, ARSIV, KAYIT):
    _d.mkdir(parents=True, exist_ok=True)

TR_SAAT = datetime.now().astimezone().tzinfo or timezone(timedelta(hours=3))  # bilgisayarın yerel saati

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/18.0 Safari/605.1.15 DunyaGundemi/1.0 (kisisel RSS okuyucu)")

_SSL = ssl.create_default_context()
_kayit_kilit = threading.Lock()


def simdi() -> datetime:
    return datetime.now(timezone.utc)


def log(*parcalar) -> None:
    satir = datetime.now(TR_SAAT).strftime("%H:%M:%S") + " " + " ".join(str(p) for p in parcalar)
    with _kayit_kilit:
        print(satir, flush=True)


def json_oku(yol: Path, varsayilan=None):
    try:
        with open(yol, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return varsayilan


def json_yaz(yol: Path, veri, girintili: bool = False) -> None:
    gecici = yol.with_suffix(yol.suffix + ".tmp")
    with open(gecici, "w", encoding="utf-8") as f:
        if girintili:
            json.dump(veri, f, ensure_ascii=False, indent=1)
        else:
            json.dump(veri, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(gecici, yol)


def ozet_kimlik(metin: str, uzunluk: int = 16) -> str:
    return hashlib.sha1(metin.encode("utf-8", "ignore")).hexdigest()[:uzunluk]


# ---------------------------------------------------------------- HTTP
class IndirmeHatasi(Exception):
    pass


def indir(url: str, zaman_asimi: float = 20, azami: int = 6_000_000):
    """URL'yi indirir; (durum_kodu, son_url, bayt, içerik_türü) döndürür."""
    basliklar = {
        "User-Agent": UA,
        "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, "
                  "text/xml;q=0.9, text/html;q=0.8, */*;q=0.5",
        "Accept-Encoding": "gzip, deflate",
        "Accept-Language": "tr,en;q=0.8,*;q=0.5",
    }
    istek = urllib.request.Request(url, headers=basliklar)
    try:
        with urllib.request.urlopen(istek, timeout=abs(zaman_asimi), context=_SSL) as yanit:
            parcalar, toplam, bitis = [], 0, time.time() + abs(zaman_asimi) * 2
            while toplam <= azami:  # yavaş akan sunucularda toplam süre sınırı
                parca = yanit.read(65536)
                if not parca:
                    break
                parcalar.append(parca)
                toplam += len(parca)
                if time.time() > bitis:
                    raise TimeoutError("toplam süre aşıldı")
            veri = b"".join(parcalar)
            kodlama = (yanit.headers.get("Content-Encoding") or "").lower()
            tur = yanit.headers.get("Content-Type") or ""
            durum, son = yanit.status, yanit.geturl()
    except urllib.error.HTTPError as h:
        yeni = h.headers.get("Location") if h.code in (307, 308) else None
        if yeni and zaman_asimi > 0:  # Python 3.9 308 yönlendirmesini kendisi izlemez
            return indir(urllib.parse.urljoin(url, yeni), -abs(zaman_asimi), azami)
        raise IndirmeHatasi(f"HTTP {h.code}") from None
    except urllib.error.URLError as u:
        raise IndirmeHatasi(f"Bağlantı: {u.reason}") from None
    except Exception as e:  # zaman aşımı, SSL vb.
        raise IndirmeHatasi(f"{type(e).__name__}: {e}") from None
    try:
        if kodlama == "gzip" or veri[:2] == b"\x1f\x8b":
            veri = gzip.decompress(veri)
        elif kodlama == "deflate":
            try:
                veri = zlib.decompress(veri)
            except zlib.error:
                veri = zlib.decompress(veri, -zlib.MAX_WBITS)
    except Exception as e:
        raise IndirmeHatasi(f"Açma hatası: {e}") from None
    return durum, son, veri, tur


def coz(veri: bytes, tur: str = "") -> str:
    """Baytları metne çevirir (Content-Type, XML/HTML bildirimi, UTF-8 sırasıyla)."""
    aday = None
    m = re.search(r"charset=([\w\-]+)", tur or "", re.I)
    if m:
        aday = m.group(1)
    if not aday:
        m = re.search(rb"""encoding=["']([\w\-]+)["']""", veri[:300]) or \
            re.search(rb"""<meta[^>]+charset=["']?([\w\-]+)""", veri[:4000], re.I)
        if m:
            aday = m.group(1).decode("ascii", "ignore")
    for kod in (aday, "utf-8", "cp1252"):
        if not kod:
            continue
        try:
            return veri.decode(kod)
        except (LookupError, UnicodeDecodeError):
            continue
    return veri.decode("utf-8", "replace")


# ---------------------------------------------------------------- metin
_ETIKET = re.compile(r"<[^>]+>")
_BOSLUK = re.compile(r"\s+")
_KALIP_SON = re.compile(
    r"\s*(The post .{0,300}? appeared first on .{0,150}?$|\[\s*(?:…|\.\.\.)\s*\]$|\[\+\d+ chars\]$|"
    r"(?:Continue reading|Read more|Read full story|Devamı için|Devamını oku|Haberin devamı|Lire la suite|"
    r"Leer más|Seguir leyendo|Weiterlesen|Leia mais|Continua a leggere)\b.*$)",
    re.I | re.S)


def temiz_metin(s, azami: int | None = None) -> str:
    if not s:
        return ""
    s = html.unescape(str(s))
    s = _ETIKET.sub(" ", s)
    s = html.unescape(s)
    s = s.replace(" ", " ").replace("​", "")
    s = _BOSLUK.sub(" ", s).strip()
    s = _KALIP_SON.sub("", s).strip()
    if azami and len(s) > azami:
        s = s[:azami].rsplit(" ", 1)[0].rstrip(",;:-–") + "…"
    return s


_KORUNAN_ISARET = {"̈", "̧", "̆"}  # ö/ü/ä, ç/ş, ğ


def _aksan_temizle(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if not unicodedata.combining(c) or c in _KORUNAN_ISARET)
    return unicodedata.normalize("NFC", s)


def normal(s: str) -> str:
    """Eşleştirme biçimi: küçük harf, tüm i'ler 'i', aksanlar silinir (Türkçe harfler korunur)."""
    s = (s or "").replace("İ", "i").replace("I", "i").replace("ı", "i")
    s = s.replace("’", "'").replace("‘", "'").replace("`", "'")
    return _aksan_temizle(s.lower())


def normal_buyuk(s: str) -> str:
    """Büyük/küçük harf duyarlı eşleştirme biçimi (kısaltmalar için: ABD, AB, UN, UK...)."""
    s = (s or "").replace("İ", "I").replace("ı", "i")
    s = s.replace("’", "'").replace("‘", "'").replace("`", "'")
    return _aksan_temizle(s)


# ---------------------------------------------------------------- tarih
_AYLAR = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
    "oct": 10, "nov": 11, "dec": 12,
    "ene": 1, "abr": 4, "ago": 8, "set": 9, "dic": 12, "gen": 1, "mag": 5, "giu": 6, "lug": 7,
    "ott": 10, "fev": 2, "avr": 4, "mai": 5, "aou": 8, "out": 10, "dez": 12, "mär": 3, "maa": 3,
    "okt": 10, "mei": 5, "oca": 1, "şub": 2, "nis": 4, "haz": 6, "tem": 7, "ağu": 8, "eyl": 9,
    "eki": 10, "kas": 11, "ara": 12, "juin": 6, "juil": 7,
}
_TZ = {"gmt": 0, "utc": 0, "ut": 0, "z": 0, "est": -5, "edt": -4, "cst": -6, "cdt": -5, "mst": -7,
       "mdt": -6, "pst": -8, "pdt": -7, "bst": 1, "cet": 1, "cest": 2, "eet": 2, "eest": 3, "msk": 3,
       "trt": 3, "ist": 5.5, "jst": 9, "kst": 9, "hkt": 8, "sgt": 8, "wib": 7, "aest": 10,
       "aedt": 11, "nzst": 12, "nzdt": 13, "sast": 2, "wat": 1, "cat": 2, "eat": 3}
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{1,2}):(\d{2})(?::(\d{2}))?(?:[.,]\d+)?)?\s*"
                  r"(Z|[+-]\d{2}:?\d{2}|[+-]\d{2}\b)?", re.I)
_YEREL = re.compile(r"(\d{1,2})\.?\s+([^\W\d_]{3,})\.?,?\s+(\d{4}),?\s*(?:[T\s]|à|um|a las|às)*\s*"
                    r"(?:(\d{1,2})[:h](\d{2})(?::(\d{2}))?)?\s*([+-]\d{2}:?\d{2}|[A-Za-z]{1,5})?")


def _tz_ofset(s: str | None) -> timezone:
    if not s:
        return timezone.utc
    s = s.strip()
    if s[0] in "+-":
        rakam = s[1:].replace(":", "")
        saat = int(rakam[:2])
        dakika = int(rakam[2:4]) if len(rakam) >= 4 else 0
        ofs = timedelta(hours=saat, minutes=dakika)
        return timezone(ofs if s[0] == "+" else -ofs)
    deger = _TZ.get(s.lower())
    return timezone(timedelta(hours=deger)) if deger is not None else timezone.utc


def tarih_coz(s) -> datetime | None:
    if not s:
        return None
    s = str(s).strip()
    try:
        d = parsedate_to_datetime(s)
        if d is not None:
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d.astimezone(timezone.utc)
    except Exception:
        pass
    m = _ISO.search(s)
    if m:
        try:
            y, a, g = int(m.group(1)), int(m.group(2)), int(m.group(3))
            sa, dk, sn = int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0)
            return datetime(y, a, g, sa, dk, sn, tzinfo=_tz_ofset(m.group(7))).astimezone(timezone.utc)
        except ValueError:
            pass
    m = _YEREL.search(normal(s))
    if m:
        ay_adi = m.group(2)
        ay = _AYLAR.get(ay_adi[:4]) or _AYLAR.get(ay_adi[:3])
        if ay:
            try:
                return datetime(int(m.group(3)), ay, int(m.group(1)), int(m.group(4) or 0),
                                int(m.group(5) or 0), int(m.group(6) or 0),
                                tzinfo=_tz_ofset(m.group(7))).astimezone(timezone.utc)
            except ValueError:
                pass
    return None


# ---------------------------------------------------------------- akış ayrıştırma
def _yerel(etiket) -> str:
    if not isinstance(etiket, str):
        return ""
    return etiket.rsplit("}", 1)[-1].split(":")[-1].lower()


def _metin(el) -> str:
    return "".join(el.itertext()).strip() if el is not None else ""


def _xml_kok(veri: bytes):
    try:
        return ET.fromstring(veri)
    except ET.ParseError:
        pass
    metin = coz(veri).lstrip("﻿").strip()
    metin = re.sub(r"^<\?xml[^>]*\?>", "", metin)
    metin = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", metin)
    metin = re.sub(r"&(?!(?:#\d+|#x[0-9a-fA-F]+|amp|lt|gt|quot|apos);)", "&amp;", metin)
    try:
        return ET.fromstring(metin)
    except ET.ParseError:
        return None


def _bag_bul(el) -> str:
    adaylar = []
    for c in el:
        ad = _yerel(c.tag)
        if ad == "origlink" and _metin(c):
            return _metin(c)
        if ad == "link":
            href = c.get("href")
            rel = (c.get("rel") or "alternate").lower()
            if href and rel == "alternate":
                adaylar.insert(0, href)
            elif href and rel not in ("self", "replies", "edit", "enclosure"):
                adaylar.append(href)
            elif _metin(c):
                adaylar.insert(0, _metin(c))
    if adaylar:
        return adaylar[0].strip()
    for c in el:
        if _yerel(c.tag) == "guid" and _metin(c).startswith("http"):
            return _metin(c)
    return ""


def _gorsel_bul(el) -> str:
    for c in el.iter():
        ad = _yerel(c.tag)
        if ad in ("thumbnail", "content") and c.get("url") and \
                (c.get("medium") in (None, "image") or ad == "thumbnail"):
            url = c.get("url")
            if re.search(r"\.(jpe?g|png|webp|gif)(\?|$)", url, re.I) or ad == "thumbnail" \
                    or c.get("medium") == "image" or (c.get("type") or "").startswith("image"):
                return url
        if ad == "enclosure" and (c.get("type") or "").startswith("image") and c.get("url"):
            return c.get("url")
    return ""


def _girdi(el) -> dict:
    baslik = ozet = icerik = tarih = ""
    for c in el:
        ad = _yerel(c.tag)
        if ad == "title" and not baslik:
            baslik = _metin(c)
        elif ad in ("description", "summary", "subtitle") and not ozet:
            ozet = _metin(c)
        elif ad in ("encoded", "content") and not icerik:
            icerik = _metin(c)
        elif ad in ("pubdate", "published", "date", "issued", "updated", "modified", "created") and not tarih:
            tarih = _metin(c)
    if not ozet and icerik:
        ozet = icerik
    gorsel = _gorsel_bul(el)
    if not gorsel:
        m = re.search(r"""<img[^>]+src=["'](https?://[^"']+)""", ozet or icerik or "")
        if m:
            gorsel = m.group(1)
    return {"baslik": temiz_metin(baslik), "link": _bag_bul(el).strip(),
            "ozet": temiz_metin(ozet, 600), "tarih": tarih_coz(tarih), "gorsel": gorsel}


_RX_BLOK = re.compile(r"<(item|entry)\b[^>]*>(.*?)</\1\s*>", re.S | re.I)


def _rx_alan(blok: str, *adlar: str) -> str:
    for ad in adlar:
        m = re.search(r"<(?:[\w\-]+:)?%s\b[^>]*>(.*?)</(?:[\w\-]+:)?%s\s*>" % (ad, ad), blok, re.S | re.I)
        if m:
            v = m.group(1).strip()
            v = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", v, flags=re.S)
            if v:
                return v
    return ""


def _rx_ayristir(veri: bytes) -> list[dict]:
    metin = coz(veri)
    cikti = []
    for _, blok in _RX_BLOK.findall(metin):
        link = _rx_alan(blok, "link")
        if not link:
            m = re.search(r"""<link\b[^>]*href=["']([^"']+)""", blok, re.I)
            link = m.group(1) if m else _rx_alan(blok, "guid")
        ozet = _rx_alan(blok, "description", "summary", "encoded", "content")
        m = re.search(r"""(?:url|src)=["'](https?://[^"']+\.(?:jpe?g|png|webp)[^"']*)""", blok, re.I)
        cikti.append({"baslik": temiz_metin(_rx_alan(blok, "title")), "link": html.unescape(link.strip()),
                      "ozet": temiz_metin(ozet, 600),
                      "tarih": tarih_coz(_rx_alan(blok, "pubDate", "published", "date", "updated")),
                      "gorsel": m.group(1) if m else ""})
    return cikti


def akis_ayristir(veri: bytes) -> list[dict]:
    """RSS 2.0 / Atom / RDF akışını ayrıştırır; başlığı olan girdileri döndürür."""
    kok = _xml_kok(veri)
    girdiler = []
    if kok is not None and _yerel(kok.tag) in ("rss", "feed", "rdf", "channel"):
        for el in kok.iter():
            if _yerel(el.tag) in ("item", "entry"):
                girdiler.append(_girdi(el))
    if not girdiler:
        bas = veri[:2000].lower()
        if b"<rss" in bas or b"<feed" in bas or b"<rdf" in bas or b"<channel" in bas:
            girdiler = _rx_ayristir(veri)
    return [g for g in girdiler if g["baslik"] and g["link"].startswith("http")]


# ---------------------------------------------------------------- kaynak listesi
def alan_adi(url: str) -> str:
    h = urllib.parse.urlsplit(url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def kaynak_anahtari(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    yol = p.path.strip("/")
    return alan_adi(url) + ("/" + yol if yol else "")


def kaynaklari_oku() -> list[dict]:
    """kaynaklar/ altındaki CSV dosyalarını okur ve birleşik kaynak listesi döndürür."""
    from sozluk import katman_agirligi, ulke_dili, KATEGORI_BOLGE  # döngüsel içe aktarımı önlemek için

    kaynaklar: dict[str, dict] = {}
    for dosya in sorted(KAYNAK_DIZIN.glob("*.csv")):
        with open(dosya, "r", encoding="utf-8-sig", newline="") as f:
            for satir in csv.DictReader(f):
                url = (satir.get("Web sitesi") or "").strip()
                ad = (satir.get("Medya kuruluşu") or "").strip()
                if not url.startswith("http") or not ad:
                    continue
                anahtar = kaynak_anahtari(url)
                if "Kapsam" in satir:  # yerel/bölgesel tablo
                    kayit = {"anahtar": anahtar, "ad": ad, "url": url, "grup": "yerel",
                             "tur": "Yerel / bölgesel", "ulke": satir.get("Ülke (Türkçe)", "").strip(),
                             "iso": (satir.get("ISO 3166") or "").strip().upper(),
                             "csv_bolge": satir.get("Bölge", "").strip()}
                else:
                    tur = (satir.get("Kategori") or "").strip()
                    kayit = {"anahtar": anahtar, "ad": ad, "url": url, "grup": "uluslararasi",
                             "tur": tur, "ulke": "", "iso": "", "csv_bolge": KATEGORI_BOLGE.get(tur, "")}
                kayit["agirlik"] = katman_agirligi(kayit["tur"])
                kayit["dil"] = ulke_dili(kayit["iso"], kayit["url"])
                eski = kaynaklar.get(anahtar)
                if eski:  # aynı site iki listede: yüksek ağırlığı ve ülke bilgisini koru
                    eski["agirlik"] = max(eski["agirlik"], kayit["agirlik"])
                    if kayit["grup"] == "uluslararasi" and kayit["tur"] not in eski["tur"]:
                        eski["tur"] = eski["tur"] + " · " + kayit["tur"]
                    continue
                kaynaklar[anahtar] = kayit
    return list(kaynaklar.values())
