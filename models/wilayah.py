"""Wilayah administrasi: Kabupaten/Kota > Kecamatan > Desa/Kelurahan, beserta batas wilayah (GeoJSON).

Kabupaten/kota terhubung ke Polres/Polresta dan kecamatan ke Polsek yang mewilayahinya.
"""
import json

from odoo import api, fields, models
from odoo.exceptions import ValidationError

JENIS_GEOJSON = ('Polygon', 'MultiPolygon', 'Feature', 'FeatureCollection')


class WilayahMixin(models.AbstractModel):
    _name = 'taktikal.wilayah.mixin'
    _description = 'Dasar Wilayah Administrasi'

    kode = fields.Char('Kode', required=True, index=True)
    name = fields.Char('Nama', required=True)
    geometri = fields.Text('Batas Wilayah (GeoJSON)')
    ada_batas = fields.Boolean('Ada Batas', compute='_compute_ada_batas', store=True)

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
