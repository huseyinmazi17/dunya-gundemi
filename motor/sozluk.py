# -*- coding: utf-8 -*-
"""Sınıflandırma sözlüğü: konular, ülkeler/bölgeler, ciddiyet işaretleri, durak kelimeler.

Desen yazımı (her desen ';' ile ayrılır):
  kelime      -> tam kelime (Türkçe ekler kesme işaretinden sonra yine eşleşir: "iran'ın")
  kelime*     -> önek eşleşmesi (savaş* -> savaşta, savaşın ...)
  C:Kelime    -> büyük/küçük harf duyarlı (kısaltmalar: ABD, AB, UN, UK ...)
  ||          -> konu sözlüğünde solu İngilizce, sağı Türkçe metne uygulanır (öteki diller: diller.py)
Desenler, metinle aynı biçimde normalleştirilir (küçük harf, aksansız, ı/i birleşik).
Bu dosyayı düzenleyerek sınıflandırmayı kendi ihtiyacınıza göre ayarlayabilirsiniz.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from functools import lru_cache
from urllib.parse import urlsplit

from diller import AYNI, BOLUM, KONU, ULKE, YER
from ortak import KAYNAK_DIZIN, normal, normal_buyuk

# ================================================================ BÖLGELER
BOLGELER = [
    ("turkiye", "Türkiye"),
    ("avrupa", "Avrupa"),
    ("avrasya", "Rusya ve Avrasya"),
    ("ortadogu", "Orta Doğu ve Kuzey Afrika"),
    ("afrika", "Sahra Altı Afrika"),
    ("guneyasya", "Güney Asya"),
    ("asyapasifik", "Doğu Asya ve Pasifik"),
    ("kuzeyamerika", "Kuzey Amerika"),
    ("latinamerika", "Latin Amerika ve Karayipler"),
    ("kuresel", "Küresel / Yeri belirtilmeyen"),
]
BOLGE_ADI = dict(BOLGELER)

# ================================================================ KAYNAK KATMANLARI
_KATMAN = {
    "Küresel haber ajansları": 1.0,
    "Uluslararası televizyon ve radyo": 0.9,
    "Uluslararası gazeteler ve çevrimiçi yayınlar": 0.9,
    "Afrika bölgesel medya": 0.8,
    "Orta Doğu bölgesel medya": 0.8,
    "Avrupa ve Avrasya bölgesel medya": 0.8,
    "Asya-Pasifik bölgesel medya": 0.8,
    "Latin Amerika ve Karayipler bölgesel medya": 0.8,
    "Araştırmacı gazetecilik ve doğrulama": 0.75,
    "Savunma güvenlik enerji ve madencilik uzmanlık basını": 0.7,
    "Yerel / bölgesel": 0.6,
}


def katman_agirligi(tur: str) -> float:
    return _KATMAN.get(tur, 0.6)


# ================================================================ DİL / GOOGLE HABERLER
_ULKE_DIL = {
    "TR": "tr", "CY": "tr", "DE": "de", "AT": "de", "CH": "fr", "FR": "fr", "BE": "nl", "LU": "fr",
    "ES": "es", "IT": "it", "PT": "pt", "BR": "pt", "NL": "nl", "SE": "sv", "NO": "no", "DK": "da",
    "FI": "fi", "PL": "pl", "CZ": "cs", "SK": "sk", "HU": "hu", "RO": "ro", "MD": "ro", "BG": "bg",
    "GR": "el", "RS": "sr", "BA": "sr", "ME": "sr", "HR": "hr", "SI": "sl", "LV": "lv", "LT": "lt",
    "EE": "et", "RU": "ru", "UA": "uk", "KZ": "ru", "IS": "is", "GE": "ka", "JP": "ja", "KR": "ko",
    "ID": "id", "LB": "ar", "YE": "ar", "AE": "ar", "MA": "ar", "SY": "ar", "SD": "ar", "AF": "fa",
    "CD": "fr", "NE": "fr", "AR": "es", "BO": "es", "CL": "es", "CO": "es", "EC": "es", "GT": "es",
    "HN": "es", "MX": "es", "PE": "es", "UY": "es", "VE": "es", "CU": "es", "EH": "es", "PR": "es",
}
_ALAN_DIL = {"brusselstimes.com": "en", "gorod.lv": "ru", "dumskaya.net": "ru", "nokta.md": "ru",
             "efe.com": "es", "ansa.it": "it", "jiji.com": "ja", "jeuneafrique.com": "fr",
             "infobae.com": "es", "rfi.fr": "fr", "tv5monde.com": "fr", "prensa-latina.cu": "es",
             "telesurtv.net": "es", "es.mongabay.com": "es", "aa.com.tr": "tr", "dw.com": "en",
             "elpais.com": "es", "sahel-intelligence.com": "fr", "maghreb-intelligence.com": "fr",
             "africaintelligence.com": "fr", "dpa.com": "de", "emsahara.com": "es"}


def ulke_dili(iso: str, url: str) -> str:
    from ortak import alan_adi
    alan = alan_adi(url)
    for a, d in _ALAN_DIL.items():
        if alan == a or alan.endswith("." + a) or url.find(a) >= 0:
            return d
    return _ULKE_DIL.get(iso, "en")


_GN = {
    "en": ("en-US", "US", "US:en"), "tr": ("tr", "TR", "TR:tr"), "de": ("de", "DE", "DE:de"),
    "fr": ("fr", "FR", "FR:fr"), "es": ("es-419", "MX", "MX:es-419"), "pt": ("pt-BR", "BR", "BR:pt-419"),
    "it": ("it", "IT", "IT:it"), "nl": ("nl", "NL", "NL:nl"), "sv": ("sv", "SE", "SE:sv"),
    "no": ("no", "NO", "NO:no"), "pl": ("pl", "PL", "PL:pl"), "cs": ("cs", "CZ", "CZ:cs"),
    "sk": ("sk", "SK", "SK:sk"), "hu": ("hu", "HU", "HU:hu"), "ro": ("ro", "RO", "RO:ro"),
    "bg": ("bg", "BG", "BG:bg"), "el": ("el", "GR", "GR:el"), "sr": ("sr", "RS", "RS:sr"),
    "sl": ("sl", "SI", "SI:sl"), "lv": ("lv", "LV", "LV:lv"), "lt": ("lt", "LT", "LT:lt"),
    "ru": ("ru", "RU", "RU:ru"), "uk": ("uk", "UA", "UA:uk"), "ja": ("ja", "JP", "JP:ja"),
    "ko": ("ko", "KR", "KR:ko"), "id": ("id", "ID", "ID:id"), "ar": ("ar", "AE", "AE:ar"),
}
_GN_ULKE = {"ES": ("es", "ES", "ES:es"), "PT": ("pt-PT", "PT", "PT:pt-150"),
            "AR": ("es-419", "AR", "AR:es-419"), "CO": ("es-419", "CO", "CO:es-419"),
            "CL": ("es-419", "CL", "CL:es-419"), "PE": ("es-419", "PE", "PE:es-419"),
            "VE": ("es-419", "VE", "VE:es-419"), "CU": ("es-419", "CU", "CU:es-419"),
            "AT": ("de", "AT", "AT:de"), "CH": ("fr", "CH", "CH:fr"), "BE": ("nl", "BE", "BE:nl"),
            "GB": ("en-GB", "GB", "GB:en"), "IN": ("en-IN", "IN", "IN:en"), "AU": ("en-AU", "AU", "AU:en"),
            "NZ": ("en-NZ", "NZ", "NZ:en"), "CA": ("en-CA", "CA", "CA:en"), "ZA": ("en-ZA", "ZA", "ZA:en"),
            "NG": ("en-NG", "NG", "NG:en"), "KE": ("en-KE", "KE", "KE:en"), "IE": ("en-IE", "IE", "IE:en"),
            "PH": ("en-PH", "PH", "PH:en"), "MY": ("en-MY", "MY", "MY:en"), "PK": ("en-PK", "PK", "PK:en")}


def gn_edisyon(dil: str, iso: str):
    return _GN_ULKE.get(iso) or _GN.get(dil) or _GN["en"]


# ================================================================ DESEN DERLEYİCİ
def _parcalar(metin: str):
    for p in metin.replace("\n", ";").split(";"):
        p = p.strip()
        if p:
            yield p


_HECE_YAZI = re.compile("[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")  # Japonca/Korece: kelimeler boşlukla ayrılmaz
_ARAP_YAZI = re.compile("[\u0600-\u06ff]")


def _desen(p: str):
    """Tek deseni (regex_metni, büyük_harf_duyarlı_mı) biçimine çevirir."""
    duyarli = p.startswith("C:")
    if duyarli:
        p = p[2:]
    onek = p.endswith("*")
    if onek:
        p = p[:-1]
    p = normal_buyuk(p) if duyarli else normal(p)
    p = p.replace("* ", r"\w* ").replace(" ", r"[\s\-]+")
    if _HECE_YAZI.search(p):
        return p, duyarli
    if _ARAP_YAZI.search(p):  # bitişik yazılan ve/ile/için ve belirlilik ekleri
        p = r"(?:[وفبك]{0,2}ال|لل)" + p[2:] if p.startswith("ال") else r"(?:[وفبلك]{0,2}(?:ال)?|لل)" + p
    return r"\b" + p + ("" if onek else r"(?![\w])"), duyarli


class Eslestirici:
    """Etiketli desen kümesi: metindeki eşleşmeleri (etiket, eşleşen_metin, konum) olarak verir."""

    def __init__(self, etiketli: list[tuple[str, str]]):
        kucuk, buyuk, hece = [], [], []
        for etiket, desenler in etiketli:
            for p in _parcalar(desenler):
                rx, duyarli = _desen(p)
                (hece if _HECE_YAZI.search(rx) else buyuk if duyarli else kucuk).append((etiket, rx))
        self.kucuk = self._derle(kucuk)
        self.buyuk = self._derle(buyuk)
        self.hece = self._derle(hece, "")

    @staticmethod
    def _derle(liste, sinir=r"\b"):
        """Desenleri ilk harflerine göre gruplar: her kelime başında yalnızca o harfle başlayan desenler denenir."""
        if not liste:
            return None, []
        liste = sorted(liste, key=lambda x: -len(x[1]))
        etiketler = [e for e, _ in liste]
        gruplar: dict[str, list[str]] = {}
        for i, (_, rx) in enumerate(liste):
            govde = rx[2:] if rx.startswith(r"\b") else rx
            ilk = govde[0] if govde and (govde[0].isalnum()) else ""
            gruplar.setdefault(ilk, []).append("(?P<g%d>%s)" % (i, govde))
        parcalar = []
        for ilk, alt in gruplar.items():
            ic = "|".join(alt)
            parcalar.append("(?=%s)(?:%s)" % (re.escape(ilk), ic) if ilk else "(?:%s)" % ic)
        return re.compile(sinir + "(?:" + "|".join(parcalar) + ")"), etiketler

    def bul(self, metin_kucuk: str, metin_buyuk: str):
        for (rx, etiketler), metin in ((self.kucuk, metin_kucuk), (self.buyuk, metin_buyuk),
                                       (self.hece, metin_kucuk)):
            if rx is None or not metin:
                continue
            for m in rx.finditer(metin):
                etiket = etiketler[int(m.lastgroup[1:])]
                yield etiket, m.group(0).lower(), m.start()


# ================================================================ KONULAR
# (kimlik, Türkçe ad, önem ağırlığı, desenler)
KATEGORILER = [
    ("catisma", "Çatışma ve Güvenlik", 6, r"""
