"""Wilayah administrasi: Kabupaten/Kota > Kecamatan > Desa/Kelurahan, beserta batas wilayah (GeoJSON).

Kabupaten/kota terhubung ke Polres/Polresta dan kecamatan ke Polsek yang mewilayahinya.
"""
import json

from odoo import api, fields, models
from odoo.exceptions import ValidationError

JENIS_GEOJSON = ('Polygon', 'MultiPolygon', 'Feature', 'FeatureCollection')

# Batas wilayah yang sudah diurai, per proses: (db, model, id, write_date) -> (kotak batas, daftar poligon).
# Mengurai GeoJSON setiap kali mencari titik terlalu lambat (batas desa bisa ribuan titik).
_TEMBOLOK = {}
_TEMBOLOK_MAKS = 2000
# Batas yang sudah disederhanakan untuk lapisan peta dashboard (models/dashboard.py), per proses
_TEMBOLOK_BATAS = {}


def _poligon(data):
    """Daftar poligon [cincin luar, lubang...] dari GeoJSON; koordinat [lng, lat]."""
    if not isinstance(data, dict):
        return []
    jenis = data.get('type')
    if jenis == 'FeatureCollection':
        return [p for f in data.get('features') or [] for p in _poligon(f)]
    if jenis == 'Feature':
        return _poligon(data.get('geometry'))
    if jenis == 'Polygon':
        return [data.get('coordinates') or []]
    if jenis == 'MultiPolygon':
        return list(data.get('coordinates') or [])
    return []


