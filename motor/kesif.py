# -*- coding: utf-8 -*-
"""Kaynakların RSS/Atom akışlarını bulur ve kaynaklar/akislar.json dosyasına yazar.

Sıra: (1) bilinen akış adresleri  (2) sitenin ana sayfasında bildirdiği akışlar
      (3) yaygın akış yolları      (4) Google Haberler 'site:' araması (son çare)

Kullanım:
  python3 kesif.py               # yalnızca henüz keşfedilmemiş kaynaklar
  python3 kesif.py --basarisiz   # Google Haberler'e düşen veya bulunamayanları yeniden dene
  python3 kesif.py --hepsi       # tüm kaynakları baştan keşfet
"""
from __future__ import annotations

import re
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta

from ortak import (KAYNAK_DIZIN, IndirmeHatasi, akis_ayristir, coz, indir, json_oku, json_yaz,
                   kaynaklari_oku, log, simdi)
from sozluk import gn_edisyon

AKIS_DOSYASI = KAYNAK_DIZIN / "akislar.json"

# Elle doğrulanmış / bilinen akış adresleri (kaynak anahtarı -> akışlar). Çalışmayanlar otomatik elenir.
BILINEN = {
    "aa.com.tr": ["https://www.aa.com.tr/tr/rss/default?cat=guncel", "https://www.aa.com.tr/tr/rss/default?cat=dunya"],
    "tass.com": ["https://tass.com/rss/v2.xml"],
    "english.kyodonews.net": ["https://english.kyodonews.net/rss/all.xml"],
    "en.yna.co.kr": ["https://en.yna.co.kr/RSS/news.xml"],
    "ansa.it": ["https://www.ansa.it/english/news/english_nr_rss.xml", "https://www.ansa.it/sito/ansait_rss.xml"],
    "bloomberg.com": ["https://feeds.bloomberg.com/markets/news.rss", "https://feeds.bloomberg.com/politics/news.rss"],
    "ipsnews.net": ["https://www.ipsnews.net/feed/"],
    "english.news.cn": ["https://english.news.cn/rss/worldrss.xml"],
    "bbc.com/news": ["https://feeds.bbci.co.uk/news/world/rss.xml", "https://feeds.bbci.co.uk/news/business/rss.xml"],
    "edition.cnn.com": ["http://rss.cnn.com/rss/edition_world.rss"],
    "aljazeera.com": ["https://www.aljazeera.com/xml/rss/all.xml"],
    "dw.com": ["https://rss.dw.com/rdf/rss-en-all"],
    "france24.com": ["https://www.france24.com/en/rss"],
    "euronews.com": ["https://www.euronews.com/rss?format=mrss&level=theme&name=news"],
    "trtworld.com": ["https://www.trtworld.com/feed/rss", "https://www.trtworld.com/rss"],
    "cgtn.com": ["https://www.cgtn.com/subscribe/rss/section/world.xml"],
    "africanews.com": ["https://www.africanews.com/feed/rss"],
    "rfi.fr": ["https://www.rfi.fr/en/rss", "https://www.rfi.fr/fr/rss"],
    "rfa.org": ["https://www.rfa.org/english/RSS"],
    "english.alarabiya.net": ["https://english.alarabiya.net/feed/rss2/en.xml"],
    "rt.com": ["https://www.rt.com/rss/news/"],
    "presstv.ir": ["https://www.presstv.ir/rss.xml"],
    "theguardian.com": ["https://www.theguardian.com/world/rss", "https://www.theguardian.com/business/rss"],
    "ft.com": ["https://www.ft.com/world?format=rss"],
    "economist.com": ["https://www.economist.com/international/rss.xml", "https://www.economist.com/finance-and-economics/rss.xml"],
    "nytimes.com": ["https://rss.nytimes.com/services/xml/rss/nyt/World.xml"],
    "washingtonpost.com": ["https://feeds.washingtonpost.com/rss/world"],
    "wsj.com": ["https://feeds.content.dowjones.io/public/rss/RSSWorldNews", "https://feeds.a.dj.com/rss/RSSWorldNews.xml"],
    "politico.com": ["https://rss.politico.com/politics-news.xml"],
    "axios.com": ["https://api.axios.com/feed/"],
    "semafor.com": ["https://www.semafor.com/rss.xml"],
    "asia.nikkei.com": ["https://asia.nikkei.com/rss/feed/nar"],
    "scmp.com": ["https://www.scmp.com/rss/91/feed", "https://www.scmp.com/rss/4/feed"],
    "businessinsider.com": ["https://feeds.businessinsider.com/custom/all"],
    "foreignpolicy.com": ["https://foreignpolicy.com/feed/"],
    "foreignaffairs.com": ["https://www.foreignaffairs.com/rss.xml"],
    "theconversation.com": ["https://theconversation.com/global/articles.atom"],
    "restofworld.org": ["https://restofworld.org/feed/latest"],
    "allafrica.com": ["https://allafrica.com/tools/headlines/rdf/latest/headlines.rdf"],
    "jeuneafrique.com": ["https://www.jeuneafrique.com/feed/"],
    "theafricareport.com": ["https://www.theafricareport.com/feed/"],
    "thenewhumanitarian.org": ["https://www.thenewhumanitarian.org/rss/all.xml"],
    "middleeasteye.net": ["https://www.middleeasteye.net/rss"],
    "al-monitor.com": ["https://www.al-monitor.com/rss"],
    "newarab.com": ["https://www.newarab.com/rss"],
    "thenationalnews.com": ["https://www.thenationalnews.com/arc/outboundfeeds/rss/?outputType=xml"],
    "arabnews.com": ["https://www.arabnews.com/rss.xml"],
    "aawsat.com": ["https://english.aawsat.com/feed"],
    "politico.eu": ["https://www.politico.eu/feed/"],
    "euractiv.com": ["https://www.euractiv.com/feed/"],
    "balkaninsight.com": ["https://balkaninsight.com/feed/"],
    "eurasianet.org": ["https://eurasianet.org/rss.xml"],
    "kyivindependent.com": ["https://kyivindependent.com/rss/"],
    "thediplomat.com": ["https://thediplomat.com/feed/"],
    "asiatimes.com": ["https://asiatimes.com/feed/"],
    "eastasiaforum.org": ["https://eastasiaforum.org/feed/"],
    "rnz.co.nz/international/pacific-news": ["https://www.rnz.co.nz/rss/pacific.xml"],
    "insightcrime.org": ["https://insightcrime.org/feed/"],
    "infobae.com": ["https://www.infobae.com/arc/outboundfeeds/rss/"],
    "elpais.com/america": ["https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/america/portada"],
    "es.mongabay.com": ["https://es.mongabay.com/feed/"],
    "americasquarterly.org": ["https://www.americasquarterly.org/feed/"],
    "icij.org": ["https://www.icij.org/feed/"],
    "bellingcat.com": ["https://www.bellingcat.com/feed/"],
    "propublica.org": ["https://feeds.propublica.org/propublica/main"],
    "theintercept.com": ["https://theintercept.com/feed/?rss"],
    "404media.co": ["https://www.404media.co/rss/"],
    "fullfact.org": ["https://fullfact.org/feed/"],
    "defensenews.com": ["https://www.defensenews.com/arc/outboundfeeds/rss/?outputType=xml"],
    "breakingdefense.com": ["https://breakingdefense.com/feed/"],
    "twz.com": ["https://www.twz.com/feed"],
    "navalnews.com": ["https://www.navalnews.com/feed/"],
    "oilprice.com": ["https://oilprice.com/rss/main"],
    "mining.com": ["https://www.mining.com/feed/"],
}

