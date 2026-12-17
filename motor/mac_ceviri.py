# -*- coding: utf-8 -*-
"""DÜNYA GÜNDEMİ — Mac çeviri yardımcısı.

Bulut taraması (GitHub Actions) Google'ın ücretsiz çeviri ucu sınıra takıldığında başlıkları çeviremez.
Bu yardımcı Mac uyanıkken (launchd: com.dunyagundemi.ceviri, saatte bir) çalışır:

1. Bulutun yayınladığı bekleyen.json'u indirir: hâlâ çevrilmemiş metinler, önem sırasıyla.
2. Bunları macOS'un cihaz üstü Apple Çeviri modelleriyle, süre bütçesi içinde çevirir
   (çeviriler veri/ceviri_onbellek.json'da da saklanır; aynı metin bir daha çevrilmez).
3. Bekleyen listesinde olup Mac'te çevirisi bulunan her şeyi mac.json.gz olarak depodaki "ceviri"
   dalına tek commit halinde gönderir. Bulut bir sonraki taramada bunları önbelleğine ekler.
4. En az 100 yeni çeviri gönderdiyse ve son bulut taraması 50 dakikadan eskiyse bulut taramasını hemen
   başlatır; böylece çeviriler telefona dakikalar içinde gelir (saatte en fazla bir ek tarama).

Kullanım:  python3 motor/mac_ceviri.py [--sure DAKIKA] [--gonderme]
"""
from __future__ import annotations

import gzip
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ceviri import Cevirmen  # noqa: E402
from ortak import KOK, UA, VERI, _SSL, json_oku, log  # noqa: E402

AYAR_DOSYASI = KOK / "ayarlar.json"
VARSAYILAN = {
    "bulut_adres": "https://huseyinmazi17.github.io/dunya-gundemi/",
    "bulut_depo": "https://huseyinmazi17@github.com/huseyinmazi17/dunya-gundemi.git",
    "mac_ceviri_dk": 15,          # bir çalışmada Apple çevirisine ayrılan en fazla süre
    "mac_ceviri_pil_alt": 25,     # pilde ve şarj bundan düşükse çalışma
}
CEVIRI_GIT = VERI / "ceviri_git"
KILIT = VERI / ".ceviri_calisiyor"
SON_GONDERIM = VERI / "mac_ceviri_son.json"   # son gönderilen çevirilerin anahtarları
TETIK_ESIGI = 100        # bu kadar yeni çeviri gönderilince bulut taraması hemen başlatılır
TETIK_ARALIK_DK = 50     # son bulut taraması bundan yeniyse başlatılmaz


def ayarlar() -> dict:
    ayar = dict(VARSAYILAN)
    ayar.update({k: v for k, v in (json_oku(AYAR_DOSYASI, {}) or {}).items() if k in VARSAYILAN})
    return ayar


def pil_durumu():
    """(pilde_mi, yüzde) — okunamazsa (False, 100)."""
    try:
        cikti = subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return False, 100
    yuzde = re.search(r"(\d+)%", cikti)
    return "Battery Power" in cikti, int(yuzde.group(1)) if yuzde else 100


def tam_uyanik() -> bool:
    """Mac gerçekten açık mı? Kapak kapalıyken yapılan kısa bakım uyanmalarında (DarkWake) ekran
    yeteneği ("Graphics") yoktur; o zaman çalışılmaz. Bilgi alınamazsa çalışmaya izin verilir."""
    try:
        r = subprocess.run(["/usr/bin/pmset", "-g", "systemstate"], capture_output=True, text=True, timeout=10)
        satir = next((x for x in r.stdout.splitlines() if "Capabilities" in x), "")
        return not satir or "Graphics" in satir
    except Exception:
        return True


def bekleyenleri_indir(adres: str):
    """(metinler, bulut_tarama_zamanı) döndürür."""
    url = adres.rstrip("/") + f"/bekleyen.json?t={int(time.time())}"
    istek = urllib.request.Request(url, headers={"User-Agent": UA, "Cache-Control": "no-cache"})
    with urllib.request.urlopen(istek, timeout=60, context=_SSL) as y:
        veri = json.loads(y.read().decode("utf-8"))
    metinler = [x for x in veri.get("metinler", []) if isinstance(x, dict) and x.get("m")]
    return metinler, float(veri.get("zaman") or 0)


