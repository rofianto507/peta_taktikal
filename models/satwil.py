from odoo import api, fields, models
from odoo.exceptions import ValidationError

TINGKAT = [('POLDA', 'Polda'), ('POLRES', 'Polres'), ('POLSEK', 'Polsek')]
# Tingkat atasan yang sah untuk setiap tingkat
ATASAN = {'POLDA': None, 'POLRES': 'POLDA', 'POLSEK': 'POLRES'}


class Satwil(models.Model):
    """Satuan wilayah berjenjang: Polda > Polres/Polresta > Polsek."""
    _name = 'taktikal.satwil'
    _description = 'Satuan Wilayah'
    _parent_store = True
    _order = 'complete_name'

    name = fields.Char('Nama', required=True)
    tingkat = fields.Selection(TINGKAT, string='Tingkat', required=True, index=True)
    parent_id = fields.Many2one('taktikal.satwil', string='Satwil Atasan', index=True, ondelete='restrict')
    parent_path = fields.Char(index=True)
    child_ids = fields.One2many('taktikal.satwil', 'parent_id', string='Satwil Jajaran')
    complete_name = fields.Char('Nama Lengkap', compute='_compute_complete_name', store=True, recursive=True)
    alamat = fields.Char('Alamat')
    active = fields.Boolean('Aktif', default=True)
    jumlah_personel = fields.Integer('Personel', compute='_compute_jumlah_personel')
    # Wilayah hukum: kabupaten/kota untuk Polres, kecamatan untuk Polsek
    kabupaten_ids = fields.One2many('taktikal.kabupaten', 'satwil_id', string='Kabupaten/Kota')
    kecamatan_ids = fields.One2many('taktikal.kecamatan', 'satwil_id', string='Kecamatan')

    _nama_unik = models.Constraint('unique(name, parent_id)', 'Nama satwil sudah ada di bawah atasan yang sama.')

    @api.depends('name', 'parent_id.complete_name')
    def _compute_complete_name(self):
        for rec in self:
            rec.complete_name = ('%s / %s' % (rec.parent_id.complete_name, rec.name)) if rec.parent_id else rec.name

    def _compute_jumlah_personel(self):
        # Termasuk personel satwil jajaran, sama dengan daftar yang dibuka action_lihat_personel
        data = self.env['taktikal.personel']._read_group(
            [('satwil_id', 'child_of', self.ids)], ['satwil_id'], ['__count']) if self.ids else []
        for rec in self:
            rec.jumlah_personel = sum(n for satwil, n in data
                                      if rec.parent_path and satwil.parent_path.startswith(rec.parent_path))

    @api.constrains('tingkat', 'parent_id')
    def _check_jenjang(self):
        # Jajaran ikut diperiksa: mengubah tingkat satwil bisa membuat jenjang jajarannya tidak sah
        for rec in self | self.with_context(active_test=False).child_ids:
            atasan = ATASAN[rec.tingkat]
            if not atasan and rec.parent_id:
                raise ValidationError('%s: Polda tidak memiliki satwil atasan.' % rec.name)
            if atasan and rec.parent_id.tingkat != atasan:
                raise ValidationError('%s: satwil atasan untuk %s harus %s.'
                                      % (rec.name, dict(TINGKAT)[rec.tingkat], dict(TINGKAT)[atasan]))
        if self._has_cycle():
            raise ValidationError('Susunan satwil tidak boleh melingkar.')

    def action_lihat_personel(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Personel %s' % self.name,
            'res_model': 'taktikal.personel',
            'view_mode': 'list,form',
            'domain': [('satwil_id', 'child_of', self.id)],
            'context': {'default_satwil_id': self.id},
        }
