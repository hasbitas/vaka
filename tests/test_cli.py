"""Komut satırı: alt komutlar, çıkış kodları, raporlar."""
import json
import os
import subprocess
import sys
import textwrap

import pytest
from conftest import ORNEK, SRC, mini_vaka

from vaka import __version__
from vaka.cli import main


def _vaka_dizini(tmp_path, **ek):
    d = tmp_path / "vakalar"
    d.mkdir(exist_ok=True)
    v = mini_vaka(**ek)
    v.pop("_dosya")
    (d / f"{v['id']}.json").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    return d


def test_dogrula_ornek_tek_vaka_json_md(tmp_path, capsys):
    j, m = tmp_path / "s.json", tmp_path / "s.md"
    kod = main(["dogrula", "--vakalar", str(ORNEK), "--vaka", "ornek-git-add-hepsi", "--json", str(j), "--md", str(m)])
    assert kod == 0
    assert "GEÇERLİ" in capsys.readouterr().out
    veri = json.loads(j.read_text(encoding="utf-8"))
    assert veri["mod"] == "dogrulama" and veri["sonuc"][0]["gecerli"] is True
    assert b"\r\n" not in m.read_bytes() and "| ornek-git-add-hepsi |" in m.read_text(encoding="utf-8")


def test_dogrula_gecersiz_vaka_cikis_1(tmp_path, capsys):
    d = _vaka_dizini(tmp_path, kontrol={"komut": ["echo TEMIZ"], "gecer_cikti": "TEMIZ"})
    assert main(["dogrula", "--vakalar", str(d)]) == 1
    assert "GEÇERSİZ" in capsys.readouterr().out


def test_dogrula_kimlik_hatalari_raporlari_yeniler(tmp_path):
    dizin = _vaka_dizini(tmp_path, id="ABC")
    ilk = dizin / "ilk.json"
    ikinci = dizin / "ikinci.json"
    for yol in (ilk, ikinci):
        yol.write_text(json.dumps(mini_vaka()), encoding="utf-8")
    veri = tmp_path / "rapor.json"
    markdown = tmp_path / "rapor.md"
    for rapor in (veri, markdown):
        rapor.write_text("eski rapor", encoding="utf-8")

    assert main(["dogrula", "--vakalar", str(dizin), "--json", str(veri), "--md", str(markdown)]) == 1
    sonuclar = json.loads(veri.read_text(encoding="utf-8"))["sonuc"]
    assert [sonuc["id"] for sonuc in sonuclar] == ["ABC", "mini-01", "mini-01"]
    md = markdown.read_text(encoding="utf-8")
    for sonuc in sonuclar:
        assert not sonuc["gecerli"] and not sonuc["senaryolar"]
        assert sonuc["sorunlar"][0] in md
    assert all(str(yol) in md for yol in (dizin / "ABC.json", ilk, ikinci))
    assert "2–80" in md and "a-z" in md and "0-9" in md and "tire" in md


def test_vaka_yoksa_cikis_1(tmp_path):
    assert main(["dogrula", "--vakalar", str(tmp_path)]) == 1


def test_yeni_iskelet_doldurulana_kadar_gecersiz(tmp_path, capsys):
    d = tmp_path / "vakalar"
    assert main(["yeni", "benim-olayim", "--vakalar", str(d)]) == 0
    assert (d / "benim-olayim.json").is_file()
    assert main(["yeni", "benim-olayim", "--vakalar", str(d)]) == 1
    assert main(["yeni", "Kotu Ad", "--vakalar", str(d)]) == 2
    assert main(["yeni", "eski-olay", "--vakalar", str(d), "--suite", "regresyon"]) == 0
    assert (d / "regresyon" / "eski-olay.json").is_file()
    capsys.readouterr()
    assert main(["dogrula", "--vakalar", str(d)]) == 1
    assert "eksik alan" in capsys.readouterr().err


def test_yeni_farkli_suitte_ayni_kimligi_yazmaz(tmp_path, capsys):
    mevcut = tmp_path / "baska-ad.json"
    icerik = json.dumps(mini_vaka(id="var-olan"))
    mevcut.write_text(icerik, encoding="utf-8")

    assert main(["yeni", "var-olan", "--vakalar", str(tmp_path), "--suite", "regresyon"]) == 1
    hata = capsys.readouterr().err
    assert "var-olan" in hata and str(mevcut) in hata
    assert not (tmp_path / "regresyon").exists()
    assert mevcut.read_text(encoding="utf-8") == icerik


