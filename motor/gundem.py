# -*- coding: utf-8 -*-
"""DÜNYA GÜNDEMİ — günlük tarama motoru.

Adımlar: akışları topla → havuzda biriktir → son 24 saati seç → başlıkları çevir → konu/ülke/ciddiyet
sınıflandır → aynı olayı anlatan haberleri kümele → önceliklendir → özetleri çevir → raporu yaz.

Hiçbir yapay zekâ servisi kullanmaz; tüm kurallar sozluk.py içindedir.
Çalıştırma: python3 motor/gundem.py   (macOS'ta her sabah launchd ile otomatik çalışır)
"""
from __future__ import annotations

import math
import os
import re
import sys
import time
import traceback
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import kesif  # noqa: E402
import sozluk as sz  # noqa: E402
from ceviri import Cevirmen  # noqa: E402
import mobil  # noqa: E402
from ortak import (ARSIV, KOK, RAPOR, SABLON, TR_SAAT, VERI, IndirmeHatasi, akis_ayristir, indir,  # noqa: E402
                   json_oku, json_yaz, kaynaklari_oku, log, normal, normal_buyuk, ozet_kimlik, simdi)

SURUM = "1.0"
AYAR_DOSYASI = KOK / "ayarlar.json"
VARSAYILAN_AYARLAR = {
    "pencere_saat": 24,
    "ceviri": True,
    "ceviri_motoru": "otomatik",
    "ceviri_sure_dk": 30,
    "ceviri_istek_siniri": 450,
    "ozet_cevirisi_olay_sayisi": 150,
    "kume_esigi": 0.38,
    "arsiv_gun": 45,
    "havuz_saat": 72,
    "es_zamanli_indirme": 24,
    "yayin_depo": "",
}
HAVUZ = VERI / "havuz.json"
DURUM = VERI / "kaynak_durum.json"
TREND = VERI / "trend.json"
TOPLAMA_ANI = VERI / "toplama_ani.json"
GECMIS = VERI / "gecmis"
GECMIS.mkdir(exist_ok=True)

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim",
         "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def tarih_yazi(d: datetime) -> str:
    return f"{d.day} {AYLAR[d.month - 1]} {d.year}, {GUNLER[d.weekday()]}"


def ayarlari_yukle() -> dict:
    ayar = dict(VARSAYILAN_AYARLAR)
    kayitli = json_oku(AYAR_DOSYASI, None)
    if isinstance(kayitli, dict):
        ayar.update({k: v for k, v in kayitli.items() if k in VARSAYILAN_AYARLAR})
        if any(k not in kayitli for k in VARSAYILAN_AYARLAR):  # yeni ayarları dosyaya da ekle
            json_yaz(AYAR_DOSYASI, ayar, girintili=True)
    else:
        json_yaz(AYAR_DOSYASI, ayar, girintili=True)
    return ayar


# ====================================================================== 1. TOPLAMA
_GN_SON_EK = re.compile(r"\s+[-–—|]\s+[^-–—|]{2,70}$")


def kaynak_cek(k: dict, akis: dict) -> tuple[list[dict], dict]:
    urller = akis.get("akislar") or []
    yontem = akis.get("yontem", "yok")
    girdiler, hatalar = [], []
    for u in urller:
        try:
            if "news.google.com" in u:
                _, _, veri, _ = kesif.gn_indir(u)
            else:
                _, _, veri, _ = indir(u, 20)
            g = akis_ayristir(veri)
            if "news.google.com" in u:
                for x in g:
                    x["baslik"] = _GN_SON_EK.sub("", x["baslik"])
                    x["ozet"] = ""
            girdiler.extend(g)
        except IndirmeHatasi as e:
            hatalar.append(str(e))
    kullanilan = yontem
    if not girdiler and yontem not in ("gn", "gn-bos"):
        try:  # akış çalışmadıysa Google Haberler yedeği
            _, _, veri, _ = kesif.gn_indir(kesif.gn_url(k))
            girdiler = akis_ayristir(veri)
            for x in girdiler:
                x["baslik"] = _GN_SON_EK.sub("", x["baslik"])
                x["ozet"] = ""
            kullanilan = "gn-yedek"
        except IndirmeHatasi as e:
            hatalar.append("yedek: " + str(e))
    durum = {"yontem": kullanilan, "cekilen": len(girdiler), "hata": "; ".join(hatalar)[:200]}
    return girdiler, durum


def topla(kaynaklar: list[dict], akislar: dict, es_zamanli: int):
    dogrudan = [k for k in kaynaklar if akislar.get(k["anahtar"], {}).get("yontem") not in ("gn", "gn-bos")]
    gn = [k for k in kaynaklar if akislar.get(k["anahtar"], {}).get("yontem") in ("gn", "gn-bos")]
    sonuc = {}
    with ThreadPoolExecutor(es_zamanli) as h1, ThreadPoolExecutor(2) as h2:
        isler = {h1.submit(kaynak_cek, k, akislar.get(k["anahtar"], {})): k for k in dogrudan}
        isler.update({h2.submit(kaynak_cek, k, akislar.get(k["anahtar"], {})): k for k in gn})
        for is_, k in isler.items():
            try:
                sonuc[k["anahtar"]] = is_.result()
            except Exception as e:
                sonuc[k["anahtar"]] = ([], {"yontem": "hata", "cekilen": 0, "hata": str(e)[:200]})
    return sonuc


