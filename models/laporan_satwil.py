"""Laporan PDF profil satwil: identitas dan kontak, pimpinan beserta riwayatnya, peta wilayah hukum dan markas,
wilayah hukum, satwil jajaran, dan ringkasan giat.

Angka giat mengikuti hak akses akun yang mencetak. Nama pejabat dibaca lewat field related (sudo) seperti di
formulir satwil, sehingga pejabat dari satwil lain tetap tercetak namanya.
"""
import base64
import logging

from odoo import api, fields, models

from . import peta_statis
from .laporan import BULAN
from .satwil import TAHAP_GIAT
from .wilayah import sederhanakan_poligon

_logger = logging.getLogger(__name__)

WARNA_WILAYAH = '#7048e8'
WARNA_MARKAS = (11, 37, 69)
WARNA_JAJARAN = (58, 123, 191)
TOLERANSI_PETA = 0.0005
GIAT_TERAKHIR = 10
LABEL_TINGKAT = {'POLDA': 'Polda', 'POLRES': 'Polres', 'POLSEK': 'Polsek'}


class LaporanSatwil(models.AbstractModel):
    _name = 'report.peta_taktikal.laporan_satwil'
    _description = 'Laporan Profil Satwil'

    @api.model
    def _get_report_values(self, docids, data=None):
        satwil = self.env['taktikal.satwil'].browse(docids)
        satwil.check_access('read')
        return {'doc_ids': docids, 'doc_model': 'taktikal.satwil', 'docs': satwil,
                'profil': {s.id: self._isi_profil(s) for s in satwil}}

    @api.model
    def _tanggal(self, nilai):
        return '%d %s %d' % (nilai.day, BULAN[nilai.month - 1], nilai.year) if nilai else ''

    @api.model
    def _pejabat(self, personel):
        personel = personel.sudo()
        return ' '.join(filter(None, [personel.pangkat, personel.name])) if personel else ''

    # ── Isi ──────────────────────────────────────────────────────────────
    @api.model
    def _wilayah_hukum(self, satwil):
        """Wilayah yang digambar di peta dan ditabelkan: kabupaten/kota untuk Polda dan Polres, kecamatan untuk Polsek."""
        if satwil.tingkat == 'POLSEK':
            return satwil.kecamatan_ids
        if satwil.tingkat == 'POLRES':
            return satwil.kabupaten_ids
        return self.env['taktikal.kabupaten'].search([('satwil_id', 'child_of', satwil.id)])

    @api.model
    def _isi_profil(self, satwil):
        Laporan = self.env['report.peta_taktikal.laporan_giat']
        hari_ini = fields.Date.context_today(self)

        pimpinan = []
        for jabatan, personel, sebutan in (('kepala', satwil.kepala_id, satwil.sebutan_kepala),
                                           ('wakil', satwil.wakil_id, satwil.sebutan_wakil)):
            menjabat = satwil.pimpinan_ids.filtered(lambda p: p.menjabat and p.jabatan == jabatan)[:1]
            pimpinan.append({'sebutan': sebutan, 'nama': self._pejabat(personel), 'nrp': menjabat.nrp or '',
                             'sejak': self._tanggal(menjabat.tanggal_mulai)})
        riwayat = [{
            'sebutan': p.sebutan, 'nama': self._pejabat(p.personel_id), 'nrp': p.nrp or '',
            'mulai': self._tanggal(p.tanggal_mulai), 'selesai': self._tanggal(p.tanggal_selesai),
            'menjabat': p.menjabat, 'keterangan': p.keterangan or '',
        } for p in satwil.pimpinan_ids.sorted(lambda p: (p.tanggal_mulai, p.id), reverse=True)]

        wilayah = self._wilayah_hukum(satwil)
        if satwil.tingkat == 'POLSEK':
            tabel_wilayah = [{'kode': k.kode, 'nama': 'Kec. %s' % k.name, 'induk': k.kabupaten_id.name,
                              'satwil': '', 'rincian': ', '.join(k.desa_ids.sorted('kode').mapped('name')),
                              'jumlah': k.jumlah_desa} for k in wilayah]
        else:
            tabel_wilayah = [{'kode': k.kode, 'nama': k.name, 'induk': '', 'satwil': k.satwil_id.name or '',
                              'rincian': ', '.join(k.kecamatan_ids.sorted('kode').mapped('name')),
                              'jumlah': k.jumlah_desa} for k in wilayah]

        jajaran = satwil.child_ids.sorted('name')
        tabel_jajaran = [{
            'label': str(i), 'nama': j.name, 'kepala': self._pejabat(j.kepala_id), 'sebutan': j.sebutan_kepala,
            'telepon': j.telepon or j.hotline or '', 'personel': j.jumlah_personel, 'giat': j.giat_total,
            'ada_markas': bool(j.latitude or j.longitude),
        } for i, j in enumerate(jajaran, start=1)]

        jumlah_kecamatan = sum(len(w.kecamatan_ids) for w in wilayah) if satwil.tingkat != 'POLSEK' else len(wilayah)
        jumlah_desa = sum(w.jumlah_desa for w in wilayah)
        giat_terakhir = []
        for g in self.env['taktikal.giat'].search(satwil._domain_giat(), limit=GIAT_TERAKHIR):
            giat_terakhir.append({
                'kode': g.code, 'nama': g.name, 'satwil': g.satwil_id.name, 'jadwal': Laporan._jadwal(g),
                'tahap': Laporan._label_pilihan(g, 'tahap'), 'tahap_kode': g.tahap,
                'kehadiran': '%d/%d' % (g.jumlah_hadir, g.jumlah_personel),
            })
        return {
            'tingkat': LABEL_TINGKAT.get(satwil.tingkat, ''),
            'markas': '%.6f, %.6f' % (satwil.latitude, satwil.longitude) if satwil.latitude or satwil.longitude else '',
            'foto': Laporan._jpeg(satwil.foto) if satwil.foto else '',
            'pimpinan': pimpinan,
            'riwayat': riwayat,
            'rekap': [
                ('Personel', satwil.jumlah_personel), ('Satwil Jajaran', len(jajaran)),
                ('Kecamatan', jumlah_kecamatan), ('Desa/Kel.', jumlah_desa),
                ('Giat', satwil.giat_total), ('Kehadiran', '%s%%' % ('%g' % satwil.kehadiran_rata)),
            ],
            'wilayah': tabel_wilayah,
            'judul_wilayah': 'Kecamatan' if satwil.tingkat == 'POLSEK' else 'Kabupaten/Kota',
            'jajaran': tabel_jajaran,
            'giat': [(label, satwil['giat_%s' % kode]) for kode, label in TAHAP_GIAT],
            'giat_terakhir': giat_terakhir,
            'peta': self._peta(satwil, wilayah, jajaran),
            'dicetak': Laporan._waktu(fields.Datetime.now()),
            'dicetak_oleh': self.env.user.name,
            'hari_ini': self._tanggal(hari_ini),
        }

    @api.model
    def _peta(self, satwil, wilayah, jajaran):
        """Peta wilayah hukum (area) dengan markas satwil (M) dan markas jajaran bernomor, atau ''."""
        bentuk = []
        for w in wilayah:
            _kotak, poligon = w._bentuk_batas()
            for p in sederhanakan_poligon(poligon, TOLERANSI_PETA):
                bentuk.append({'label': '', 'jenis': 'area', 'warna': WARNA_WILAYAH,
                               'titik': [[lat, lng] for lng, lat in p[0]]})
        titik = []
        for i, j in enumerate(jajaran.sorted('name'), start=1):
            if j.latitude or j.longitude:
                titik.append({'label': str(i), 'lat': j.latitude, 'lng': j.longitude, 'radius_m': 0,
                              'warna': WARNA_JAJARAN})
        if satwil.latitude or satwil.longitude:
            titik.append({'label': 'M', 'lat': satwil.latitude, 'lng': satwil.longitude, 'radius_m': 0,
                          'warna': WARNA_MARKAS})
        if not titik and not bentuk:
            return ''
        try:
            gambar = peta_statis.gambar_peta(titik, bentuk, self.env['taktikal.pengaturan']._peta_dasar_laporan())
        except Exception:  # noqa: BLE001 - laporan tetap tercetak tanpa peta
            _logger.exception('Gambar peta profil satwil gagal dibuat.')
            return ''
        return 'data:image/jpeg;base64,' + base64.b64encode(gambar).decode() if gambar else ''
