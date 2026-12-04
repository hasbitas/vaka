"""Koşu başlatma bütçesi; uçuştaki koşulara duyarlı, paralel süreçler arasında ortak defter.

Kural: bir koşu yalnız  harcanan + uçuştaki rezervler + tahmin <= sınır  ise başlar. `tahmin`, gözlenen
koşu maliyetlerinin ortalamasıdır; gözlem yoksa tohum (`tahmini_kosu_usd`). Kontrol ve rezerv tek kilit
altında yapılır: iki süreç aynı boşluğu kapamaz.

Maliyet bildirilmediğinde tahmini harcama yazılır; koşunun rezervi varsa bu tutar kullanılır.
Bildirilen gerçek maliyet, rezervi aşsa da olduğu gibi yazılır.

Defter satırları: `S <kimlik> <rezerv>` başlangıç, `E <kimlik> <usd>` bildirilen harcama, `T <kimlik> <usd>`
tahminle sayılan harcama (ortalamaya girmez); ikisi de koşuyu uçuştan çıkarır.
Kilit: Linux/macOS `fcntl.flock`, Windows `msvcrt.locking`.
"""
import math
import os
import secrets
import time
import unicodedata
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

# Windows bayt kilitleri zorunludur; veri bölgesinin çok ötesindeki tek bayt kilitlenir.
_WIN_KILIT_OFSET = 0x7FFFFFFF