YOLLAR = ["feed/", "rss", "rss.xml", "feed.xml", "index.xml", "atom.xml", "rss/", "feeds/posts/default",
          "arc/outboundfeeds/rss/?outputType=xml", "?feed=rss2", "rss/home.xml", "export/rss2/archives.xml"]

_gn_kilit = threading.Lock()
_gn_son = [0.0]


def gn_url(kaynak: dict) -> str:
    p = urllib.parse.urlsplit(kaynak["url"])
    alan = p.netloc.lower().removeprefix("www.")
    yol = p.path.strip("/")
    sorgu = f"site:{alan}" + (f"/{yol}" if yol and "/" not in yol and len(yol) < 20 else "")
    hl, gl, ceid = gn_edisyon(kaynak.get("dil", "en"), kaynak.get("iso", ""))
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": sorgu + " when:1d", "hl": hl, "gl": gl, "ceid": ceid})


def gn_indir(url: str, zaman_asimi: float = 20):
    """Google Haberler isteklerini sıraya koyar (saniyede en çok ~1 istek)."""
    with _gn_kilit:
        bekle = 1.1 - (time.time() - _gn_son[0])
        if bekle > 0:
            time.sleep(bekle)
        try:
            return indir(url, zaman_asimi)
        finally:
            _gn_son[0] = time.time()


def dogrula(url: str, zaman_asimi: float = 15):
    """Akışı indirip geçerliliğini sınar: (geçerli_mi, girdi_sayısı, en_yeni_tarih, not)."""
    try:
        _, _, veri, _ = indir(url, zaman_asimi)
    except IndirmeHatasi as e:
        return False, 0, None, str(e)
    girdiler = akis_ayristir(veri)
    if len(girdiler) < 2:
        return False, len(girdiler), None, "akış değil / boş"
    tarihler = [g["tarih"] for g in girdiler if g["tarih"]]
    en_yeni = max(tarihler) if tarihler else None
    if en_yeni and en_yeni < simdi() - timedelta(days=14):
        return False, len(girdiler), en_yeni, "akış eski (14 günden fazla)"
    return True, len(girdiler), en_yeni, ""


_ALT_LINK = re.compile(r"<link\b[^>]*>", re.I)