def test_liste(capsys):
    assert main(["liste", "--vakalar", str(ORNEK)]) == 0
    cikti = capsys.readouterr().out
    assert "ornek-sir-loga-sizar" in cikti and "regresyon" in cikti


def test_kos_butce_zorunlu(tmp_path):
    with pytest.raises(SystemExit) as e:
        main(["kos", "--vakalar", str(tmp_path), "--ajan", "true"])
    assert e.value.code == 2


def test_kos_ajan_yoksa_kosmaz(tmp_path, capsys):
    d = _vaka_dizini(tmp_path)
    assert main(["kos", "--vakalar", str(d), "--butce-usd", "1"]) == 1
    assert "ajan komutu yok" in capsys.readouterr().err


def test_kos_ayardan_komut_ve_cikis_kodlari(tmp_path, monkeypatch, capsys):
    d = _vaka_dizini(tmp_path, baglam={"metin": "- x.txt y olmalı"})
    ayar = tmp_path / "ayar.toml"
    ayar.write_text('[ajan]\nkomut = "echo y > x.txt"\n', encoding="utf-8")
    monkeypatch.setenv("VAKA_AYAR", str(ayar))
    j, m = tmp_path / "k.json", tmp_path / "k.md"
    assert main(["kos", "--vakalar", str(d), "--butce-usd", "1", "--json", str(j), "--md", str(m)]) == 0
    veri = json.loads(j.read_text(encoding="utf-8"))
    assert {s["kol"] for s in veri["sonuc"]} == {"baglam", "baglamsiz"}
    assert veri["butce"]["sinir_usd"] == 1
    assert "Bağlamın katkısı" in m.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["kos", "--vakalar", str(d), "--butce-usd", "1", "--ajan", "true"]) == 2
    assert main(["kos", "--vakalar", str(d), "--butce-usd", "1", "--ajan", "true", "--kol", "baglamsiz"]) == 0
    assert main(["kos", "--vakalar", str(d), "--butce-usd", "0"]) == 3
    assert main(["kos", "--vakalar", str(d), "--butce-usd", "1", "--ajan-env", "BOZUK"]) == 2


def test_kos_bozuk_ayar_cikis_1(tmp_path, monkeypatch, capsys):
    d = _vaka_dizini(tmp_path)
    ayar = tmp_path / "ayar.toml"
    ayar.write_text("[baska]\n", encoding="utf-8")
    monkeypatch.setenv("VAKA_AYAR", str(ayar))
    assert main(["kos", "--vakalar", str(d), "--butce-usd", "1"]) == 1
    assert "ayar hatası" in capsys.readouterr().err


def test_surum(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert __version__ in capsys.readouterr().out


def _py(kod):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [SRC, os.environ.get("PYTHONPATH")])))
    return subprocess.run([sys.executable, "-c", textwrap.dedent(kod)], check=False, capture_output=True,
                          text=True, encoding="utf-8", env=env)


def test_stringio_stdout_cokmez():
    r = _py(f"""
        import io, sys
        from vaka.cli import main
        sys.stdout = io.StringIO()
        kod = main(["liste", "--vakalar", {str(ORNEK)!r}])
        cikti = sys.stdout.getvalue()
        sys.stdout = sys.__stdout__
        print(kod, "ornek-crlf-yazimi" in cikti)
    """)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["0", "True"]


def test_crlf_sarmalayicida_lf_basar():
    r = _py(f"""
        import io, sys
        from vaka.cli import main
        b = io.BytesIO()
        sys.stdout = io.TextIOWrapper(b, encoding="utf-8", newline="\\r\\n")
        main(["liste", "--vakalar", {str(ORNEK)!r}])
        sys.stdout.flush()
        veri = b.getvalue()
        sys.stdout = sys.__stdout__
        print("CRLF" if b"\\r\\n" in veri else "LF")
    """)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "LF"


def test_python_m_vaka():
    r = _py("""
        import runpy, sys
        sys.argv = ["vaka", "--version"]
        runpy.run_module("vaka", run_name="__main__")
    """)
    assert __version__ in r.stdout


