"""Gambar peta statis untuk laporan PDF: ubin peta dasar disusun di server, lalu titik pos (dengan
lingkaran radius), garis rute, dan area pengamanan digambar di atasnya dengan PIL.

Peta interaktif (Leaflet) tidak dapat dijalankan andal oleh pembuat PDF, sehingga laporan memakai
gambar ini. Server perlu akses internet ke penyedia ubin; bila ubin gagal diambil, bagian itu dibiarkan
polos dan semua bentuk tetap digambar.
"""
import io
import logging
import math
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import requests
from PIL import Image, ImageDraw, ImageFont

_logger = logging.getLogger(__name__)

UBIN = 256
LEBAR, TINGGI = 1600, 900
SKALA = 2                  # bentuk digambar dua kali lebih besar lalu diperkecil agar tepinya halus
ZOOM_MAKS = 18
BATAS_WAKTU = 10           # detik per ubin
# Unduhan serentak dibatasi: tiap proses Odoo punya batas memori ketat (limit_memory_hard) dan tiap sambungan
# HTTPS baru memakan memori. Satu sesi bersama memakai ulang sambungan dan konteks SSL-nya.
PEKERJA = 3
AGEN = 'Odoo Peta Taktikal (laporan PDF)'
WARNA_POS = (28, 63, 110)
WARNA_LATAR = (232, 236, 240)


# ── Proyeksi Web Mercator (piksel global pada zoom tertentu) ─────────────
def ke_piksel(lat, lng, zoom):
    n = UBIN * 2 ** zoom
    lat = max(min(lat, 85.0511), -85.0511)
    x = (lng + 180.0) / 360.0 * n
    rad = math.radians(lat)
    y = (1 - math.log(math.tan(rad) + 1 / math.cos(rad)) / math.pi) / 2 * n
    return x, y


def meter_per_piksel(lat, zoom):
    return 156543.03392 * math.cos(math.radians(lat)) / 2 ** zoom


def pilih_zoom(titik, lebar, tinggi, zoom_maks, isi=0.8):
    """Zoom terbesar yang memuat semua titik [(lat, lng, radius_m)] dalam isi x ukuran gambar."""
    for zoom in range(zoom_maks, 1, -1):
        xs, ys = [], []
        for lat, lng, radius in titik:
            x, y = ke_piksel(lat, lng, zoom)
            r = radius / meter_per_piksel(lat, zoom) if radius else 0
            xs += [x - r, x + r]
            ys += [y - r, y + r]
        if max(xs) - min(xs) <= lebar * isi and max(ys) - min(ys) <= tinggi * isi:
            return zoom
    return 2


def teks_atribusi(html):
    """Atribusi penyedia tanpa tag HTML, mis. "© OpenStreetMap © CARTO"."""
    teks = re.sub(r'<[^>]+>', '', html or '').replace('&copy;', '©').replace('&amp;', '&')
    return re.sub(r'\s+', ' ', teks).strip()


def huruf(ukuran, tebal=False):
    for nama in (('arialbd.ttf', 'DejaVuSans-Bold.ttf') if tebal else ('arial.ttf', 'DejaVuSans.ttf')):
        try:
            return ImageFont.truetype(nama, ukuran)
        except OSError:
            continue
    return ImageFont.load_default(size=ukuran)


def heks_ke_rgb(heks, cadangan=(201, 42, 42)):
    if isinstance(heks, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', heks):
        return tuple(int(heks[i:i + 2], 16) for i in (1, 3, 5))
    return cadangan


# ── Ubin ─────────────────────────────────────────────────────────────────
def url_ubin(pola, z, x, y):
    return (pola.replace('{s}', 'a').replace('{r}', '')
            .replace('{z}', str(z)).replace('{x}', str(x)).replace('{y}', str(y)))


_SESI = None
_KUNCI_SESI = threading.Lock()


def sesi_unduh():
    """Satu sesi HTTP bersama per proses, agar sambungan dan konteks SSL dipakai ulang."""
    global _SESI
    with _KUNCI_SESI:
        if _SESI is None:
            sesi = requests.Session()
            adaptor = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=PEKERJA)
            sesi.mount('https://', adaptor)
            sesi.mount('http://', adaptor)
            sesi.headers['User-Agent'] = AGEN
            _SESI = sesi
        return _SESI


def ambil_ubin(url):
    """Isi gambar satu ubin, atau None bila gagal."""
    try:
        jawab = sesi_unduh().get(url, timeout=BATAS_WAKTU)
        jawab.raise_for_status()
        return Image.open(io.BytesIO(jawab.content)).convert('RGB')
    except Exception as galat:  # noqa: BLE001 - satu ubin gagal tidak boleh menggagalkan laporan
        _logger.info('Ubin peta laporan gagal diambil: %s', galat)
        return None