def bulut_taramasi_baslat(depo: str) -> bool:
    """GitHub Actions'taki taramayı başlatır (anahtar Anahtar Zinciri'nden okunur, hiçbir yere yazılmaz)."""
    m = re.match(r"https://(?:([^@/]+)@)?github\.com/([^/]+/[^/.]+)", depo or "")
    if not m:
        return False
    girdi = f"protocol=https\nhost=github.com\nusername={m.group(1) or ''}\n\n"
    r = subprocess.run(["/usr/bin/git", "credential", "fill"], input=girdi, capture_output=True, text=True,
                       timeout=30, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    anahtar = next((x[len("password="):] for x in r.stdout.splitlines() if x.startswith("password=")), "")
    if not anahtar:
        log("Mac çevirisi: bulut taraması başlatılamadı (anahtar bulunamadı).")
        return False
    istek = urllib.request.Request(
        f"https://api.github.com/repos/{m.group(2)}/actions/workflows/tarama.yml/dispatches",
        data=b'{"ref":"main"}', method="POST",
        headers={"Authorization": f"Bearer {anahtar}", "Accept": "application/vnd.github+json", "User-Agent": UA})
    try:
        with urllib.request.urlopen(istek, timeout=30, context=_SSL) as y:
            return y.status == 204
    except Exception as e:
        log("Mac çevirisi: bulut taraması başlatılamadı:", getattr(e, "code", "") or type(e).__name__)
        return False


def _git(*args, zaman=180):
    ortam = dict(os.environ, GIT_TERMINAL_PROMPT="0",
                 GIT_AUTHOR_NAME="Dunya Gundemi", GIT_AUTHOR_EMAIL="dunya-gundemi@localhost",
                 GIT_COMMITTER_NAME="Dunya Gundemi", GIT_COMMITTER_EMAIL="dunya-gundemi@localhost")
    return subprocess.run(["/usr/bin/git", "-C", str(CEVIRI_GIT), *args], env=ortam, timeout=zaman,
                          capture_output=True, text=True)


def gonder(depo: str, paket: bytes, adet: int) -> bool:
    """paket'i depodaki 'ceviri' dalına tek commit olarak (geçmiş biriktirmeden) gönderir."""
    CEVIRI_GIT.mkdir(parents=True, exist_ok=True)
    if not (CEVIRI_GIT / ".git").exists():
        _git("init", "-q")
    _git("remote", "remove", "origin")
    _git("remote", "add", "origin", depo)
    (CEVIRI_GIT / "mac.json.gz").write_bytes(paket)
    (CEVIRI_GIT / "README.md").write_text(
        "Mac'in cihaz üstü Apple Çeviri ile ürettiği çeviriler (motor/mac_ceviri.py).\n"
        "Bulut taraması bunları bir sonraki taramada önbelleğine ekler. Otomatik güncellenir.\n", encoding="utf-8")
    _git("checkout", "-q", "--orphan", "ceviri-gecici")
    _git("add", "-A")
    r = _git("commit", "-q", "-m", f"Mac çevirileri: {adet}")
    if r.returncode != 0 and "nothing to commit" not in (r.stdout or "") + (r.stderr or ""):
        log("Mac çevirisi: commit oluşturulamadı:", (r.stderr or r.stdout or "")[-300:])
        return False
    _git("branch", "-D", "ceviri")
    _git("branch", "-m", "ceviri")
    r = _git("push", "-f", "-q", "origin", "ceviri", zaman=300)
    if r.returncode != 0:
        log("Mac çevirisi gönderilemedi:", (r.stderr or "").strip()[-300:])
        return False
    _git("gc", "-q", "--prune=now", zaman=120)
    return True


def calistir() -> int:
    ayar = ayarlar()
    sure_dk = float(ayar["mac_ceviri_dk"])
    if "--sure" in sys.argv:
        sure_dk = float(sys.argv[sys.argv.index("--sure") + 1])
    if not tam_uyanik():
        log("Mac çevirisi atlandı: Mac bakım uyanmasında (kapak kapalı ya da uykuda).")
        return 0
    pilde, yuzde = pil_durumu()
    if pilde and yuzde < int(ayar["mac_ceviri_pil_alt"]):
        log(f"Mac çevirisi atlandı: pil %{yuzde}.")
        return 0
    try:
        bekleyen, bulut_zaman = bekleyenleri_indir(ayar["bulut_adres"])
    except Exception as e:
        log("Mac çevirisi: bekleyen liste indirilemedi:", e)
        return 0
    if not bekleyen:
        log("Mac çevirisi: bulutta çeviri bekleyen metin yok.")
        return 0
    # Çeviri sürerken Mac'in boşta uykuya geçmesini engelle (kapak kapanınca yine uyur).
    # caffeinate bu işlem bitince ya da süre dolunca kendiliğinden kapanır.
    try:
        subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid()), "-t", str(int(sure_dk * 60) + 600)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass

    cevirmen = Cevirmen(True, 0, motor="apple")
    metinler = [x["m"] for x in bekleyen]
    ipuclari = [x.get("d", "") for x in bekleyen]
    eksik = sum(1 for m in metinler if cevirmen._anahtar(m) not in cevirmen.onbellek)
    log(f"Mac çevirisi: bulutta {len(bekleyen)} metin bekliyor; Mac'te çevrilmemiş {eksik}. "
        f"Süre bütçesi {sure_dk:g} dk.")
    if eksik and sure_dk > 0:
        cevirmen.cevir(metinler, ipuclari, google=False, apple_sure=sure_dk * 60)
        if cevirmen.apple_not:
            log("Not:", cevirmen.apple_not)
    cevirmen.kaydet()

    ceviriler = {}
    for m in metinler:
        k = cevirmen._anahtar(m)
        kayit = cevirmen.onbellek.get(k)
        if kayit and kayit[0]:
            ceviriler[k] = kayit[0]
    if not ceviriler:
        log("Mac çevirisi: gönderilecek çeviri yok.")
        return 0
    govde = json.dumps({"zaman": int(time.time()), "ceviriler": dict(sorted(ceviriler.items()))},
                       ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    onceki = set(json_oku(SON_GONDERIM, []) or [])
    yeni = len(set(ceviriler) - onceki)
    if not yeni:
        log(f"Mac çevirisi: {len(ceviriler)} çeviri zaten gönderilmişti; değişiklik yok.")
        return 0
    if "--gonderme" in sys.argv:
        log(f"Mac çevirisi: {len(ceviriler)} çeviri hazır, {yeni} yeni (--gonderme: gönderilmedi).")
        return 0
    if not gonder(ayar["bulut_depo"], gzip.compress(govde, mtime=0), len(ceviriler)):
        return 0
    SON_GONDERIM.write_text(json.dumps(sorted(ceviriler)), encoding="utf-8")
    log(f"Mac çevirisi: {len(ceviriler)} çeviri ({yeni} yeni) buluta gönderildi.")
    if yeni >= TETIK_ESIGI and time.time() - bulut_zaman > TETIK_ARALIK_DK * 60 and "--tetikleme" not in sys.argv:
        if bulut_taramasi_baslat(ayar["bulut_depo"]):
            log("Mac çevirisi: bulut taraması başlatıldı; çeviriler birkaç dakika içinde telefona gelir.")
    else:
        log("Mac çevirisi: çeviriler bir sonraki bulut taramasında kullanılacak.")
    return 0


def main() -> int:
    if KILIT.exists():
        try:
            os.kill(int(KILIT.read_text().strip()), 0)
            if time.time() - KILIT.stat().st_mtime < 3 * 3600:
                return 0  # önceki çalışma sürüyor
        except (ValueError, OSError):
            pass
    KILIT.write_text(str(os.getpid()))
    try:
        kayit = KOK / "kayit" / "ceviri.log"
        if kayit.exists() and kayit.stat().st_size > 1_000_000:
            os.replace(kayit, kayit.with_name("ceviri.eski.log"))
        return calistir()
    except Exception as e:
        log("Mac çevirisi hatası:", repr(e))
        return 1
    finally:
        KILIT.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
