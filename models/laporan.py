"""Laporan PDF detail giat: identitas, peta (pos, rute, area), rute & area, pos, dan personel per pos.
Untuk giat yang sudah selesai ditambah grafik kehadiran, tren check-in, riwayat check-in, dan dokumentasi.

Isi laporan disusun di sini agar template QWeb tetap sederhana. Hak baca giat diperiksa dengan akun
yang mencetak; nama personel BKO dari satwil lain dibaca dengan sudo seperti di dashboard.
"""
import base64
import io
import logging
import re
import string
from datetime import timedelta

import pytz
from PIL import Image

from odoo import api, fields, models

from . import peta_statis
from .bentuk import WARNA_BAWAAN
from .giat import BUKA_SEBELUM

_logger = logging.getLogger(__name__)

LABEL_STATUS = {'lengkap': 'Lengkap', 'sebagian': 'Sebagian', 'belum': 'Belum check-in'}
# Warna status pos di peta laporan, sama dengan peta dashboard (dashboard_grafik.js WARNA_STATUS)
WARNA_STATUS_PETA = {'lengkap': (43, 138, 62), 'sebagian': (232, 89, 12), 'belum': (134, 142, 150)}
ZONA_INDONESIA =('Asia/Jakarta', 'Asia/Pontianak', 'Asia/Makassar', 'Asia/Jayapura')
BULAN = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober',
         'November', 'Desember']


