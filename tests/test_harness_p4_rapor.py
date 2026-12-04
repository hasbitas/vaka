import re
import unicodedata

from vaka.rapor import kol_farki, markdown


def _sonuc(vaka, kol, gecen, kosu):
    return {"id": vaka, "kol": kol, "gecen": gecen, "kosu": kosu, "gecti": None if kosu == 0 else gecen == kosu}


def _sadelestir(metin):
    metin = unicodedata.normalize("NFKD", metin.casefold().replace("ı", "i"))
    return "".join(harf for harf in metin if not unicodedata.combining(harf))


def _karsilastirma_bolumu(rapor):
    basliklar = list(re.finditer(r"(?m)^ {0,3}(#{1,6})[ \t]+([^\r\n]+)", rapor))
    for sira, baslik in enumerate(basliklar):
        ad = _sadelestir(baslik[2])
        if not re.search(r"baglam.*(?:katki|fark)|karsilastir|kol\s+fark", ad):
            continue
        bitis = next(
            (sonraki.start() for sonraki in basliklar[sira + 1:] if len(sonraki[1]) <= len(baslik[1])),
            len(rapor),
        )
        return rapor[baslik.end():bitis]
    return ""


def _vaka_satiri(bolum, vaka):
    basliklar = []
    satirlar = []
    for satir in bolum.splitlines():
        if "|" not in satir:
            basliklar = []
            continue
        hucreler = [hucre.strip() for hucre in satir.strip().removeprefix("|").removesuffix("|").split("|")]
        adlar = [_sadelestir(hucre) for hucre in hucreler]
        if {"vaka", "baglam", "baglamsiz", "fark"}.issubset(adlar):
            basliklar = adlar
        elif basliklar and len(hucreler) == len(basliklar):
            veri = dict(zip(basliklar, hucreler))
            if veri["vaka"].strip("`") == vaka:
                satirlar.append(veri)
    assert len(satirlar) == 1, f"{vaka} için tek karşılaştırma satırı bekleniyor:\n{bolum}"
    return satirlar[0]


def _orneklem_farki_bildiriliyor(bolum):
    ozne = r"(?:orneklem(?:ler|\s+buyuklukleri)?|(?:deneme|kosu)\s+sayilari)"
    yuklem = r"(?:farkli(?:dir)?|esit\s+degil(?:dir)?|esitsiz(?:dir)?)"
    return any(
        re.fullmatch(rf"(?:uyari\s*:\s*)?{ozne}\s+{yuklem}[.!]?", satir.strip(" \t-*>_").replace("**", ""))
        for satir in _sadelestir(bolum).splitlines()
    )


def _payda_gorunuyor(orneklem, pay, payda):
    return re.fullmatch(
        rf"(?:{pay}\s*/\s*{payda}|n\s*[:=]\s*{payda}|{payda}\s+(?:deneme|kosu))",
        _sadelestir(orneklem).strip(),
    ) is not None


def _kolu_dogrula(hucre, gecen, kosu):
    eslesme = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(?:\s*\(([^()]+)\)|\s+([^()]+))?", hucre)
    assert eslesme, f"Kol hücresinde oran bekleniyor: {hucre!r}"
    oran, parantezli, yalin = eslesme.groups()
    assert float(oran) == gecen / kosu, hucre
    orneklem = parantezli or yalin
    if orneklem is None:
        return False
    assert _payda_gorunuyor(orneklem, gecen, kosu), f"Geçersiz örneklem: {hucre!r}"
    return True


def _farki_dogrula(hucre, beklenen):
    assert re.fullmatch(r"[+-][0-9]+(?:\.[0-9]+)?", hucre), f"İşaretli fark bekleniyor: {hucre!r}"
    assert float(hucre) == beklenen


def test_markdown_esit_olmayan_orneklemleri_karsilastirma_bolumunde_gosterir():
    sonuc = [_sonuc("sentetik-a", "baglam", 1, 2), _sonuc("sentetik-a", "baglamsiz", 1, 1)]

    bolum = _karsilastirma_bolumu(markdown("ajan", sonuc))

    satir = _vaka_satiri(bolum, "sentetik-a")
    baglam_paydasi = _kolu_dogrula(satir["baglam"], 1, 2)
    baglamsiz_paydasi = _kolu_dogrula(satir["baglamsiz"], 1, 1)
    _farki_dogrula(satir["fark"], 0.50 - 1.00)
    assert _orneklem_farki_bildiriliyor(bolum) or (
        baglam_paydasi and baglamsiz_paydasi
    ), f"Karşılaştırma bölümü 1/2 ve 1/1 için örneklem farkını göstermiyor:\n{bolum}"


def test_markdown_esit_orneklemleri_karsilastirir_ve_fark_uyarisi_vermez():
    sonuc = [_sonuc("sentetik-a", "baglam", 1, 2), _sonuc("sentetik-a", "baglamsiz", 2, 2)]

    bolum = _karsilastirma_bolumu(markdown("ajan", sonuc))

    satir = _vaka_satiri(bolum, "sentetik-a")
    _kolu_dogrula(satir["baglam"], 1, 2)
    _kolu_dogrula(satir["baglamsiz"], 2, 2)
    _farki_dogrula(satir["fark"], 0.50 - 1.00)
    assert not _orneklem_farki_bildiriliyor(bolum)


def test_farkli_vaka_kimlikleri_karsilastirilmaz():
    sonuc = [_sonuc("sentetik-a", "baglam", 1, 2), _sonuc("sentetik-b", "baglamsiz", 1, 1)]

    assert kol_farki(sonuc) == []
    bolum = _karsilastirma_bolumu(markdown("ajan", sonuc))
    assert "sentetik-a" not in bolum
    assert "sentetik-b" not in bolum


def test_orneklem_farki_uyarisi_olumsuzlamayi_ayirt_eder():
    assert _orneklem_farki_bildiriliyor("- Uyarı: Örneklemler farklı.")
    assert _orneklem_farki_bildiriliyor("Deneme sayıları eşit değildir.")
    assert not _orneklem_farki_bildiriliyor("Örneklemler farklı değildir.")


def test_payda_tam_orneklem_ifadesi_olarak_eslesir():
    assert _payda_gorunuyor("1/2", 1, 2)
    assert _payda_gorunuyor("1/1", 1, 1)
    assert not _payda_gorunuyor("1/2.5", 1, 2)
    assert not _payda_gorunuyor("1/1.7", 1, 1)
    assert not _payda_gorunuyor("1/2/3", 1, 2)


def test_kosu_yoksa_sonuc_belirsizdir_ve_karsilastirilmaz():
    kosmayan = _sonuc("sentetik-a", "baglam", 0, 0)
    assert kosmayan["gecti"] is None
    sonuc = [kosmayan, _sonuc("sentetik-a", "baglamsiz", 1, 1)]
    assert kol_farki(sonuc) == []
