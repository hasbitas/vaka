"""Bütçe defteri: toplam, uçuştaki rezerv, bildirilmeyen maliyet, paralel süreçler."""
import os
import subprocess
import sys
import textwrap

import pytest
from conftest import SRC

from vaka.butce import Butce


def test_toplar_ve_sinirda_durur(tmp_path):
    b = Butce(0.03, tmp_path / "d.txt", tahmini_kosu_usd=0.01)
    for _ in range(3):
        k = b.baslat()
        assert k
        b.bitir(k, 0.01)
    assert b.harcanan() == pytest.approx(0.03)
    assert b.baslat() is None


def test_ucustaki_kosu_rezerv_alir(tmp_path):
    b = Butce(0.015, tmp_path / "d.txt", tahmini_kosu_usd=0.01)
    k1 = b.baslat()
    assert k1 and b.ucustaki() == 1
    assert b.baslat() is None  # 0.01 rezerv + 0.01 tahmin > 0.015
    b.bitir(k1, 0.001)
    assert b.ucustaki() == 0
    assert b.baslat()  # artık tahmin gözlenen ortalama (0.001): 0.001 + 0.001 <= 0.015


def test_tahmin_gozlenen_ortalama(tmp_path):
    b = Butce(1, tmp_path / "d.txt", tahmini_kosu_usd=0.5)
    assert b.tahmin() == 0.5
    k = b.baslat()
    b.bitir(k, 0.02)
    assert b.tahmin() == pytest.approx(0.02)


def test_bildirilmeyen_maliyet_tahminle_sayilir_iptal_sayilmaz(tmp_path):
    b = Butce(0.025, tmp_path / "d.txt", tahmini_kosu_usd=0.01)
    k = b.baslat()
    b.bitir(k, None)
    assert b.harcanan() == pytest.approx(0.01)
    assert b.tahmin() == 0.01  # tahminle sayılan ortalamaya girmez
    k = b.baslat()
    b.iptal(k)
    assert b.harcanan() == pytest.approx(0.01) and b.ucustaki() == 0
    b.bitir(b.baslat(), None)
    assert b.baslat() is None


def test_negatif_sinir_reddedilir(tmp_path):
    with pytest.raises(ValueError):
        Butce(-1, tmp_path / "d.txt")


@pytest.mark.parametrize("tahmin", [float("nan"), -0.1, float("inf"), -float("inf")])
def test_gecersiz_rezerv_defteri_degistirmez(tmp_path, tahmin):
    defter = tmp_path / "d.txt"
    onceki = b"S onceki 0.10\n"
    defter.write_bytes(onceki)
    butce = Butce(1, defter, tahmini_kosu_usd=tahmin)

    with pytest.raises(ValueError, match="rezerv"):
        butce.baslat()

    assert defter.read_bytes() == onceki


@pytest.mark.parametrize("tur", ["S", "E", "T"])
@pytest.mark.parametrize("alanlar", ["onceki", "onceki 0.10 fazla"])
def test_yanlis_alan_sayili_defter_kaydi_reddedilir(tmp_path, tur, alanlar):
    defter = tmp_path / "d.txt"
    defter.write_text(f"\n  \n{tur} {alanlar}\n", encoding="utf-8")

    with pytest.raises(ValueError, match=f"satır 3: {tur} kaydı"):
        Butce(1, defter).baslat()


def test_paralel_surecler_siniri_asmaz(tmp_path):
    defter = tmp_path / "ortak.txt"
    kod = textwrap.dedent(f"""
        from vaka.butce import Butce
        b = Butce(0.1, {str(defter)!r}, tahmini_kosu_usd=0.01)
        n = 0
        while True:
            k = b.baslat()
            if k is None:
                break
            b.bitir(k, 0.01)
            n += 1
        print(n)
    """)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [SRC, os.environ.get("PYTHONPATH")])))
    ps = [subprocess.Popen([sys.executable, "-c", kod], stdout=subprocess.PIPE, text=True, env=env) for _ in range(4)]
    toplam = sum(int(p.communicate()[0].strip()) for p in ps)
    assert toplam == 10
    assert Butce(0.1, defter).harcanan() == pytest.approx(0.1)


@pytest.mark.parametrize("tutar", ["nan", "inf", "-inf", "-0.01", "gecersiz"])
def test_gecersiz_kapanis_tutari_reddedilir(tmp_path, tutar):
    defter = tmp_path / "d.txt"
    onceki = b"S acik 0.10\n"
    defter.write_bytes(onceki)
    butce = Butce(1, defter)

    with pytest.raises(ValueError, match="harcama"):
        butce.bitir("acik", tutar)
    assert defter.read_bytes() == onceki
    assert butce.ucustaki() == 1

    for tur in ("E", "T"):
        bozuk = onceki + f"{tur} acik {tutar}\n".encode()
        defter.write_bytes(bozuk)
        with pytest.raises(ValueError, match=f"satır 2: {tur}"):
            butce.baslat()
        assert defter.read_bytes() == bozuk