def _kilitle(f):
    if fcntl is not None:
        fcntl.flock(f, fcntl.LOCK_EX)
        return None
    fd = os.open(f.name, os.O_RDWR | getattr(os, "O_BINARY", 0))
    try:
        while True:
            os.lseek(fd, _WIN_KILIT_OFSET, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return fd
            except OSError:
                time.sleep(0.005)
    except BaseException:
        os.close(fd)
        raise


def _birak(f, fd):
    if fcntl is not None:
        fcntl.flock(f, fcntl.LOCK_UN)
        return
    try:
        f.flush()
        os.lseek(fd, _WIN_KILIT_OFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)


def _tutar_dogrula(tutar, alan):
    hata = f"{alan} sonlu ve negatif olmayan bir sayı olmalı"
    if isinstance(tutar, bool):
        raise ValueError(hata)
    try:
        deger = float(tutar)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(hata) from exc
    if not math.isfinite(deger) or deger < 0:
        raise ValueError(hata)
    return deger


def _kimlik_dogrula(kimlik, konum):
    if not isinstance(kimlik, str) or not kimlik or any(
        harf.isspace() or unicodedata.category(harf) in {"Cc", "Cf", "Cs"} for harf in kimlik
    ):
        raise ValueError(f"{konum}: koşu kimliği boş olmayan, boşluk ve kontrol karakteri içermeyen bir dize olmalı")


class Butce:
    def __init__(self, sinir, defter, tahmini_kosu_usd=0.01):
        self.sinir = _tutar_dogrula(sinir, "Bütçe sınırı")
        self.tahmin0 = float(tahmini_kosu_usd)
        self.defter = Path(defter)
        self.defter.parent.mkdir(parents=True, exist_ok=True)
        self.defter.touch()

    @staticmethod
    def _coz(icerik):
        harcanan, ucus, gozlem, kapanan = 0.0, {}, [], {}
        for satir_no, satir in enumerate(icerik.removeprefix("\ufeff").splitlines(), start=1):
            alanlar = satir.split()
            if not alanlar:
                continue
            konum = f"Bütçe defteri, satır {satir_no}"
            if alanlar[0] not in ("S", "E", "T"):
                raise ValueError(f"{konum}: tanınmayan kayıt türü {alanlar[0]!r}")
            if len(alanlar) != 3:
                raise ValueError(f"{konum}: {alanlar[0]} kaydı tam üç alan içermeli")
            tur, kimlik, tutar = alanlar
            _kimlik_dogrula(kimlik, konum)
            if tur == "S":
                if kimlik in ucus or kimlik in kapanan:
                    raise ValueError(f"{konum}: yinelenen S kaydı {kimlik!r}")
                ucus[kimlik] = _tutar_dogrula(tutar, f"{konum}: rezerv")
            else:
                if kimlik in kapanan:
                    raise ValueError(f"{konum}: yinelenen kapanış {kimlik!r}")
                usd = _tutar_dogrula(tutar, f"{konum}: {tur} kaydındaki harcama")
                if tur == "T" and kimlik in ucus and usd != ucus[kimlik]:
                    raise ValueError(f"{konum}: T tutarı açık rezervle eşleşmiyor ({kimlik!r})")
                harcanan += usd
                ucus.pop(kimlik, None)
                kapanan[kimlik] = (tur, usd)
                if tur == "E" and usd > 0:
                    gozlem.append(usd)
        return harcanan, ucus, gozlem, kapanan

    def _tahmin(self, gozlem):
        if not math.isfinite(self.tahmin0) or self.tahmin0 <= 0:
            raise ValueError("Başlangıç rezerv tahmini sonlu ve pozitif bir sayı olmalı")
        return sum(gozlem) / len(gozlem) if gozlem else self.tahmin0

    def _kilitli(self, islem=None):
        with open(self.defter, "a+", encoding="utf-8", newline="\n") as f:
            kilit = _kilitle(f)
            try:
                f.seek(0)
                icerik = f.read()
                durum = self._coz(icerik)
                satirlar = islem(*durum) if islem is not None else None
                if satirlar:
                    ayirici = "\n" if icerik and not icerik.endswith("\n") else ""
                    f.write(ayirici + "".join(satir + "\n" for satir in satirlar))
                    f.flush()
                    f.seek(0)
                    durum = self._coz(f.read())
                return durum
            finally:
                _birak(f, kilit)

    def harcanan(self):
        return self._kilitli()[0]

    def ucustaki(self):
        return len(self._kilitli()[1])

    def tahmin(self):
        return self._tahmin(self._kilitli()[2])

    def baslat(self):
        """Atomik kontrol + rezerv. Kimlik ya da sığmıyorsa None (koşu BAŞLATILMAZ)."""
        kimlik = secrets.token_hex(6)
        sonuc = {}

        def islem(harcanan, ucus, gozlem, kapanan):
            rezerv = _tutar_dogrula(self._tahmin(gozlem), "Koşu başlangıcı: rezerv")
            if self.sinir == 0 or harcanan + sum(ucus.values()) + rezerv > self.sinir + 1e-12:
                return None
            if kimlik in ucus or kimlik in kapanan:
                raise ValueError(f"Koşu başlangıcı: yinelenen kimlik {kimlik!r}")
            sonuc["id"] = kimlik
            return [f"S {kimlik} {rezerv!r}"]

        self._kilitli(islem)
        return sonuc.get("id")

    def bitir(self, kimlik, usd):
        """Gerçek harcamayı yaz; None bildirilmemiş maliyet demektir. Aynı kapanış yeniden yazılmaz."""
        _kimlik_dogrula(kimlik, "Koşu kapanışı")
        tur = "T" if usd is None else "E"
        bildirilen = None if usd is None else _tutar_dogrula(usd, "Koşu kapanışı: harcama")

        def islem(_harcanan, ucus, gozlem, kapanan):
            if kimlik in kapanan:
                onceki_tur, onceki_tutar = kapanan[kimlik]
                if tur == onceki_tur and (tur == "T" or bildirilen == onceki_tutar):
                    return None
                raise ValueError(f"Koşu kapanışı: önceki kayıtla çelişiyor ({kimlik!r})")
            if tur == "T":
                tutar = ucus[kimlik] if kimlik in ucus else self._tahmin(gozlem)
                tutar = _tutar_dogrula(tutar, "Koşu kapanışı: harcama")
            else:
                tutar = bildirilen
            return [f"{tur} {kimlik} {tutar!r}"]
        return self._kilitli(islem)[0]

    def iptal(self, kimlik):
        """Koşu hiç başlamadı (ör. kurulum hatası): rezervi bırak, harcama yok."""
        return self.bitir(kimlik, 0.0)
