from odoo import api, fields, models
from odoo.exceptions import UserError

# Diisi hanya oleh aplikasi ponsel (tahap C), yang berjalan dengan sudo
KOLOM_LAPANGAN = ('sumber', 'hadir', 'waktu_hadir', 'dicatat_oleh_id')


class Anggota(models.Model):
    """Personel yang ditugaskan di satu pos, beserta status kehadirannya."""
    _name = 'taktikal.anggota'
    _description = 'Anggota Pos'
    _order = 'pos_id, id'
    _rec_name = 'personel_id'

    pos_id = fields.Many2one('taktikal.pos', string='Pos', required=True, ondelete='cascade', index=True)
    giat_id = fields.Many2one(related='pos_id.giat_id', store=True, index=True, string='Giat')
    personel_id = fields.Many2one('taktikal.personel', string='Personel', required=True, ondelete='restrict',
                                  index=True)
    nrp = fields.Char(related='personel_id.nrp', string='NRP / NIP')
    pangkat = fields.Char(related='personel_id.pangkat')
    jabatan = fields.Char(related='personel_id.jabatan')
    personel_satwil_id = fields.Many2one(related='personel_id.satwil_id', string='Satwil Personel')
    sumber = fields.Selection([('rencana', 'Rencana'), ('tambahan', 'Tambahan di lapangan')],
                              string='Sumber', default='rencana', required=True, readonly=True)
    hadir = fields.Boolean('Hadir', readonly=True)
    waktu_hadir = fields.Datetime('Waktu Hadir', readonly=True)
    dicatat_oleh_id = fields.Many2one('res.users', string='Dicatat oleh', readonly=True)

    _personel_satu_pos = models.Constraint(
        'unique(giat_id, personel_id)', 'Personel hanya boleh ditugaskan di satu pos dalam satu giat.')

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                if vals.get('sumber', 'rencana') != 'rencana' or any(vals.get(k) for k in KOLOM_LAPANGAN[1:]):
                    raise UserError('Kehadiran hanya dicatat lewat aplikasi ponsel.')
        self.env['taktikal.pos'].browse({v['pos_id'] for v in vals_list if v.get('pos_id')}) \
            .giat_id._cek_rencana_bisa_diubah()
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if set(KOLOM_LAPANGAN) & vals.keys():
                raise UserError('Kehadiran hanya dicatat lewat aplikasi ponsel.')
            if 'pos_id' in vals:
                raise UserError('Pindahkan personel dengan melepasnya dari pos lama, lalu menambahkannya di pos baru.')
        self.pos_id.giat_id._cek_rencana_bisa_diubah()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _cek_hapus(self):
        if self.env.su:
            return
        if self.filtered('hadir'):
            raise UserError('Personel yang sudah tercatat hadir tidak dapat dilepas dari pos.')
        self.pos_id.giat_id._cek_rencana_bisa_diubah()
