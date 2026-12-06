"""Data dashboard pemantauan. Semua angka dihitung di server dengan hak akun sendiri, sehingga cakupan
satwil (akun beserta jajarannya) mengikuti record rule yang sama dengan backend."""
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .giat import BUKA_SEBELUM
from .wilayah import _TEMBOLOK_BATAS

ZONA = pytz.timezone('Asia/Jakarta')
PERIODE = {'berlangsung': 'Sedang berlangsung', 'hari_ini': 'Hari ini', 'minggu_ini': 'Minggu ini',
           'bulan_ini': 'Bulan ini', 'rentang': 'Rentang tanggal'}
BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']
RENTANG_MAKS_HARI = 92
# Dokumentasi: foto kecil terbaru per pos di popup peta, dan jumlah per halaman panel dokumentasi
DOK_PER_POS = 4
DOK_PER_HALAMAN_MAKS = 60
PERAN_DASHBOARD = ('group_pimpinan', 'group_admin_satwil', 'group_admin')
# Lapisan batas wilayah: model dan toleransi penyederhanaan garis (derajat; 0,0001° ≈ 11 m)
BATAS_WILAYAH = {
    'kabupaten': ('taktikal.kabupaten', 0.0005),
    'kecamatan': ('taktikal.kecamatan', 0.0003),
    'desa': ('taktikal.desa', 0.0002),
}


def utc(nilai):
    return fields.Datetime.to_string(nilai) if nilai else ''


def persen(hadir, total):
    return round(100.0 * hadir / total, 1) if total else 0.0


