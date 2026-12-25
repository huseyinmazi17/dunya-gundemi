# -*- coding: utf-8 -*-
"""Sınıflandırma kurallarının kısa sınaması: /usr/bin/python3 motor/sinama.py
bulut/gonder.sh göndermeden önce çalıştırır; sözlükte bir yazım hatası buluta gitmesin diye."""
from ceviri import model_uygun  # noqa: E402
from gundem import Haber, analiz_et, birlestir, kumele, vektorlestir

# (kaynağın ülkesi, dili, başlık, beklenen konu, beklenen ülke ya da "" = metinde yer yok)
ORNEKLER = [
    # Aynı başlık hangi ülkenin gazetesinde çıkarsa çıksın sonuç değişmez
    ("TR", "en", "Earthquake kills dozens in Peru", "afet", "PE"),
    ("GB", "en", "Earthquake kills dozens in Peru", "afet", "PE"),
    ("", "en", "Earthquake kills dozens in Peru", "afet", "PE"),
    # Metinde yer adı yoksa haber kaynağın ülkesine yazılmaz
    ("TR", "tr", "Apple yeni iPhone modelini tanıttı", "teknoloji", ""),
    ("ES", "es", "El Senado aprueba el presupuesto", "siyaset", ""),
    # Yerel yer adı metinde geçiyorsa sayılır
    ("TR", "tr", "Bursa'da zincirleme trafik kazası: 3 yaralı", "afet", "TR"),
    ("PE", "es", "Terremoto sacude Arequipa", "afet", "PE"),
    # Can kaybı kelimeleri tek başına "afet" yapmaz
    ("", "es", "Al menos 17 muertos en explosión suicida en Pakistán", "catisma", "PK"),
    # Öteki diller kendi sözlükleriyle
    ("RU", "ru", "В Екатеринбурге суд арестовал мэра", "hukuk", "RU"),
    ("JP", "ja", "北海道で地震、津波の心配なし", "afet", "JP"),
    ("YE", "ar", "قصف مدفعي على مدينة تعز", "catisma", "YE"),
    ("DE", "de", "Bundesliga: Dortmund gewinnt Pokalspiel", "kultur", "DE"),
    ("", "en", "Airstrike hits outskirts of Bethlehem and Nablus", "catisma", "PS"),
]


def sina() -> None:
    for iso, dil, baslik, konu, ulke in ORNEKLER:
        h = Haber()
        h.kaynak = {"iso": iso, "dil": dil, "grup": "yerel" if iso else "uluslararasi"}
        h.b, h.o, h.b_tr, h.o_tr, h.u = baslik, "", "", "", "https://ornek.test/haber"
        analiz_et(h)
        bulunan = h.ulk.most_common(1)[0][0] if h.ulk else ""
        assert (h.kat, bulunan) == (konu, ulke), "%s | beklenen %s/%s, bulunan %s/%s" % (baslik, konu, ulke, h.kat, bulunan)
        assert ulke or h.bolge == "kuresel", baslik


def sina_deprem() -> None:
    """Aynı depremin haberleri birleşir; başka ülkenin, başka büyüklükteki ya da yeri belirsiz deprem ayrı kalır."""
    depremler = [
        ("en", "5.1-magnitude earthquake hits Bangladesh, tremors felt in Assam", "BD"),
        ("en", "5.1-magnitude earthquake strikes Bangladesh, felt in Assam", "BD"),
        ("en", "4.8-magnitude earthquake strikes Himachal Pradesh, felt in Assam", "Himachal"),
        ("es", "Se registra sismo de 4.1 de magnitud", "belirsiz"),
        ("es", "Se registra sismo de magnitud 4.1 en Perú", "PE"),
        ("es", "Se registra sismo de magnitud 4 en Perú", "PE"),
        ("es", "Se registra sismo de magnitud 4.0 en Cintalapa", "belirsiz-2"),
        ("es", "Se registra sismo en Chile", "CL"),
        ("es", "Se registra sismo de magnitud 6.0 en Filipinas", "PH"),
    ]
    haberler = []
    for i, (dil, baslik, _) in enumerate(depremler):
        h = Haber()
        h.kaynak = {"iso": "", "dil": dil, "grup": "uluslararasi", "agirlik": 1}
        h.b, h.o, h.b_tr, h.o_tr, h.u, h.sira = baslik, "", "", "", "https://ornek.test/haber", i
        analiz_et(h)
        haberler.append(h)
    vektorlestir(haberler)
    olaylar = kumele(haberler, 0.38)
    birlestir(olaylar, [{"ulk": o.ulk} for o in olaylar])
    yer = {b: y for _, b, y in depremler}
    kumeler = sorted(sorted({yer[h.b] for h in o.uyeler}) for o in olaylar)
    assert kumeler == [["BD"], ["CL"], ["Himachal"], ["PE"], ["PH"], ["belirsiz"], ["belirsiz-2"]], kumeler


def sina_ceviri() -> None:
    assert model_uygun("Quake kills 340,000 on December 12", "Deprem 12 Aralık'ta 340.000 can aldı")
    assert model_uygun("[12월 24일] 제주도지사", "[24 Aralık] Jeju Valisi")
    assert not model_uygun("Truce extended for 48 hours", "Ateşkes 24 saat uzatıldı")          # sayı değişmiş
    assert not model_uygun("Gužve na ulazu u BiH", "Gužve na ulazu u BiH")                      # çevrilmemiş
    assert not model_uygun("Mulig innbruddsforsøk", "Stavanger'de " + "girişimci " * 30)        # takılıp tekrarlamış
    assert not model_uygun("Truce", "")
    assert model_uygun("Houthis claim attack in Gaza", "Husiler Gazze'deki saldırıyı üstlendi")
    assert not model_uygun("Christmas in occupied West Bank", "İşgal altındaki Batı Kudüs'te Noel")
    assert not model_uygun("Floods in DRC's Kinshasa", "Sudan Demokratik Cumhuriyeti'nin Kinşasa kentinde sel")


if __name__ == "__main__":
    sina()
    sina_deprem()
    sina_ceviri()
    print("Sınıflandırma sınaması geçti (%d örnek)." % len(ORNEKLER))