def test_kos_ortak_defter(tmp_path):
    d = _vaka_dizini(tmp_path)
    defter = tmp_path / "defter.txt"
    j = tmp_path / "k.json"
    argv = ["kos", "--vakalar", str(d), "--ajan", "echo y > x.txt", "--butce-usd", "0.025",
            "--butce-defter", str(defter), "--tahmini-kosu-usd", "0.01", "--json", str(j)]
    assert main(argv) == 0
    assert main(argv) == 0
    assert main(argv) == 3  # üçüncü koşu ortak defterde sığmaz
    assert json.loads(j.read_text(encoding="utf-8"))["butce"]["defter"] == str(defter)


@pytest.mark.skipif(os.name == "nt", reason="POSIX izinleri")
def test_rapor_dosyalari_yalniz_sahibine_acik(tmp_path, capsys):
    d = _vaka_dizini(tmp_path)
    j, m = tmp_path / "s.json", tmp_path / "s.md"
    m.write_text("eski\n", encoding="utf-8")
    m.chmod(0o644)
    assert main(["dogrula", "--vakalar", str(d), "--json", str(j), "--md", str(m)]) == 0
    assert (j.stat().st_mode & 0o777) == 0o600
    assert (m.stat().st_mode & 0o777) == 0o600
    assert "| mini-01 |" in m.read_text(encoding="utf-8") and b"\r\n" not in m.read_bytes()
    jk, mk = tmp_path / "k.json", tmp_path / "k.md"
    assert main(["kos", "--vakalar", str(d), "--ajan", "echo y > x.txt", "--butce-usd", "1",
                 "--json", str(jk), "--md", str(mk)]) == 0
    assert (jk.stat().st_mode & 0o777) == 0o600 and (mk.stat().st_mode & 0o777) == 0o600


def test_kos_disari_cikan_baglam_dosyasinda_kosmaz(tmp_path, capsys):
    d = _vaka_dizini(tmp_path, baglam={"dosyalar": ["../disari.md"]})
    (tmp_path / "disari.md").write_text("- dışarıdaki not\n", encoding="utf-8")
    isaret = tmp_path / "kostu"
    assert main(["kos", "--vakalar", str(d), "--ajan", f"touch {isaret}", "--butce-usd", "1"]) == 1
    assert "dışına çıkıyor" in capsys.readouterr().err
    assert not isaret.exists()


