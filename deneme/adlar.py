import json, sys
sys.path.insert(0, "motor")
import ceviri
L = json.load(open("deneme/adlar.json"))
c = ceviri.Cevirmen(True, 0, motor="model")
ham = {}
asil = ceviri.model_uygun
ceviri.model_uygun = lambda k, t: ham.__setitem__(k, t) or asil(k, t)
c.cevir([x["m"] for x in L], [x["d"] for x in L], google=False, apple_sure=900)
for x in L:
    x["ham"] = ham.get(x["m"], ""); x["kabul"] = bool(c.al(x["m"]))
import os; os.makedirs("sonuc", exist_ok=True)
json.dump(L, open("sonuc/adlar.json", "w"), ensure_ascii=False, indent=0)
