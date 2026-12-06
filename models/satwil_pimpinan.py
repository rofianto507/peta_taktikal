"""Pimpinan satwil (kepala dan wakil) beserta riwayat masa jabatannya."""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError

JABATAN = [('kepala', 'Kepala'), ('wakil', 'Wakil')]


def sebutan_jabatan(satwil, jabatan):
    """Sebutan sesuai nama satwil, mis. Kapolresta untuk Polresta Sleman, Wakapolsek untuk Polsek Depok."""
    kata = (satwil.name or '').split()
    dasar = kata[0] if kata and kata[0].lower().startswith('pol') else (satwil.tingkat or '').capitalize()
    dasar = dasar.lower()
    return ('Ka%s' if jabatan == 'kepala' else 'Waka%s') % dasar


class SatwilPimpinan(models.Model):
    _name = 'taktikal.satwil.pimpinan'
    _description = 'Pimpinan Satwil'
    _order = 'satwil_id, jabatan, tanggal_mulai desc, id desc'
    _rec_name = 'personel_id'

    satwil_id = fields.Many2one('taktikal.satwil', string='Satwil', required=True, index=True, ondelete='cascade')
    jabatan = fields.Selection(JABATAN, string='Jabatan', required=True, default='kepala')
    sebutan = fields.Char('Sebutan', compute='_compute_sebutan')
    personel_id = fields.Many2one('taktikal.personel', string='Personel', required=True, index=True,
                                  ondelete='restrict')
    # Dibaca lewat related (sudo): personel satwil lain tetap tampil namanya di profil
    nrp = fields.Char(related='personel_id.nrp', string='NRP')
    pangkat = fields.Char(related='personel_id.pangkat')
    tanggal_mulai = fields.Date('Mulai Menjabat', required=True, default=fields.Date.context_today)
    tanggal_selesai = fields.Date('Selesai Menjabat')
    keterangan = fields.Char('Keterangan', help='Mis. nomor surat perintah atau keputusan.')
    menjabat = fields.Boolean('Sedang Menjabat', compute='_compute_menjabat')

    @api.depends('satwil_id.name', 'satwil_id.tingkat', 'jabatan')
    def _compute_sebutan(self):
        for rec in self:
            rec.sebutan = sebutan_jabatan(rec.satwil_id, rec.jabatan) if rec.satwil_id else ''

    @api.depends('tanggal_mulai', 'tanggal_selesai')
    def _compute_menjabat(self):
        hari_ini = fields.Date.context_today(self)
        for rec in self:
            rec.menjabat = bool(rec.tanggal_mulai and rec.tanggal_mulai <= hari_ini
                                and (not rec.tanggal_selesai or rec.tanggal_selesai >= hari_ini))

    @api.constrains('satwil_id', 'jabatan', 'tanggal_mulai', 'tanggal_selesai')
    def _check_masa_jabatan(self):
        for rec in self:
            if rec.tanggal_selesai and rec.tanggal_selesai < rec.tanggal_mulai:
                raise ValidationError('Tanggal selesai menjabat tidak boleh sebelum tanggal mulai.')
            lain = self.search([('id', '!=', rec.id), ('satwil_id', '=', rec.satwil_id.id),
                                ('jabatan', '=', rec.jabatan)])
            for l in lain:
                if l.tanggal_mulai <= (rec.tanggal_selesai or l.tanggal_mulai) and \
                        rec.tanggal_mulai <= (l.tanggal_selesai or rec.tanggal_mulai):
                    raise ValidationError('%s %s: masa jabatan %s bertabrakan dengan %s.' % (
                        rec.sebutan, rec.satwil_id.name, rec.personel_id.name, l.personel_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        # Pejabat baru: masa jabatan pendahulu yang belum ditutup diakhiri sehari sebelumnya
        for vals in vals_list:
            if not vals.get('satwil_id'):
                continue
            mulai = fields.Date.to_date(vals.get('tanggal_mulai')) or fields.Date.context_today(self)
            lama = self.search([('satwil_id', '=', vals['satwil_id']), ('jabatan', '=', vals.get('jabatan', 'kepala')),
                                ('tanggal_selesai', '=', False), ('tanggal_mulai', '<', mulai)])
            lama.write({'tanggal_selesai': mulai - timedelta(days=1)})
        return super().create(vals_list)
