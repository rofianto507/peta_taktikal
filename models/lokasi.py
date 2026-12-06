"""Lokasi penting: titik objek penting (rumah sakit, kampus, pasar, tokoh, dll.) yang dikelola admin masing-masing
satwil dan ditampilkan sebagai lapisan peta untuk memperkaya informasi saat menyusun giat pengamanan.

Semua pengguna bisa melihat semua lokasi; admin satwil mengelola milik satwilnya dan jajarannya
(security/rules.xml).
"""
import math
import re

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Ikon Font Awesome 4 (sudah dimuat Odoo) untuk penanda di peta
IKON = [
    ('fa-map-marker', 'Umum'),
    ('fa-shield', 'Kepolisian / Keamanan'),
    ('fa-hospital-o', 'Rumah Sakit / Puskesmas'),
    ('fa-medkit', 'Klinik / Apotek'),
    ('fa-graduation-cap', 'Sekolah'),
    ('fa-university', 'Kampus / Perguruan Tinggi'),
    ('fa-building', 'Gedung / Kantor Pemerintahan'),
    ('fa-bank', 'Bank / Keuangan'),
    ('fa-shopping-cart', 'Pasar / Pusat Belanja'),
    ('fa-camera', 'Objek Wisata'),
    ('fa-plane', 'Bandara / Stasiun / Terminal'),
    ('fa-bus', 'Terminal / Transportasi'),
    ('fa-star', 'Tempat Ibadah / Tokoh Agama'),
    ('fa-users', 'Tokoh Masyarakat / Komunitas'),
    ('fa-home', 'Permukiman'),
    ('fa-industry', 'Industri / Pabrik'),
    ('fa-cutlery', 'Kuliner / Hotel'),
    ('fa-fire', 'Pemadam Kebakaran'),
    ('fa-bolt', 'Listrik / PLN'),
    ('fa-tint', 'Air / PDAM'),
    ('fa-signal', 'Menara Telekomunikasi'),
    ('fa-tree', 'Taman / Ruang Terbuka'),
    ('fa-flag', 'Pos / Checkpoint'),
]
WARNA_BAWAAN = '#1c4f8a'
POLA_WARNA = re.compile(r'#[0-9a-fA-F]{6}')
# Jumlah titik maksimum sekali ambil untuk lapisan peta
BATAS_TITIK_PETA = 1500
# Pencarian di sekitar giat: batas jumlah titik acuan dan jarak (meter)
BATAS_TITIK_ACUAN = 500
JARAK_MIN_M, JARAK_MAKS_M = 50, 20000
RADIUS_BUMI_M = 6371000