@pytest.mark.parametrize("sinir", [float("nan"), float("inf"), -float("inf")])
def test_sonlu_olmayan_sinir_reddedilir(tmp_path, sinir):
    defter = tmp_path / "d.txt"
    with pytest.raises(ValueError, match="sınırı"):
        Butce(sinir, defter)
    assert not defter.exists()


def test_bom_okunur_taninmayan_kayit_reddedilir(tmp_path):
    defter = tmp_path / "d.txt"
    icerik = b"\xef\xbb\xbfS acik 0.10\n \n"
    defter.write_bytes(icerik)
    butce = Butce(0.10, defter)
    assert butce.ucustaki() == 1
    assert butce.baslat() is None

    defter.write_bytes(icerik + b"X acik 0.10\n")
    with pytest.raises(ValueError, match="satır 3:.*'X'"):
        butce.harcanan()


def test_yinelenen_baslangic_ve_kapanis(tmp_path):
    defter = tmp_path / "d.txt"
    ilk = b"S ayni 0.10\n"
    defter.write_bytes(ilk + b"S ayni 0.20\n")
    butce = Butce(1, defter)
    with pytest.raises(ValueError, match="satır 2: yinelenen S"):
        butce.ucustaki()

    defter.write_bytes(ilk)
    assert butce.bitir("ayni", None) == pytest.approx(0.10)
    onceki = defter.read_bytes()
    diger = Butce(1, defter)
    with pytest.raises(ValueError, match="çelişiyor"):
        diger.bitir("ayni", 0.10)
    assert diger.bitir("ayni", None) == pytest.approx(0.10)
    with pytest.raises(ValueError, match="çelişiyor"):
        diger.iptal("ayni")
    assert defter.read_bytes() == onceki
    assert diger.bitir("yeni", None) == pytest.approx(0.11)

    assert diger.bitir("gercek", 0.20) == pytest.approx(0.31)
    onceki = defter.read_bytes()
    assert diger.bitir("gercek", 0.20) == pytest.approx(0.31)
    assert diger.bitir("ayni", None) == pytest.approx(0.31)
    with pytest.raises(ValueError, match="çelişiyor"):
        diger.bitir("gercek", 0.30)
    with pytest.raises(ValueError, match="harcama"):
        diger.bitir("gercek", float("nan"))
    assert defter.read_bytes() == onceki


def test_satir_sonu_eksik_deftere_ayirici_eklenir(tmp_path):
    defter = tmp_path / "d.txt"
    onceki = b"S acik 0.10"
    defter.write_bytes(onceki)
    butce = Butce(1, defter)
    kimlik = butce.baslat()
    assert kimlik is not None
    assert defter.read_bytes() == onceki + f"\nS {kimlik} 0.01\n".encode()
    assert butce.ucustaki() == 2


def test_sifir_baslangic_tahmini_reddedilir(tmp_path):
    defter = tmp_path / "d.txt"
    butce = Butce(1, defter, tahmini_kosu_usd=0)
    with pytest.raises(ValueError, match="rezerv tahmini.*pozitif"):
        butce.baslat()
    assert defter.read_bytes() == b""

    butce = Butce(1, defter)
    assert butce.bitir(butce.baslat(), 0.0) == 0.0
    assert butce.ucustaki() == 0


def test_tahmini_kapanis_acik_rezerve_esit_olmali(tmp_path):
    defter = tmp_path / "d.txt"
    defter.write_bytes(b"S acik 0.10\nT acik 0\n")
    butce = Butce(1, defter)
    with pytest.raises(ValueError, match="satır 2: T tutarı açık rezervle eşleşmiyor"):
        butce.harcanan()
    defter.write_bytes(b"S acik 0.10\nE acik 0\n")
    assert butce.harcanan() == 0.0
    assert butce.ucustaki() == 0


@pytest.mark.parametrize("son_tur", ["E", "T"])
def test_defterde_ikinci_kapanis_reddedilir(tmp_path, son_tur):
    defter = tmp_path / "d.txt"
    defter.write_bytes(f"S acik 0.10\nE acik 0.10\n{son_tur} acik 0.10\n".encode())
    with pytest.raises(ValueError, match="satır 3: yinelenen kapanış"):
        Butce(1, defter).harcanan()


def test_sifir_butce_kucuk_pozitif_rezervi_reddeder(tmp_path):
    defter = tmp_path / "d.txt"
    assert Butce(0, defter, tahmini_kosu_usd=1e-13).baslat() is None
    assert defter.read_bytes() == b""


def test_kapanis_kimligi_ve_bool_tutar_reddedilir(tmp_path):
    defter = tmp_path / "d.txt"
    onceki = b"S acik 0.10\n"
    defter.write_bytes(onceki)
    butce = Butce(1, defter)
    for kimlik in (None, 123, "", "a b", "a\n", "a\x00", "a\u200b"):
        with pytest.raises(ValueError, match="kimliği"):
            butce.bitir(kimlik, 0.0)
        with pytest.raises(ValueError, match="kimliği"):
            butce.iptal(kimlik)
    for tutar in (True, False):
        with pytest.raises(ValueError, match="harcama"):
            butce.bitir("acik", tutar)
    assert defter.read_bytes() == onceki