def susun_ubin(pola, zoom, kiri, atas, lebar, tinggi):
    """Gambar peta dasar seukuran lebar x tinggi dengan pojok kiri atas pada piksel global (kiri, atas).
    Mengembalikan (gambar, jumlah ubin berhasil, jumlah ubin)."""
    kanvas = Image.new('RGB', (lebar, tinggi), WARNA_LATAR)
    n = 2 ** zoom
    daftar = [(tx, ty) for tx in range(int(kiri // UBIN), int((kiri + lebar) // UBIN) + 1)
              for ty in range(int(atas // UBIN), int((atas + tinggi) // UBIN) + 1) if 0 <= ty < n]
    with ThreadPoolExecutor(max_workers=PEKERJA) as pool:
        hasil = list(pool.map(lambda t: ambil_ubin(url_ubin(pola, zoom, t[0] % n, t[1])), daftar))
    berhasil = 0
    for (tx, ty), gambar in zip(daftar, hasil):
        if gambar is not None:
            kanvas.paste(gambar.resize((UBIN, UBIN)), (int(tx * UBIN - kiri), int(ty * UBIN - atas)))
            berhasil += 1
    return kanvas, berhasil, len(daftar)


# ── Gambar peta ──────────────────────────────────────────────────────────
def gambar_peta(pos, bentuk, peta_dasar, lebar=LEBAR, tinggi=TINGGI):
    """JPEG (bytes) peta laporan, atau None bila tidak ada titik sama sekali.

    pos: [{label, lat, lng, radius_m}]; bentuk: [{label, jenis, warna, titik: [[lat, lng], ...]}];
    peta_dasar: {url, opsi: {maxZoom, attribution}} seperti hasil taktikal.pengaturan._daftar_peta_dasar().
    """
    semua = [(p['lat'], p['lng'], p['radius_m']) for p in pos]
    semua += [(lat, lng, 0) for b in bentuk for lat, lng in b['titik']]
    if not semua:
        return None
    opsi = peta_dasar.get('opsi') or {}
    zoom = pilih_zoom(semua, lebar, tinggi, min(ZOOM_MAKS, int(opsi.get('maxZoom') or ZOOM_MAKS)))
    xs = [ke_piksel(lat, lng, zoom)[0] for lat, lng, _r in semua]
    ys = [ke_piksel(lat, lng, zoom)[1] for lat, lng, _r in semua]
    kiri = (min(xs) + max(xs)) / 2 - lebar / 2
    atas = (min(ys) + max(ys)) / 2 - tinggi / 2

    dasar, berhasil, total = susun_ubin(peta_dasar['url'], zoom, kiri, atas, lebar, tinggi)
    lapis = Image.new('RGBA', (lebar * SKALA, tinggi * SKALA), (0, 0, 0, 0))
    lebar_lapis, tinggi_lapis = lapis.size

    def xy(lat, lng):
        x, y = ke_piksel(lat, lng, zoom)
        return (x - kiri) * SKALA, (y - atas) * SKALA

    def tempel(kotak, lukis):
        """Gambar satu bentuk di lapisannya sendiri lalu campurkan (alpha composite) ke peta.
        ImageDraw menimpa piksel, tidak mencampur: tanpa ini bentuk transparan menghapus garis di bawahnya,
        mis. rute yang melewati lingkaran radius pos."""
        x0, y0 = max(0, int(kotak[0]) - 2), max(0, int(kotak[1]) - 2)
        x1, y1 = min(lebar_lapis, int(kotak[2]) + 3), min(tinggi_lapis, int(kotak[3]) + 3)
        if x1 <= x0 or y1 <= y0:
            return
        potong = Image.new('RGBA', (x1 - x0, y1 - y0), (0, 0, 0, 0))
        lukis(ImageDraw.Draw(potong), lambda t: (t[0] - x0, t[1] - y0))
        lapis.alpha_composite(potong, dest=(x0, y0))

    def kotak_titik(titik, tepi):
        return (min(x for x, _y in titik) - tepi, min(y for _x, y in titik) - tepi,
                max(x for x, _y in titik) + tepi, max(y for _x, y in titik) + tepi)

    lencana = []

    def tanda(pusat, teks, warna, jari=17):
        """Lencana bulat bernomor/berhuruf; digambar paling akhir agar selalu di atas."""
        lencana.append((pusat, teks, warna, jari))

    # Urutan seperti peta dashboard: area, rute, lingkaran pos, lalu lencana di paling atas
    for b in sorted(bentuk, key=lambda b: b['jenis'] != 'area'):
        warna = heks_ke_rgb(b['warna'])
        titik = [xy(lat, lng) for lat, lng in b['titik']]
        if len(titik) < 2:
            continue
        if b['jenis'] == 'area':
            def lukis(gambar, geser, titik=titik, warna=warna):
                t = [geser(p) for p in titik]
                gambar.polygon(t, fill=warna + (45,))
                gambar.line(t + [t[0]], fill=warna + (235,), width=4 * SKALA, joint='curve')
            tempel(kotak_titik(titik, 4 * SKALA), lukis)
            pusat = (sum(x for x, _y in titik) / len(titik), sum(y for _x, y in titik) / len(titik))
        else:
            def lukis(gambar, geser, titik=titik, warna=warna):
                t = [geser(p) for p in titik]
                gambar.line(t, fill=(255, 255, 255, 200), width=10 * SKALA, joint='curve')
            tempel(kotak_titik(titik, 10 * SKALA), lukis)

            def lukis(gambar, geser, titik=titik, warna=warna):
                gambar.line([geser(p) for p in titik], fill=warna + (240,), width=6 * SKALA, joint='curve')
            tempel(kotak_titik(titik, 10 * SKALA), lukis)
            pusat = titik[len(titik) // 2]
        # Bentuk tanpa label (mis. pulau kecil dari satu wilayah) digambar tanpa lencana
        if b['label']:
            tanda(pusat, b['label'], warna)

    for p in pos:
        x, y = xy(p['lat'], p['lng'])
        warna = p.get('warna') or WARNA_POS
        if p['radius_m']:
            r = p['radius_m'] / meter_per_piksel(p['lat'], zoom) * SKALA

            def lukis(gambar, geser, x=x, y=y, r=r, warna=warna):
                a, b = geser((x - r, y - r))
                c, d = geser((x + r, y + r))
                gambar.ellipse((a, b, c, d), fill=warna + (40,), outline=warna + (230,), width=3 * SKALA)
            tempel((x - r, y - r, x + r, y + r), lukis)
        tanda((x, y), p['label'], warna)

    gambar = ImageDraw.Draw(lapis)
    for (x, y), teks, warna, jari in lencana:
        j = jari * SKALA
        gambar.ellipse((x - j, y - j, x + j, y + j), fill=warna + (255,), outline=(255, 255, 255, 255),
                       width=3 * SKALA)
        gambar.text((x, y), teks, fill=(255, 255, 255, 255), font=huruf(17 * SKALA, tebal=True), anchor='mm')

    lapis = lapis.resize((lebar, tinggi), Image.LANCZOS)
    hasil = Image.alpha_composite(dasar.convert('RGBA'), lapis)
    tulis = ImageDraw.Draw(hasil)

    # Skala (kiri bawah) dan atribusi penyedia (kanan bawah)
    mpp = meter_per_piksel((min(s[0] for s in semua) + max(s[0] for s in semua)) / 2, zoom)
    panjang_m = next(m for m in (10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000,
                                 200000, 500000) if m / mpp >= 90 or m == 500000)
    px = panjang_m / mpp
    tulis.rectangle((16, tinggi - 44, 32 + px, tinggi - 14), fill=(255, 255, 255, 210))
    tulis.line((24, tinggi - 22, 24 + px, tinggi - 22), fill=(40, 40, 40, 255), width=3)
    tulis.line((24, tinggi - 30, 24, tinggi - 22), fill=(40, 40, 40, 255), width=3)
    tulis.line((24 + px, tinggi - 30, 24 + px, tinggi - 22), fill=(40, 40, 40, 255), width=3)
    label_skala = '%d km' % (panjang_m // 1000) if panjang_m >= 1000 else '%d m' % panjang_m
    tulis.text((30, tinggi - 40), label_skala, fill=(40, 40, 40, 255), font=huruf(15))
    atribusi = teks_atribusi(opsi.get('attribution'))
    if atribusi:
        font = huruf(15)
        kotak = tulis.textbbox((0, 0), atribusi, font=font)
        lebar_teks = kotak[2] - kotak[0]
        tulis.rectangle((lebar - lebar_teks - 20, tinggi - 28, lebar, tinggi), fill=(255, 255, 255, 210))
        tulis.text((lebar - lebar_teks - 10, tinggi - 25), atribusi, fill=(60, 60, 60, 255), font=font)
    if not berhasil:
        _logger.warning('Peta dasar laporan tidak dapat dimuat (%d ubin gagal).', total)

    keluaran = io.BytesIO()
    hasil.convert('RGB').save(keluaran, format='JPEG', quality=85)
    return keluaran.getvalue()