def jarak_m(lat1, lng1, lat2, lng2):
    """Jarak lingkaran besar (haversine) dalam meter."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 2 * RADIUS_BUMI_M * math.asin(min(1.0, math.sqrt(a)))


class LokasiKategori(models.Model):
    _name = 'taktikal.lokasi.kategori'
    _description = 'Kategori Lokasi Penting'
    _order = 'sequence, name'

    name = fields.Char('Nama', required=True, translate=False)
    ikon = fields.Selection(IKON, string='Ikon Peta', required=True, default='fa-map-marker')
    warna = fields.Char('Warna Penanda', required=True, default=WARNA_BAWAAN,
                        help='Kode heksa, mis. #e03131.')
    penanda = fields.Html('Penanda', compute='_compute_penanda', sanitize=False)
    sequence = fields.Integer('Urutan', default=10)
    keterangan = fields.Text('Keterangan')
    active = fields.Boolean('Aktif', default=True)
    lokasi_ids = fields.One2many('taktikal.lokasi', 'kategori_id', string='Daftar Lokasi')
    jumlah_lokasi = fields.Integer('Lokasi', compute='_compute_jumlah_lokasi')

    _nama_unik = models.Constraint('unique(name)', 'Nama kategori lokasi sudah ada.')

    @api.depends('ikon', 'warna')
    def _compute_penanda(self):
        # Pratinjau penanda seperti di peta: lingkaran berwarna dengan ikon di tengah
        for rec in self:
            warna = escape(rec.warna if POLA_WARNA.fullmatch(rec.warna or '') else WARNA_BAWAAN)
            rec.penanda = Markup(
                '<span style="display:inline-flex;align-items:center;justify-content:center;width:%spx;height:%spx;'
                'border-radius:50%%;background:%s;color:#fff;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.4)">'
                '<i class="fa %s"/></span>') % (30, 30, warna, escape(rec.ikon or 'fa-map-marker'))

    def _compute_jumlah_lokasi(self):
        data = dict(self.env['taktikal.lokasi']._read_group(
            [('kategori_id', 'in', self.ids)], ['kategori_id'], ['__count'])) if self.ids else {}
        for rec in self:
            rec.jumlah_lokasi = data.get(rec, 0)

    @api.constrains('warna')
    def _check_warna(self):
        # Warna dipakai di atribut style penanda peta: hanya kode heksa yang diterima
        for rec in self:
            if not POLA_WARNA.fullmatch(rec.warna or ''):
                raise ValidationError('Warna penanda %s harus berupa kode heksa, mis. #e03131.' % rec.name)

    @api.model
    def kategori_peta(self):
        """Kategori aktif untuk filter lapisan peta."""
        return [{'id': k.id, 'nama': k.name, 'ikon': k.ikon, 'warna': k.warna} for k in self.search([])]

    def action_lihat_lokasi(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Lokasi %s' % self.name,
            'res_model': 'taktikal.lokasi',
            'view_mode': 'list,form',
            'domain': [('kategori_id', '=', self.id)],
            'context': {'default_kategori_id': self.id},
        }


class Lokasi(models.Model):
    _name = 'taktikal.lokasi'
    _description = 'Lokasi Penting'
    _inherit = ['taktikal.titik.wilayah', 'mail.thread']
    _order = 'name, id'
    _rec_names_search = ['name', 'kode', 'alamat']

    kode = fields.Char('Kode', readonly=True, copy=False, default='Baru', index=True)
    name = fields.Char('Nama Lokasi', required=True, tracking=True)
    kategori_id = fields.Many2one('taktikal.lokasi.kategori', string='Kategori', required=True, index=True,
                                  ondelete='restrict', tracking=True)
    ikon = fields.Selection(related='kategori_id.ikon')
    warna = fields.Char(related='kategori_id.warna')
    satwil_id = fields.Many2one('taktikal.satwil', string='Satwil Pemilik', required=True, index=True,
                                ondelete='restrict', tracking=True,
                                default=lambda self: self.env.user.taktikal_satwil_id)
    alamat = fields.Char('Alamat', tracking=True)
    kontak_nama = fields.Char('Nama Kontak / Penanggung Jawab')
    kontak_telepon = fields.Char('Telepon')
    latitude = fields.Float('Latitude', digits=(10, 6), tracking=True)
    longitude = fields.Float('Longitude', digits=(10, 6), tracking=True)
    foto = fields.Image('Foto', max_width=1280, max_height=1280)
    keterangan = fields.Text('Keterangan')
    active = fields.Boolean('Aktif', default=True, tracking=True)

    @api.constrains('latitude', 'longitude')
    def _check_titik(self):
        for rec in self:
            if not (-90 <= rec.latitude <= 90 and -180 <= rec.longitude <= 180) \
                    or not (rec.latitude or rec.longitude):
                raise ValidationError('Titik koordinat %s belum diisi atau tidak valid.' % rec.name)

    @api.model
    def _cari_sekitar(self, sekitar, limit):
        try:
            titik = [(float(t[0]), float(t[1])) for t in sekitar.get('titik') or []][:BATAS_TITIK_ACUAN]
            jarak = float(sekitar.get('jarak_m'))
        except (TypeError, ValueError, IndexError, AttributeError):
            raise ValidationError('Titik acuan atau jarak pencarian tidak valid.')
        if not titik:
            return self.browse()
        jarak = max(JARAK_MIN_M, min(jarak, JARAK_MAKS_M))
        lintang = [t[0] for t in titik]
        bujur = [t[1] for t in titik]
        # Kotak pembatas di database; jarak sebenarnya dihitung setelahnya
        dlat = jarak / 111000
        dlng = dlat / max(math.cos(math.radians(max(abs(min(lintang)), abs(max(lintang))))), 0.01)
        calon = self.search_fetch([('latitude', '>=', min(lintang) - dlat), ('latitude', '<=', max(lintang) + dlat),
                                   ('longitude', '>=', min(bujur) - dlng), ('longitude', '<=', max(bujur) + dlng)],
                                  ['latitude', 'longitude'])
        dekat = calon.filtered(lambda r: any(jarak_m(r.latitude, r.longitude, la, lo) <= jarak for la, lo in titik))
        return dekat[:limit]

    @api.model
    def lokasi_peta(self, batas, limit=BATAS_TITIK_PETA, sekitar=None):
        """Lokasi aktif untuk lapisan peta.

        Tanpa `sekitar`: yang berada di area peta yang terlihat; batas = [selatan, barat, utara, timur].
        Dengan `sekitar` = {'titik': [[lat, lng], ...], 'jarak_m': n}: yang berjarak paling jauh n meter dari
        salah satu titik acuan (pos, rute, atau area giat); `batas` diabaikan.
        """
        limit = max(1, min(int(limit), BATAS_TITIK_PETA))
        if sekitar:
            hasil = self._cari_sekitar(sekitar, limit)
        else:
            try:
                selatan, barat, utara, timur = (float(n) for n in batas)
            except (TypeError, ValueError):
                raise ValidationError('Batas area peta tidak valid.')
            hasil = self.search([('latitude', '>=', selatan), ('latitude', '<=', utara),
                                 ('longitude', '>=', barat), ('longitude', '<=', timur)], limit=limit)
        # Foto disimpan sebagai lampiran: cukup tahu mana yang punya, tanpa memuat gambarnya
        punya_foto = set(self.env['ir.attachment'].sudo().search([
            ('res_model', '=', self._name), ('res_field', '=', 'foto'), ('res_id', 'in', hasil.ids)]).mapped('res_id'))
        return [{
            'id': rec.id,
            'foto': rec.id in punya_foto,
            'nama': rec.name,
            'kode': rec.kode,
            'kategori_id': rec.kategori_id.id,
            'kategori': rec.kategori_id.name,
            'ikon': rec.ikon,
            'warna': rec.warna,
            'latitude': rec.latitude,
            'longitude': rec.longitude,
            'alamat': rec.alamat or '',
            'kontak_nama': rec.kontak_nama or '',
            'kontak_telepon': rec.kontak_telepon or '',
            'keterangan': rec.keterangan or '',
            'satwil': rec.satwil_id.name,
            'wilayah': rec._wilayah_ringkas(),
            'ubah': fields.Datetime.to_string(rec.write_date),
        } for rec in hasil]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('kode') or vals['kode'] == 'Baru':
                vals['kode'] = self.env['ir.sequence'].sudo().next_by_code('taktikal.lokasi') or 'Baru'
        return super().create(vals_list)
