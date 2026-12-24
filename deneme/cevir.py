"""Çeviri modeli denemesi: python deneme/cevir.py nllb|madlad|firefox  -> sonuc/<model>.json"""
import gzip, hashlib, json, sys, time, urllib.request
from collections import defaultdict
from pathlib import Path

metinler = json.load(open("deneme/metinler.json", encoding="utf-8"))  # [{"l": dil, "m": metin}]
Path("sonuc").mkdir(exist_ok=True)


def kaydet(ad, ceviriler, **olcum):
    json.dump({"ceviriler": ceviriler, "olcum": olcum}, open(f"sonuc/{ad}.json", "w"), ensure_ascii=False)
    print(ad, olcum, flush=True)


def ct2(ad, depo, surum, dosyalar, kaynak, onek=None, birlestir=None):
    import ctranslate2
    from huggingface_hub import snapshot_download
    t = time.time()
    yol = snapshot_download(depo, revision=surum, allow_patterns=dosyalar)
    indirme = time.time() - t
    t = time.time()
    model = ctranslate2.Translator(yol, device="cpu", compute_type="int8", inter_threads=1, intra_threads=4)
    kod, coz = kaynak(yol)
    yukleme = time.time() - t
    t = time.time()
    girdi = [kod(x) for x in metinler]
    s = model.translate_batch(girdi, target_prefix=[onek] * len(girdi) if onek else None, beam_size=2, max_batch_size=1024,
                              batch_type="tokens", max_decoding_length=160, no_repeat_ngram_size=5)
    cikti = [coz(x.hypotheses[0][1:] if onek else x.hypotheses[0]) for x in s]
    kaydet(ad, cikti, indirme=round(indirme), yukleme=round(yukleme), ceviri=round(time.time() - t, 1), adet=len(cikti))


NLLB = dict(en="eng_Latn", es="spa_Latn", fr="fra_Latn", pt="por_Latn", it="ita_Latn", de="deu_Latn", nl="nld_Latn", ru="rus_Cyrl",
            sr="bos_Latn", hr="hrv_Latn", pl="pol_Latn", el="ell_Grek", id="ind_Latn", ja="jpn_Jpan", ar="arb_Arab", lt="lit_Latn",
            bg="bul_Cyrl", ro="ron_Latn", sv="swe_Latn", no="nob_Latn", ko="kor_Hang", sk="slk_Latn", lv="lvs_Latn", hu="hun_Latn",
            sl="slv_Latn", fi="fin_Latn", ka="kat_Geor", da="dan_Latn", cs="ces_Latn", et="est_Latn")
is_ = {"fa": "pes_Arab", "is": "isl_Latn"}
NLLB.update(is_)


def nllb_kaynak(yol):
    from tokenizers import Tokenizer
    tk = Tokenizer.from_file(yol + "/tokenizer.json")
    return (lambda x: [NLLB[x["l"]]] + tk.encode(x["m"], add_special_tokens=False).tokens + ["</s>"],
            lambda p: tk.decode([tk.token_to_id(k) for k in p]))


def madlad_kaynak(yol):
    import sentencepiece
    sp = sentencepiece.SentencePieceProcessor(yol + "/spiece.model")
    return lambda x: sp.encode("<2tr> " + x["m"], out_type=str) + ["</s>"], lambda p: sp.decode(p)


