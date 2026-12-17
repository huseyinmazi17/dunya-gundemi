# -*- coding: utf-8 -*-
"""Telefon uygulaması (ana ekrana eklenen web uygulaması).

Her raporla birlikte mobil/ klasörüne hafif bir sürüm yazar:
  mobil/index.html, sw.js, manifest.webmanifest, simgeler  ← sablon/mobil/ içinden kopyalanır
  mobil/veri.json                                          ← önemli olaylar ve haberleri (masaüstü raporunun özeti)
ayarlar.json içinde "yayin_depo" doluysa (ör. https://github.com/kullanici/dunya-gundemi.git) mobil/ klasörünü
o deponun gh-pages dalına gönderir; GitHub Pages telefona https://kullanici.github.io/dunya-gundemi/ adresinden sunar.

Elle kullanım:
  python3 motor/mobil.py --yayinla          → mevcut mobil/ klasörünü yayınlar
  python3 motor/mobil.py --yayinla --ilk    → ilk yayın: git kullanıcı adı ve erişim anahtarını sorar
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ortak import KOK, SABLON, VERI, json_oku, log  # noqa: E402

MOBIL = KOK / "mobil"
MOBIL_SABLON = SABLON / "mobil"
YAYIN_GIT = VERI / "yayin_git"
AYAR_DOSYASI = KOK / "ayarlar.json"

AZAMI_OLAY = 1500          # önemli (orta ve üstü) olaylardan en fazla
EK_DUSUK = 300             # ayrıca: çok kaynaklı ya da Türkiye ile ilgili düşük öncelikli olaylar
HABER_UST = 14             # kritik/yüksek olay başına gösterilecek haber
HABER_DIGER = 6            # diğer olaylarda
OZETLI_OLAY = 150          # haber özetleri yalnız ilk bu kadar olayda taşınır (boyut için)


def mobil_verisi(veri: dict) -> dict:
    O, H, K = veri["olaylar"], veri["haberler"], veri["kaynaklar"]
    onemli = [i for i, o in enumerate(O) if o["s"] != "dusuk"][:AZAMI_OLAY]
    ek = [i for i, o in enumerate(O) if o["s"] == "dusuk" and (o["ks"] >= 2 or o["tr"])][:EK_DUSUK]
    secilen = sorted(set(onemli) | set(ek))  # O puana göre sıralı; sıra korunur

    k_yeni, k_liste = {}, []
    h_liste = []
    o_liste = []
    for sira, i in enumerate(secilen):
        o = O[i]
        ust = o["s"] in ("kritik", "yuksek")
        hs = []
        for hi in o["h"][:HABER_UST if ust else HABER_DIGER]:
            h = H[hi]
            if h["k"] not in k_yeni:
                k = K[h["k"]]
                k_yeni[h["k"]] = len(k_liste)
                k_liste.append([k["ad"], k["iso"] or ""])
            kayit = {"k": k_yeni[h["k"]], "b": h["b"], "u": h["u"], "t": h["t"]}
            if h.get("bo"):
                kayit["bo"] = h["bo"]
            if h.get("o") and (ust or sira < OZETLI_OLAY):
                kayit["o"] = h["o"][:300]
            hs.append(len(h_liste))
            h_liste.append(kayit)
        o_liste.append({
            "b": o["b"], "o": o["o"][:500 if ust else 280], "h": hs, "n": len(o["h"]),
            "kat": o["kat"], "bol": o["bol"], "ulk": o["ulk"][:3], "s": o["s"], "ks": o["ks"],
            "t1": o["t1"], "t2": o["t2"], "gun": o["gun"], "tr": o["tr"], "r": o["r"], "ky": o["ky"],
        })

    ulke_say = Counter()
    for o in o_liste:
        if o["s"] != "dusuk":
            ulke_say.update(o["ulk"])
    kullanilan = {iso for o in o_liste for iso in o["ulk"]} | {k[1] for k in k_liste if k[1]}
    m = veri["meta"]
    return {
        "meta": {k: m.get(k) for k in ("tarih", "tarih_yazi", "saat", "zaman", "haber", "olay", "kaynak_toplam",
                                       "kaynak_calisan", "seviye", "cok_kaynakli")} |
                {"ceviri_oran": (m.get("ceviri") or {}).get("oran", 0),
                 "gecmis_var": bool((veri.get("egilim") or {}).get("gecmis_gun"))},
        "kategoriler": veri["kategoriler"], "bolgeler": veri["bolgeler"],
        "ulkeler": {iso: v for iso, v in veri["ulkeler"].items() if iso in kullanilan},
        "kaynaklar": k_liste, "haberler": h_liste, "olaylar": o_liste,
        "gundem_ulkeler": [[iso, n] for iso, n in ulke_say.most_common(16) if iso in veri["ulkeler"]],
    }


def _sablon_surumu() -> str:
    h = hashlib.sha1()
    for dosya in sorted(MOBIL_SABLON.iterdir()):
        if dosya.is_file():
            h.update(dosya.name.encode())
            h.update(dosya.read_bytes())
    return h.hexdigest()[:10]


def mobil_yaz(veri: dict) -> None:
    """Mobil uygulama dosyalarını mobil/ klasörüne yazar."""
    if not MOBIL_SABLON.exists():
        log("Telefon uygulaması şablonu bulunamadı:", MOBIL_SABLON)
        return
    MOBIL.mkdir(exist_ok=True)
    surum = _sablon_surumu()
    for dosya in MOBIL_SABLON.iterdir():
        if not dosya.is_file() or dosya.name.startswith("."):
            continue
        if dosya.suffix in (".html", ".js", ".webmanifest"):
            metin = dosya.read_text(encoding="utf-8").replace("__SURUM__", surum)
            (MOBIL / dosya.name).write_text(metin, encoding="utf-8")
        else:
            shutil.copyfile(dosya, MOBIL / dosya.name)
    (MOBIL / ".nojekyll").write_text("", encoding="utf-8")
    (MOBIL / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    mv = mobil_verisi(veri)
    gecici = MOBIL / "veri.json.tmp"
    gecici.write_text(json.dumps(mv, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(gecici, MOBIL / "veri.json")
    log(f"Mobil sürüm yazıldı: {len(mv['olaylar'])} olay, {len(mv['haberler'])} haber, "
        f"{(MOBIL / 'veri.json').stat().st_size // 1024} KB.")


# ---------------------------------------------------------------- yayın (GitHub Pages)
def _git(*args, etkilesimli=False, zaman=180):
    ortam = dict(os.environ)
    if not etkilesimli:
        ortam["GIT_TERMINAL_PROMPT"] = "0"  # arka planda parola sormasın, hata versin
    ortam.setdefault("GIT_AUTHOR_NAME", "Dunya Gundemi")
    ortam.setdefault("GIT_AUTHOR_EMAIL", "dunya-gundemi@localhost")
    ortam.setdefault("GIT_COMMITTER_NAME", "Dunya Gundemi")
    ortam.setdefault("GIT_COMMITTER_EMAIL", "dunya-gundemi@localhost")
    return subprocess.run(["/usr/bin/git", "-C", str(YAYIN_GIT), *args], env=ortam, timeout=zaman,
                          capture_output=not etkilesimli, text=True)


def yayinla(depo: str, etiket: str = "", etkilesimli: bool = False) -> bool:
    """mobil/ klasörünü depo adresinin gh-pages dalına tek bir commit olarak gönderir (geçmiş birikmez)."""
    if not depo or not (MOBIL / "index.html").exists():
        return False
    try:
        if not (YAYIN_GIT / ".git").exists():
            YAYIN_GIT.mkdir(parents=True, exist_ok=True)
            _git("init", "-q")
        _git("remote", "remove", "origin")
        _git("remote", "add", "origin", depo)
        # çalışma kopyasını mobil/ ile birebir eşitle
        for oge in YAYIN_GIT.iterdir():
            if oge.name == ".git":
                continue
            shutil.rmtree(oge) if oge.is_dir() else oge.unlink()
        for oge in MOBIL.iterdir():
            if oge.is_file() and not oge.name.endswith(".tmp"):
                shutil.copyfile(oge, YAYIN_GIT / oge.name)
        _git("checkout", "-q", "--orphan", "yayin-gecici")
        _git("add", "-A")
        r = _git("commit", "-q", "-m", f"Dünya Gündemi {etiket}".strip())
        if r.returncode != 0 and "nothing to commit" not in ((r.stdout or "") + (r.stderr or "")):
            log("Yayın: commit oluşturulamadı:", (r.stderr or r.stdout or "")[-300:])
            return False
        _git("branch", "-D", "gh-pages")
        _git("branch", "-m", "gh-pages")
        r = _git("push", "-f", "-q", "origin", "gh-pages", etkilesimli=etkilesimli, zaman=300)
        if r.returncode != 0:
            log("Yayın başarısız (telefon uygulaması güncellenemedi):",
                ((r.stderr or "") if not etkilesimli else "").strip()[-300:])
            return False
        _git("gc", "-q", "--prune=now", zaman=120)
        log("Telefon uygulaması yayınlandı:", sayfa_adresi(depo))
        return True
    except Exception as e:  # yayın sorunu raporu bozmasın
        log("Yayın hatası:", e)
        return False


def sayfa_adresi(depo: str) -> str:
    import re
    m = re.match(r"https://(?:[^@/]+@)?github\.com/([^/]+)/([^/.]+)(?:\.git)?/?$", depo or "")
    if not m:
        return depo
    kullanici, ad = m.group(1), m.group(2)
    if ad.lower() == f"{kullanici.lower()}.github.io":
        return f"https://{kullanici.lower()}.github.io/"
    return f"https://{kullanici.lower()}.github.io/{ad}/"


def rapordan_uret() -> bool:
    """Mevcut rapor/index.html içindeki veriden mobil sürümü yeniden üretir (tarama beklemeden)."""
    import re
    rapor = KOK / "rapor" / "index.html"
    if not rapor.exists():
        return False
    m = re.search(r'<script type="application/json" id="veri">(.*?)</script>', rapor.read_text(encoding="utf-8"), re.S)
    if not m:
        return False
    mobil_yaz(json.loads(m.group(1)))
    return True


if __name__ == "__main__":
    if "--uret" in sys.argv:
        print("Mobil sürüm üretildi." if rapordan_uret() else "Rapor bulunamadı; önce bir tarama çalıştırın.")
    if "--yayinla" in sys.argv:
        ayar = json_oku(AYAR_DOSYASI, {}) or {}
        depo = ayar.get("yayin_depo", "")
        if not depo:
            print("ayarlar.json içinde yayin_depo boş. Önce telefon_kur.sh çalıştırın.")
            sys.exit(1)
        ok = yayinla(depo, "elle", etkilesimli="--ilk" in sys.argv)
        print(("Yayınlandı: " + sayfa_adresi(depo)) if ok else "Yayın başarısız; ayrıntı için kayit/calisma.log")
        sys.exit(0 if ok else 1)