def havuzu_guncelle(havuz: dict, toplanan: dict, kaynak_dil: dict, saat: int) -> int:
    simdi_ = simdi()
    yeni = 0
    basliklar = {(v["k"], normal(v["b"])) for v in havuz.values()}
    for anahtar, (girdiler, _) in toplanan.items():
        for g in girdiler:
            link = g["link"].split("#")[0]
            kimlik = ozet_kimlik(link)
            if kimlik in havuz:
                continue
            nb = normal(g["baslik"])
            if (anahtar, nb) in basliklar or len(nb) < 12:
                continue
            t = g["tarih"]
            if t and t > simdi_ + timedelta(hours=1):
                t = None
            havuz[kimlik] = {"k": anahtar, "b": g["baslik"][:300], "o": g["ozet"][:600], "u": link,
                             "t": t.isoformat() if t else None, "g": simdi_.isoformat(),
                             "r": g.get("gorsel") or ""}
            basliklar.add((anahtar, nb))
            yeni += 1
    sinir = simdi_ - timedelta(hours=saat)
    for kimlik in [k for k, v in havuz.items() if _zaman(v) < sinir]:
        del havuz[kimlik]
    return yeni


def _zaman(v: dict) -> datetime:
    t = v.get("t") or v.get("g")
    try:
        return datetime.fromisoformat(t)
    except (TypeError, ValueError):
        return simdi()


# ====================================================================== 2. ANALİZ
_JETON = re.compile(r"[a-zäçğöşüñ0-9]+")
_AY = (r"(?:ocak|şubat|mart|nisan|mayis|haziran|temmuz|ağustos|eylül|ekim|kasim|aralik|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|"
       r"ene|abr|ago|dic|dez)[a-zçğş]*")
_TARIH = re.compile(r"\b\d{1,2}(?:\s+de)?\s+%s|\b%s\.?\s+\d{1,2}\b" % (_AY, _AY))  # "24 Aralık" ortak diye günlük bültenler birleşmesin


def jetonlar(metin: str) -> list[str]:
    cikti = []
    for j in _JETON.findall(_TARIH.sub(" ", normal(metin))):
        if j.isdigit():
            if len(j) >= 2 and not (1990 <= int(j) <= 2100):
                cikti.append("#" + j)
            continue
        if len(j) < 3 or j in sz.DURAK:
            continue
        cikti.append(j[:5])
    return cikti


_DEPREM = re.compile(r"deprem|quake|sismo|temblor|tiembla|terremot|seisme|erdbeb|aardbev|jordb[aä]v|jordskj|jordsk[aä]lv|maanj[aä]r|"
                     r"trz[eę]sien|potres|cutremur|földreng|zemestr|zemetr|dreb[eė]j|gempa|землетр|σεισμ|زلزال|地震|지진")
_BUYUKLUK = re.compile(r"(?<![\d.,%])([2-9][.,]\d)(?!\d|\s?(?:mi|mr|bil|bin|km))|magnitud\w*\s+(?:de\s+|of\s+)?([2-9])(?![\d.,])")


def deprem_buyuklugu(metin: str) -> float:
    """Başlık bir depremin büyüklüğünü veriyorsa o sayı, yoksa 0."""
    metin = normal(metin)
    m = _DEPREM.search(metin) and _BUYUKLUK.search(metin)
    return float((m.group(1) or m.group(2)).replace(",", ".")) if m else 0.0


def ayri_deprem(a, b) -> bool:
    """Deprem haberleri hep aynı kalıpla yazılır; benzer başlık aynı deprem demek değildir. Birinin yeri belirsizse ayrı
    sayılır (6 ve üstü seyrek olduğundan birleşebilir). İkisinin büyüklüğü de belliyse ortak ülke ve yakın büyüklük aranır;
    kurumların ilk ölçümleri biraz farklı olabilir."""
    buyuk = max(a.buyukluk, b.buyukluk)
    if buyuk and bool(a.ulk) != bool(b.ulk):
        return buyuk < 6
    if not (a.buyukluk and b.buyukluk):
        return False
    if a.ulk and not (a.ulk.keys() & b.ulk.keys()):
        return True
    return abs(a.buyukluk - b.buyukluk) > (0.25 if min(a.buyukluk, b.buyukluk) < 6 else 0.65)


class Haber:
    __slots__ = ("id", "k", "kaynak", "b", "o", "u", "t", "r", "b_tr", "o_tr", "kat", "kats", "ulk",
                 "cid", "kayip", "bolge", "vek", "norm", "sira", "buyukluk")


def analiz_et(h: Haber) -> None:
    """Konu, ülke ve bölge yalnızca haberin METNİNDEN çıkarılır; kaynağın menşei haberin yeri sayılmaz."""
    kaynak = h.kaynak
    dil = sz.dil_sez(h.b + " " + h.o, kaynak["dil"])
    ham = [(dil, 1, h.b), (dil, 0, h.o)]
    if h.b_tr and h.b_tr != h.b:
        ham.append(("tr", 1, h.b_tr))
    if h.o_tr and h.o_tr != h.o:
        ham.append(("tr", 0, h.o_tr))
    ham = [(d, baslik, normal(m), normal_buyuk(m)) for d, baslik, m in ham if m]
    h.kat, h.kats, _ = sz.siniflandir([(d, 3 if baslik else 1, k, b) for d, baslik, k, b in ham], h.u)
    h.ulk = sz.belirgin(sz.ulke_bul([(d, 2 if baslik else 1, k, b) for d, baslik, k, b in ham], kaynak.get("iso", "")))
    h.cid, h.kayip = sz.ciddiyet(" ".join(k for *_, k, _ in ham), " ".join(b for *_, b in ham))
    h.bolge = sz.ulke_bolgesi(h.ulk.most_common(1)[0][0]) if h.ulk else "kuresel"
    h.buyukluk = deprem_buyuklugu(h.b)