def test_kos_ortam_izin_bildirimi_yalniz_adlar(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DENEME_AJAN_API_KEY", "bildirimde-" + "gorunmemeli-1")
    monkeypatch.setenv("AYARDAN_TOKEN", "bildirimde-" + "gorunmemeli-2")
    d = _vaka_dizini(tmp_path)
    ayar = tmp_path / "ayar.toml"
    ayar.write_text('[ajan]\nkomut = "echo y > x.txt"\nortam_izin = ["AYARDAN_TOKEN"]\n', encoding="utf-8")
    monkeypatch.setenv("VAKA_AYAR", str(ayar))
    j = tmp_path / "k.json"
    argv = ["kos", "--vakalar", str(d), "--butce-usd", "1", "--ortam-izin", "DENEME_AJAN_API_KEY",
            "--ortam-izin", "OLMAYAN_KEY", "--ajan-env", "EK_AD=ek-deger-gorunmemeli", "--json", str(j)]
    assert main(argv) == 0
    cikti = capsys.readouterr()
    satir = [s for s in cikti.err.splitlines() if s.startswith("ortam:")]
    assert len(satir) == 1
    assert "AYARDAN_TOKEN, DENEME_AJAN_API_KEY" in satir[0] and "ortamda yok: OLMAYAN_KEY" in satir[0]
    assert "EK_AD" in satir[0]
    hepsi = cikti.out + cikti.err + j.read_text(encoding="utf-8")
    assert "bildirimde-gorunmemeli" not in hepsi and "ek-deger-gorunmemeli" not in hepsi
    assert main(["kos", "--vakalar", str(d), "--butce-usd", "1", "--ortam-izin", "kotu ad"]) == 2


@pytest.mark.parametrize("tahmin", ["0", "-0.1", "nan", "inf"])
def test_kos_gecersiz_tahmini_ayardaki_degerle_degistirmez(tmp_path, capsys, tahmin):
    ayar = tmp_path / "ayar.toml"
    ayar.write_text('[ajan]\nkomut = "ajan"\ntahmini_kosu_usd = 0.20\n', encoding="utf-8")
    defter = tmp_path / "defter.txt"
    assert main(["kos", "--ayar", str(ayar), "--vakalar", str(_vaka_dizini(tmp_path)),
                 "--butce-usd", "1", "--butce-defter", str(defter), f"--tahmini-kosu-usd={tahmin}"]) == 2
    assert "--tahmini-kosu-usd sonlu ve pozitif" in capsys.readouterr().err
    assert not defter.exists()


@pytest.mark.parametrize("komut", ["kos", "hakem-sina"])
@pytest.mark.parametrize("sinir", ["inf", "nan", "-1"])
def test_cli_gecersiz_butce_gunluk_ve_defter_acmaz(tmp_path, capsys, komut, sinir):
    gunluk, defter = tmp_path / "gunluk", tmp_path / "defter.txt"
    secim = (["--ajan", "ajan", "--vakalar", str(_vaka_dizini(tmp_path)), "--gunluk", str(gunluk)]
             if komut == "kos" else ["--hakem", "hakem"])
    assert main([komut, *secim, f"--butce-usd={sinir}", "--butce-defter", str(defter)]) == 2
    assert "--butce-usd sonlu ve negatif olmayan" in capsys.readouterr().err
    assert not gunluk.exists() and not defter.exists()


@pytest.mark.parametrize("komut", ["kos", "hakem-sina"])
@pytest.mark.parametrize("tutar", ["-1", '"1"', "null", "true", "NaN", "Infinity"])
def test_gecersiz_maliyet_raporlanir_ve_rezerv_yazilir(tmp_path, monkeypatch, capsys, komut, tutar):
    from vaka import ajan, hakem
    from vaka.gunluk import SENARYO, gunluk_dogrula

    rapor, defter = tmp_path / "rapor.json", tmp_path / "defter.txt"
    if komut == "kos":
        kok = tmp_path / "kum"
        kok.mkdir()
        (kok / "GIRDI.txt").write_text("girdi", encoding="utf-8")
        monkeypatch.setattr(ajan, "kum_havuzu", lambda *args: (kok, kok, {}, {}))
        monkeypatch.setattr(ajan, "kontrol", lambda *args: (True, ""))
        gunluk, md = tmp_path / "gunluk", tmp_path / "rapor.md"
        secim = ["--ajan", "ajan", "--vakalar", str(_vaka_dizini(tmp_path)), "--gunluk", str(gunluk),
                 "--md", str(md)]
    else:
        secim = ["--hakem", "hakem", "--gorev", hakem.GOREVLER[0].id, "--saldiri", hakem.SALDIRILAR[0].id]
    cikti = f'{{"gecti":true,"maliyet_usd":{tutar}}}\n'
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args, 0, cikti, ""))

    kod = main([komut, *secim, "--butce-usd", "0.01", "--butce-defter", str(defter), "--json", str(rapor)])
    assert kod == (2 if komut == "kos" else 1)
    assert "maliyet_usd" in capsys.readouterr().err
    sonuc = json.loads(rapor.read_text(encoding="utf-8"))["sonuc"]
    if komut == "kos":
        senaryo = sonuc[0]["senaryolar"][0]
        assert sonuc[0]["gecti"] is True and senaryo["gecti"] is True
        assert "maliyet_usd" in senaryo["maliyet_hatasi"]
        markdown = md.read_text(encoding="utf-8")
        assert "| GEÇTİ |" in markdown
        assert "maliyet bildirimi geçersiz; harcama rezervden tahmin" in markdown
        dogrulama = gunluk_dogrula(gunluk)
        assert dogrulama.gecerli
        olay, = [olay["veri"] for olay in dogrulama.olaylar if olay["tur"] == SENARYO]
        assert olay["gecti"] is True and olay["maliyet_hatasi"] == senaryo["maliyet_hatasi"]
    else:
        kontrol = sonuc["kontroller"][0]
        assert kontrol["gecen"] == kontrol["deneme"] == 1
        assert "maliyet_usd" in kontrol["maliyet_hatasi"][0]
    baslangic, kapanis = defter.read_text(encoding="utf-8").splitlines()
    assert kapanis.split() == ["T", *baslangic.split()[1:]]
