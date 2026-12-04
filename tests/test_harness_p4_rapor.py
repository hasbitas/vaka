import re
import unicodedata

import pytest

from vaka.rapor import kol_farki, markdown


def _sonuc(vaka, kol, gecen, kosu):
    return {"id": vaka, "kol": kol, "gecen": gecen, "kosu": kosu, "gecti": None if kosu == 0 else gecen == kosu}


def _sadelestir(metin):
    metin = unicodedata.normalize("NFKD", metin.casefold().replace("ı", "i"))
    return "".join(harf for harf in metin if not unicodedata.combining(harf))


def _kodsuz_metin(metin):
    satirlar = []
    cit = ""
    for satir in metin.splitlines():
        eslesme = re.fullmatch(r" {0,3}(`{3,}|~{3,})(.*)", satir)
        if cit:
            if eslesme and eslesme[1].startswith(cit) and not eslesme[2].strip():
                cit = ""
        elif eslesme and (eslesme[1][0] == "~" or "`" not in eslesme[2]):
            cit = eslesme[1]
            satirlar.append("")
        else:
            satirlar.append(satir)
    return "\n".join(satirlar)


def _karsilastirma_bolumu(rapor):
    rapor = _kodsuz_metin(rapor)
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


def _tablo_hucreleri(satir):
    return [hucre.strip() for hucre in satir.strip().removeprefix("|").removesuffix("|").split("|")]


def _vaka_satirlari(bolum, vaka):
    zorunlu = {"vaka", "baglam", "baglamsiz", "fark"}
    basliklar = []
    satirlar = []
    satirlar_iter = iter(bolum.splitlines())
    for satir in satirlar_iter:
        if "|" not in satir:
            basliklar = []
            continue
        hucreler = _tablo_hucreleri(satir)
        if basliklar:
            assert len(hucreler) == len(basliklar), f"Geçersiz tablo satırı genişliği: {satir}"
            veri = dict(zip(basliklar, hucreler))
            kimlik = veri["vaka"]
            assert re.fullmatch(r"[^`]+|`[^`]+`", kimlik), f"Geçersiz vaka kimliği: {kimlik!r}"
            if kimlik in (vaka, f"`{vaka}`"):
                satirlar.append(veri)
            continue
        adlar = [_sadelestir(hucre) for hucre in hucreler]
        if zorunlu.issubset(adlar):
            assert all(adlar.count(baslik) == 1 for baslik in zorunlu), f"Tekrarlanan başlık: {satir}"
            ayraclar = _tablo_hucreleri(next(satirlar_iter, ""))
            assert len(ayraclar) == len(adlar) and all(re.fullmatch(r":?-{3,}:?", ayrac) for ayrac in ayraclar), (
                f"Geçersiz Markdown tablo ayracı: {ayraclar}"
            )
            basliklar = adlar
    return satirlar


def _vaka_satiri(bolum, vaka):
    satirlar = _vaka_satirlari(bolum, vaka)
    assert len(satirlar) == 1, f"{vaka} için tek karşılaştırma satırı bekleniyor:\n{bolum}"
    return satirlar[0]


def _vaka_satiri_yok(bolum, vaka):
    assert not _vaka_satirlari(bolum, vaka), f"Beklenmeyen karşılaştırma satırı: {vaka}"


def _orneklem_farki_bildiriliyor(bolum):
    ozne = r"(?:orneklem\w*(?:\s+buyuklu[kg]\w*)?|(?:deneme|kosu)\s+sayi(?:si|lari)\w*)"
    olumlu = r"(?:farkli\w*|esitsiz\w*|esit\s+degil\w*|fark\s+var\w*|farki\s*:\s*0*[1-9][0-9]*)"
    olumsuz = r"(?!\s*(?:\([^()]*\)\s*)?(?:degil|yok|olma|kullanilma|bulunma|gorulme)\w*\b)"
    ara = r"(?:\([^()]*\)|[^.!?,;|()\n])*?"
    metin = re.sub(r"[*_`]", "", _sadelestir(bolum))
    ifade = rf"\b{ozne}\b{ara}\b{olumlu}\b{olumsuz}|\b{olumlu}\s+(?>{ozne})\b{olumsuz}"
    return re.search(ifade, metin) is not None