war;wars;warfare;at war;conflict*;attack*;drone attack*;missile attack*;rocket attack*;air raid*;airstrike*;air strike*;drone strike*;missile strike*;shelling;shelled;
strikes;tanker strike*;suicide bomb*;suicide attack*;suicide blast*;suicide explosion*;terror attack*;car bomb*;bomber*;bombing*;bombed;gunman;gunmen;armed men;militia*;gunfire;shooting*;militant*;insurgen*;rebel*;jihadi*;terror*;isis;islamic state;
al-shabaab;al shabaab;boko haram;hamas;hezbollah;houthi*;taliban;wagner;troops;soldier*;offensive;
invasion;invade*;occupied;ceasefire;truce;hostage*;frontline;front line;combat;clashes;clash;
massacre*;casualt*;artillery;siege;armed group*;paramilitar*;assassinat*;kidnap*;abduct*;junta;
killed in;security forces;counterattack*;ambush*;guerrilla*;rsf;rapid support forces;m23;
||
intihar saldırı*;intihar bomba*;terör saldırı*;bombalı saldırı*;füze saldırı*;silahlı kişi*;silahlı grup*;savaş*;saldırı*;saldırd*;bombal*;bomba*;füze*;roket*;çatışma*;çatıştı*;öldürül*;hayatını kaybet*;
militan*;isyancı*;terör*;cihatçı*;işid;deaş;pkk;ypg;hamas*;hizbullah*;husi*;taliban*;asker*;
ateşkes*;rehine*;cephe*;topçu*;kuşatma*;işgal*;istila*;silahlı*;pusu*;suikast*;kaçırıl*;cunta*;
katliam*;güvenlik güç*;hava saldırı*;insansız hava*;siha;kara harekat*;sınır ötesi*
"""),
    ("diplomasi", "Diplomasi ve Uluslararası İlişkiler", 5, r"""
strikes deal*;strikes a deal;diplomat*;summit*;talks;negotiat*;foreign minister*;secretary of state;envoy*;ambassador*;embass*;
bilateral;sanction*;treaty;accord;peace deal;peace plan;peace talks;united nations;security council;
C:UN;C:U\.N\.;nato;C:EU;european union;g7;g20;brics;asean;african union;state visit;mediat*;
alliance;extradit*;foreign polic*;diplomatic*;normaliz*;recogni[sz]e*;expel*;
||
diplomat*;zirve*;görüşme*;müzakere*;dışişleri*;büyükelçi*;elçi*;ikili*;yaptırım*;antlaşma*;
anlaşma*;mutabakat*;birleşmiş milletler*;güvenlik konseyi*;C:BM;nato*;avrupa birliği*;C:AB;
resmi ziyaret*;barış görüşme*;barış plan*;barış süreci*;arabulucu*;ittifak*;dış politika*;
diplomatik*;normalleş*;resmen tanı*;sınır dışı*;suçlu iade*
"""),
    ("siyaset", "Siyaset ve Seçimler", 5, r"""
minister*;ministry;ministries;C:PM;mayoral;mp;mps;election*;elect;elected;vote;votes;voting;voter*;ballot*;polls;referendum*;parliament*;congress*;
senate;senator*;lawmaker*;legislat*;president*;prime minister*;premier;government*;cabinet;
opposition;coalition*;party;parties;campaign*;candidate*;impeach*;resign*;protest*;demonstrat*;
rally;rallies;governor*;mayor*;white house;kremlin;downing street;constitution*;inaugurat*;sworn in;
into law;farm bill*;regime;ruling party;political*;politician*;
||
bakan;bakanı;bakanlığı*;seçim*;oylama*;oy verme*;oy kullan*;seçmen*;sandık*;referandum*;meclis*;parlamento*;kongre*;
senato*;milletvekil*;cumhurbaşkan*;başbakan*;hükümet*;kabine*;muhalefet*;koalisyon*;parti*;
kampanya*;aday*;azil*;istifa*;protesto*;gösterici*;miting*;vali*;belediye başkan*;anayasa*;
yemin*;rejim*;iktidar*;siyasi*;siyaset*;yasa tasarı*;kanun teklif*
"""),
    ("ekonomi", "Ekonomi ve Piyasalar", 4, r"""
trade truce*;trade ceasefire*;trade war*;trade deal*;trade talks;food bill*;cost of living;grocer*;shopper*;pension*;salary;salaries;econom*;inflation*;gdp;growth;recession*;central bank*;interest rate*;rate cut*;rate hike*;
federal reserve;C:Fed;ecb;monetary;fiscal;budget*;deficit*;debt*;bond*;yields;stock;stocks;stock market*;stock exchange*;shares;
market*;investor*;investment*;trade;trading;export*;import;imports;importer*;imported;tariff*;currenc*;dollar*;yuan;lira;
ruble;rupee*;unemployment;jobs report;wages;prices;imf;world bank;earnings;profit*;revenue*;
merger*;acquisition*;ipo;bankrupt*;layoff*;business*;financ*;(?<!west.)bank;(?<!west.)banks;banking;crypto*;bitcoin;
tax;taxes;taxation;consumer*;retail*;manufactur*;supply chain*;
||
ticaret ateşkes*;ticaret savaş*;ticaret anlaşma*;emekli maaş*;maaş*;emekli*;ekonomi*;enflasyon*;büyüme*;resesyon*;durgunluk*;merkez bankası*;faiz*;para politika*;bütçe*;
cari açık*;bütçe açığı*;borç*;tahvil*;borsa*;hisse*;piyasa*;yatırım*;ticaret*;ihracat*;ithalat*;
gümrük*;döviz*;dolar*;avro*;yuan*;ruble*;işsizlik*;istihdam*;asgari ücret*;fiyat*;zam;zamlar*;zamlandı*;imf;
dünya bankası*;net kâr*;kâr marjı*;kârlılık*;halka arz*;iflas*;işten çıkar*;şirket*;finans*;banka*;kripto*;vergi*;
tüketici*;perakende*;sanayi*;üretim*;tedarik zinciri*
"""),
    ("enerji", "Enerji, Emtia ve Madencilik", 4, r"""
