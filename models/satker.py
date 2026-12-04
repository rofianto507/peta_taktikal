from odoo import fields, models

from .satwil import TINGKAT


class Satker(models.Model):
    """Satuan kerja/fungsi, misalnya Ditsamapta (Polda), Satlantas (Polres), Unit Reskrim (Polsek)."""
    _name = 'taktikal.satker'
    _description = 'Satuan Kerja'
    _order = 'tingkat, sequence, name'

    name = fields.Char('Singkatan', required=True)
    nama_lengkap = fields.Char('Nama Lengkap')
    tingkat = fields.Selection(TINGKAT, string='Tingkat', required=True, index=True)
    sequence = fields.Integer('Urutan', default=10)
    active = fields.Boolean('Aktif', default=True)

    _nama_unik = models.Constraint('unique(name, tingkat)', 'Satker dengan nama itu sudah ada di tingkat yang sama.')