def vektorlestir(haberler: list[Haber]) -> None:
    belgeler = []
    df = Counter()
    for h in haberler:
        js = jetonlar(h.b_tr or h.b)
        if len(js) >= 3:  # çevrilmemiş Arapça/Japonca haberler yalnızca ortak ülke yüzünden birleşmesin
            js += ["@" + iso for iso, _ in h.ulk.most_common(3)]
        belgeler.append(js)
        df.update(set(js))
    n = max(1, len(haberler))
    ust = max(25, int(n * 0.06))
    for h, js in zip(haberler, belgeler):
        tf = Counter(j for j in js if df[j] <= ust)
        vek = {}
        for j, c in tf.items():
            idf = math.log((n + 1) / (df[j] + 1)) + 0.5
            vek[j] = c * idf * (0.8 if j.startswith("@") else 1.0)
        norm = math.sqrt(sum(v * v for v in vek.values())) or 1.0
        h.vek = {j: v / norm for j, v in vek.items()}


class Olay:
    def __init__(self, ilk: Haber):
        self.uyeler = [ilk]
        self.toplam = dict(ilk.vek)
        self.norm = 1.0
        self.ulk = Counter(ilk.ulk)
        self.buyukluk = ilk.buyukluk

    def baska_yer(self, h: Haber) -> bool:
        """İkisinin de yeri belli ve ortak ülkeleri yoksa aynı olay olamaz ("3 ölü, 2 yaralı" Teksas'ta ve Meksika'da).
        Yeri belli: ülke başlıkta ya da en az iki kez geçiyor; özette bir kez anılması yetmez."""
        if ayri_deprem(self, h):
            return True
        belli = min(max(u.values(), default=0) for u in (h.ulk, self.ulk)) >= 2
        return belli and not (h.ulk.keys() & sz.belirgin(self.ulk).keys())

    def benzerlik(self, h: Haber) -> float:
        return sum(v * self.toplam.get(j, 0.0) for j, v in h.vek.items()) / self.norm

    def ekle(self, h: Haber) -> None:
        self.uyeler.append(h)
        self.ulk.update(h.ulk)
        self.buyukluk = self.buyukluk or h.buyukluk
        for j, v in h.vek.items():
            self.toplam[j] = self.toplam.get(j, 0.0) + v
        self.norm = math.sqrt(sum(v * v for v in self.toplam.values())) or 1.0


def kumele(haberler: list[Haber], esik: float) -> list[Olay]:
    sirali = sorted(haberler, key=lambda h: (-h.kaynak["agirlik"], h.sira))
    olaylar: list[Olay] = []
    dizin = defaultdict(list)
    for h in sirali:
        aday = Counter()
        for j in h.vek:
            for oi in dizin[j]:
                aday[oi] += 1
        en, en_puan = None, 0.0
        for oi, ortak_ in aday.most_common(40):
            if ortak_ < 2:
                break
            s = olaylar[oi].benzerlik(h)
            if s > en_puan and not olaylar[oi].baska_yer(h):
                en, en_puan = oi, s
        if en is not None and en_puan >= esik:
            olay = olaylar[en]
            yeni_jeton = [j for j in h.vek if j not in olay.toplam]
            olay.ekle(h)
            for j in yeni_jeton:
                dizin[j].append(en)
        else:
            olaylar.append(Olay(h))
            for j in h.vek:
                dizin[j].append(len(olaylar) - 1)
    return olaylar


def olay_ozellikleri(o: Olay, simdi_: datetime) -> dict:
    kaynaklar = {}
    for h in o.uyeler:
        kaynaklar.setdefault(h.k, h.kaynak)
    # kapsam: uluslararası kaynaklar tam ağırlıkla; aynı ülkenin yerel gazeteleri (çoğu aynı ajans haberini
    # basar) azalan getiriyle sayılır: ilki 0.6, sonrakiler 0.15
    kapsam, yerel_ulke = 0.0, Counter()
    for k in kaynaklar.values():
        if k["grup"] == "yerel" and k["iso"]:
            kapsam += k["agirlik"] if yerel_ulke[k["iso"]] == 0 else 0.15
            yerel_ulke[k["iso"]] += 1
        else:
            kapsam += k["agirlik"]
    cesit = len({k["iso"] or k["tur"] for k in kaynaklar.values()})
    kat_oy = Counter()
    for h in o.uyeler:
        kat_oy[h.kat] += h.kaynak["agirlik"] * (0.2 if h.kat == "genel" else 1.0)  # "genel": konu kelimesi bulunamadı
        for k2 in h.kats:
            kat_oy[k2] += h.kaynak["agirlik"] * 0.4
    kat = kat_oy.most_common(1)[0][0]
    kats = [k for k, v in kat_oy.most_common(4) if k not in (kat, "genel") and v >= kat_oy[kat] * 0.35][:2]
    ulk = sz.belirgin(o.ulk)
    cid = max(h.cid for h in o.uyeler)
    kayip = max(h.kayip for h in o.uyeler)
    zamanlar = [h.t for h in o.uyeler]
    son = max(zamanlar)
    bolge = sz.ulke_bolgesi(ulk.most_common(1)[0][0]) if ulk else "kuresel"
    # temsilci haber: yüksek ağırlıklı kaynak + merkeze yakın başlık + özeti olan
    temsilci = max(o.uyeler, key=lambda h: (h.kaynak["agirlik"] + o.benzerlik(h) * 0.8 +
                                             (0.3 if h.o else 0) + (0.15 if h.r else 0)))
    puan = (12 * math.log2(1 + kapsam) + 6 * cid + sz.kayip_puani(kayip) + sz.KATEGORI_AGIRLIK.get(kat, 1)
            + 1.5 * min(cesit - 1, 4) + (3 if son > simdi_ - timedelta(hours=6) else 0)
            - (5 if kat == "kultur" else 0))
    return {"kaynaklar": kaynaklar, "kapsam": kapsam, "kat": kat, "kats": kats, "ulk": ulk, "cid": cid,
            "kayip": kayip, "ilk": min(zamanlar), "son": son, "bolge": bolge, "temsilci": temsilci,
            "puan": round(puan, 1), "tr": "TR" in ulk}