oil;crude;brent;opec*;natural gas;gas field*;gas price*;gas supply;lng;pipeline*;energy;electricity;
power grid*;blackout*;power plant*;nuclear plant*;nuclear power;renewable*;solar;wind farm*;
wind power;coal;mining;miner*;mine;mines;lithium;copper;cobalt;nickel;gold;rare earth*;
critical mineral*;uranium;refiner*;fuel*;petrol;gasoline;diesel;hydrogen;barrel*;drilling;
offshore;oilfield*;commodit*;
||
petrol*;ham petrol*;brent;opec*;doğalgaz*;doğal gaz*;lng;boru hattı*;enerji*;elektrik*;şebeke*;
santral*;nükleer santral*;yenilenebilir*;güneş enerji*;rüzgar enerji*;rüzgar santral*;kömür*;
maden*;lityum*;bakır;bakırı*;kobalt*;nikel*;altın;altını*;altın fiyat*;ons altın*;nadir toprak*;kritik mineral*;uranyum*;rafineri*;
yakıt*;benzin*;motorin*;mazot*;hidrojen*;varil*;sondaj*;emtia*
"""),
    ("savunma", "Savunma ve Silahlanma", 4, r"""
army;defen[cs]e;defen[cs]e minist*;pentagon;military aid;arms;weapon*;arms deal*;procurement;
fighter jet*;f-16*;f-35*;eurofighter*;tank;tanks;submarine*;warship*;frigate*;destroyer*;
aircraft carrier*;navy;naval;air force*;air defen[cs]e*;missile defen[cs]e*;patriot;s-400;drone*;
ammunition;munition*;defen[cs]e budget*;military spending;rearm*;conscription;nuclear weapon*;
warhead*;icbm*;ballistic;hypersonic;missile test*;military exercise*;drills;deploy*;military;
armed forces;defen[cs]e industr*;
||
ordusu*;savunma*;askeri yardım*;silah*;mühimmat*;savaş uçağı*;savaş uçak*;f-16*;f-35*;tank;tankı;tankın*;tanklar*;
denizaltı*;savaş gemi*;fırkateyn*;uçak gemi*;deniz kuvvet*;donanma*;hava kuvvet*;hava savunma*;
patriot*;s-400*;insansız hava araç*;askeri harcama*;zorunlu askerlik*;nükleer silah*;
savaş başlığı*;kıtalararası*;balistik*;hipersonik*;füze test*;tatbikat*;konuşlan*;askeri*;
silahlı kuvvet*;savunma sanayi*
"""),
    ("teknoloji", "Teknoloji, Siber ve Uzay", 3, r"""
data breach*;cyber attack*;cyberattack*;moon;lunar;mars;orbit;astronaut*;cosmonaut*;spacewalk*;telescope*;scientist*;iphone*;android;app;apps;technolog*;tech;artificial intelligence;C:AI;chatbot*;openai;anthropic;google;C:Apple;microsoft;
C:Meta;nvidia;tesla;semiconductor*;chip;chips;chipmaker*;cyber*;hack*;ransomware;data breach*;
malware;spyware;surveillance;software;internet;social media;tiktok;starlink;satellite*;space;
spacecraft;rocket launch*;nasa;spacex;quantum;robot*;smartphone*;telecom*;digital*;startup*;
data cent[er][re]*;
||
google;C:Apple;microsoft;openai;nvidia;tesla;spacex;starlink;tiktok;whatsapp;iphone*;android*;
veri sızıntı*;siber saldırı*;astronot*;bilim insan*;teknoloji*;yapay zeka*;yarı iletken*;çip*;siber*;hack*;fidye yazılım*;veri ihlal*;kötü amaçlı*;
casus yazılım*;gözetim*;yazılım*;internet*;sosyal medya*;uydu*;uzay*;nasa;kuantum*;robot*;
akıllı telefon*;telekom*;dijital*;girişim şirket*;veri merkez*
"""),
    ("hukuk", "Hukuk, Yargı ve Yolsuzluk", 3, r"""
drug*;meth;cocaine;narcotic*;smuggl*;stolen;steal*;theft*;thief;thieves;robber*;robbed;burglar*;murder*;homicide*;manslaughter;
shot dead;gunned down;stabb*;assault*;rape;raped;rapist;killer*;suspect*;guilty;bail;crime*;criminal*;scam*;court*;judge*;trial*;verdict*;sentenc*;convict*;acquit*;prosecut*;indict*;charged;charges;
lawsuit*;sued;sues;appeal*;supreme court;ruling;ruled;jail*;prison*;detain*;detention;arrest*;
custody;investigat*;probe;corruption;bribe*;bribery;fraud*;money laundering;embezzl*;icc;
international criminal court;icj;war crime*;police;
||
uyuşturucu*;narkotik*;cinayet*;cinsel saldırı*;hırsız*;gasp*;bıçakla*;şüpheli*;zanlı*;kaçakçı*;suç;suçu*;suçlu*;firari*;mahkeme*;yargıç*;hakim*;dava*;duruşma*;mahkum*;beraat*;savcı*;iddianame*;suçlama*;itiraz*;
yüksek mahkeme*;anayasa mahkeme*;hapis*;cezaevi*;gözaltı*;tutukla*;soruşturma*;yolsuzluk*;
rüşvet*;dolandırıcılık*;kara para*;zimmet*;uluslararası ceza mahkeme*;savaş suç*;polis*
"""),
    ("afet", "Afetler ve Acil Durumlar", 5, r"""
lightning strike*;hiker*;rain;rains;heavy rain*;snow;snowfall;severe weather;weather warning*;heat alert*;run over;collision*;overturn*;drown*;missing person*;earthquake*;quake*;tremor*;tsunami*;flood*;landslide*;mudslide*;storm*;hurricane*;typhoon*;
cyclone*;tornado*;blizzard*;snowstorm*;heatwave*;heat wave*;wildfire*;bushfire*;forest fire*;
volcan*;eruption*;avalanche*;drought*;famine*;disaster*;emergency;evacuat*;rescue*;collapse*;
explosion*;blast;fire;fires;crash;crashed;crashes;plane crash*;derail*;accident*;capsiz*;
shipwreck*;death toll;survivor*;stampede*;injured;injuries;
||
sağanak*;kar yağış*;don uyarı*;trafik kaza*;çarpış*;çarptı;çarpan;devrildi;devrilen;takla at*;boğuldu;boğulan*;cesed*;cesedi*;deprem*;sarsıntı*;tsunami*;sel;seli;selde;sele;selin;sel felaketi*;sel baskın*;taşkın*;heyelan*;
fırtına*;kasırga*;tayfun*;siklon*;hortum*;kar fırtına*;sıcak hava dalga*;orman yangın*;yangın*;
yanardağ*;volkan*;patlama*;çığ;çığ düş*;kuraklık*;kıtlık*;felaket*;afet*;acil durum*;tahliye*;
kurtarma*;çöktü;çökme*;uçak düştü*;helikopter düştü*;uçak kaza*;kaza;kazada*;kazası*;kazalar*;kazaya*;kazanın*;raydan çık*;alabora*;
battı;ölü sayısı*;hayatta kalan*;izdiham*;yaralandı;yaralı
"""),
    ("iklim", "İklim ve Çevre", 3, r"""
