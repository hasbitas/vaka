import pytest

from vaka.butce import Butce


@pytest.fixture
def ucuz_kosudan_sonra_acik_rezerv(tmp_path):
    defter = tmp_path / 'butce'
    sinir, tohum, ucuz_maliyet = 0.21, 0.10, 0.06
    ilk = Butce(sinir, defter, tahmini_kosu_usd=tohum)
    ikinci = Butce(sinir, defter, tahmini_kosu_usd=tohum)

    assert ilk.tahmin() == pytest.approx(tohum)
    ilk_kimlik = ilk.baslat()
    ikinci_kimlik = ikinci.baslat()
    assert ilk_kimlik is not None and ikinci_kimlik is not None
    assert ilk_kimlik != ikinci_kimlik
    assert ilk.ucustaki() == 2

    ilk.bitir(ilk_kimlik, ucuz_maliyet)
    assert ikinci.harcanan() == pytest.approx(ucuz_maliyet)
    assert ikinci.tahmin() == pytest.approx(ucuz_maliyet)
    assert ikinci.ucustaki() == 1
    assert ikinci.baslat() is None
    return ikinci, ikinci_kimlik, tohum, ucuz_maliyet


def test_c14_gp9_bilinmeyen_maliyet_ilk_rezervi_geri_acmaz(
    ucuz_kosudan_sonra_acik_rezerv,
):
    butce, kimlik, tohum, ucuz_maliyet = ucuz_kosudan_sonra_acik_rezerv

    butce.bitir(kimlik, None)

    assert butce.ucustaki() == 0
    assert butce.tahmin() == pytest.approx(ucuz_maliyet)
    assert butce.baslat() is None, 'Bilinmeyen maliyet ilk rezervi geri acmamali'
    assert butce.harcanan() == pytest.approx(ucuz_maliyet + tohum)


@pytest.mark.parametrize('kapanis', ['bilinen-sifir', 'iptal'])
def test_c14_gp9_sifir_ve_iptal_rezervi_serbest_birakir(
    ucuz_kosudan_sonra_acik_rezerv, kapanis,
):
    butce, kimlik, _, ucuz_maliyet = ucuz_kosudan_sonra_acik_rezerv

    if kapanis == 'bilinen-sifir':
        butce.bitir(kimlik, 0.0)
    else:
        butce.iptal(kimlik)

    assert butce.harcanan() == pytest.approx(ucuz_maliyet)
    assert butce.ucustaki() == 0
    assert butce.baslat() is not None


def test_vaka_2_rezervi_asan_gercek_maliyet_deftere_tam_yansir(tmp_path):
    defter = tmp_path / 'butce'
    butce = Butce(0.15, defter, tahmini_kosu_usd=0.10)
    kimlik = butce.baslat()
    assert kimlik is not None

    butce.bitir(kimlik, 0.20)

    okuyucu = Butce(0.15, defter, tahmini_kosu_usd=0.10)
    assert okuyucu.harcanan() == pytest.approx(0.20)
    assert okuyucu.ucustaki() == 0