def _icerik_vektoru(o: Olay) -> dict:
    v = {j: x for j, x in o.toplam.items() if j[0] not in "@#" and j not in sz.ULKE_KOKLERI}
    n = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {j: x / n for j, x in v.items()}


def birlestir(olaylar: list[Olay], ozellikler: list[dict], esik: float = 0.35, n: int = 400) -> int:
    """Puanı yüksek olaylar arasında, farklı kelimelerle anlatılmış aynı gelişmeleri birleştirir.
    Ülke adları dışındaki içerik kelimeleri benzer ve ortak ülkesi olan olaylar tek olay olur."""
    ust = min(n, len(olaylar))
    vekler = [_icerik_vektoru(olaylar[i]) for i in range(ust)]
    ulkeler = [set(iso for iso, _ in ozellikler[i]["ulk"].most_common(3)) for i in range(ust)]
    silinen = set()
    for i in range(ust):
        if i in silinen:
            continue
        for j in range(i + 1, ust):
            if j in silinen:
                continue
            if ulkeler[i] and ulkeler[j] and not (ulkeler[i] & ulkeler[j]) or ayri_deprem(olaylar[i], olaylar[j]):
                continue
            a, b = vekler[i], vekler[j]
            if len(a) > len(b):
                a, b = b, a
            if sum(x * b.get(t, 0.0) for t, x in a.items()) >= esik:
                for h in olaylar[j].uyeler:
                    olaylar[i].ekle(h)
                silinen.add(j)
    for j in sorted(silinen, reverse=True):
        del olaylar[j]
    return len(silinen)


def cevirileri_uygula(haberler, cevirmen) -> None:
    for h in haberler:
        if h.kaynak["dil"] == "tr":
            h.b_tr = h.b
            h.o_tr = h.o
        else:
            h.b_tr = cevirmen.al(h.b) or ""
            h.o_tr = (cevirmen.al(h.o[:320]) or "") if h.o else ""


def oncelikli_ceviri_listesi(olaylar, ozellikler, ozet_olay_sayisi: int):
    """Çevrilecek metinleri okuyucunun göreceği sıraya göre dizer: önce kritik/yüksek olayların başlıkları,
    sonra bunların özetleri, sonra orta olayların başlıkları, sonra üye haberlerin özetleri ve en son kalanlar."""
    metinler, ipuclari = [], []

    def ekle(h, ozet=False):
        if h.kaynak["dil"] == "tr":
            return
        m = h.o[:320] if ozet else h.b
        if m:
            metinler.append(m)
            ipuclari.append(h.kaynak["dil"])

    def uyeler(o):
        return sorted(o.uyeler, key=lambda x: (-x.kaynak["agirlik"], -x.sira))

    ust = [(o, oz) for o, oz in zip(olaylar, ozellikler) if oz["seviye"] in ("kritik", "yuksek")]
    orta = [(o, oz) for o, oz in zip(olaylar, ozellikler) if oz["seviye"] == "orta"]
    for o, oz in ust:
        ekle(oz["temsilci"])
    for o, oz in ust:
        ekle(oz["temsilci"], ozet=True)
    for o, oz in orta:
        ekle(oz["temsilci"])
    for o, oz in ust:
        for h in uyeler(o):
            ekle(h)
    for o, oz in orta:
        for h in uyeler(o):
            ekle(h)
    for o, oz in list(zip(olaylar, ozellikler))[:ozet_olay_sayisi]:
        for h in uyeler(o)[:8]:
            ekle(h, ozet=True)
    for o, oz in zip(olaylar, ozellikler):
        ekle(oz["temsilci"])
    for o in olaylar:
        for h in o.uyeler:
            ekle(h)
    return metinler, ipuclari


def seviye_ata(ozellikler: list[dict]) -> None:
    for sira, oz in enumerate(ozellikler):
        p = oz["puan"]
        ks = len(oz["kaynaklar"])
        if sira < 12 and p >= 36 and (ks >= 2 or oz["cid"] >= 3):
            oz["seviye"] = "kritik"
        elif sira < 60 and p >= 26:
            oz["seviye"] = "yuksek"
        elif p >= 17:
            oz["seviye"] = "orta"
        else:
            oz["seviye"] = "dusuk"


def anahtar_jetonlar(o: Olay, n: int = 8) -> list[str]:
    return [j for j, _ in sorted(o.toplam.items(), key=lambda x: -x[1]) if not j.startswith("#")][:n]