def firefox():
    import bergamot, ctranslate2, subprocess
    from transformers import AutoTokenizer
    kok = "https://storage.googleapis.com/moz-fx-translations-data--303e-prod-translations-data/"
    d = json.load(urllib.request.urlopen(kok + "db/models.json"))
    servis = bergamot.Service(bergamot.ServiceConfig(numWorkers=4, logLevel="off"))
    ESLE = {"sr": "bs", "no": "nb"}

    def model(cift):
        m = sorted(d["models"][cift], key=lambda m: m.get("releaseStatus") != "Release")[0]
        kl = Path("ff") / cift
        kl.mkdir(parents=True, exist_ok=True)
        yol = {}
        for ad, f in m["files"].items():
            veri = gzip.decompress(urllib.request.urlopen(d["baseUrl"].rstrip("/") + "/" + f["path"]).read())
            if f.get("uncompressedHash"):
                assert hashlib.sha256(veri).hexdigest() == f["uncompressedHash"], (cift, ad)
            yol[ad] = kl / Path(f["path"]).stem
            yol[ad].write_bytes(veri)
        sozluk = [yol.get("srcVocab", yol.get("vocab")), yol.get("trgVocab", yol.get("vocab"))]
        ayar = {"relative-paths": False, "models": [str(yol["model"].resolve())], "vocabs": [str(v.resolve()) for v in sozluk],
                "beam-size": 1, "normalize": 1.0, "word-penalty": 0, "max-length-break": 128, "mini-batch-words": 1024,
                "workspace": 128, "max-length-factor": 2.0, "skip-cost": True, "cpu-threads": 0, "quiet": True,
                "quiet-translation": True, "gemm-precision": "int8shiftAlphaAll"}
        if "lexicalShortlist" in yol:
            ayar["shortlist"] = [str(yol["lexicalShortlist"].resolve()), False]
        (kl / "ayar.yml").write_text(json.dumps(ayar))
        print(cift, m["architecture"], m["metrics"].get("flores200-plus", {}).get("comet22"), flush=True)
        return servis.modelFromConfigPath(str(kl / "ayar.yml"))

    def cevir(m, liste):
        return [r.target.text for r in servis.translate(m, bergamot.VectorString(liste), bergamot.ResponseOptions())]

    grup = defaultdict(list)
    for i, x in enumerate(metinler):
        grup[x["l"]].append(i)
    t0 = time.time()
    entr = model("en-tr")
    modeller, hata = {}, {}
    for l in grup:
        if l != "en":
            try:
                modeller[l] = model(ESLE.get(l, l) + "-en")
            except Exception as e:
                hata[l] = repr(e)[:200]
    yukleme = time.time() - t0
    t = time.time()
    ing = [x["m"] if x["l"] == "en" else "" for x in metinler]
    for l, m in modeller.items():
        for i, c in zip(grup[l], cevir(m, [metinler[i]["m"] for i in grup[l]])):
            ing[i] = c
    ara = time.time() - t
    kaydet("ingilizce", ing, ceviri=round(ara, 1), hata=hata)
    t = time.time()
    kaydet("firefox", cevir(entr, ing), yukleme=round(yukleme), ceviri=round(ara + time.time() - t, 1), adet=len(ing))

    subprocess.run(["ct2-transformers-converter", "--model", "Helsinki-NLP/opus-mt-tc-big-en-tr", "--revision",
                    "e539fc16a8a1a0ea5950eb339b595bfcce990e90", "--quantization", "int8", "--output_dir", "opus"], check=True)
    tk = AutoTokenizer.from_pretrained("Helsinki-NLP/opus-mt-tc-big-en-tr", revision="e539fc16a8a1a0ea5950eb339b595bfcce990e90")
    model_ = ctranslate2.Translator("opus", device="cpu", compute_type="int8", inter_threads=1, intra_threads=4)
    t = time.time()
    s = model_.translate_batch([tk.convert_ids_to_tokens(tk.encode(x or ".")) for x in ing], beam_size=2, max_batch_size=1024,
                               batch_type="tokens", max_decoding_length=160, no_repeat_ngram_size=5)
    c = [tk.decode(tk.convert_tokens_to_ids(x.hypotheses[0]), skip_special_tokens=True) for x in s]
    kaydet("firefox_opus", c, ceviri=round(ara + time.time() - t, 1), adet=len(c))


ad = sys.argv[1]
if ad == "nllb":
    ct2("nllb", "OpenNMT/nllb-200-distilled-1.3B-ct2-int8", "70f572adafa4794890ce7826156a4209717855af", ["*.json", "model.bin"],
        nllb_kaynak, ["tur_Latn"])
elif ad == "madlad":
    ct2("madlad", "Nextcloud-AI/madlad400-3b-mt-ct2-int8", "aa32bbdeba7880eff2096ec044cb155a340a9400",
        ["*.json", "model.bin", "spiece.model"], madlad_kaynak)
else:
    firefox()