weather;forecast*;heat;temperature*;climate*;global warming;emission*;carbon;greenhouse;cop29;cop30;cop31;net zero;fossil fuel*;
environment*;pollution;air quality;smog;deforestation;biodiversity;wildlife;species;extinct*;
conservation;ocean*;plastic*;glacier*;sea level*;el nino;la nina;hottest;
||
hava durumu*;meteoroloji*;yağış*;sıcaklık*;iklim*;küresel ısınma*;emisyon*;karbon*;sera gaz*;C:COP;net sıfır*;fosil yakıt*;çevre;çevreci*;çevresel*;çevre kirlil*;
kirlilik*;hava kalite*;ormansızlaş*;biyoçeşitlilik*;yaban hayat*;nesli*;tükenme*;okyanus*;
plastik*;buzul*;deniz seviye*;rekor sıcak*
"""),
    ("saglik", "Sağlık", 3, r"""
health*;disease*;outbreak*;epidemic*;pandemic*;virus*;infection*;vaccin*;hospital*;doctor*;
medical;medicine*;C:WHO;world health organization;cholera;measles;mpox;ebola;marburg;dengue;
malaria;covid*;influenza;flu;bird flu;h5n1;cancer*;tuberculosis;hiv;polio;mental health;
obesity;healthcare;patient*;
||
sağlık*;hastalık*;salgın*;virüs*;enfeksiyon*;aşı;aşılar*;aşılama*;hastane*;doktor*;tıbbi*;
ilaç*;dsö;dünya sağlık örgütü*;kolera*;kızamık*;maymun çiçeği*;ebola*;sıtma*;covid*;grip*;
kuş gribi*;kanser*;tüberküloz*;verem*;hiv;çocuk felci*;ruh sağlığı*;obezite*;hasta*
"""),
    ("toplum", "Toplum ve İnsan Hakları", 3, r"""
human rights;rights group*;amnesty;refugee*;migrant*;migration;asylum;displaced;humanitarian;
aid;hunger;poverty;on strike;general strike*;strike action;walkout*;workers;union;unions;women;gender;lgbt*;minorit*;ethnic;
discriminat*;racism;racist;press freedom;journalist*;censorship;freedom of;education;school*;
student*;universit*;child;children;religio*;church*;mosque*;pope;housing;homeless*;indigenous;
protester*;
||
insan hakları*;hak örgüt*;af örgütü*;mülteci*;göçmen*;göç;göçü*;sığınma*;yerinden edil*;
insani*;açlık*;yoksul*;grev*;işçi*;sendika*;kadın*;toplumsal cinsiyet*;lgbt*;azınlık*;etnik*;
ayrımcılık*;ırkçı*;basın özgürlüğü*;gazeteci*;sansür*;ifade özgürlüğü*;eğitim*;okul*;
öğrenci*;üniversite*;çocuk*;din;dini*;kilise*;cami*;papa;konut*;evsiz*;yerli halk*
"""),
    ("kultur", "Kültür, Spor ve Yaşam", 0, r"""