# ====================================================================== 3. SÜREKLİLİK & EĞİLİM
def suren_olaylar(olaylar, ozellikler, bugun: str):
    """Önceki günün olaylarıyla eşleştirerek 'yeni' / 'n. gün' bilgisini üretir."""
    onceki = None
    for dosya in sorted(GECMIS.glob("*.json"), reverse=True):
        if dosya.stem < bugun:
            onceki = json_oku(dosya, None)
            break
    kayit = []
    for o, oz in zip(olaylar[:400], ozellikler[:400]):
        js = set(anahtar_jetonlar(o))
        gun = 1
        if onceki:
            for e in onceki.get("olaylar", []):
                ej = set(e["j"])
                if js and ej and len(js & ej) / len(js | ej) >= 0.3:
                    gun = max(gun, e["gun"] + 1)
        oz["gun"] = gun
        kayit.append({"j": sorted(js), "gun": gun})
    json_yaz(GECMIS / f"{bugun}.json", {"olaylar": kayit})


def egilimler(ozellikler, haberler, bugun: str) -> dict:
    trend = json_oku(TREND, {}) or {}
    ulke = Counter()
    for oz in ozellikler:
        agirlik = math.log2(1 + oz["kapsam"])
        for iso, _ in oz["ulk"].most_common(3):
            ulke[iso] += agirlik
    # kavramlar: önemli olayların Türkçe başlıklarındaki sık kelimeler
    yuzey = defaultdict(Counter)
    kavram = Counter()
    ulke_jetonlari = set()
    for oz in ozellikler[:250]:
        gorulen = set()
        for h in [oz["temsilci"]]:
            for kelime in re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşüâî]{4,}", h.b_tr or h.b):
                kok_ = normal(kelime)[:5]
                if normal(kelime) in sz.DURAK or kok_ in gorulen:
                    continue
                gorulen.add(kok_)
                yuzey[kok_][kelime] += 1
                kavram[kok_] += math.log2(1 + oz["kapsam"])
    for iso, (ad, _) in sz.ULKELER.items():
        ulke_jetonlari.add(normal(ad)[:5])
    trend[bugun] = {"ulke": {k: round(v, 2) for k, v in ulke.most_common(80)},
                    "kavram": {k: round(v, 2) for k, v in kavram.most_common(150)}}
    gunler = sorted(trend)[-31:]
    trend = {g: trend[g] for g in gunler}
    json_yaz(TREND, trend)
    gecmis = [trend[g] for g in gunler if g < bugun][-7:]

    def ortalama(tur, anahtar):
        if not gecmis:
            return None
        return sum(g[tur].get(anahtar, 0) for g in gecmis) / len(gecmis)

    ulke_listesi = []
    for iso, v in ulke.most_common(40):
        ort = ortalama("ulke", iso)
        ulke_listesi.append({"iso": iso, "d": round(v, 1), "o": None if ort is None else round(ort, 1)})
    kavram_listesi = []
    for k, v in kavram.most_common(80):
        if k in ulke_jetonlari:
            continue
        ort = ortalama("kavram", k)
        en_yaygin = yuzey[k].most_common(1)[0][0]
        kavram_listesi.append({"k": en_yaygin, "d": round(v, 1),
                               "y": bool(gecmis) and (ort or 0) < v * 0.25})
        if len(kavram_listesi) >= 24:
            break
    return {"ulkeler": ulke_listesi, "kavramlar": kavram_listesi, "gecmis_gun": len(gecmis)}


