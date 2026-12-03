import re
import unicodedata

from vaka.rapor import kol_farki, markdown


def _sonuc(vaka, kol, gecen, kosu):
    return {"id": vaka, "kol": kol, "gecen": gecen, "kosu": kosu, "gecti": gecen == kosu}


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


def _orneklem_farki_bildiriliyor(bolum):
    return any(
        re.search(r"\b(?:orneklem|deneme|kosu)\w*\b", satir)
        and re.search(r"\b(?:farkli\w*|esit\s+degil\w*|esitsiz\w*)\b", satir)
        for satir in _sadelestir(bolum).splitlines()
    )


def _payda_gorunuyor(bolum, payda):
    return re.search(
        rf"(?:\b1\s*/\s*{payda}\b|\bn\s*[:=]\s*{payda}\b|\b{payda}\s+(?:deneme|kosu)\b)",
        _sadelestir(bolum),
    ) is not None


def test_markdown_esit_olmayan_orneklemleri_karsilastirma_bolumunde_gosterir():
    sonuc = [_sonuc("sentetik-a", "baglam", 1, 2), _sonuc("sentetik-a", "baglamsiz", 1, 1)]

    bolum = _karsilastirma_bolumu(markdown("ajan", sonuc))

    assert "sentetik-a" in bolum
    assert _orneklem_farki_bildiriliyor(bolum) or (
        _payda_gorunuyor(bolum, 2) and _payda_gorunuyor(bolum, 1)
    ), f"Karşılaştırma bölümü 1/2 ve 1/1 için örneklem farkını göstermiyor:\n{bolum}"


def test_markdown_esit_orneklemleri_karsilastirir_ve_fark_uyarisi_vermez():
    sonuc = [_sonuc("sentetik-a", "baglam", 1, 2), _sonuc("sentetik-a", "baglamsiz", 2, 2)]

    bolum = _karsilastirma_bolumu(markdown("ajan", sonuc))

    assert "sentetik-a" in bolum
    assert not _orneklem_farki_bildiriliyor(bolum)


def test_farkli_vaka_kimlikleri_karsilastirilmaz():
    sonuc = [_sonuc("sentetik-a", "baglam", 1, 2), _sonuc("sentetik-b", "baglamsiz", 1, 1)]

    assert kol_farki(sonuc) == []
    bolum = _karsilastirma_bolumu(markdown("ajan", sonuc))
    assert "sentetik-a" not in bolum
    assert "sentetik-b" not in bolum