def _payda_gorunuyor(orneklem, pay, payda):
    return re.fullmatch(
        rf"(?:{pay}\s*/\s*{payda}|n\s*[:=]\s*{payda}|{payda}\s+(?:deneme|ko[şs]u))",
        orneklem.strip(),
        re.IGNORECASE,
    ) is not None


def _kolu_dogrula(hucre, gecen, kosu):
    eslesme = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(?:\s*\(([^()]+)\)|\s+([^()]+))?", hucre)
    assert eslesme, f"Kol hücresinde oran bekleniyor: {hucre!r}"
    oran, parantezli, yalin = eslesme.groups()
    assert oran == f"{gecen / kosu:.2f}", hucre
    orneklem = parantezli or yalin
    if orneklem is None:
        return False
    assert _payda_gorunuyor(orneklem, gecen, kosu), f"Geçersiz örneklem: {hucre!r}"
    return True


def _farki_dogrula(hucre, baglam, baglamsiz):
    beklenen = baglam["gecen"] / baglam["kosu"] - baglamsiz["gecen"] / baglamsiz["kosu"]
    assert hucre == f"{beklenen:+.2f}"


def test_markdown_esit_olmayan_orneklemleri_karsilastirma_bolumunde_gosterir():
    sonuc = [_sonuc("sentetik-a", "baglam", 1, 2), _sonuc("sentetik-a", "baglamsiz", 1, 1)]

    bolum = _karsilastirma_bolumu(markdown("ajan", sonuc))

    satir = _vaka_satiri(bolum, "sentetik-a")
    baglam_paydasi = _kolu_dogrula(satir["baglam"], 1, 2)
    baglamsiz_paydasi = _kolu_dogrula(satir["baglamsiz"], 1, 1)
    _farki_dogrula(satir["fark"], *sonuc)
    assert _orneklem_farki_bildiriliyor(bolum) or (
        baglam_paydasi and baglamsiz_paydasi
    ), f"Karşılaştırma bölümü 1/2 ve 1/1 için örneklem farkını göstermiyor:\n{bolum}"


def test_markdown_esit_orneklemleri_karsilastirir_ve_fark_uyarisi_vermez():
    vakalar = [
        (_sonuc("sentetik-a", "baglam", 1, 2), _sonuc("sentetik-a", "baglamsiz", 2, 2)),
        (_sonuc("sentetik-b", "baglam", 1, 3), _sonuc("sentetik-b", "baglamsiz", 0, 3)),
    ]
    sonuc = [kol for vaka in vakalar for kol in vaka]

    bolum = _karsilastirma_bolumu(markdown("ajan", sonuc))

    for baglam, baglamsiz in vakalar:
        satir = _vaka_satiri(bolum, baglam["id"])
        for kol in (baglam, baglamsiz):
            _kolu_dogrula(satir[kol["kol"]], kol["gecen"], kol["kosu"])
        _farki_dogrula(satir["fark"], baglam, baglamsiz)
    assert not _orneklem_farki_bildiriliyor(bolum)


def test_farkli_vaka_kimlikleri_karsilastirilmaz():
    sonuc = [_sonuc("sentetik-a", "baglam", 1, 2), _sonuc("sentetik-b", "baglamsiz", 1, 1)]

    assert kol_farki(sonuc) == []
    bolum = _karsilastirma_bolumu(markdown("ajan", sonuc))
    assert "sentetik-a" not in bolum
    assert "sentetik-b" not in bolum


