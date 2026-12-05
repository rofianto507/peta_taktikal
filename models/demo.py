"""Cerita demo: beberapa giat dengan tahap berbeda, dibuat relatif terhadap waktu pemasangan.

Dipanggil dari demo/02_cerita.xml setiap modul dipasang atau di-upgrade (hanya pada database dengan data
demo). Cerita hanya dibuat bila belum ada; data yang sudah ada (termasuk check-in hasil uji) tidak dihapus.
"""
import base64
import io
from datetime import datetime, time, timedelta

import pytz
from PIL import Image, ImageDraw

from odoo import api, fields, models

PARAM_GIAT = 'peta_taktikal.cerita_giat_ids'
WIB = pytz.timezone('Asia/Jakarta')


def _foto(judul):
    """Foto contoh sederhana (JPEG) bertuliskan nama pos."""
    gambar = Image.new('RGB', (800, 600), (52, 73, 94))
    tulis = ImageDraw.Draw(gambar)
    tulis.rectangle((40, 40, 760, 560), outline=(236, 240, 241), width=6)
    tulis.text((80, 260), 'FOTO CONTOH', fill=(236, 240, 241))
    tulis.text((80, 300), judul, fill=(189, 195, 199))
    keluaran = io.BytesIO()
    gambar.save(keluaran, format='JPEG', quality=80)
    return base64.b64encode(keluaran.getvalue())


