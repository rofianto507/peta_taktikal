"""API aplikasi ponsel /taktikal (dipanggil controller dengan akun yang login).

- Hanya Petugas Lapangan, dan hanya giat yang penyelenggaranya tepat satwil akun (tanpa jajaran).
- Data dibaca dengan hak akun sendiri, sehingga record rule yang sama dengan backend berlaku.
  sudo hanya untuk mencatat kehadiran dan riwayat check-in, setelah semua pemeriksaan lolos.
- Semua aturan check-in diperiksa di server; pemeriksaan di ponsel hanya untuk kenyamanan.
- Posisi GPS dari ponsel tetap bisa dipalsukan. Check-in adalah alat bantu pemantauan, bukan bukti hukum.
"""
import base64
import math
import re
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .dokumentasi import CATATAN_MAKS as CATATAN_DOK_MAKS, UNGGAH_SESUDAH
from .giat import BUKA_SEBELUM

LOKASI_SEKITAR_M = 1000                  # lokasi penting yang ditampilkan: sejauh ini dari pos
LOKASI_SEKITAR_MAKS = 100
AKURASI_MAKS_M = 100                     # akurasi GPS terburuk yang masih diterima
TAMPIL_SEBELUM = timedelta(hours=24)     # giat Siap sudah tampil di ponsel sejak sehari sebelum mulai
JEDA_KIRIM = timedelta(seconds=10)       # batas kiriman beruntun per akun
FOTO_MAKS_BYTE = 5 * 1024 * 1024
CARI_MIN, CARI_MAKS = 3, 10
CATATAN_MAKS = 500
POLA_KUNCI = re.compile(r'[A-Za-z0-9_-]{8,64}')


