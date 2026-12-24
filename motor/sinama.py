# -*- coding: utf-8 -*-
"""Sınıflandırma kurallarının kısa sınaması: /usr/bin/python3 motor/sinama.py
bulut/gonder.sh göndermeden önce çalıştırır; sözlükte bir yazım hatası buluta gitmesin diye."""
from gundem import Haber, analiz_et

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


if __name__ == "__main__":
    sina()
    print("Sınıflandırma sınaması geçti (%d örnek)." % len(ORNEKLER))
