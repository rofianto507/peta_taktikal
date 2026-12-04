import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .satwil import TINGKAT


class Personel(models.Model):
    """Master personel. Dipakai saat menyusun pos giat dan saat menambah anggota di lapangan."""
    _name = 'taktikal.personel'
    _description = 'Personel'
    _inherit = ['mail.thread']
    _order = 'satwil_id, name'
    _rec_names_search = ['name', 'nrp']

    nrp = fields.Char('NRP / NIP', required=True, index=True, tracking=True)
    name = fields.Char('Nama', required=True, tracking=True)
    pangkat = fields.Char('Pangkat', tracking=True)
    jabatan = fields.Char('Jabatan', tracking=True)
    satwil_id = fields.Many2one('taktikal.satwil', string='Satwil', required=True, index=True, tracking=True,
                                ondelete='restrict')
    tingkat = fields.Selection(related='satwil_id.tingkat', store=True, string='Tingkat Satwil')
    satker_id = fields.Many2one('taktikal.satker', string='Satker', index=True, tracking=True, ondelete='restrict',
                                domain="[('tingkat', '=', tingkat)]")
    active = fields.Boolean('Aktif', default=True, tracking=True)

    _nrp_unik = models.Constraint('unique(nrp)', 'NRP / NIP sudah terdaftar.')

    @api.depends('name', 'nrp', 'pangkat')
    def _compute_display_name(self):
        for rec in self:
            nama = ' '.join(filter(None, [rec.pangkat, rec.name]))
            rec.display_name = '%s (%s)' % (nama, rec.nrp) if rec.nrp else nama

    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)
        if 'satwil_id' in fields_list and not defaults.get('satwil_id'):
            defaults['satwil_id'] = self.env.user.taktikal_satwil_id.id or False
        return defaults

    @api.onchange('satwil_id')
    def _onchange_satwil_id(self):
        if self.satker_id and self.satker_id.tingkat != self.satwil_id.tingkat:
            self.satker_id = False

    @api.model
    def _rapikan(self, vals):
        if vals.get('nrp'):
            vals['nrp'] = re.sub(r'\s+', '', vals['nrp'])
        for kunci in ('name', 'pangkat', 'jabatan'):
            if isinstance(vals.get(kunci), str):
                vals[kunci] = vals[kunci].strip()
        return vals

    @api.constrains('nrp')
    def _check_nrp(self):
        for rec in self:
            if not re.fullmatch(r'\d{6,20}', rec.nrp or ''):
                raise ValidationError('NRP / NIP "%s" harus berupa angka (6 sampai 20 digit).' % (rec.nrp or ''))

    @api.constrains('satwil_id', 'satker_id')
    def _check_satker(self):
        for rec in self.sudo():
            if rec.satker_id and rec.satker_id.tingkat != rec.satwil_id.tingkat:
                raise ValidationError('Satker %s bukan satker tingkat %s.'
                                      % (rec.satker_id.name, dict(TINGKAT)[rec.satwil_id.tingkat]))

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._rapikan(dict(vals)) for vals in vals_list])

    def write(self, vals):
        result = super().write(self._rapikan(dict(vals)))
        if 'satwil_id' in vals:
            # Record rule diperiksa terhadap data sebelum diubah; personel tidak boleh dipindah ke luar cakupan
            self.flush_recordset()
            self.check_access('write')
        return result