def label_bentuk(i):
    """A, B, ..., Z, AA, AB, ... untuk rute/area di peta dan tabel."""
    huruf = string.ascii_uppercase
    return huruf[i] if i < 26 else huruf[i // 26 - 1] + huruf[i % 26]


class LaporanGiat(models.AbstractModel):
    _name = 'report.peta_taktikal.laporan_giat'
    _description = 'Laporan Giat Pengamanan'

    @api.model
    def _get_report_values(self, docids, data=None):
        giat = self.env['taktikal.giat'].browse(docids)
        giat.check_access('read')
        return {'doc_ids': docids, 'doc_model': 'taktikal.giat', 'docs': giat,
                'laporan': {g.id: self._isi_laporan(g) for g in giat}}

    # ── Format ───────────────────────────────────────────────────────────
    @api.model
    def _zona(self):
        """Zona waktu Indonesia akun (WIB/WITA/WIT); akun dengan zona lain memakai WIB."""
        tz = self.env.user.tz
        return pytz.timezone(tz if tz in ZONA_INDONESIA else 'Asia/Jakarta')

    @api.model
    def _waktu(self, nilai, jam_saja=False):
        """'6 Desember 2026 07.00' atau '07.00' di zona waktu akun."""
        if not nilai:
            return ''
        lokal = pytz.utc.localize(nilai).astimezone(self._zona())
        jam = '%02d.%02d' % (lokal.hour, lokal.minute)
        return jam if jam_saja else '%d %s %d %s' % (lokal.day, BULAN[lokal.month - 1], lokal.year, jam)

    @api.model
    def _jadwal(self, giat):
        mulai = pytz.utc.localize(giat.waktu_mulai).astimezone(self._zona())
        selesai = pytz.utc.localize(giat.waktu_selesai).astimezone(self._zona())
        akhir = self._waktu(giat.waktu_selesai, jam_saja=mulai.date() == selesai.date())
        return '%s – %s %s' % (self._waktu(giat.waktu_mulai), akhir, mulai.tzname())

    @api.model
    def _label_pilihan(self, rec, kolom):
        return dict(rec._fields[kolom]._description_selection(self.env)).get(rec[kolom], '')

    # ── Isi ──────────────────────────────────────────────────────────────
    @api.model
    def _isi_laporan(self, giat):
        bentuk = giat.bentuk_ids._data_peta()
        for i, b in enumerate(bentuk):
            b['label'] = label_bentuk(i)
            # Warna dari isian pengguna dipakai di atribut style: hanya kode heksa yang diterima
            if not re.fullmatch(r'#[0-9a-fA-F]{6}', b['warna'] or ''):
                b['warna'] = WARNA_BAWAAN.get(b['jenis'], '#c92a2a')
            b['jenis_label'] = 'Area Pengamanan' if b['jenis'] == 'area' else 'Rute'
            b['ukuran'] = ('%s · keliling %s' % (b['luas'], b['panjang'])) if b['jenis'] == 'area' else b['panjang']

        # Setelah check-in dibuka, pos di peta diwarnai sesuai status seperti di dashboard
        ada_status = giat.tahap in ('berlangsung', 'selesai')
        ada_checkin = set(giat.sudo().checkin_ids.pos_id.ids) if ada_status else set()
        pos = []
        for i, p in enumerate(giat.pos_ids, start=1):
            anggota = []
            for a in p.anggota_ids.sudo():
                personel = a.personel_id
                anggota.append({
                    'nama': ' '.join(filter(None, [personel.pangkat, personel.name])),
                    'nrp': personel.nrp, 'jabatan': personel.jabatan or '', 'satwil': personel.satwil_id.name,
                    'tambahan': a.sumber == 'tambahan', 'hadir': a.hadir,
                    'waktu_hadir': self._waktu(a.waktu_hadir, jam_saja=True),
                })
            pos.append({
                'label': str(i), 'nama': p.name, 'tugas': p.tugas or '', 'keterangan': p.keterangan or '',
                'lat': p.latitude, 'lng': p.longitude, 'radius_m': p.radius_m,
                'koordinat': '%.6f, %.6f' % (p.latitude, p.longitude),
                'wilayah': p.sudo()._wilayah_ringkas(),
                'jumlah_anggota': len(anggota), 'jumlah_hadir': sum(1 for a in anggota if a['hadir']),
                'anggota': anggota,
            })
            if ada_status:
                data = pos[-1]
                if p.id not in ada_checkin:
                    data['status'] = 'belum'
                elif data['jumlah_anggota'] and data['jumlah_hadir'] == data['jumlah_anggota']:
                    data['status'] = 'lengkap'
                else:
                    data['status'] = 'sebagian'
                data['warna'] = WARNA_STATUS_PETA[data['status']]
                data['warna_heks'] = '#%02x%02x%02x' % data['warna']

        personel, hadir = giat.jumlah_personel, giat.jumlah_hadir
        return {
            'jenis': self._label_pilihan(giat, 'jenis'),
            'tahap': self._label_pilihan(giat, 'tahap'),
            'tahap_kode': giat.tahap,
            'jadwal': self._jadwal(giat),
            'dicetak': self._waktu(fields.Datetime.now()),
            'dicetak_oleh': self.env.user.name,
            'rekap': [
                ('Pos', giat.jumlah_pos), ('Personel', personel), ('Hadir', hadir),
                ('Kehadiran', '%s%%' % (round(100 * hadir / personel) if personel else 0)),
                ('Rute', sum(1 for b in bentuk if b['jenis'] == 'rute')),
                ('Area', sum(1 for b in bentuk if b['jenis'] == 'area')),
            ],
            'bentuk': bentuk,
            'pos': pos,
            'peta': self._peta(pos, bentuk),
            # Grafik, riwayat check-in, dan dokumentasi hanya untuk giat yang sudah selesai
            'pelaksanaan': self._pelaksanaan(giat, pos) if giat.tahap == 'selesai' else False,
            'status_peta': ada_status,
        }

    # ── Pelaksanaan (giat selesai) ───────────────────────────────────────
    @api.model
    def _pelaksanaan(self, giat, pos):
        # Hak baca giat sudah diperiksa; riwayat dan dokumentasi giat ini dibaca lengkap
        giat_su = giat.sudo()
        checkin = giat_su.checkin_ids.sorted(lambda c: (c.waktu, c.id))
        status = {'lengkap': 0, 'sebagian': 0, 'belum': 0}
        kehadiran = []
        for p in pos:
            # Status sudah ditentukan saat menyusun pos (giat selesai selalu memilikinya)
            kode = p['status']
            status[kode] += 1
            kehadiran.append({'label': p['label'], 'nama': p['nama'], 'hadir': p['jumlah_hadir'],
                              'anggota': p['jumlah_anggota'], 'status': kode,
                              'persen': round(100 * p['jumlah_hadir'] / p['jumlah_anggota'])
                              if p['jumlah_anggota'] else 0})
        jumlah_pos = len(pos) or 1
        komposisi = [{'kode': k, 'label': LABEL_STATUS[k], 'jumlah': status[k],
                      'persen': round(100 * status[k] / jumlah_pos, 1)} for k in ('lengkap', 'sebagian', 'belum')]

        dok = giat_su.dokumentasi_ids.sorted(lambda d: (d.waktu, d.id))
        return {
            'kehadiran': kehadiran,
            'komposisi': komposisi,
            'tren': self._tren(giat_su, checkin),
            'checkin': [{
                'waktu': self._waktu(c.waktu, jam_saja=True), 'tanggal': self._waktu(c.waktu),
                'pos': c.pos_id.name, 'oleh': c.user_id.name,
                'hadir': '%d/%d' % (c.jumlah_hadir, c.jumlah_anggota), 'tambahan': c.jumlah_tambahan,
                'jarak': '%d m' % round(c.jarak_m), 'akurasi': '±%d m' % round(c.akurasi_m),
                'catatan': c.catatan or '',
            } for c in checkin],
            'foto': [f for f in (self._data_dok(d) for d in dok if d.jenis == 'foto') if f['gambar']],
            'video': [self._data_dok(d) for d in dok if d.jenis == 'video'],
        }

    @api.model
    def _data_dok(self, d):
        return {
            'gambar': self._jpeg(d.pratinjau) if d.jenis == 'foto' else '',
            'pos': d.pos_id.name or '', 'waktu': self._waktu(d.waktu), 'oleh': d.diunggah_oleh_id.name,
            'catatan': d.catatan or '', 'nama': d.nama_berkas or '',
        }

    @api.model
    def _jpeg(self, b64):
        """Data URI JPEG dari gambar base64 (pembuat PDF tidak mengenal WebP), atau '' bila gagal."""
        if not b64:
            return ''
        try:
            gambar = Image.open(io.BytesIO(base64.b64decode(b64))).convert('RGBA')
            # Bagian transparan (mis. logo PNG) menjadi putih, bukan hitam
            latar = Image.new('RGBA', gambar.size, (255, 255, 255, 255))
            gambar = Image.alpha_composite(latar, gambar).convert('RGB')
            keluaran = io.BytesIO()
            gambar.save(keluaran, format='JPEG', quality=82)
        except Exception:  # noqa: BLE001 - satu foto rusak tidak boleh menggagalkan laporan
            _logger.info('Foto dokumentasi tidak dapat dimasukkan ke laporan.', exc_info=True)
            return ''
        return 'data:image/jpeg;base64,' + base64.b64encode(keluaran.getvalue()).decode()

    @api.model
    def _tren(self, giat, checkin):
        """Jumlah check-in dan personel hadir per jam (atau per hari bila giat lebih dari 36 jam),
        sejak check-in dibuka sampai giat selesai."""
        zona = self._zona()
        awal = pytz.utc.localize(giat.waktu_mulai - BUKA_SEBELUM).astimezone(zona)
        akhir = pytz.utc.localize(giat.waktu_selesai).astimezone(zona)
        per_jam = akhir - awal <= timedelta(hours=36)

        def ember(waktu):
            lokal = pytz.utc.localize(waktu).astimezone(zona)
            return lokal.replace(minute=0, second=0, microsecond=0) if per_jam else lokal.date()

        daftar, ini = [], ember(giat.waktu_mulai - BUKA_SEBELUM)
        while ini <= ember(giat.waktu_selesai) and len(daftar) < 60:
            daftar.append(ini)
            ini = zona.normalize(ini + timedelta(hours=1)) if per_jam else ini + timedelta(days=1)
        urutan = {e: i for i, e in enumerate(daftar)}
        jumlah_checkin, jumlah_hadir = [0] * len(daftar), [0] * len(daftar)
        for c in checkin:
            i = urutan.get(ember(c.waktu))
            if i is not None:
                jumlah_checkin[i] += 1
        for a in giat.pos_ids.anggota_ids.filtered('waktu_hadir'):
            i = urutan.get(ember(a.waktu_hadir))
            if i is not None:
                jumlah_hadir[i] += 1
        tertinggi = max(jumlah_checkin + jumlah_hadir + [1])
        return {
            'satuan': 'jam' if per_jam else 'hari',
            'tertinggi': tertinggi,
            'kolom': [{
                'label': '%02d.00' % e.hour if per_jam else '%d %s' % (e.day, BULAN[e.month - 1][:3]),
                'checkin': jumlah_checkin[i], 'hadir': jumlah_hadir[i],
                # Tinggi batang dalam piksel (grafik setinggi 120 px)
                'tinggi_checkin': round(120 * jumlah_checkin[i] / tertinggi),
                'tinggi_hadir': round(120 * jumlah_hadir[i] / tertinggi),
            } for i, e in enumerate(daftar)],
            'total_checkin': sum(jumlah_checkin), 'total_hadir': sum(jumlah_hadir),
        }

    @api.model
    def _peta(self, pos, bentuk):
        """Gambar peta (data URI JPEG), atau '' bila tidak ada titik atau gambar gagal dibuat."""
        titik_pos = [p for p in pos if p['lat'] or p['lng']]
        if not titik_pos and not bentuk:
            return ''
        try:
            gambar = peta_statis.gambar_peta(titik_pos, bentuk, self.env['taktikal.pengaturan']._peta_dasar_laporan())
        except Exception:  # noqa: BLE001 - laporan tetap tercetak tanpa peta
            _logger.exception('Gambar peta laporan gagal dibuat.')
            return ''
        return 'data:image/jpeg;base64,' + base64.b64encode(gambar).decode() if gambar else ''