def _dalam_cincin(cincin, x, y):
    """Uji titik di dalam cincin dengan ray casting."""
    dalam = False
    j = len(cincin) - 1
    for i in range(len(cincin)):
        xi, yi = cincin[i][0], cincin[i][1]
        xj, yj = cincin[j][0], cincin[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            dalam = not dalam
        j = i
    return dalam


def sederhanakan_garis(titik, toleransi):
    """Douglas-Peucker: buang titik yang menyimpang kurang dari toleransi (derajat) dari garis lurusnya."""
    if len(titik) < 3:
        return titik
    simpan = [False] * len(titik)
    simpan[0] = simpan[-1] = True
    batas = toleransi * toleransi
    tumpukan = [(0, len(titik) - 1)]
    while tumpukan:
        awal, akhir = tumpukan.pop()
        ax, ay = titik[awal][0], titik[awal][1]
        dx, dy = titik[akhir][0] - ax, titik[akhir][1] - ay
        panjang = dx * dx + dy * dy
        terjauh, indeks = -1, None
        for i in range(awal + 1, akhir):
            px, py = titik[i][0] - ax, titik[i][1] - ay
            if panjang:
                t = max(0.0, min(1.0, (px * dx + py * dy) / panjang))
                px, py = px - t * dx, py - t * dy
            jarak = px * px + py * py
            if jarak > terjauh:
                terjauh, indeks = jarak, i
        if indeks is not None and terjauh > batas:
            simpan[indeks] = True
            tumpukan += [(awal, indeks), (indeks, akhir)]
    return [t for t, s in zip(titik, simpan) if s]


def sederhanakan_poligon(daftar_poligon, toleransi):
    """Poligon untuk ditampilkan di peta: garis disederhanakan dan koordinat dibulatkan 5 desimal (±1 m)."""
    hasil = []
    for poligon in daftar_poligon:
        cincin_baru = []
        for cincin in poligon:
            ringkas = sederhanakan_garis(cincin, toleransi)
            if len(ringkas) < 4:
                ringkas = cincin
            cincin_baru.append([[round(t[0], 5), round(t[1], 5)] for t in ringkas])
        hasil.append(cincin_baru)
    return hasil


def titik_dalam_poligon(daftar_poligon, lng, lat):
    for poligon in daftar_poligon:
        if poligon and _dalam_cincin(poligon[0], lng, lat) and \
                not any(_dalam_cincin(lubang, lng, lat) for lubang in poligon[1:]):
            return True
    return False


class WilayahMixin(models.AbstractModel):
    _name = 'taktikal.wilayah.mixin'
    _description = 'Dasar Wilayah Administrasi'

    kode = fields.Char('Kode', required=True, index=True)
    name = fields.Char('Nama', required=True)
    # Tidak ikut prefetch: batas wilayah besar dan jarang dibutuhkan bersama field lain
    geometri = fields.Text('Batas Wilayah (GeoJSON)', prefetch=False)
    ada_batas = fields.Boolean('Ada Batas', compute='_compute_ada_batas', store=True)

    def write(self, vals):
        if 'geometri' in vals:
            _TEMBOLOK.clear()
            _TEMBOLOK_BATAS.clear()
        return super().write(vals)

    def _bentuk_batas(self):
        """(kotak batas, poligon) dari tembolok; diurai bila belum ada atau record sudah berubah."""
        self.ensure_one()
        kunci = (self.env.cr.dbname, self._name, self.id, self.write_date)
        if kunci not in _TEMBOLOK:
            if len(_TEMBOLOK) >= _TEMBOLOK_MAKS:
                _TEMBOLOK.clear()
            try:
                poligon = _poligon(json.loads(self.geometri or 'null'))
            except ValueError:
                poligon = []
            titik = [t for p in poligon for cincin in p[:1] for t in cincin]
            kotak = (min(t[0] for t in titik), min(t[1] for t in titik),
                     max(t[0] for t in titik), max(t[1] for t in titik)) if titik else None
            _TEMBOLOK[kunci] = (kotak, poligon)
        return _TEMBOLOK[kunci]

    def _induk_peta(self):
        """Keterangan wilayah induk pada label peta, mis. nama kabupaten untuk kecamatan."""
        return ''

    @api.model
    def _fitur_peta(self, toleransi):
        """Batas semua wilayah yang punya batas, disederhanakan untuk ditampilkan di peta."""
        fitur = []
        for rec in self.search([('ada_batas', '=', True)]):
            kotak, poligon = rec._bentuk_batas()
            if not poligon:
                continue
            fitur.append({
                'id': rec.id, 'kode': rec.kode, 'nama': rec.name, 'induk': rec._induk_peta(),
                'geometri': {'type': 'MultiPolygon', 'coordinates': sederhanakan_poligon(poligon, toleransi)},
            })
        return fitur

    @api.model
    def _cari_titik(self, lat, lng, domain=None):
        """Wilayah pertama yang batasnya memuat titik (lat, lng), atau record kosong."""
        for rec in self.search([('ada_batas', '=', True)] + (domain or [])):
            kotak, poligon = rec._bentuk_batas()
            if kotak and kotak[0] <= lng <= kotak[2] and kotak[1] <= lat <= kotak[3] \
                    and titik_dalam_poligon(poligon, lng, lat):
                return rec
        return self.browse()

    @api.depends('geometri')
    def _compute_ada_batas(self):
        for rec in self:
            rec.ada_batas = bool(rec.geometri and rec.geometri.strip())

    @api.constrains('geometri')
    def _check_geometri(self):
        for rec in self.filtered('ada_batas'):
            try:
                data = json.loads(rec.geometri)
            except ValueError:
                data = None
            if not isinstance(data, dict) or data.get('type') not in JENIS_GEOJSON:
                raise ValidationError('%s: batas wilayah harus berupa GeoJSON Polygon/MultiPolygon.' % rec.name)


class TitikWilayah(models.AbstractModel):
    """Wilayah administrasi (desa, kecamatan, kabupaten) yang terisi otomatis dari titik latitude/longitude.
    Dipakai model yang punya titik, mis. pos giat dan lokasi penting."""
    _name = 'taktikal.titik.wilayah'
    _description = 'Wilayah dari Titik Koordinat'

    desa_id = fields.Many2one('taktikal.desa', string='Desa/Kelurahan', compute='_compute_wilayah', store=True,
                              index=True)
    kecamatan_id = fields.Many2one('taktikal.kecamatan', string='Kecamatan', compute='_compute_wilayah',
                                   store=True, index=True)
    kabupaten_id = fields.Many2one('taktikal.kabupaten', string='Kabupaten/Kota', compute='_compute_wilayah',
                                   store=True, index=True)

    @api.depends('latitude', 'longitude')
    def _compute_wilayah(self):
        Kabupaten = self.env['taktikal.kabupaten'].sudo()
        Kecamatan = self.env['taktikal.kecamatan'].sudo()
        Desa = self.env['taktikal.desa'].sudo()
        for rec in self:
            lat, lng = rec.latitude, rec.longitude
            if not (lat or lng):
                rec.desa_id = rec.kecamatan_id = rec.kabupaten_id = False
                continue
            kecamatan = Kecamatan._cari_titik(lat, lng)
            desa = Desa._cari_titik(lat, lng, [('kecamatan_id', '=', kecamatan.id)] if kecamatan else None)
            kecamatan = kecamatan or desa.kecamatan_id
            kabupaten = kecamatan.kabupaten_id or Kabupaten._cari_titik(lat, lng)
            rec.desa_id, rec.kecamatan_id, rec.kabupaten_id = desa.id, kecamatan.id, kabupaten.id

    def _wilayah_ringkas(self):
        """Mis. 'Caturtunggal, Kec. Depok, Sleman'; kosong bila titik di luar wilayah yang tercatat."""
        self.ensure_one()
        bagian = [self.desa_id.name, self.kecamatan_id and 'Kec. %s' % self.kecamatan_id.name,
                  self.kabupaten_id.name]
        return ', '.join(b for b in bagian if b)


class Kabupaten(models.Model):
    _name = 'taktikal.kabupaten'
    _inherit = 'taktikal.wilayah.mixin'
    _description = 'Kabupaten/Kota'
    _order = 'kode'
    _rec_names_search = ['name', 'kode']

    tipe = fields.Selection([('KABUPATEN', 'Kabupaten'), ('KOTA', 'Kota')], string='Tipe', required=True)
    satwil_id = fields.Many2one('taktikal.satwil', string='Polres', index=True, ondelete='set null',
                                domain=[('tingkat', '=', 'POLRES')])
    kecamatan_ids = fields.One2many('taktikal.kecamatan', 'kabupaten_id', string='Kecamatan')
    jumlah_kecamatan = fields.Integer('Jumlah Kecamatan', compute='_compute_jumlah')
    jumlah_desa = fields.Integer('Jumlah Desa/Kel.', compute='_compute_jumlah')

    _kode_unik = models.Constraint('unique(kode)', 'Kode kabupaten/kota sudah dipakai.')

    def _compute_jumlah(self):
        kec = dict(self.env['taktikal.kecamatan']._read_group(
            [('kabupaten_id', 'in', self.ids)], ['kabupaten_id'], ['__count'])) if self.ids else {}
        desa = dict(self.env['taktikal.desa']._read_group(
            [('kabupaten_id', 'in', self.ids)], ['kabupaten_id'], ['__count'])) if self.ids else {}
        for rec in self:
            rec.jumlah_kecamatan = kec.get(rec, 0)
            rec.jumlah_desa = desa.get(rec, 0)

    @api.constrains('satwil_id')
    def _check_satwil(self):
        for rec in self:
            if rec.satwil_id and rec.satwil_id.tingkat != 'POLRES':
                raise ValidationError('%s: kabupaten/kota hanya bisa dihubungkan ke Polres.' % rec.name)

    def action_lihat_kecamatan(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Kecamatan %s' % self.name,
            'res_model': 'taktikal.kecamatan',
            'view_mode': 'list,form',
            'domain': [('kabupaten_id', '=', self.id)],
            'context': {'default_kabupaten_id': self.id},
        }

    def action_lihat_desa(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Desa/Kelurahan %s' % self.name,
            'res_model': 'taktikal.desa',
            'view_mode': 'list,form',
            'domain': [('kabupaten_id', '=', self.id)],
        }


class Kecamatan(models.Model):
    _name = 'taktikal.kecamatan'
    _inherit = 'taktikal.wilayah.mixin'
    _description = 'Kecamatan'
    _order = 'kode'
    _rec_names_search = ['name', 'kode']

    kabupaten_id = fields.Many2one('taktikal.kabupaten', string='Kabupaten/Kota', required=True, index=True,
                                   ondelete='restrict')
    satwil_id = fields.Many2one('taktikal.satwil', string='Polsek', index=True, ondelete='set null',
                                domain=[('tingkat', '=', 'POLSEK')])
    desa_ids = fields.One2many('taktikal.desa', 'kecamatan_id', string='Desa/Kelurahan')
    jumlah_desa = fields.Integer('Jumlah Desa/Kel.', compute='_compute_jumlah_desa')

    _kode_unik = models.Constraint('unique(kode)', 'Kode kecamatan sudah dipakai.')

    def _induk_peta(self):
        return self.kabupaten_id.name or ''

    def _compute_jumlah_desa(self):
        data = dict(self.env['taktikal.desa']._read_group(
            [('kecamatan_id', 'in', self.ids)], ['kecamatan_id'], ['__count'])) if self.ids else {}
        for rec in self:
            rec.jumlah_desa = data.get(rec, 0)

    @api.constrains('satwil_id')
    def _check_satwil(self):
        for rec in self:
            if rec.satwil_id and rec.satwil_id.tingkat != 'POLSEK':
                raise ValidationError('%s: kecamatan hanya bisa dihubungkan ke Polsek.' % rec.name)

    def action_lihat_desa(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Desa/Kelurahan %s' % self.name,
            'res_model': 'taktikal.desa',
            'view_mode': 'list,form',
            'domain': [('kecamatan_id', '=', self.id)],
            'context': {'default_kecamatan_id': self.id},
        }


class Desa(models.Model):
    _name = 'taktikal.desa'
    _inherit = 'taktikal.wilayah.mixin'
    _description = 'Desa/Kelurahan'
    _order = 'kode'
    _rec_names_search = ['name', 'kode']

    tipe = fields.Selection([('DESA', 'Desa'), ('KELURAHAN', 'Kelurahan')], string='Tipe', required=True,
                            default='DESA')
    kecamatan_id = fields.Many2one('taktikal.kecamatan', string='Kecamatan', required=True, index=True,
                                   ondelete='restrict')
    kabupaten_id = fields.Many2one(related='kecamatan_id.kabupaten_id', store=True, index=True,
                                   string='Kabupaten/Kota')

    _kode_unik = models.Constraint('unique(kode)', 'Kode desa/kelurahan sudah dipakai.')

    def _induk_peta(self):
        return ', '.join(filter(None, [self.kecamatan_id and 'Kec. %s' % self.kecamatan_id.name,
                                       self.kabupaten_id.name]))