def jarak_meter(lat1, lng1, lat2, lng2):
    """Jarak garis lurus dua titik (rumus haversine), dalam meter."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def angka(nilai):
    """Bilangan pecahan yang sah, atau None."""
    try:
        hasil = float(nilai)
    except (TypeError, ValueError):
        return None
    return hasil if math.isfinite(hasil) else None


def daftar_id(nilai):
    hasil = set()
    for satu in nilai or []:
        if isinstance(satu, bool):
            continue
        try:
            hasil.add(int(satu))
        except (TypeError, ValueError):
            continue
    return hasil


def jenis_foto(data):
    """'jpeg', 'png', 'webp', atau None, dibaca dari magic byte."""
    if data.startswith(b'\xff\xd8\xff'):
        return 'jpeg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 'webp'
    return None


def utc(nilai):
    return fields.Datetime.to_string(nilai) if nilai else ''


class Ponsel(models.AbstractModel):
    _name = 'taktikal.ponsel'
    _description = 'API Aplikasi Ponsel Peta Taktikal'

    # ── Akun dan cakupan ─────────────────────────────────────────────────
    @api.model
    def _petugas(self):
        user = self.env.user
        if self.env.su or not user.has_group('peta_taktikal.group_petugas') or not user.taktikal_satwil_id:
            raise AccessError('Aplikasi ponsel hanya untuk Petugas Lapangan.')
        return user

    @api.model
    def _domain_giat(self, now=None):
        """Giat Siap milik satwil akun (tepat, tanpa jajaran) yang sudah dekat waktunya. Giat yang sudah
        selesai tetap tampil selama dokumentasinya masih bisa diunggah."""
        now = now or fields.Datetime.now()
        return [('satwil_id', '=', self._petugas().taktikal_satwil_id.id),
                ('state', '=', 'siap'), ('active', '=', True),
                ('waktu_mulai', '<=', now + TAMPIL_SEBELUM), ('waktu_selesai', '>=', now - UNGGAH_SESUDAH)]

    @api.model
    def _giat(self, giat_id):
        giat = self.env['taktikal.giat'].search(self._domain_giat() + [('id', '=', int(giat_id or 0))])
        if not giat:
            raise AccessError('Giat tidak ditemukan.')
        return giat

    @api.model
    def _pos(self, pos_id):
        pos = self.env['taktikal.pos'].search([('id', '=', int(pos_id or 0))])
        if not pos:
            raise AccessError('Pos tidak ditemukan.')
        self._giat(pos.giat_id.id)
        return pos

    # ── Bentuk data ──────────────────────────────────────────────────────
    @api.model
    def _data_giat(self, giat):
        boleh, pesan = giat._jendela_checkin()
        bisa_unggah, pesan_unggah = self.env['taktikal.dokumentasi']._jendela_unggah(giat)
        return {
            'id': giat.id, 'kode': giat.code, 'nama': giat.name,
            'jenis': dict(giat._fields['jenis']._description_selection(self.env)).get(giat.jenis, ''),
            'lokasi': giat.lokasi or '', 'satwil': giat.satwil_id.name,
            'mulai': utc(giat.waktu_mulai), 'selesai': utc(giat.waktu_selesai),
            'buka': utc(giat.waktu_mulai - BUKA_SEBELUM),
            'bisa_checkin': boleh, 'pesan': pesan,
            'sudah_selesai': giat.waktu_selesai < fields.Datetime.now(),
            'bisa_unggah': bisa_unggah, 'pesan_unggah': pesan_unggah,
            'jumlah_dokumentasi': giat.jumlah_dokumentasi,
            'jumlah_pos': giat.jumlah_pos, 'jumlah_personel': giat.jumlah_personel,
            'jumlah_hadir': giat.jumlah_hadir,
        }

    @api.model
    def _data_anggota(self, anggota):
        p = anggota.personel_id
        return {'id': anggota.id, 'nama': p.name, 'nrp': p.nrp, 'pangkat': p.pangkat or '',
                'jabatan': p.jabatan or '', 'satwil': p.satwil_id.name, 'sumber': anggota.sumber,
                'hadir': anggota.hadir, 'waktu_hadir': utc(anggota.waktu_hadir)}

    # ── Baca ─────────────────────────────────────────────────────────────
    @api.model
    def awal(self):
        user = self._petugas()
        giat = self.env['taktikal.giat'].search(self._domain_giat(), order='waktu_mulai, id')
        return {
            'pengguna': {'nama': user.name, 'satwil': user.taktikal_satwil_id.name},
            'akurasi_maks_m': AKURASI_MAKS_M,
            'giat': [self._data_giat(g) for g in giat],
        }

    @api.model
    def daftar_pos(self, giat_id, latitude=None, longitude=None):
        giat = self._giat(giat_id)
        lat, lng = angka(latitude), angka(longitude)
        ada_posisi = lat is not None and lng is not None
        daftar = []
        for pos in giat.pos_ids:
            jarak = jarak_meter(lat, lng, pos.latitude, pos.longitude) if ada_posisi else None
            daftar.append({
                'id': pos.id, 'nama': pos.name, 'tugas': pos.tugas or '', 'wilayah': pos._wilayah_ringkas(),
                'latitude': pos.latitude, 'longitude': pos.longitude, 'radius_m': pos.radius_m,
                'jarak_m': round(jarak) if jarak is not None else None,
                'dalam_radius': jarak is not None and jarak <= pos.radius_m,
                'jumlah_anggota': pos.jumlah_anggota, 'jumlah_hadir': pos.jumlah_hadir,
            })
        # Terdekat di atas; tanpa posisi GPS, urutan rencana dipertahankan
        if ada_posisi:
            daftar.sort(key=lambda p: p['jarak_m'])
        return {'giat': self._data_giat(giat), 'pos': daftar}

    @api.model
    def detail_pos(self, pos_id):
        pos = self._pos(pos_id)
        return {
            'id': pos.id, 'nama': pos.name, 'tugas': pos.tugas or '', 'keterangan': pos.keterangan or '',
            'wilayah': pos._wilayah_ringkas(),
            'latitude': pos.latitude, 'longitude': pos.longitude, 'radius_m': pos.radius_m,
            'giat': self._data_giat(pos.giat_id),
            'anggota': [self._data_anggota(a) for a in pos.anggota_ids],
            'bentuk': pos.giat_id.bentuk_ids._data_peta(),
            'peta_dasar': self.env['taktikal.pengaturan']._daftar_peta_dasar(),
        }

    @api.model
    def lokasi_sekitar(self, pos_id):
        """Lokasi penting di sekitar pos (data ringkas untuk peta check-in), terdekat lebih dulu."""
        pos = self._pos(pos_id)
        if not (pos.latitude or pos.longitude):
            return []
        lokasi = self.env['taktikal.lokasi']._cari_sekitar(
            {'titik': [[pos.latitude, pos.longitude]], 'jarak_m': LOKASI_SEKITAR_M}, LOKASI_SEKITAR_MAKS * 5)
        hasil = [{
            'id': rec.id, 'nama': rec.name, 'kategori': rec.kategori_id.name,
            'ikon': rec.ikon, 'warna': rec.warna,
            'latitude': rec.latitude, 'longitude': rec.longitude,
            'alamat': rec.alamat or '', 'kontak_nama': rec.kontak_nama or '', 'kontak_telepon': rec.kontak_telepon or '',
            'jarak_m': round(jarak_meter(pos.latitude, pos.longitude, rec.latitude, rec.longitude)),
        } for rec in lokasi]
        hasil.sort(key=lambda h: h['jarak_m'])
        return hasil[:LOKASI_SEKITAR_MAKS]

    @api.model
    def cari_personel(self, pos_id, kata):
        pos = self._pos(pos_id)
        kata = (kata or '').strip()[:60]
        if len(kata) < CARI_MIN:
            return []
        # Anggota tambahan boleh dari satwil mana pun (BKO); hanya data ringkas yang dikirim
        sudah = set(pos.giat_id.sudo().pos_ids.anggota_ids.personel_id.ids)
        hasil = self.env['taktikal.personel'].sudo().search(
            ['|', ('nrp', 'ilike', kata), ('name', 'ilike', kata)], limit=CARI_MAKS, order='name')
        return [{'id': p.id, 'nama': p.name, 'nrp': p.nrp, 'pangkat': p.pangkat or '',
                 'jabatan': p.jabatan or '', 'satwil': p.satwil_id.name, 'sudah_ditugaskan': p.id in sudah}
                for p in hasil]

    # ── Dokumentasi ──────────────────────────────────────────────────────
    @api.model
    def _data_dokumentasi(self, dok, bisa_unggah):
        user = self.env.user
        unik = '?unique=%s' % dok.ukuran_byte
        milik_saya = dok.diunggah_oleh_id == user and dok.sumber == 'ponsel'
        return {
            'id': dok.id, 'jenis': dok.jenis, 'catatan': dok.catatan or '', 'waktu': utc(dok.waktu),
            'pengunggah': dok.diunggah_oleh_id.name, 'pos': dok.pos_id.name or '',
            'url': '/web/content/taktikal.dokumentasi/%d/berkas%s' % (dok.id, unik),
            'pratinjau': ('/web/image/taktikal.dokumentasi/%d/pratinjau%s' % (dok.id, unik)
                          if dok.jenis == 'foto' else ''),
            'milik_saya': milik_saya, 'bisa_hapus': milik_saya and bisa_unggah,
        }

    @api.model
    def daftar_dokumentasi(self, giat_id):
        giat = self._giat(giat_id)
        bisa_unggah = self.env['taktikal.dokumentasi']._jendela_unggah(giat)[0]
        return {
            'giat': self._data_giat(giat),
            'pos': [{'id': p.id, 'nama': p.name} for p in giat.pos_ids],
            'dokumentasi': [self._data_dokumentasi(d, bisa_unggah) for d in giat.dokumentasi_ids],
        }

    @api.model
    def unggah_dokumentasi(self, giat_id, kunci, berkas=None, nama_berkas=None, pos_id=None, catatan=None,
                           latitude=None, longitude=None):
        """Satu berkas (bytes) per kiriman; beberapa berkas dikirim berurutan dengan kunci masing-masing.
        Jenis dan ukuran berkas diperiksa model dokumentasi."""
        user = self._petugas()
        kunci = kunci if isinstance(kunci, str) else ''
        if not POLA_KUNCI.fullmatch(kunci):
            raise UserError('Kunci kiriman tidak sah. Muat ulang aplikasi.')
        Dok = self.env['taktikal.dokumentasi'].sudo()
        giat = self._giat(giat_id)
        lama = Dok.search([('diunggah_oleh_id', '=', user.id), ('kunci', '=', kunci)])
        if lama:
            if lama.giat_id != giat:
                raise UserError('Kunci kiriman sudah dipakai.')
            return self._data_dokumentasi(lama, True)
        boleh, pesan = Dok._jendela_unggah(giat)
        if not boleh:
            raise UserError(pesan)
        if not berkas:
            raise UserError('Pilih foto atau video yang akan diunggah.')
        pos = self.env['taktikal.pos']
        if pos_id:
            pos = giat.pos_ids.filtered(lambda p: p.id == angka(pos_id))
            if not pos:
                raise UserError('Pos tidak termasuk giat ini.')
        lat, lng = angka(latitude), angka(longitude)
        ada_posisi = lat is not None and lng is not None and -90 <= lat <= 90 and -180 <= lng <= 180
        dok = Dok.create({
            'giat_id': giat.id, 'pos_id': pos.id, 'berkas': base64.b64encode(berkas),
            'nama_berkas': (nama_berkas if isinstance(nama_berkas, str) else '')[:200] or False,
            'catatan': (catatan if isinstance(catatan, str) else '').strip()[:CATATAN_DOK_MAKS],
            'diunggah_oleh_id': user.id, 'sumber': 'ponsel', 'kunci': kunci,
            'latitude': lat if ada_posisi else False, 'longitude': lng if ada_posisi else False,
        })
        return self._data_dokumentasi(dok.with_env(self.env), True)

    @api.model
    def hapus_dokumentasi(self, dok_id):
        """Petugas hanya menghapus unggahannya sendiri dari ponsel, selama jendela unggah masih terbuka."""
        user = self._petugas()
        dok = self.env['taktikal.dokumentasi'].search([('id', '=', int(dok_id or 0))])
        if not dok:
            raise AccessError('Dokumentasi tidak ditemukan.')
        giat = self._giat(dok.giat_id.id)
        if dok.diunggah_oleh_id != user or dok.sumber != 'ponsel':
            raise UserError('Hanya dokumentasi unggahan Anda sendiri yang bisa dihapus.')
        boleh, pesan = dok._jendela_unggah(giat)
        if not boleh:
            raise UserError(pesan)
        dok.sudo().unlink()
        return {'id': int(dok_id)}

    # ── Check-in ─────────────────────────────────────────────────────────
    @api.model
    def _periksa_foto(self, data):
        if not data:
            raise UserError('Foto wajib dilampirkan sebagai dokumentasi.')
        if len(data) > FOTO_MAKS_BYTE:
            raise UserError('Ukuran foto maksimal 5 MB.')
        if not jenis_foto(data):
            raise UserError('Foto harus berformat JPEG, PNG, atau WebP.')
        return base64.b64encode(data)

    @api.model
    def _hasil_checkin(self, log):
        return {'checkin_id': log.id, 'waktu': utc(log.waktu),
                'jumlah_hadir': log.jumlah_hadir, 'jumlah_anggota': log.jumlah_anggota}

    @api.model
    def checkin(self, pos_id, kunci, latitude=None, longitude=None, akurasi=None,
                hadir_ids=None, tambahan_ids=None, foto=None, catatan=None):
        """Catat kehadiran di satu pos. foto berupa bytes. Daftar centang (hadir_ids, id anggota)
        mewakili keadaan terkini: yang dicentang hadir, sisanya tidak hadir."""
        user = self._petugas()
        kunci = kunci if isinstance(kunci, str) else ''
        if not POLA_KUNCI.fullmatch(kunci):
            raise UserError('Kunci kiriman tidak sah. Muat ulang aplikasi.')
        Checkin = self.env['taktikal.checkin'].sudo()
        lama = Checkin.search([('user_id', '=', user.id), ('kunci', '=', kunci)])
        if lama:
            if lama.pos_id.id != int(pos_id or 0):
                raise UserError('Kunci kiriman sudah dipakai.')
            return self._hasil_checkin(lama)

        pos = self._pos(pos_id)
        giat = pos.giat_id
        boleh, pesan = giat._jendela_checkin()
        if not boleh:
            raise UserError(pesan)
        now = fields.Datetime.now()
        if Checkin.search_count([('user_id', '=', user.id), ('waktu', '>', now - JEDA_KIRIM)], limit=1):
            raise UserError('Tunggu beberapa detik sebelum mengirim lagi.')

        lat, lng, akurasi = angka(latitude), angka(longitude), angka(akurasi)
        if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise UserError('Lokasi GPS belum didapat. Aktifkan GPS lalu coba lagi.')
        if akurasi is None or akurasi < 0 or akurasi > AKURASI_MAKS_M:
            raise UserError('Akurasi GPS kurang baik (±%s m, maksimal %d m). Tunggu sebentar atau pindah ke '
                            'tempat terbuka.' % (round(akurasi) if akurasi is not None else '?', AKURASI_MAKS_M))
        jarak = jarak_meter(lat, lng, pos.latitude, pos.longitude)
        if jarak > pos.radius_m:
            raise UserError('Anda berada %d m dari pos %s. Check-in hanya bisa dalam radius %d m.'
                            % (round(jarak), pos.name, pos.radius_m))
        foto_b64 = self._periksa_foto(foto)

        pos_su = pos.sudo()
        # Anggota tambahan: personel aktif yang belum ditugaskan di giat ini
        minta_tambahan = daftar_id(tambahan_ids)
        tambahan = self.env['taktikal.personel'].sudo().browse(minta_tambahan).exists().filtered('active')
        if len(tambahan) != len(minta_tambahan):
            raise UserError('Sebagian personel tambahan tidak ditemukan atau sudah tidak aktif.')
        sudah = giat.sudo().pos_ids.anggota_ids.filtered(lambda a: a.personel_id in tambahan)
        if sudah:
            raise UserError('%s sudah ditugaskan di pos %s.' % (sudah[0].personel_id.display_name,
                                                                sudah[0].pos_id.name))
        baru = self.env['taktikal.anggota'].sudo().create([
            {'pos_id': pos.id, 'personel_id': p.id, 'sumber': 'tambahan',
             'hadir': True, 'waktu_hadir': now, 'dicatat_oleh_id': user.id} for p in tambahan])

        hadir = daftar_id(hadir_ids)
        lama_anggota = pos_su.anggota_ids - baru
        if hadir - set(lama_anggota.ids):
            raise UserError('Ada anggota yang bukan bagian dari pos ini.')
        for anggota in lama_anggota:
            if anggota.id in hadir and not anggota.hadir:
                anggota.write({'hadir': True, 'waktu_hadir': now, 'dicatat_oleh_id': user.id})
            elif anggota.id not in hadir and anggota.hadir:
                anggota.write({'hadir': False, 'waktu_hadir': False, 'dicatat_oleh_id': user.id})

        log = Checkin.create({
            'pos_id': pos.id, 'user_id': user.id, 'waktu': now, 'kunci': kunci,
            'latitude': lat, 'longitude': lng, 'akurasi_m': akurasi, 'jarak_m': jarak,
            'jumlah_hadir': pos_su.jumlah_hadir, 'jumlah_anggota': pos_su.jumlah_anggota,
            'jumlah_tambahan': len(baru), 'foto': foto_b64,
            'catatan': (catatan if isinstance(catatan, str) else '').strip()[:CATATAN_MAKS],
        })
        return self._hasil_checkin(log)