class Demo(models.AbstractModel):
    _name = 'taktikal.demo'
    _description = 'Cerita Demo Peta Taktikal'

    @api.model
    def _ref(self, xmlid):
        return self.env.ref('peta_taktikal.' + xmlid, raise_if_not_found=False)

    @api.model
    def _personel(self, *kode):
        hasil = self.env['taktikal.personel']
        for k in kode:
            hasil |= self._ref('demo_personel_' + k) or hasil.browse()
        return hasil

    @api.model
    def _cerita_sudah_ada(self):
        Param = self.env['ir.config_parameter'].sudo()
        ids = [int(i) for i in (Param.get_param(PARAM_GIAT) or '').split(',') if i.isdigit()]
        return bool(self.env['taktikal.giat'].sudo().with_context(active_test=False).browse(ids).exists())

    @api.model
    def _giat(self, satwil, nama, jenis, lokasi, mulai, jam, pos, state='siap'):
        """pos: daftar (nama, tugas, lat, lng, radius, personel)."""
        giat = self.env['taktikal.giat'].sudo().create({
            'name': nama, 'jenis': jenis, 'lokasi': lokasi, 'satwil_id': satwil.id,
            'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=jam),
            'pos_ids': [(0, 0, {'sequence': i, 'name': n, 'tugas': t, 'latitude': lat, 'longitude': lng,
                                'radius_m': r, 'personel_ids': [(6, 0, p.ids)]})
                        for i, (n, t, lat, lng, r, p) in enumerate(pos)]})
        giat.write({'state': state})
        return giat

    @api.model
    def _checkin(self, pos, user, waktu, hadir, tambahan=None, catatan=False):
        """Catat check-in seperti aplikasi ponsel: tandai hadir, tambahkan personel lapangan, simpan riwayat."""
        Anggota = self.env['taktikal.anggota'].sudo()
        catat = {'hadir': True, 'waktu_hadir': waktu, 'dicatat_oleh_id': user.id}
        pos.anggota_ids.filtered(lambda a: a.personel_id in hadir).write(catat)
        if tambahan:
            Anggota.create([dict(catat, pos_id=pos.id, personel_id=p.id, sumber='tambahan') for p in tambahan])
        self.env['taktikal.checkin'].sudo().create({
            'pos_id': pos.id, 'user_id': user.id, 'waktu': waktu,
            'latitude': pos.latitude + 0.0002, 'longitude': pos.longitude - 0.0001,
            'akurasi_m': 12.0, 'jarak_m': 24.5,
            'jumlah_hadir': len(hadir) + len(tambahan or []), 'jumlah_anggota': len(pos.anggota_ids),
            'jumlah_tambahan': len(tambahan or []), 'foto': _foto(pos.name), 'catatan': catatan,
        })

    @api.model
    def _muat_cerita(self):
        satwil = {k: self._ref(x) for k, x in (('polda', 'satwil_polda_diy'), ('sleman', 'satwil_polresta_sleman'),
                                               ('depok', 'satwil_polsek_34_04_07'))}
        user = {k: self._ref('demo_user_' + k) for k in ('petugas_sleman', 'petugas_depok', 'admin_polda')}
        if not all(satwil.values()) or not all(user.values()):
            return
        # Cerita dibuat sekali saja; upgrade tidak menghapus atau mengubah data yang sudah ada
        if self._cerita_sudah_ada():
            return

        now = fields.Datetime.now().replace(second=0, microsecond=0)
        now -= timedelta(minutes=now.minute % 15)
        hari_ini = datetime.now(WIB).date()

        def jam_wib(tanggal, jam, menit=0):
            return WIB.localize(datetime.combine(tanggal, time(jam, menit))).astimezone(pytz.utc).replace(tzinfo=None)

        P = self._personel
        # 1. Berlangsung (Polresta Sleman): pos lengkap, sebagian (BKO Polda belum hadir), dan belum check-in
        laga = self._giat(
            satwil['sleman'], 'Pengamanan Laga Sepak Bola Stadion Maguwoharjo', 'EVENT',
            'Stadion Maguwoharjo, Depok, Sleman', now - timedelta(hours=1), 5, [
                ('Pos Pintu Utama', 'Penjagaan dan pemeriksaan penonton', -7.749700, 110.418300, 100,
                 P('sleman_02', 'sleman_03', 'sleman_04')),
                ('Pos Tribun Selatan', 'Pengamanan tribun', -7.751800, 110.419200, 100,
                 P('sleman_05', 'sleman_06', 'polda_05', 'polda_06')),
                ('Pos Simpang Jalan Raya Tajem', 'Pengaturan lalu lintas', -7.747000, 110.415000, 150,
                 P('sleman_07', 'mlati_01', 'mlati_02')),
            ])
        pintu, tribun, _tajem = laga.pos_ids
        self._checkin(pintu, user['petugas_sleman'], now - timedelta(minutes=80),
                      P('sleman_02', 'sleman_03', 'sleman_04'), tambahan=P('sleman_01'),
                      catatan='Kabagops ikut memantau di pintu utama.')
        self._checkin(tribun, user['petugas_sleman'], now - timedelta(minutes=55), P('sleman_05', 'sleman_06'),
                      catatan='Personel BKO Dalmas Polda masih dalam perjalanan.')

        # 2. Selesai kemarin (Polda DIY): semua pos lengkap
        kemarin = hari_ini - timedelta(days=1)
        vip = self._giat(
            satwil['polda'], 'Pengamanan Kunjungan Tamu VIP di Malioboro', 'VIP',
            'Kawasan Malioboro, Kota Yogyakarta', jam_wib(kemarin, 9), 4, [
                ('Pos Titik Nol Kilometer', 'Penjagaan rute', -7.801300, 110.364700, 100,
                 P('polda_03', 'polda_04', 'polda_07')),
                ('Pos Pasar Beringharjo', 'Penjagaan rute', -7.798800, 110.365500, 100,
                 P('polda_02', 'polda_08', 'gondokusuman_01')),
            ])
        for i, pos in enumerate(vip.pos_ids):
            self._checkin(pos, user['admin_polda'], jam_wib(kemarin, 8, 30 + i * 10), pos.anggota_ids.personel_id)

        # 3. Terjadwal besok (Polsek Depok)
        kampus = self._giat(
            satwil['depok'], 'Pengamanan Kegiatan Kampus di Caturtunggal', 'EVENT',
            'Kawasan UGM, Caturtunggal, Depok', jam_wib(hari_ini + timedelta(days=1), 7), 5, [
                ('Pos Bundaran UGM', 'Pengaturan lalu lintas', -7.776800, 110.376200, 100,
                 P('depok_02', 'depok_04', 'depok_05')),
                ('Pos Gerbang Lembah UGM', 'Penjagaan', -7.770300, 110.382600, 100, P('depok_03', 'depok_06')),
            ])

        # 4. Draf (Polsek Depok): malam tahun baru berikutnya
        tahun_baru = datetime(hari_ini.year, 12, 31).date()
        if tahun_baru <= hari_ini:
            tahun_baru = tahun_baru.replace(year=tahun_baru.year + 1)
        draf = self._giat(
            satwil['depok'], 'Rencana Pengamanan Malam Tahun Baru', 'LAINNYA',
            'Jalan Gejayan dan Babarsari, Depok', jam_wib(tahun_baru, 20), 7, [
                ('Pos Simpang Gejayan', 'Pengaturan lalu lintas', -7.774500, 110.390000, 100, P('depok_04')),
                ('Pos Jalan Babarsari', 'Patroli', -7.776600, 110.414000, 200, P('depok_05')),
            ], state='draft')

        self.env['ir.config_parameter'].sudo().set_param(
            PARAM_GIAT, ','.join(str(i) for i in (laga | vip | kampus | draf).ids))