class Dashboard(models.AbstractModel):
    _name = 'taktikal.dashboard'
    _description = 'Dashboard Peta Taktikal'

    @api.model
    def _cek_akses(self):
        user = self.env.user
        if self.env.su or not any(user.has_group('peta_taktikal.%s' % peran) for peran in PERAN_DASHBOARD):
            raise AccessError('Dashboard hanya untuk Pimpinan, Admin Satwil, dan Administrator.')
        return user

    @api.model
    def _satwil_cakupan(self):
        user = self._cek_akses()
        Satwil = self.env['taktikal.satwil']
        if user.taktikal_satwil_id:
            return Satwil.search([('id', 'child_of', user.taktikal_satwil_id.id)])
        if user.has_group('peta_taktikal.group_admin'):
            return Satwil.search([])
        return Satwil

    @api.model
    def _label_cakupan(self, cakupan):
        """Nama cakupan akun untuk pilihan satwil teratas, mis. "Polresta Sleman dan jajaran"."""
        satwil = self.env.user.taktikal_satwil_id
        if not satwil:
            return 'Semua satwil' if cakupan else 'Tanpa satwil'
        return '%s dan jajaran' % satwil.name if len(cakupan) > 1 else satwil.name

    @api.model
    def pilihan(self):
        cakupan = self._satwil_cakupan()
        # Satwil akun sendiri sudah diwakili pilihan teratas (seluruh cakupan), jadi tidak diulang
        bawahan = cakupan - self.env.user.taktikal_satwil_id
        now = fields.Datetime.now()

        def label(kunci, nama):
            # Minggu dan bulan ini disertai tanggalnya, mis. "Minggu ini (30 Nov – 6 Des)"
            if kunci not in ('minggu_ini', 'bulan_ini'):
                return nama
            dari, sampai = self._tanggal_periode(kunci, now)
            return '%s (%d %s – %d %s)' % (nama, dari.day, BULAN[dari.month - 1], sampai.day, BULAN[sampai.month - 1])
        return {
            'periode': [[k, label(k, v)] for k, v in PERIODE.items()],
            'cakupan': self._label_cakupan(cakupan),
            'satwil': [{'id': s.id, 'nama': s.complete_name, 'tingkat': s.tingkat} for s in bawahan],
            'peta_dasar': self.env['taktikal.pengaturan']._daftar_peta_dasar(),
        }

    @api.model
    def markas(self):
        """Markas satwil dalam cakupan akun yang sudah punya titik, untuk lapisan markas di peta dashboard."""
        cakupan = self._satwil_cakupan()
        # bin_size: cukup tahu foto ada atau tidak, isi gambarnya tidak perlu dibaca
        satwil = cakupan.with_context(bin_size=True).filtered(lambda s: s.latitude or s.longitude)
        if not satwil:
            return []
        # Giat dihitung bersama jajarannya dan mengikuti hak akses akun
        Giat = self.env['taktikal.giat']
        semua = dict(Giat._read_group([('satwil_id', 'in', cakupan.ids)], ['satwil_id'], ['__count']))
        berlangsung = dict(Giat._read_group([('satwil_id', 'in', cakupan.ids), ('tahap', 'in', ['berlangsung'])],
                                            ['satwil_id'], ['__count']))

        def jumlah(data, induk):
            return sum(n for s, n in data.items() if s.parent_path.startswith(induk.parent_path))

        def pejabat(personel):
            personel = personel.sudo()
            return ' '.join(filter(None, [personel.pangkat, personel.name])) if personel else ''
        hasil = []
        for s in satwil:
            hasil.append({
                'id': s.id, 'nama': s.name, 'tingkat': s.tingkat, 'alamat': s.alamat or '',
                'latitude': s.latitude, 'longitude': s.longitude,
                'foto': '/web/image/taktikal.satwil/%d/foto/96x96?unique=%d' % (
                    s.id, int(s.write_date.timestamp())) if s.foto else '',
                'kepala': {'sebutan': s.sebutan_kepala, 'nama': pejabat(s.kepala_id)},
                'wakil': {'sebutan': s.sebutan_wakil, 'nama': pejabat(s.wakil_id)},
                'telepon': s.telepon or '', 'hotline': s.hotline or '',
                'personel': s.jumlah_personel,
                'giat': jumlah(semua, s), 'giat_berlangsung': jumlah(berlangsung, s),
            })
        return hasil

    @api.model
    def batas_wilayah(self, tingkat):
        """Batas wilayah satu tingkat (kabupaten, kecamatan, atau desa) untuk lapisan peta dashboard."""
        self._cek_akses()
        if tingkat not in BATAS_WILAYAH:
            raise UserError('Tingkat wilayah tidak dikenal.')
        model, toleransi = BATAS_WILAYAH[tingkat]
        Wilayah = self.env[model]
        [(jumlah, terakhir)] = Wilayah._read_group([], aggregates=['__count', 'write_date:max'])
        kunci = (self.env.cr.dbname, tingkat, jumlah, terakhir)
        if kunci not in _TEMBOLOK_BATAS:
            for lama in [k for k in _TEMBOLOK_BATAS if k[:2] == kunci[:2]]:
                del _TEMBOLOK_BATAS[lama]
            _TEMBOLOK_BATAS[kunci] = Wilayah._fitur_peta(toleransi)
        return _TEMBOLOK_BATAS[kunci]

    @api.model
    def _tanggal_periode(self, periode, now):
        """(tanggal pertama, tanggal terakhir) WIB untuk hari ini, minggu ini (Senin-Minggu), atau bulan ini.
        Minggu dan bulan ini mencakup hari yang belum lewat, sehingga rencana giat ikut tampil."""
        hari_ini = pytz.utc.localize(now).astimezone(ZONA).date()
        if periode == 'hari_ini':
            return hari_ini, hari_ini
        if periode == 'minggu_ini':
            senin = hari_ini - timedelta(days=hari_ini.weekday())
            return senin, senin + timedelta(days=6)
        if periode == 'bulan_ini':
            awal = hari_ini.replace(day=1)
            return awal, (awal + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        raise AccessError('Periode tidak dikenal.')

    @api.model
    def _rentang_hari(self, periode, now, dari=False, sampai=False):
        """(awal, akhir) dalam UTC untuk periode berbasis hari WIB; akhir tidak termasuk."""
        if periode == 'rentang':
            try:
                tgl_dari, tgl_sampai = fields.Date.to_date(dari), fields.Date.to_date(sampai)
            except ValueError:
                tgl_dari = tgl_sampai = None
            if not tgl_dari or not tgl_sampai or tgl_sampai < tgl_dari:
                raise UserError('Rentang tanggal tidak valid.')
            if (tgl_sampai - tgl_dari).days >= RENTANG_MAKS_HARI:
                raise UserError('Rentang tanggal paling lama %d hari.' % RENTANG_MAKS_HARI)
        else:
            tgl_dari, tgl_sampai = self._tanggal_periode(periode, now)

        def utc_naif(tanggal):
            return ZONA.localize(datetime.combine(tanggal, time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        return utc_naif(tgl_dari), utc_naif(tgl_sampai + timedelta(days=1))

    @api.model
    def _domain_periode(self, periode, now=None, dari=False, sampai=False):
        now = now or fields.Datetime.now()
        if periode == 'berlangsung':
            # Termasuk giat yang jendela check-in-nya sudah dibuka
            return [('waktu_mulai', '<=', now + BUKA_SEBELUM), ('waktu_selesai', '>=', now)]
        awal, akhir = self._rentang_hari(periode, now, dari, sampai)
        # Giat yang jadwalnya beririsan dengan rentang hari (WIB)
        return [('waktu_mulai', '<', akhir), ('waktu_selesai', '>=', awal)]

    @api.model
    def _tren(self, giat, periode, now, dari=False, sampai=False):
        """Jumlah check-in dan personel hadir per jam (rentang hingga 48 jam) atau per hari (WIB)."""
        if periode == 'berlangsung':
            if not giat:
                return {'satuan': 'jam', 'label': [], 'checkin': [], 'hadir': [], 'per_giat': {}}
            awal, akhir = min(giat.mapped('waktu_mulai')) - BUKA_SEBELUM, now
        else:
            awal, akhir = self._rentang_hari(periode, now, dari, sampai)
            # Hari ini cukup sampai jam sekarang; periode lain sampai akhir hari terakhir
            akhir = now if periode == 'hari_ini' else akhir - timedelta(seconds=1)
        per_jam = akhir - awal <= timedelta(hours=48)

        def ember(waktu):
            lokal = pytz.utc.localize(waktu).astimezone(ZONA)
            return lokal.replace(minute=0, second=0, microsecond=0) if per_jam else lokal.date()

        # Daftar ember berurutan dari awal sampai akhir rentang
        daftar, langkah, ini = [], timedelta(hours=1) if per_jam else timedelta(days=1), ember(awal)
        batas = ember(akhir)
        while ini <= batas and len(daftar) < 100:
            daftar.append(ini)
            ini = ZONA.normalize(ini + langkah) if per_jam else ini + langkah
        urutan = {e: i for i, e in enumerate(daftar)}
        checkin, hadir = [0] * len(daftar), [0] * len(daftar)
        # Rincian per giat (label sama) agar dashboard bisa menampilkan tren satu giat saja
        per_giat = {str(g.id): {'checkin': [0] * len(daftar), 'hadir': [0] * len(daftar)} for g in giat}
        for c in self.env['taktikal.checkin'].search([('giat_id', 'in', giat.ids)]):
            i = urutan.get(ember(c.waktu))
            if i is not None:
                checkin[i] += 1
                per_giat[str(c.giat_id.id)]['checkin'][i] += 1
        # Waktu hadir dibaca dengan sudo hanya untuk dihitung (anggota BKO dari satwil lain)
        for a in giat.pos_ids.anggota_ids.sudo().filtered('waktu_hadir'):
            i = urutan.get(ember(a.waktu_hadir))
            if i is not None:
                hadir[i] += 1
                per_giat[str(a.giat_id.id)]['hadir'][i] += 1
        lintas_hari = per_jam and len({e.date() for e in daftar}) > 1

        def label(e):
            tanggal = '%d %s' % (e.day, BULAN[e.month - 1])
            if not per_jam:
                return tanggal
            return '%s %02d.00' % (tanggal, e.hour) if lintas_hari else '%02d.00' % e.hour
        return {'satuan': 'jam' if per_jam else 'hari', 'label': [label(e) for e in daftar],
                'checkin': checkin, 'hadir': hadir, 'per_giat': per_giat}

    @api.model
    def data(self, periode='berlangsung', satwil_id=False, giat_id=False, dari=False, sampai=False):
        """dari, sampai: tanggal (YYYY-MM-DD, WIB) untuk periode 'rentang'."""
        cakupan = self._satwil_cakupan()
        now = fields.Datetime.now()
        domain = [('state', '=', 'siap'), ('active', '=', True)] + self._domain_periode(periode, now, dari, sampai)
        if satwil_id:
            if int(satwil_id) not in cakupan.ids:
                raise AccessError('Satwil di luar cakupan akun.')
            domain.append(('satwil_id', 'child_of', int(satwil_id)))
        semua_giat = self.env['taktikal.giat'].search(domain, order='waktu_mulai, id')
        giat = semua_giat.filtered(lambda g: g.id == int(giat_id)) if giat_id else semua_giat

        pos = giat.pos_ids
        terakhir = dict(self.env['taktikal.checkin']._read_group(
            [('pos_id', 'in', pos.ids)], ['pos_id'], ['waktu:max']))
        Dok = self.env['taktikal.dokumentasi']
        dok_per_pos = dict(Dok._read_group([('pos_id', 'in', pos.ids)], ['pos_id'], ['__count']))
        dok_per_giat = dict(Dok._read_group([('giat_id', 'in', giat.ids)], ['giat_id'], ['__count']))
        data_pos = []
        for p in pos:
            anggota = p.anggota_ids
            hadir = anggota.filtered('hadir')
            waktu = terakhir.get(p)
            if not waktu:
                status = 'belum'
            elif anggota and len(hadir) == len(anggota):
                status = 'lengkap'
            else:
                status = 'sebagian'
            data_pos.append({
                'id': p.id, 'nama': p.name, 'tugas': p.tugas or '', 'giat_id': p.giat_id.id, 'giat': p.giat_id.name,
                'latitude': p.latitude, 'longitude': p.longitude, 'radius_m': p.radius_m,
                'anggota': len(anggota), 'hadir': len(hadir), 'status': status,
                'checkin_terakhir': utc(waktu),
                'dokumentasi': dok_per_pos.get(p, 0),
                # Anggota pos ini memang boleh dilihat akun; personel BKO dari satwil lain dibaca dengan
                # sudo hanya untuk nama dan NRP-nya
                'belum_hadir': [{'nama': ' '.join(filter(None, [a.personel_id.pangkat, a.personel_id.name])),
                                 'nrp': a.personel_id.nrp} for a in (anggota - hadir).sudo()],
            })

        rekap = {}
        for g in giat:
            baris = rekap.setdefault(g.satwil_id, {'giat': 0, 'pos': 0, 'personel': 0, 'hadir': 0})
            baris['giat'] += 1
            baris['pos'] += g.jumlah_pos
            baris['personel'] += g.jumlah_personel
            baris['hadir'] += g.jumlah_hadir
        tahap = dict(giat._fields['tahap']._description_selection(self.env))
        personel = sum(g.jumlah_personel for g in giat)
        hadir = sum(g.jumlah_hadir for g in giat)
        return {
            'waktu_server': utc(now),
            'tren': self._tren(giat, periode, now, dari, sampai),
            'kartu': {'giat': len(giat), 'pos': len(pos), 'personel': personel, 'hadir': hadir,
                      'persen': persen(hadir, personel)},
            'pilihan_giat': [{'id': g.id, 'nama': '%s · %s' % (g.code, g.name)} for g in semua_giat],
            'pos': data_pos,
            'bentuk': giat.bentuk_ids._data_peta(),
            'dokumentasi_pos': self._dokumentasi_pos(pos),
            'rekap': sorted(({'satwil_id': s.id, 'satwil': s.complete_name, 'nama': s.name,
                              'induk': s.parent_id.complete_name or '', **b,
                              'persen': persen(b['hadir'], b['personel'])} for s, b in rekap.items()),
                            key=lambda b: b['satwil']),
            'giat': [{'id': g.id, 'kode': g.code, 'nama': g.name, 'satwil': g.satwil_id.name,
                      'tahap': tahap.get(g.tahap, ''), 'tahap_kode': g.tahap, 'mulai': utc(g.waktu_mulai), 'selesai': utc(g.waktu_selesai),
                      'pos': g.jumlah_pos, 'personel': g.jumlah_personel, 'hadir': g.jumlah_hadir,
                      'persen': persen(g.jumlah_hadir, g.jumlah_personel),
                      'dokumentasi': dok_per_giat.get(g, 0)} for g in giat],
        }

    # ── Dokumentasi ──────────────────────────────────────────────────────
    @api.model
    def _baris_dokumentasi(self, d):
        """Satu dokumentasi. Berkasnya diambil browser lewat /web/content, sehingga hak baca record
        tetap diperiksa server."""
        unik = 'unique=%s' % d.ukuran_byte
        return {
            'id': d.id, 'giat_id': d.giat_id.id, 'pos_id': d.pos_id.id or False, 'pos': d.pos_id.name or '',
            'jenis': d.jenis, 'mimetype': d.mimetype or '', 'nama': d.nama_berkas or '',
            'catatan': d.catatan or '', 'waktu': utc(d.waktu), 'pengunggah': d.diunggah_oleh_id.name,
            'sumber': d.sumber,
            'url': '/web/content/taktikal.dokumentasi/%d/berkas?%s' % (d.id, unik),
            'unduh': '/web/content/taktikal.dokumentasi/%d/berkas?download=true&filename_field=nama_berkas&%s'
                     % (d.id, unik),
            'pratinjau': ('/web/image/taktikal.dokumentasi/%d/pratinjau?%s' % (d.id, unik)
                          if d.jenis == 'foto' else ''),
        }

    @api.model
    def _dokumentasi_pos(self, pos):
        """Beberapa dokumentasi terbaru tiap pos, untuk foto kecil di popup peta."""
        hasil, jumlah = [], {}
        for d in self.env['taktikal.dokumentasi'].search([('pos_id', 'in', pos.ids)]):
            jumlah[d.pos_id.id] = jumlah.get(d.pos_id.id, 0) + 1
            if jumlah[d.pos_id.id] <= DOK_PER_POS:
                hasil.append(self._baris_dokumentasi(d))
        return hasil

    @api.model
    def dokumentasi(self, giat_id, halaman=1, per_halaman=20):
        """Satu halaman dokumentasi giat (terbaru dulu) untuk panel dokumentasi dashboard."""
        self._cek_akses()
        giat = self.env['taktikal.giat'].search([('id', '=', int(giat_id or 0))])
        if not giat:
            raise AccessError('Giat tidak ditemukan.')
        per_halaman = min(max(int(per_halaman or 20), 1), DOK_PER_HALAMAN_MAKS)
        domain = [('giat_id', '=', giat.id)]
        Dok = self.env['taktikal.dokumentasi']
        total = Dok.search_count(domain)
        jumlah_halaman = max(1, -(-total // per_halaman))
        halaman = min(max(int(halaman or 1), 1), jumlah_halaman)
        daftar = Dok.search(domain, offset=(halaman - 1) * per_halaman, limit=per_halaman)
        return {'total': total, 'halaman': halaman, 'jumlah_halaman': jumlah_halaman,
                'per_halaman': per_halaman, 'data': [self._baris_dokumentasi(d) for d in daftar]}