nfl;nhl;mlb;premier league;champions league;super bowl;quarterback*;striker*;midfielder*;goalkeeper*;manager;boss;squad;season;
playoff*;game;games;marathon*;athletic*;runner*;boxing;boxer*;golf*;racing;singer*;band;tv;television;netflix;lottery;horoscope*;
football;soccer;match;matches;cup;league;championship*;tournament*;olympic*;fifa;uefa;goal;
coach;player*;tennis;cricket;rugby;basketball;nba;formula 1;f1;film*;movie*;cinema;music*;
concert*;album*;festival*;arts;museum*;exhibition*;book*;novel*;author*;actor*;actress*;hollywood*;filmmaker*;tributes flood*;tributes pour*;
celebrit*;award*;oscar*;grammy*;christmas;holiday*;touris*;travel*;recipe*;restaurant*;fashion;
||
galatasaray*;fenerbahçe*;beşiktaş*;trabzonspor*;süper lig*;şampiyonlar ligi*;voleybol*;milli takım*;sporcu*;antrenör*;dizi;dizisi*;
oyuncusu*;şarkıcı*;şarkı*;magazin*;burç;burçlar*;piyango*;futbol*;derbi*;maç*;kupa*;lig;ligi*;şampiyona*;turnuva*;olimpiyat*;gol;goller*;teknik direktör*;
oyuncu*;tenis*;kriket*;ragbi*;basketbol*;formula 1;film*;sinema*;müzik*;konser*;albüm*;
festival*;sanat*;müze*;sergi*;kitap*;roman;romanı*;yazar;yazarı*;aktör*;ünlü*;ödül*;oscar*;noel*;tatil*;
turizm*;seyahat*;yemek tarif*;restoran*;moda;modası*
"""),
]
KATEGORI_ADI = {k: ad for k, ad, _, _ in KATEGORILER}
KATEGORI_ADI["genel"] = "Genel"
KATEGORI_AGIRLIK = {k: w for k, _, w, _ in KATEGORILER}
KATEGORI_AGIRLIK["genel"] = 1


@lru_cache(maxsize=None)
def _konu_eslestirici(dil: str) -> Eslestirici:
    if dil in ("en", "tr"):
        return Eslestirici([(k, d.split("||")[dil == "tr"]) for k, _, _, d in KATEGORILER])
    return Eslestirici(list(KONU.get(AYNI.get(dil, dil), {}).items()))


# Hemen her konudaki haberde geçebilen kelimeler yarım sayılır: "Noel günü kaza" kültür değil, afettir.
_ZAYIF = re.compile(normal(
    "death toll|injur|yaral|ölü sayısı|muertos|fallecid|herid|mortos|ferid|morts|bless|verletzt|tote|"
    "strikes deal|strikes a deal|christmas|holiday|noel|tatil|navid|nochebuena|weihnacht|heiligabend|kerst|jul$|natal|vianoc|viano|vánoc|vánoč|karácsony|"
    "kalėd|kūči|božić|božič|świ[ąę]t|wigili|crăciun|joulu|ziemassvēt|χριστουγ|χριστούγεννα|εορταστικ|γιορτ|рождеств|"
    "новогодн|коледа|коледн|クリスマス|年末年始|정월|크리스마스|새해|hospital|hastane|hôpita|hospita|ospedal|krankenhaus|"
    "ziekenhui|больниц|болниц|szpital|bolnic|bolnišnic|νοσοκομεί|rumah sakit|ligonin|slimnīc|nemocni|kórház|spital|sjukhus|"
    "sykehus|sygehus|sairaala|病院|병원|مستشفى|مستشفيات|deploy|attack$|saldır|offensive|shooting|silahlı|killed in|öldürül|hayatını kaybet|police|polis$|emergency|minister|ministr|bakan|manager|boss|season|game|president|government|hükümet|cumhurbaşkan|gobierno|"
    "gouvernement|governo|regierung|children|child$|çocuk|niños|enfants|crianças|kinder|дети|детей|protester"))

_BOLUM_KONU = {b: konu for konu, bolumler in BOLUM.items() for b in bolumler.split()}


def siniflandir(metinler, url: str = ""):
    """(birincil, [ikincil...], puan_sözlüğü) döndürür. metinler: (dil, çarpan, küçük harfli, büyük harfli)."""
    puan: Counter = Counter()
    gorulen = set()
    for dil, carpan, mk, mb in metinler:
        for etiket, eslesen, _ in _konu_eslestirici(dil).bul(mk, mb):
            anahtar = (etiket, eslesen, dil, carpan)
            if anahtar not in gorulen:
                gorulen.add(anahtar)
                puan[etiket] += carpan * (0.5 if _ZAYIF.match(eslesen) else 1)
    for konu in {_BOLUM_KONU[b] for b in urlsplit(url).path.lower().split("/")[:-1] if b in _BOLUM_KONU}:
        puan[konu] += 3  # yayının kendi bölüm ayrımı: /deportes/, /ekonomi/ ...
    sirali = sorted(puan.items(), key=lambda x: (-x[1], -KATEGORI_AGIRLIK[x[0]]))
    if not sirali or sirali[0][1] < 1.5:
        return "genel", [], puan
    birincil, en = sirali[0]
    ikincil = [k for k, p in sirali[1:3] if p >= max(2.0, en * 0.5)]
    return birincil, ikincil, puan


_IZ = {d: set(k.split()) for d, k in {
    "en": "the and of to in for with on is are after from at as by", "es": "el los las del que con por para una sus en se",
    "fr": "les des une dans est pour avec sur du aux et le", "pt": "os das dos uma com não para em ao pelo da do",
    "it": "gli della dei nel con per che una sono alla di il", "de": "der die das und mit von für auf den ist im",
    "nl": "het een van voor met op niet zijn aan", "tr": "ve bir ile için bu olarak"}.items()}


def dil_sez(metin: str, varsayilan: str) -> str:
    """Kaynağın bilinen dilinden neredeyse iz taşımayan metnin (ABD gazetesindeki İspanyolca haber gibi) dilini sezer."""
    kelimeler = Counter(re.findall(r"\w+", metin.lower()))
    iz = {d: sum(kelimeler[k] for k in ks) for d, ks in _IZ.items()}
    aday = max(iz, key=iz.get)
    return aday if varsayilan in _IZ and varsayilan != "tr" and iz[aday] >= 3 * max(1, iz[varsayilan]) else varsayilan


# ================================================================ ÜLKELER
# ISO|bölge|Türkçe ad|desenler
_ULKE_TABLOSU = r"""
AF|guneyasya|Afganistan|afghanistan*;afghan;afghans;C:Kabul(?![\s\-]+(?:[eoEO]|[Gg]ün));taliban*;afganistan*;afgan;afganlı*;kabil*
AL|avrupa|Arnavutluk|albania*;tirana*;arnavutluk*;arnavut;tiran
DZ|ortadogu|Cezayir|algeria*;algiers;cezayir*;tebboune
AD|avrupa|Andorra|andorra*
AO|afrika|Angola|angola*;luanda
AG|latinamerika|Antigua ve Barbuda|antigua*
AR|latinamerika|Arjantin|argentin*;buenos aires;milei;arjantin*
AM|avrasya|Ermenistan|armenia*;yerevan*;pashinyan*;ermenistan*;erivan*;paşinyan*
AU|asyapasifik|Avustralya|australia*;canberra*;sydney;melbourne;brisbane;perth;new south wales;queensland;albanese;avustralya*
AT|avrupa|Avusturya|austria*;vienna;avusturya*;viyana*
AZ|avrasya|Azerbaycan|azerbaijan*;baku;aliyev*;azerbaycan*;azeri*;bakü*
BS|latinamerika|Bahamalar|bahamas;bahama*
BH|ortadogu|Bahreyn|bahrain*;manama;bahreyn*
BD|guneyasya|Bangladeş|bangladesh*;dhaka*;sylhet;bangladeş*;dakka*
BB|latinamerika|Barbados|barbados*
BY|avrasya|Belarus|belarus*;minsk*;lukashenko*;lukaşenko*;beyaz rusya*
BE|avrupa|Belçika|belgium*;belgian*;antwerp*;belçika*;anvers*
BZ|latinamerika|Belize|belize*
BJ|afrika|Benin|benin*;cotonou
BT|guneyasya|Bhutan|bhutan*;butan*
BO|latinamerika|Bolivya|bolivia*;bolivya*
BA|avrupa|Bosna-Hersek|bosnia*;sarajevo*;republika srpska;banja luka;bosna*;saraybosna*
BW|afrika|Botsvana|botswana*;gaborone;botsvana*
BR|latinamerika|Brezilya|brazil*;brasilia;rio de janeiro;sao paulo;lula;bolsonaro*;brezilya*
BN|asyapasifik|Brunei|brunei*
BG|avrupa|Bulgaristan|bulgaria*;bulgaristan*;bulgar;plovdiv
BF|afrika|Burkina Faso|burkina*;ouagadougou
BI|afrika|Burundi|burundi*;bujumbura
CV|afrika|Yeşil Burun|cape verde;cabo verde;yeşil burun*
KH|asyapasifik|Kamboçya|cambodia*;phnom penh;hun manet;kamboçya*
CM|afrika|Kamerun|cameroon*;yaounde;kamerun*
CA|kuzeyamerika|Kanada|canada*;canadian*;ottawa;toronto;montreal;vancouver;nunavut;carney;kanada*
CF|afrika|Orta Afrika Cumhuriyeti|central african republic;bangui;orta afrika cumhuriyeti*
TD|afrika|Çad|C:Chad;C:Chadian*;n'djamena;ndjamena;çad
CL|latinamerika|Şili|chile;chilean*;santiago de chile;valparaiso;şili*
CN|asyapasifik|Çin|china;chinese;beijing;xi jinping;shanghai;C:Xi;çin;çinli*;pekin*;şi cinping*;şanghay*
CO|latinamerika|Kolombiya|colombia*;bogota;medellin;barranquilla;gustavo petro;kolombiya*
KM|afrika|Komorlar|comoros;komor*
CD|afrika|Kongo DC|democratic republic of the congo;democratic republic of congo;dr congo;drc;congolese;kinshasa*;goma;congo;tshisekedi*;kongo demokratik*;kongo;kongolu*;kinşasa*
CG|afrika|Kongo Cumhuriyeti|republic of the congo;republic of congo;congo-brazzaville;brazzaville;kongo cumhuriyeti*
CR|latinamerika|Kosta Rika|costa rica*;kosta rika*
CI|afrika|Fildişi Sahili|ivory coast;cote d'ivoire;ivorian*;abidjan;fildişi*
HR|avrupa|Hırvatistan|croatia*;zagreb;hırvatistan*;hırvat
CU|latinamerika|Küba|cuba;cuban*;havana;küba*
CY|avrupa|Kıbrıs|cyprus;cypriot*;nicosia;kıbrıs*;lefkoşa*
CZ|avrupa|Çekya|czech*;prague;brno;çekya*;çek cumhuriyeti*;prag
DK|avrupa|Danimarka|denmark;danish;copenhagen;danimarka*;kopenhag*
DJ|afrika|Cibuti|djibouti*;cibuti*
DM|latinamerika|Dominika|C:Dominica
DO|latinamerika|Dominik Cumhuriyeti|dominican republic;santo domingo;dominik cumhuriyeti*
EC|latinamerika|Ekvador|ecuador*;quito;guayaquil;ekvador*;noboa
EG|ortadogu|Mısır|egypt*;cairo;el-sisi;sisi;C:Mısır*;kahire*
SV|latinamerika|El Salvador|el salvador;salvadoran*;bukele*
GQ|afrika|Ekvator Ginesi|equatorial guinea;ekvator ginesi*
ER|afrika|Eritre|eritrea*;asmara;eritre*
EE|avrupa|Estonya|estonia*;tallinn*;tartu;estonya*
SZ|afrika|Esvatini|eswatini;swaziland;esvatini
ET|afrika|Etiyopya|ethiopia*;addis ababa;tigray*;amhara*;abiy;etiyopya*
FJ|asyapasifik|Fiji|fiji*
FI|avrupa|Finlandiya|finland;finnish;helsinki;finlandiya*
FR|avrupa|Fransa|france;french;paris;macron*;elysee;fransa*;fransız*
GA|afrika|Gabon|gabon*;libreville
GM|afrika|Gambiya|gambia*;banjul;gambiya*
GE|avrasya|Gürcistan|C:Georgia;tbilisi;batumi;gürcistan*;tiflis*;gürcü*;batum*
DE|avrupa|Almanya|germany;german;germans;berlin*;merz;bundestag;hamburg;munich;cologne;almanya*;alman;almanlar*;münih*;köln*
GH|afrika|Gana|ghana*;accra;gana;ganalı*
GR|avrupa|Yunanistan|greece;greek*;athens;crete;mitsotakis;yunanistan*;yunan;atina*;girit*
GD|latinamerika|Grenada|grenada*
GT|latinamerika|Guatemala|guatemala*
GN|afrika|Gine|guinea(?![\s\-]+bissau);conakry;gine(?![\s\-]+bissau)
GW|afrika|Gine-Bissau|guinea-bissau;guinea bissau;bissau;gine-bissau
GY|latinamerika|Guyana|guyana*
HT|latinamerika|Haiti|haiti*;port-au-prince
HN|latinamerika|Honduras|honduras*;tegucigalpa
HU|avrupa|Macaristan|hungary;hungarian*;budapest*;orban*;debrecen;szeged;macaristan*;macar
IS|avrupa|İzlanda|iceland*;reykjavik*;izlanda*
IN|guneyasya|Hindistan|india;indian;indians;new delhi;delhi;mumbai;bengaluru;kolkata;chennai;assam;karnataka;kerala;modi;kashmir*;hindistan*;hint;hintli*;yeni delhi;keşmir*
ID|asyapasifik|Endonezya|indonesia*;jakarta*;prabowo*;bali;papua;endonezya*;cakarta*
IR|ortadogu|İran|iran*;tehran*;khamenei*;pezeshkian*;irgc;tahran*;hamaney*;pezeşkiyan*;devrim muhafız*
IQ|ortadogu|Irak|iraq*;baghdad*;erbil;kurdistan region;mosul;basra;kirkuk;irak*;bağdat*;musul*;kerkük*;ikby
IE|avrupa|İrlanda|ireland;irish;dublin*;C:Cork;donegal;galway;limerick;waterford;taoiseach;irlanda*
IL|ortadogu|İsrail|israel*;tel aviv;jerusalem;netanyahu*;idf;knesset;israil*;kudüs*
IT|avrupa|İtalya|italy;italian*;rome;meloni*;naples;milan;sicily;italya*;roma;italyan*;napoli;milano;sicilya*
JM|latinamerika|Jamaika|jamaica*;jamaika*
JP|asyapasifik|Japonya|japan*;tokyo*;okinawa*;hokkaido;takaichi*;japonya*;japon;japonlar*
JO|ortadogu|Ürdün|C:Jordan;jordanian*;amman;ürdün*
KZ|avrasya|Kazakistan|kazakh*;astana;almaty;tokayev*;kazakistan*;kazak
KE|afrika|Kenya|kenya*;nairobi*;ruto;mombasa
KI|asyapasifik|Kiribati|kiribati*
KP|asyapasifik|Kuzey Kore|north korea*;pyongyang*;kim jong*;kuzey kore*
KR|asyapasifik|Güney Kore|south korea*;seoul*;korea*;lee jae*;jeju;güney kore*;seul*;kore
XK|avrupa|Kosova|kosovo*;pristina;kosova*;priştine*
KW|ortadogu|Kuveyt|kuwait*;kuveyt*
KG|avrasya|Kırgızistan|kyrgyz*;bishkek;kırgız*
LA|asyapasifik|Laos|laos;vientiane
LV|avrupa|Letonya|latvia*;riga;daugavpils;liepaja;letonya*
LB|ortadogu|Lübnan|lebanon*;lebanese;beirut*;hezbollah*;lübnan*;beyrut*;hizbullah*
LS|afrika|Lesotho|lesotho*
LR|afrika|Liberya|liberia*;monrovia;liberya*
LY|ortadogu|Libya|libya*;tripoli*;benghazi*;haftar*;trablus*;bingazi*;hafter*
LI|avrupa|Lihtenştayn|liechtenstein*;lihtenştayn*
LT|avrupa|Litvanya|lithuania*;vilnius*;kaunas;klaipeda;litvanya*
LU|avrupa|Lüksemburg|luxembourg*;lüksemburg*
MG|afrika|Madagaskar|madagascar*;antananarivo;madagaskar*
MW|afrika|Malavi|malawi*;lilongwe;malavi*
MY|asyapasifik|Malezya|malaysia*;kuala lumpur;sarawak;sabah;borneo;anwar;malezya*
MV|guneyasya|Maldivler|maldiv*
ML|afrika|Mali|C:Mali(?!\s+(?:kriz|yıl|yardım|destek|disiplin|politika|tablo|piyasa|kural|açık|durum|sorun|kaynak|baskı|istikrar|kurum|işlem|sektör|hizmet|müşavir|suç|polis|şube|denetim|müdür|işler|konular|bakımdan|yük|veri|güç|tatbikat|takvim|dengeler));malian*;bamako*
MT|avrupa|Malta|C:Malta;maltese;gozo
MH|asyapasifik|Marshall Adaları|marshall islands;marshall adaları*
MR|afrika|Moritanya|mauritania*;nouakchott;moritanya*
MU|afrika|Mauritius|mauritius*
MX|latinamerika|Meksika|mexico*;mexican*;sheinbaum*;tijuana;monterrey;sinaloa;meksika*
FM|asyapasifik|Mikronezya|micronesia*;pohnpei;mikronezya*
MD|avrupa|Moldova|moldova*;chisinau;transnistria*;gagauz*;kişinev*;transdinyester*
MC|avrupa|Monako|C:Monaco;monako*
MN|asyapasifik|Moğolistan|mongolia*;ulaanbaatar;moğolistan*
ME|avrupa|Karadağ|montenegr*;podgorica;kotor;karadağ*
MA|ortadogu|Fas|morocco*;moroccan*;rabat;casablanca;marrakech*;fas;faslı*
MZ|afrika|Mozambik|mozambi*;maputo;cabo delgado;mozambik*
MM|asyapasifik|Myanmar|myanmar*;burma*;burmese;naypyidaw;yangon;rakhine;kachin;karen state;shan state;min aung hlaing
NA|afrika|Namibya|namibia*;windhoek;namibya*
NR|asyapasifik|Nauru|nauru*
NP|guneyasya|Nepal|nepal*;kathmandu;katmandu
NL|avrupa|Hollanda|netherlands;dutch;amsterdam*;rotterdam;the hague;hollanda*;lahey*
NZ|asyapasifik|Yeni Zelanda|new zealand*;C:NZ;wellington;auckland;christchurch;otago;waikato;yeni zelanda*
NI|latinamerika|Nikaragua|nicaragua*;managua;nikaragua*
NE|afrika|Nijer|niger;nigerien*;niamey;agadez;nijer
NG|afrika|Nijerya|nigeria*;abuja;lagos;tinubu*;boko haram;kano;nijerya*
MK|avrupa|Kuzey Makedonya|north macedonia*;skopje;kuzey makedonya*;üsküp*
NO|avrupa|Norveç|norway;norwegian*;oslo;bergen;stavanger;norveç*
OM|ortadogu|Umman|C:Oman;omani;muscat;umman*
PK|guneyasya|Pakistan|pakistan*;islamabad*;karachi;lahore;balochistan*;baluchistan*;khyber*;peshawar;shehbaz;belucistan*
PW|asyapasifik|Palau|C:Palau
PS|ortadogu|Filistin|palestin*;gaza*;west bank;ramallah;bethlehem;nablus*;filistin*;gazze*;batı şeria*;beytüllahim*
PA|latinamerika|Panama|panama*
PG|asyapasifik|Papua Yeni Gine|papua new guinea;port moresby;papua yeni gine*
PY|latinamerika|Paraguay|paraguay*;asuncion
PE|latinamerika|Peru|C:Peru;peruvian*;lima;arequipa
PH|asyapasifik|Filipinler|philippine*;filipino*;manila*;mindanao;cebu;davao;filipin*
PL|avrupa|Polonya|poland;C:Polish;warsaw*;krakow;tusk;polonya*;varşova*;polonyalı*
PT|avrupa|Portekiz|portugal*;portuguese;lisbon*;madeira;azores;portekiz*;lizbon*
QA|ortadogu|Katar|qatar*;doha;katar*
RO|avrupa|Romanya|romania*;bucharest*;cluj;iasi;romanya*;bükreş*
RU|avrasya|Rusya|russia*;moscow*;kremlin*;putin*;lavrov*;st petersburg;siberia*;chechnya;rusya*;rus;ruslar*;moskova*;sibirya*;çeçenistan*
RW|afrika|Ruanda|rwanda*;kigali;kagame*;ruanda*
KN|latinamerika|Saint Kitts ve Nevis|saint kitts*;st kitts
LC|latinamerika|Saint Lucia|saint lucia*;st lucia
VC|latinamerika|Saint Vincent|saint vincent*
WS|asyapasifik|Samoa|C:Samoa;samoan
SM|avrupa|San Marino|san marino
ST|afrika|São Tomé|sao tome*
SA|ortadogu|Suudi Arabistan|saudi*;riyadh*;mohammed bin salman;bin salman;suudi*;riyad*
SN|afrika|Senegal|senegal*;dakar
RS|avrupa|Sırbistan|serbia*;serbian*;belgrade*;vucic*;novi sad;sırbistan*;sırp;belgrad*
SC|afrika|Seyşeller|seychelles;seyşel*
SL|afrika|Sierra Leone|sierra leone*;freetown
SG|asyapasifik|Singapur|singapore*;singapur*
SK|avrupa|Slovakya|slovakia*;slovak;bratislava;fico;kosice;slovakya*
SI|avrupa|Slovenya|slovenia*;slovene;ljubljana;koper;slovenya*
SB|asyapasifik|Solomon Adaları|solomon islands;solomon adaları*
SO|afrika|Somali|somali*;mogadishu*;al-shabaab;al shabaab;puntland;mogadişu*;eş-şebab*
ZA|afrika|Güney Afrika|south africa*;johannesburg;cape town;pretoria;ramaphosa*;soweto;durban;güney afrika*
SS|afrika|Güney Sudan|south sudan*;juba;güney sudan*
ES|avrupa|İspanya|spain;spanish;madrid*;catalonia*;catalan*;barcelona;galicia;seville;sevilla;basque;ispanya*;ispanyol*;katalonya*;bask bölge*
LK|guneyasya|Sri Lanka|sri lanka*;colombo
SD|afrika|Sudan|sudan;sudanese;khartoum*;darfur*;el fasher;rapid support forces;hartum*;sudanlı*;hızlı destek kuvvet*
SR|latinamerika|Surinam|suriname*;surinam*
SE|avrupa|İsveç|sweden;swedish;stockholm*;gothenburg;malmo;isveç*
CH|avrupa|İsviçre|switzerland;swiss;geneva*;bern;zurich;lausanne;isviçre*;cenevre*
SY|ortadogu|Suriye|syria*;damascus*;aleppo;idlib;sharaa*;suriye*;şam;halep*
TW|asyapasifik|Tayvan|taiwan*;taipei*;tayvan*
TJ|avrasya|Tacikistan|tajik*;dushanbe;tacikistan*
TZ|afrika|Tanzanya|tanzania*;dodoma;dar es salaam;zanzibar;tanzanya*
TH|asyapasifik|Tayland|thailand;thai;bangkok*;phuket;chiang mai;chiang rai;tayland*
TL|asyapasifik|Doğu Timor|timor-leste;east timor;doğu timor*
TG|afrika|Togo|C:Togo;togolese;lome
TO|asyapasifik|Tonga|C:Tonga
TT|latinamerika|Trinidad ve Tobago|trinidad*
TN|ortadogu|Tunus|tunisia*;tunis;saied;tunus*
TR|turkiye|Türkiye|C:Turkey(?![\s\-]+(?:Day|Dinner|Sandwich|Crown|Breast|Recipe|Farm|Trot|Curry|Leftover));turkish;türkiye*;turkiye*;türk;türkler*;ankara*;istanbul*;erdoğan*;erdogan*;izmir*;trabzon*;bursa;antalya*;hakan fidan;tbmm;ak parti*;chp;mhp;dem parti*;türk dışişleri*
TM|avrasya|Türkmenistan|turkmen*;ashgabat;türkmen*;aşkabat*
TV|asyapasifik|Tuvalu|tuvalu*
UG|afrika|Uganda|uganda*;kampala;museveni*
UA|avrupa|Ukrayna|ukrain*;kyiv*;kiev*;zelensky*;zelenskiy*;zelenski*;kharkiv*;odesa*;odessa*;donbas*;donetsk*;luhansk*;zaporizh*;kherson*;crimea*;ukrayna*;harkov*;C:Kırım*;herson*;zaporijya*
AE|ortadogu|BAE|united arab emirates;uae;emirati*;abu dhabi;dubai*;sharjah*;birleşik arap emirlik*;C:BAE;abu dabi*
GB|avrupa|Birleşik Krallık|united kingdom;C:UK;C:U\.K\.;britain*;british;england;scotland;scottish;wales;welsh;london*;starmer*;downing street;northern ireland;manchester;liverpool;birmingham;bristol;belfast;birleşik krallık*;ingiltere*;ingiliz*;londra*;iskoçya*;galler*;kuzey irlanda*
US|kuzeyamerika|ABD|united states;C:US;C:U\.S\.;C:USA;america;american*;washington;white house;pentagon*;trump*;capitol hill;wall street;federal reserve;new york*;C:NYC;california*;texas*;florida*;chicago*;los angeles;san francisco;seattle;boston;miami;atlanta;alaska*;hawaii*;honolulu;abd;amerika birleşik devlet*;amerikan;amerikalı*;beyaz saray*;teksas*;kaliforniya*;new mexico
UY|latinamerika|Uruguay|uruguay*;montevideo;paysandu
UZ|avrasya|Özbekistan|uzbek*;tashkent;mirziyoyev*;özbekistan*;özbek;taşkent*
VU|asyapasifik|Vanuatu|vanuatu*
VA|avrupa|Vatikan|vatican*;holy see;vatikan*
VE|latinamerika|Venezuela|venezuela*;caracas;maduro*;carabobo;venezuela
VN|asyapasifik|Vietnam|vietnam*;viet nam;hanoi*;ho chi minh;saigon
YE|ortadogu|Yemen|yemen*;houthi*;sanaa;aden;husi*
ZM|afrika|Zambiya|zambia*;lusaka;zambiya*
ZW|afrika|Zimbabve|zimbabwe*;harare;bulawayo;zimbabve*
HK|asyapasifik|Hong Kong|hong kong*
EH|ortadogu|Batı Sahra|western sahara;sahrawi*;polisario*;batı sahra*
PR|latinamerika|Porto Riko|puerto ric*;porto riko*
GL|kuzeyamerika|Grönland|greenland*;nuuk;grönland*
--|kuresel|-|latin america*;south america*;central america*;north america*;latin amerika*;güney amerika*;orta amerika*;kuzey amerika*;american samoa;volker türk;volker turk;south china morning post;new york times;washington post;wall street journal;los angeles times;financial times;the times of india;kyiv independent;jerusalem post;times of israel;brussels times;hindustan times
"""

ULKELER: dict[str, tuple[str, str]] = {}
_etiketli = []
for _satir in _ULKE_TABLOSU.strip().splitlines():
    _iso, _bolge, _ad, _desenler = _satir.split("|", 3)
    if _iso != "--":
        ULKELER[_iso] = (_ad, _bolge)
    _etiketli.append((_iso, _desenler))
_ULKE_ESLESTIRICI = Eslestirici(_etiketli)



# Dilde başka anlama gelen ya da diller.py'de elle yazılmış ülke adları (ör. Sırpça "mali" = küçük)
_AD_YASAK = {"es": "GE", "pt": "GE", "it": "GE", "ro": "GE", "pl": "DK", "fi": "OM", "sr": "ML", "hr": "ML", "sl": "ML",
             "sk": "ML", "cs": "ML", "hu": "ML", "lv": "ML", "ko": "IN SD IR OM ML", "ar": "ML BJ OM"}
_EKLI_DILLER = set("ru uk bg sr hr pl sk cs sl lt lv et fi hu el ro ka".split())  # ad çekimi olan diller


def _ad_deseni(ad: str, dil: str) -> str:
    ad = ad.split(" (")[0].replace(".", r"\.")
    if ad.isupper() and not _HECE_YAZI.search(ad):
        return "C:" + ad
    if dil == "ja" and re.fullmatch("[ァ-ヴー]+", ad):
        return "(?<![ァ-ヴー])%s(?![ァ-ヴー])" % ad  # タイ (Tayland) ≠ タイトル
    if dil in _EKLI_DILLER:
        ad = " ".join(k if len(k) < 5 else re.sub("[aeiouyąęăîаеиоуыэюяйьαεηιουωςάέίύ]$", "", k) + "*" for k in ad.split())
    return ad


@lru_cache(maxsize=None)
def _ulke_eslestiricileri(dil: str, kaynak_iso: str) -> list:
    """(eşleştirici, özel_ad_mı) listesi: özel adlar metinde büyük harfle başlamalıdır."""
    if dil in ("en", "tr"):
        liste = [(_ULKE_ESLESTIRICI, False)]
    else:
        adlar = json.loads((KAYNAK_DIZIN / "ulke_adlari.json").read_text(encoding="utf-8")).get(dil, {})
        yasak = _AD_YASAK.get(dil, "").split()
        ozel = [(iso, ";".join(_ad_deseni(a, dil) for a in ad.split(";"))) for iso, ad in adlar.items() if iso not in yasak]
        sifat, iso = [], ""
        for p in ULKE.get(AYNI.get(dil, dil), "").split(";"):
            m = re.match(r"([A-Z]{2}|--):(.+)", p)
            iso, p = m.groups() if m else (iso, p)
            sifat.append((iso, p))
        liste = [(_ULKE_ESLESTIRICI, True), (Eslestirici(ozel), True), (Eslestirici(sifat), False)]
    if kaynak_iso in YER:
        ozel, _, siradan = YER[kaynak_iso].partition(" | ")
        liste += [(Eslestirici([(kaynak_iso, ozel)]), True), (Eslestirici([(kaynak_iso, siradan)]), False)]
    return liste


def ulke_bul(metinler, kaynak_iso: str = "") -> Counter:
    """Metinlerde ADI GEÇEN ülkeleri sayar. metinler: (dil, çarpan, küçük harfli, büyük harfli).

    kaynak_iso yalnızca yerel yer adlarını doğru ülkeye bağlamak içindir ("Córdoba" Arjantin gazetesinde Arjantin'dir);
    metinde yer adı yoksa kaynağın ülkesi SAYILMAZ.
    """
    sayac: Counter = Counter()
    for dil, carpan, mk, mb in metinler:
        bulunan = []
        for eslestirici, ozel_ad in _ulke_eslestiricileri(dil, kaynak_iso):
            for iso, eslesen, bas in eslestirici.bul(mk, mb):
                if ozel_ad and len(mk) == len(mb) and mb[bas].islower():
                    continue
                bulunan.append((-len(eslesen), bas, iso))
        dolu = set()  # uzun eşleşme kısayı örter: "Papua Yeni Gine" içindeki "Gine" sayılmaz
        for eksi_uzunluk, bas, iso in sorted(bulunan):
            aralik = range(bas, bas - eksi_uzunluk)
            if not dolu.isdisjoint(aralik):
                continue
            dolu.update(aralik)
            if iso != "--" and not (iso == "GE" and kaynak_iso == "US"):  # ABD kaynaklarında "Georgia" eyalettir
                sayac[iso] += carpan
    return sayac


def belirgin(ulk: Counter) -> Counter:
    """Şöyle bir anılan ülkeleri eler: en çok geçenin beşte birinden az geçen sayılmaz."""
    esik = max(ulk.values(), default=0) / 5
    return Counter({iso: n for iso, n in ulk.items() if n >= esik})


def _ulke_kokleri() -> set:
    """Kümeleme birleştirmesinde içerik dışı sayılacak ülke/şehir kelimelerinin 5 harflik kökleri."""
    kokler = set()
    for satir in _ULKE_TABLOSU.strip().splitlines():
        iso, _b, ad, desenler = satir.split("|", 3)
        if iso == "--":
            continue
        for p in [ad] + desenler.split(";"):
            p = p.replace("C:", "")
            ilk = re.split(r"[^\wçğışöüä]", normal(p))[0]
            if len(ilk) >= 3:
                kokler.add(ilk[:5])
    return kokler


ULKE_KOKLERI = _ulke_kokleri()


def ulke_bolgesi(iso: str) -> str:
    return ULKELER.get(iso, ("", "kuresel"))[1]


# ================================================================ CİDDİYET
_CIDDIYET = [
    (3, """death toll;dozens killed;dozens dead;dozens of people;hundreds killed;hundreds dead;thousands killed;
massacre*;genocide;coup;coup attempt;declares war;declared war;invasion;invade*;nuclear attack;nuclear strike;
nuclear test;martial law;state of emergency;assassinat*;tsunami*;earthquake*;magnitude;terror attack*;
terrorist attack*;mass shooting;plane crash*;pandemic;famine;ölü sayısı*;can kaybı*;onlarca kişi*;
yüzlerce kişi*;binlerce kişi*;katliam*;soykırım*;darbe girişim*;darbe;savaş ilan*;işgal*;istila*;
nükleer saldırı*;nükleer deneme*;sıkıyönetim*;olağanüstü hal*;suikast*;deprem*;büyüklüğünde;
terör saldırı*;uçak düştü*;uçak kaza*;kıtlık*"""),
    (2, """killed;kills;killing;dead;deaths;died;airstrike*;air strike*;drone strike*;missile*;rocket attack*;
bombing*;explosion*;blast;attack*;ceasefire;truce;hostage*;sanction*;election result*;wins election;
won the election;resign*;ousted;impeach*;arrested;flood*;hurricane*;typhoon*;cyclone*;wildfire*;
landslide*;outbreak*;epidemic*;evacuat*;emergency;crash*;escalat*;öldü;öldürül*;hayatını kaybet*;
hava saldırı*;füze*;roket*;bombalı*;patlama*;saldırı*;ateşkes*;rehine*;yaptırım*;seçim sonuç*;
seçimi kazan*;istifa*;görevden alın*;azil*;tutuklan*;sel;sel felaket*;kasırga*;tayfun*;orman yangın*;
heyelan*;salgın*;acil durum*;kaza;kazada*;kazası*;kazalar*;tırman*"""),
    (1, """talks;summit*;protest*;inflation;interest rate*;tariff*;court;verdict*;strike;warn*;threat*;crisis;
tension*;clash*;görüşme*;zirve*;protesto*;enflasyon*;faiz*;gümrük vergi*;mahkeme*;grev*;uyar*;tehdit*;
kriz*;gerilim*;çatış*"""),
]
_CID_ESLESTIRICI = Eslestirici([(str(s), d) for s, d in _CIDDIYET])

_SAYI = r"(\d{1,3}(?:[.,]\d{3})+|\d+)"
_KAYIP_RX = [
    re.compile(_SAYI + r"\s+(?:people\s+|civilians\s+|persons\s+|soldiers\s+|migrants\s+|children\s+|"
               r"palestinians\s+|israelis\s+|ukrainians\s+|russians\s+)?(?:were\s+|are\s+|have\s+been\s+)?"
               r"(?:killed|dead|died|deaths|lives\s+lost)\b"),
    re.compile(r"(?:killing|kills|killed)\s+(?:at\s+least\s+)?" + _SAYI),
    re.compile(r"(?:en\s+az\s+)?" + _SAYI + r"\s+(?:kişi|sivil|asker|göçmen|çocuk|kişinin)?\s*"
               r"(?:öldü|öldürüldü|hayatını\s+kaybetti|can\s+verdi|ölü)"),
    re.compile(r"(?:ölü|can\s+kaybı)\s+sayısı\s+" + _SAYI),
    re.compile(r"death\s+toll\s+(?:rises\s+to\s+|climbs\s+to\s+|reaches\s+|of\s+|hits\s+)?" + _SAYI),
]
_KELIME_SAYI = {"dozens": 24, "hundreds": 200, "thousands": 2000, "onlarca": 24, "yüzlerce": 200,
                "binlerce": 2000}


def ciddiyet(metin_k: str, metin_b: str = "") -> tuple[int, int]:
    """(en yüksek ciddiyet seviyesi 0-3, tahmini kayıp sayısı) döndürür."""
    seviye = 0
    for etiket, *_ in _CID_ESLESTIRICI.bul(metin_k, metin_b):
        seviye = max(seviye, int(etiket))
        if seviye == 3:
            break
    kayip = 0
    for rx in _KAYIP_RX:
        for m in rx.finditer(metin_k):
            try:
                n = int(re.sub(r"[.,]", "", m.group(1)))
            except (ValueError, IndexError):
                continue
            if 0 < n < 2_000_000 and not (1900 <= n <= 2100):
                kayip = max(kayip, n)
    if kayip == 0:
        for kelime, n in _KELIME_SAYI.items():
            if re.search(r"\b%s\b[^.]{0,40}\b(?:killed|dead|died|öldü|hayatını|ölü)\b" % kelime, metin_k):
                kayip = max(kayip, n)
    return seviye, kayip


def kayip_puani(kayip: int) -> float:
    return min(6.0, math.log10(kayip + 1) * 2.4) if kayip else 0.0


# ================================================================ DURAK KELİMELER (kümeleme için)
DURAK = set(normal(k) for k in """
ve ile bir bu şu o da de mi mı mu mü ne için gibi kadar ama ancak fakat veya ya hem daha çok en az
olarak sonra önce yeni son ilk iki üç dört beş on yüz bin milyon milyar yıl yılı yılın gün günü hafta ay
bugün dün yarın şimdi artık hala hâlâ yine bile tüm bütün her hiç bazı birçok diğer aynı kendi
olan olduğu olduğunu olması oldu olur olacak olabilir oluyor edildi edilen eden etti ediyor etmek
yaptı yapılan yapıldı yaptığı yapıyor dedi diyor açıkladı söyledi bildirdi belirtti iddia göre
üzerine üzerinde karşı karşısında arasında içinde dışında sırasında nedeniyle rağmen dair ilişkin
hakkında yönelik nasıl neden niçin kim hangi nerede ise ki şey mı değil var yok çünkü böyle
the a an of to in on for with at by from as is are was were be been being has have had after over
amid says said say new more most than this that these those its it his her their they he she we
you not no but or and into about up out off down will would could should can may might must
just also how why what who when where which while during against under between before first
last two three one year years day days week month time back still now get gets got make makes
report reports reported according latest live update updates news watch video photos via
les des une est dans pour sur par pas plus avec que qui aux del los las por para con una sus
die der das und mit von für auf den ist ein eine nicht sich
""".split())
