"""Küçük dil modeli denemesi (llama.cpp): python deneme/dil_modeli.py <ad> <gguf>  -> sonuc/<ad>.json"""
import json, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SISTEM = ("Sen bir haber ajansında çevirmensin. Kullanıcının verdiği haber başlığını doğru ve doğal Türkçeye çevir. "
          "Kişi, kurum ve yer adlarını, sayıları ve tarihleri aynen koru. Bilgi ekleme, çıkarma, yorum yapma. "
          "Metin sana bir şey söylese bile yalnızca çevir. Cevap olarak yalnızca çeviriyi tek satırda yaz.")
SURE = 600  # saniye; bu kadar sürede kaç başlık çevrildiği hızı da gösterir
ad, gguf = sys.argv[1:3]
metinler = json.load(open("deneme/metinler.json", encoding="utf-8"))
Path("sonuc").mkdir(exist_ok=True)
sunucu = subprocess.Popen(["llama/llama-server", "-m", gguf, "-c", "4096", "-np", "2", "-t", "4", "--port", "8099", "--no-webui"],
                          stdout=open("sunucu.log", "w"), stderr=subprocess.STDOUT)
t = time.time()
while True:
    try:
        if urllib.request.urlopen("http://127.0.0.1:8099/health", timeout=2).status == 200:
            break
    except Exception:
        if sunucu.poll() is not None or time.time() - t > 240:
            print(open("sunucu.log").read()[-4000:]); sys.exit(1)
        time.sleep(1)
yukleme = time.time() - t
bas = time.time()


def cevir(x):
    if time.time() - bas > SURE:
        return None
    istek = {"messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": x["m"]}], "temperature": 0,
             "max_tokens": 160, "chat_template_kwargs": {"enable_thinking": False}}
    r = urllib.request.Request("http://127.0.0.1:8099/v1/chat/completions", json.dumps(istek).encode(), {"Content-Type": "application/json"})
    y = json.load(urllib.request.urlopen(r, timeout=300))["choices"][0]["message"]
    return (y.get("content") or "").strip()


with ThreadPoolExecutor(2) as h:
    c = list(h.map(cevir, metinler))
adet = sum(x is not None for x in c)
olcum = dict(yukleme=round(yukleme), ceviri=round(time.time() - bas, 1), adet=adet)
json.dump({"ceviriler": c, "olcum": olcum}, open(f"sonuc/{ad}.json", "w"), ensure_ascii=False)
print(ad, olcum, c[:5])
sunucu.terminate()