def _sayfa_akislari(html_metin: str, taban: str) -> list[str]:
    bulunan = []
    for etiket in _ALT_LINK.findall(html_metin):
        if not re.search(r"""rel=["']?alternate""", etiket, re.I):
            continue
        if not re.search(r"""type=["']?application/(?:rss|atom)\+xml""", etiket, re.I):
            continue
        m = re.search(r"""href=["']([^"']+)["']""", etiket, re.I)
        if not m:
            continue
        u = urllib.parse.urljoin(taban, m.group(1).replace("&amp;", "&"))
        if re.search(r"comment|/wp-json/|oembed", u, re.I) or u in bulunan:
            continue
        bulunan.append(u)
    return bulunan


def kesfet(kaynak: dict) -> dict:
    anahtar = kaynak["anahtar"]
    notlar = []

    def sonuc(akislar, yontem, not_=""):
        return {"ad": kaynak["ad"], "akislar": akislar, "yontem": yontem, "not": not_,
                "tarih": simdi().strftime("%Y-%m-%d")}

    # 1) bilinen adresler
    gecerli = []
    for u in BILINEN.get(anahtar, []):
        ok, n, _, hata = dogrula(u)
        if ok:
            gecerli.append(u)
        else:
            notlar.append(f"bilinen akış: {hata}")
    if gecerli:
        return sonuc(gecerli, "bilinen")

    # 2) ana sayfadaki <link rel="alternate">
    erisilebilir = True
    try:
        _, son_url, veri, tur = indir(kaynak["url"], 15)
        if akis_ayristir(veri):  # adres zaten bir akış
            return sonuc([son_url], "sayfa")
        adaylar = _sayfa_akislari(coz(veri, tur)[:400_000], son_url)
        en_iyi = None
        for u in adaylar[:5]:
            ok, n, en_yeni, hata = dogrula(u)
            if ok:
                puan = n + (100 if en_yeni and en_yeni > simdi() - timedelta(days=2) else 0)
                if not en_iyi or puan > en_iyi[0]:
                    en_iyi = (puan, u)
        if en_iyi:
            return sonuc([en_iyi[1]], "sayfa")
        if adaylar:
            notlar.append("sayfadaki akışlar geçersiz")
    except IndirmeHatasi as e:
        notlar.append(f"ana sayfa: {e}")
        erisilebilir = not re.search(r"HTTP 40[13]|Bağlantı|getaddrinfo|timed out|Timeout", str(e))

    # 3) yaygın yollar
    if erisilebilir:
        p = urllib.parse.urlsplit(kaynak["url"])
        tabanlar = [f"{p.scheme}://{p.netloc}/"]
        if p.path.strip("/"):
            tabanlar.insert(0, f"{p.scheme}://{p.netloc}/{p.path.strip('/')}/")
        for taban in tabanlar:
            for yol in YOLLAR:
                ok, n, _, _ = dogrula(taban + yol, 10)
                if ok:
                    return sonuc([taban + yol], "yol")

    # 4) Google Haberler
    gu = gn_url(kaynak)
    try:
        _, _, veri, _ = gn_indir(gu)
        n = len(akis_ayristir(veri))
        if n > 0:
            return sonuc([gu], "gn", "; ".join(notlar))
        notlar.append("Google Haberler'de son 24 saatte haber yok")
        return sonuc([gu], "gn-bos", "; ".join(notlar))
    except IndirmeHatasi as e:
        notlar.append(f"Google Haberler: {e}")
    return sonuc([], "yok", "; ".join(notlar))


def calistir(kip: str = "eksik", es_zamanli: int = 24) -> dict:
    kaynaklar = kaynaklari_oku()
    kayit = json_oku(AKIS_DOSYASI, {}) or {}
    if kip == "hepsi":
        hedef = kaynaklar
    elif kip == "basarisiz":
        hedef = [k for k in kaynaklar if kayit.get(k["anahtar"], {}).get("yontem") in (None, "gn", "gn-bos", "yok")]
    else:
        hedef = [k for k in kaynaklar if k["anahtar"] not in kayit]
    if not hedef:
        log("Keşfedilecek yeni kaynak yok.")
        return kayit
    log(f"{len(hedef)} kaynak için akış keşfi başlıyor…")
    bitti = 0
    with ThreadPoolExecutor(es_zamanli) as havuz:
        isler = {havuz.submit(kesfet, k): k for k in hedef}
        for is_ in as_completed(isler):
            k = isler[is_]
            try:
                kayit[k["anahtar"]] = is_.result()
            except Exception as e:  # beklenmeyen hata keşfi durdurmasın
                kayit[k["anahtar"]] = {"ad": k["ad"], "akislar": [], "yontem": "yok", "not": f"hata: {e}",
                                       "tarih": simdi().strftime("%Y-%m-%d")}
            bitti += 1
            if bitti % 25 == 0:
                log(f"  {bitti}/{len(hedef)} tamam")
    json_yaz(AKIS_DOSYASI, kayit, girintili=True)
    from collections import Counter
    ozet = Counter(v["yontem"] for v in kayit.values())
    log("Keşif tamam:", dict(ozet))
    return kayit


if __name__ == "__main__":
    kip = "hepsi" if "--hepsi" in sys.argv else "basarisiz" if "--basarisiz" in sys.argv else "eksik"
    calistir(kip)