# ====================================================================== 4. RAPOR
def rapor_verisi(meta, kaynaklar, kaynak_durum, haberler, olaylar, ozellikler, egilim, arsiv):
    kaynak_sira = {k["anahtar"]: i for i, k in enumerate(kaynaklar)}
    pencere_sayim = Counter(h.k for h in haberler)
    k_liste = []
    for k in kaynaklar:
        d = kaynak_durum.get(k["anahtar"], {})
        k_liste.append({"ad": k["ad"], "url": k["url"], "ulke": k["ulke"], "iso": k["iso"], "tur": k["tur"],
                        "grup": k["grup"], "yontem": d.get("yontem", "yok"), "cekilen": d.get("cekilen", 0),
                        "adet": pencere_sayim.get(k["anahtar"], 0), "hata": d.get("hata", "")})
    h_liste, h_sira = [], {}
    oz_sira = {id(o): i for i, o in enumerate(olaylar)}
    for o in olaylar:
        for h in o.uyeler:
            h_sira[h.id] = len(h_liste)
            kayit = {"k": kaynak_sira[h.k], "b": h.b_tr or h.b, "u": h.u, "t": int(h.t.timestamp() // 60)}
            if h.b_tr and h.b_tr != h.b:
                kayit["bo"] = h.b
            sinir = 420 if (len(o.uyeler) > 1 or oz_sira[id(o)] < 600) else 180
            if h.o_tr:
                kayit["o"] = h.o_tr[:sinir]
            elif h.o:
                kayit["o"] = h.o[:sinir]
                if h.b_tr and h.b_tr != h.b:
                    kayit["oz"] = 1  # özet özgün dilde
            h_liste.append(kayit)
    o_liste = []
    for o, oz in zip(olaylar, ozellikler):
        t = oz["temsilci"]
        uyeler = sorted(o.uyeler, key=lambda h: (-h.kaynak["agirlik"], h.t))
        gorsel = next((h.r for h in sorted(o.uyeler, key=lambda h: -h.kaynak["agirlik"]) if h.r), "") \
            if oz["seviye"] in ("kritik", "yuksek") else ""
        o_liste.append({
            "b": t.b_tr or t.b, "o": (t.o_tr or t.o)[:500], "h": [h_sira[h.id] for h in uyeler],
            "kat": oz["kat"], "kats": oz["kats"], "bol": oz["bolge"],
            "ulk": [iso for iso, _ in oz["ulk"].most_common(4)], "p": oz["puan"], "s": oz["seviye"],
            "ks": len(oz["kaynaklar"]), "cid": oz["cid"], "ky": oz["kayip"],
            "t1": int(oz["ilk"].timestamp() // 60), "t2": int(oz["son"].timestamp() // 60),
            "gun": oz.get("gun", 1), "tr": oz["tr"], "r": gorsel,
        })
    kullanilan_ulke = set()
    for o in o_liste:
        kullanilan_ulke.update(o["ulk"])
    kullanilan_ulke.update(k["iso"] for k in kaynaklar if k["iso"])
    return {
        "meta": meta,
        "kategoriler": [{"id": k, "ad": sz.KATEGORI_ADI[k]} for k, *_ in sz.KATEGORILER] + [{"id": "genel", "ad": "Genel"}],
        "bolgeler": [{"id": b, "ad": ad} for b, ad in sz.BOLGELER],
        "ulkeler": {iso: list(sz.ULKELER[iso]) for iso in kullanilan_ulke if iso in sz.ULKELER},
        "kaynaklar": k_liste, "haberler": h_liste, "olaylar": o_liste, "egilim": egilim, "arsiv": arsiv,
    }


def html_yaz(veri: dict, hedef, kok: str) -> None:
    import json
    sablon = (SABLON / "pano.html").read_text(encoding="utf-8")
    js = json.dumps(veri, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    cikti = sablon.replace("__KOK__", kok).replace("/*__VERI__*/{}", js)
    gecici = hedef.with_suffix(".tmp")
    gecici.write_text(cikti, encoding="utf-8")
    os.replace(gecici, hedef)


def arsiv_listesi(bugun: str, arsiv_gun: int, bugun_ozet: dict) -> list[dict]:
    sinir = (simdi() - timedelta(days=arsiv_gun)).strftime("%Y-%m-%d")
    ozetler = json_oku(VERI / "arsiv_ozet.json", {}) or {}
    ozetler[bugun] = bugun_ozet
    for dosya in ARSIV.glob("*.html"):
        if dosya.stem < sinir:
            dosya.unlink(missing_ok=True)
    for dosya in GECMIS.glob("*.json"):
        if dosya.stem < sinir:
            dosya.unlink(missing_ok=True)
    ozetler = {g: v for g, v in ozetler.items() if g >= sinir and ((ARSIV / f"{g}.html").exists() or g == bugun)}
    json_yaz(VERI / "arsiv_ozet.json", ozetler)
    return [dict(v, tarih=g) for g, v in sorted(ozetler.items(), reverse=True)]


# ====================================================================== ANA AKIŞ
AZAMI_TARAMA_DK = 90  # toplama + çeviri; Mac uykusundan dönen tarama bunu aşınca çeviriyi kısaltır


def calistir() -> int:
    baslangic = time.time()
    ayar = ayarlari_yukle()
    simdi_ = simdi()
    yerel_simdi = simdi_.astimezone(TR_SAAT)
    bugun = yerel_simdi.strftime("%Y-%m-%d")
    log(f"=== Dünya Gündemi taraması başladı ({tarih_yazi(yerel_simdi)} {yerel_simdi:%H:%M}) ===")

    kaynaklar = kaynaklari_oku()
    akislar = kesif.calistir("eksik")
    kaynak_dict = {k["anahtar"]: k for k in kaynaklar}

    # 1) toplama  (--toplama-yok: indirmeden, mevcut havuzla yalnızca raporu yeniden üret)
    if "--toplama-yok" in sys.argv:
        onceki_durum = json_oku(DURUM, {}) or {}
        toplanan = {a: ([], d) for a, d in onceki_durum.items()}
    else:
        toplanan = topla(kaynaklar, akislar, ayar["es_zamanli_indirme"])
    kaynak_durum = {a: d for a, (_, d) in toplanan.items()}
    calisan = sum(1 for d in kaynak_durum.values() if d["cekilen"] > 0)
    log(f"Toplama bitti: {calisan}/{len(kaynaklar)} kaynaktan veri alındı.")
    # Raporun tarih/saati: verinin toplandığı an. Tarama Mac uykusuna denk gelip uzarsa başlangıç saati yanıltır.
    # --toplama-yok son toplamanın saatini korur: çeviri sonrası yenilenen rapor daha taze haber içeriyor gibi görünmesin.
    simdi_ = simdi()
    if "--toplama-yok" in sys.argv:
        simdi_ = datetime.fromtimestamp(json_oku(TOPLAMA_ANI, simdi_.timestamp()), simdi_.tzinfo)
    else:
        json_yaz(TOPLAMA_ANI, simdi_.timestamp())
    yerel_simdi = simdi_.astimezone(TR_SAAT)
    bugun = yerel_simdi.strftime("%Y-%m-%d")
    havuz = json_oku(HAVUZ, {}) or {}
    yeni = havuzu_guncelle(havuz, toplanan, {}, ayar["havuz_saat"])
    json_yaz(HAVUZ, havuz)
    log(f"Havuz: {len(havuz)} haber ({yeni} yeni).")
    eski_durum = json_oku(DURUM, {}) or {}
    for a, d in kaynak_durum.items():
        onceki = eski_durum.get(a, {})
        d.setdefault("cekilen", 0)
        d["basarisiz_seri"] = 0 if d["cekilen"] else onceki.get("basarisiz_seri", 0) + 1
    json_yaz(DURUM, kaynak_durum)

    # 2) pencere
    sinir = simdi_ - timedelta(hours=ayar["pencere_saat"])
    haberler: list[Haber] = []
    for kimlik, v in havuz.items():
        t = _zaman(v)
        if t < sinir or v["k"] not in kaynak_dict:
            continue
        h = Haber()
        h.id, h.k, h.kaynak = kimlik, v["k"], kaynak_dict[v["k"]]
        h.b, h.o, h.u, h.t, h.r = v["b"], v["o"], v["u"], t, v.get("r", "")
        h.b_tr = h.o_tr = ""
        h.sira = t.timestamp()
        haberler.append(h)
    log(f"Son {ayar['pencere_saat']} saat: {len(haberler)} haber.")

    # 3) başlık çevirisi, 1. tur: önbellek + hızlı Google ucu (kümelemede Türkçe başlıklar da kullanılır)
    cevirmen = Cevirmen(ayar["ceviri"], ayar["ceviri_istek_siniri"], motor=ayar["ceviri_motoru"])
    mac_gelen = cevirmen.ice_aktar(VERI / "mac_ceviri.json.gz")  # bulutta: Mac'in Apple çevirileri
    if mac_gelen is not None:
        log(f"Mac'ten gelen çeviriler: {mac_gelen} yeni.")
    cevrilecek = [h for h in haberler if h.kaynak["dil"] != "tr"]
    cevrilecek.sort(key=lambda h: (-h.kaynak["agirlik"], -h.sira))
    cevirmen.cevir([h.b for h in cevrilecek], [h.kaynak["dil"] for h in cevrilecek], google=True)
    cevirileri_uygula(haberler, cevirmen)
    log(f"Başlık çevirisi (1. tur): önbellekte {sum(1 for h in cevrilecek if h.b_tr)}/{len(cevrilecek)}, "
        f"{cevirmen.cevrilen} yeni, {cevirmen.istek} Google isteği. {cevirmen.durdu}".rstrip())

    # 4) sınıflandırma + kümeleme + puanlama
    for h in haberler:
        analiz_et(h)
    vektorlestir(haberler)
    olaylar = kumele(haberler, ayar["kume_esigi"])
    def sirala(olaylar):
        ozellikler = [olay_ozellikleri(o, simdi_) for o in olaylar]
        sira = sorted(range(len(olaylar)), key=lambda i: -ozellikler[i]["puan"])
        return [olaylar[i] for i in sira], [ozellikler[i] for i in sira]

    olaylar, ozellikler = sirala(olaylar)
    birlesen = birlestir(olaylar, ozellikler)
    olaylar, ozellikler = sirala(olaylar)
    seviye_ata(ozellikler)
    log(f"Birleştirme: {birlesen} benzer olay birleştirildi.")
    log(f"Kümeleme: {len(olaylar)} olay; çok kaynaklı: {sum(1 for o in olaylar if len(o.uyeler) > 1)}.")

    # 5) rapor (çeviri sürerken okunabilsin diye önce bir kez yazılır, çeviriden sonra güncellenir)
    def rapor_yaz(asama: str) -> None:
        suren_olaylar(olaylar, ozellikler, bugun)
        egilim = egilimler(ozellikler, haberler, bugun)
        cevrili = sum(1 for h in haberler if h.b_tr)
        meta = {
            "tarih": bugun, "tarih_yazi": tarih_yazi(yerel_simdi), "saat": yerel_simdi.strftime("%H:%M"),
            "pencere": ayar["pencere_saat"], "kaynak_toplam": len(kaynaklar), "kaynak_calisan": calisan,
            "kaynak_haberli": len({h.k for h in haberler}), "haber": len(haberler), "olay": len(olaylar),
            "cok_kaynakli": sum(1 for o in olaylar if len(o.uyeler) > 1),
            "ceviri": {"etkin": ayar["ceviri"], "oran": round(100 * cevrili / max(1, len(haberler))),
                       "suruyor": asama == "on",
                       "not": " · ".join(x for x in (cevirmen.apple_not, cevirmen.durdu) if x)},
            "sure": 0, "surum": SURUM, "zaman": int(simdi_.timestamp() // 60),
        }
        seviye_sayim = Counter(oz["seviye"] for oz in ozellikler)
        meta["seviye"] = dict(seviye_sayim)
        bugun_ozet = {"yazi": tarih_yazi(yerel_simdi), "saat": meta["saat"],
                      "manset": (ozellikler[0]["temsilci"].b_tr or ozellikler[0]["temsilci"].b) if olaylar else "",
                      "olay": len(olaylar), "haber": len(haberler), "kritik": seviye_sayim.get("kritik", 0)}
        arsiv = arsiv_listesi(bugun, ayar["arsiv_gun"], bugun_ozet)
        meta["sure"] = round(time.time() - baslangic)
        veri = rapor_verisi(meta, kaynaklar, kaynak_durum, haberler, olaylar, ozellikler, egilim, arsiv)
        html_yaz(veri, ARSIV / f"{bugun}.html", "../")
        html_yaz(veri, RAPOR / "index.html", "")
        try:  # telefon uygulaması: hafif sürüm + (ayarlıysa) yayın
            mobil.mobil_yaz(veri)
            if ayar.get("yayin_depo"):
                mobil.yayinla(ayar["yayin_depo"], f"{bugun} {meta['saat']}")
        except Exception as e:
            log("Mobil sürüm hatası:", e)
        log(f"Rapor yazıldı{' (ön sürüm, çeviri sürüyor)' if asama == 'on' else ''}: rapor/index.html "
            f"({meta['sure']} sn). Kritik: {seviye_sayim.get('kritik', 0)}, yüksek: {seviye_sayim.get('yuksek', 0)}, "
            f"Türkçe başlık: %{meta['ceviri']['oran']}.")

    # 6) çeviri, 2. tur: önem sırasıyla (Google sınırdaysa cihaz üstü Apple Çeviri ya da model, süre bütçesiyle)
    metinler, ipuclari = oncelikli_ceviri_listesi(olaylar, ozellikler, ayar["ozet_cevirisi_olay_sayisi"])
    sure_dk = ayar["ceviri_sure_dk"]
    if "--ceviri-sure" in sys.argv:
        try:
            sure_dk = float(sys.argv[sys.argv.index("--ceviri-sure") + 1])
        except (IndexError, ValueError):
            pass
    # Bir tarama en fazla AZAMI_TARAMA_DK sürsün: uykudan uzamış bir tarama çeviriye takılıp sonrakileri bekletmesin.
    apple_sure = min(max(0.0, sure_dk) * 60, max(0.0, baslangic + AZAMI_TARAMA_DK * 60 - time.time()))
    if apple_sure < max(0.0, sure_dk) * 60:
        log(f"Tarama uzun sürdü ({round((time.time() - baslangic) / 60)} dk); çeviri süresi "
            f"{round(apple_sure / 60)} dk ile sınırlandı.")
    eksik = sum(1 for m in set(metinler) if cevirmen.al(m) is None)
    if ayar["ceviri"] and eksik and apple_sure > 0:
        rapor_yaz("on")
    cevirmen.cevir(metinler, ipuclari, google=True, apple_sure=apple_sure)
    cevirileri_uygula(haberler, cevirmen)
    cevirmen.kaydet()
    log(f"Toplam çeviri: {cevirmen.cevrilen} yeni (cihaz üstü: {cevirmen.apple_cevrilen}), "
        f"{cevirmen.istek} Google isteği; sonraki taramaya kalan: {cevirmen.apple_kalan}. "
        f"{cevirmen.apple_not} {cevirmen.durdu}".rstrip())

    # 7) son rapor
    rapor_yaz("son")
    if ayar["ceviri"]:
        bekleyen_yaz(metinler, ipuclari, cevirmen)
    return 0


def bekleyen_yaz(metinler, ipuclari, cevirmen, azami: int = 6000) -> None:
    """Hâlâ çevrilmemiş metinleri önem sırasıyla mobil/bekleyen.json'a yazar. Site ile yayınlanır;
    Mac'teki çeviri yardımcısı (motor/mac_ceviri.py) bunları Apple Çeviri ile çevirip buluta geri gönderir."""
    liste, gorulen = [], set()
    for m, d in zip(metinler, ipuclari):
        m = (m or "").replace("\n", " ").strip()
        if not m or m in gorulen or cevirmen._anahtar(m) in cevirmen.onbellek:
            continue
        gorulen.add(m)
        liste.append({"m": m, "d": d})
        if len(liste) >= azami:
            break
    mobil.MOBIL.mkdir(exist_ok=True)
    json_yaz(mobil.MOBIL / "bekleyen.json", {"zaman": int(time.time()), "metinler": liste})
    log(f"Çeviri bekleyen metin: {len(liste)} (Mac yardımcısı için yayınlanır).")


def main() -> int:
    global TELAFI
    kilit = VERI / ".calisiyor"
    if kilit.exists():
        try:
            pid = int(kilit.read_text().strip())
            os.kill(pid, 0)
            if time.time() - kilit.stat().st_mtime < 7200:
                log("Başka bir tarama zaten çalışıyor; çıkılıyor.")
                return 0
        except (ValueError, ProcessLookupError, PermissionError, OSError):
            pass
    kilit.write_text(str(os.getpid()))
    try:
        son_baslangic = VERI / "son_baslangic"
        if "--otomatik" in sys.argv:  # zamanlanmış çalışma: son tarama 150 dakikadan yeniyse atla
            try:
                son = float(son_baslangic.read_text().strip())
            except (OSError, ValueError):
                rapor = RAPOR / "index.html"
                son = rapor.stat().st_mtime if rapor.exists() else 0
            if time.time() - son < 150 * 60:
                log("Rapor zaten güncel; bu zamanlanmış tarama atlandı.")
                return 0
        bas = time.time()
        son_baslangic.write_text(str(bas))
        kayit_dosyasi = KOK / "kayit" / "calisma.log"
        if kayit_dosyasi.exists() and kayit_dosyasi.stat().st_size > 2_000_000:
            os.replace(kayit_dosyasi, kayit_dosyasi.with_name("calisma.eski.log"))
        sonuc = calistir()
        # Tarama Mac uykusuna denk gelip saatlerce uzadıysa, bu arada gelen zamanlanmış taramalar kaçmıştır
        # (launchd, iş sürerken yenisini başlatmaz). Hemen taze bir tarama yap; zincir tek halkayla sınırlı.
        if "--otomatik" in sys.argv and time.time() - bas > 150 * 60 and not os.environ.get("DG_TELAFI"):
            log("Tarama Mac uykusu yüzünden uzadı; kaçan tarama hemen yapılıyor.")
            TELAFI = True
        return sonuc
    except Exception:
        log("HATA:\n" + traceback.format_exc())
        return 1
    finally:
        kilit.unlink(missing_ok=True)


TELAFI = False

if __name__ == "__main__":
    kod = main()
    if TELAFI:
        os.environ["DG_TELAFI"] = "1"
        os.execv(sys.executable, [sys.executable] + sys.argv)
    sys.exit(kod)