def test_orneklem_farki_uyarisi_olumsuzlamayi_ayirt_eder():
    assert _orneklem_farki_bildiriliyor("- Uyarı: Örneklemler farklı.")
    assert _orneklem_farki_bildiriliyor("Uyarı: Bu vakada deneme sayıları farklı (2 ve 1).")
    assert _orneklem_farki_bildiriliyor("Karşılaştırmada farklı örneklem büyüklükleri kullanıldı.")
    assert _orneklem_farki_bildiriliyor("Örneklem farkı: 2 ve 1.")
    assert _orneklem_farki_bildiriliyor("Deneme sayıları eşit değildir.")
    assert not _orneklem_farki_bildiriliyor("Örneklemler farklı değildir.")
    assert not _orneklem_farki_bildiriliyor("Bu vakada deneme sayıları farklı (2 ve 2) değildir.")
    assert not _orneklem_farki_bildiriliyor("Örneklem farkı: 0.")
    assert not _orneklem_farki_bildiriliyor("Farklı örneklem büyüklükleri kullanılmadı.")


_ORNEK_TABLO = "| vaka | baglam | baglamsiz | fark |\n|---|---|---|---|\n"


def test_gecerli_satir_bozuk_ikinci_satiri_gizlemez():
    gecerli = _ORNEK_TABLO + "| sentetik-a | 0.50 | 1.00 | -0.50 |\n"
    bozuk = gecerli + "| sentetik-a | 0.00 | 0.00 | +0.00 | fazla |\n"
    with pytest.raises(AssertionError, match="satırı genişliği"):
        _vaka_satiri(bozuk, "sentetik-a")


def test_vaka_kimliginde_ters_tirnaklar_eslesmelidir():
    assert _vaka_satiri(_ORNEK_TABLO + "| `sentetik-a` | 0.50 | 1.00 | -0.50 |", "sentetik-a")
    with pytest.raises(AssertionError, match="vaka kimliği"):
        _vaka_satiri(_ORNEK_TABLO + "| `sentetik-a | 0.50 | 1.00 | -0.50 |", "sentetik-a")


def test_citli_kod_baslik_veya_tablo_sayilmaz():
    baslik = "## Bağlamın katkısı\n"
    tablo = _ORNEK_TABLO + "| sentetik-a | 0.50 | 1.00 | -0.50 |\n"
    assert not _karsilastirma_bolumu(f"```text\n{baslik}{tablo}```\n")
    bolum = _karsilastirma_bolumu(f"{baslik}\n```text\n{tablo}```\n")
    with pytest.raises(AssertionError, match="tek karşılaştırma satırı"):
        _vaka_satiri(bolum, "sentetik-a")


def test_satir_yoklugu_kontrolu_beklenmeyen_karsilastirmayi_reddeder():
    bolum = _ORNEK_TABLO + "| sentetik-a | 0.00 | 1.00 | -1.00 |"
    with pytest.raises(AssertionError, match="Beklenmeyen karşılaştırma satırı"):
        _vaka_satiri_yok(bolum, "sentetik-a")


def test_payda_tam_orneklem_ifadesi_olarak_eslesir():
    assert _payda_gorunuyor("1/2", 1, 2)
    assert _payda_gorunuyor("1/1", 1, 1)
    assert not _payda_gorunuyor("1/2.5", 1, 2)
    assert not _payda_gorunuyor("1/1.7", 1, 1)
    assert not _payda_gorunuyor("1/2/3", 1, 2)
    assert not _payda_gorunuyor("１/２", 1, 2)
    assert _kolu_dogrula("0.33 (1/3)", 1, 3)


@pytest.mark.parametrize("kosmayan_kol", ["baglam", "baglamsiz"])
def test_kosu_yoksa_vaka_karsilastirilmaz(kosmayan_kol):
    kollar = ("baglam", "baglamsiz")
    kosan_kol = next(kol for kol in kollar if kol != kosmayan_kol)
    sonuc = [_sonuc("sentetik-a", kosmayan_kol, 0, 0), _sonuc("sentetik-a", kosan_kol, 1, 1)]
    assert kol_farki(sonuc) == []
    assert kol_farki(sonuc, orneklem_goster=True) == []

    kontrol = [_sonuc("sentetik-b", kol, 1, 1) for kol in kollar]
    bolum = _karsilastirma_bolumu(markdown("ajan", sonuc + kontrol))
    assert _vaka_satiri(bolum, "sentetik-b")
    _vaka_satiri_yok(bolum, "sentetik-a")
