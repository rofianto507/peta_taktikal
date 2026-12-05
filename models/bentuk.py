import json

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

JENIS_BENTUK = [('rute', 'Rute'), ('area', 'Area Pengamanan')]
# Rute minimal dua titik (garis), area minimal tiga titik (poligon)
TITIK_MIN = {'rute': 2, 'area': 3}
KOLOM_LETAK = {'koordinat'}
# Warna bawaan per jenis; sama dengan WARNA_BENTUK di peta_giat.js
WARNA_BAWAAN = {'rute': '#e8590c', 'area': '#c92a2a'}


class Bentuk(models.Model):
    """Rute (garis) atau area pengamanan (poligon) pada peta giat."""
    _name = 'taktikal.bentuk'
    _description = 'Rute / Area Giat'
    _order = 'giat_id, sequence, id'

    giat_id = fields.Many2one('taktikal.giat', string='Giat', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer('Urutan', default=10)
    name = fields.Char('Nama', required=True)
    jenis = fields.Selection(JENIS_BENTUK, string='Jenis', required=True, default='rute')
    warna = fields.Char('Warna')
    keterangan = fields.Text('Keterangan')
    # Daftar titik [[lat, lng], ...] dalam JSON; diisi lewat peta di form giat
    koordinat = fields.Text('Koordinat')

    def _titik(self):
        """Daftar titik [[lat, lng], ...] dari koordinat; daftar kosong bila belum digambar."""
        self.ensure_one()
        return json.loads(self.koordinat) if self.koordinat else []

    def _data_peta(self):
        """Data rute/area yang sudah digambar, untuk peta dashboard dan aplikasi ponsel."""
        return [{'id': b.id, 'giat_id': b.giat_id.id, 'nama': b.name, 'jenis': b.jenis,
                 'warna': b.warna or WARNA_BAWAAN.get(b.jenis), 'keterangan': b.keterangan or '',
                 'titik': b._titik()}
                for b in self if b.koordinat]

    @api.onchange('jenis')
    def _onchange_jenis(self):
        # Warna bawaan ikut jenis; warna pilihan sendiri tidak ditimpa
        for rec in self:
            if not rec.warna or rec.warna in WARNA_BAWAAN.values():
                rec.warna = WARNA_BAWAAN.get(rec.jenis)

    @api.model
    def _isi_warna_kosong(self):
        """Rute/area tanpa warna (data lama) diberi warna bawaan sesuai jenisnya."""
        for jenis, warna in WARNA_BAWAAN.items():
            self.sudo().search([('warna', 'in', (False, '')), ('jenis', '=', jenis)]).write({'warna': warna})

    @api.constrains('koordinat', 'jenis')
    def _check_koordinat(self):
        for rec in self:
            if not rec.koordinat:
                continue
            try:
                titik = json.loads(rec.koordinat)
                valid = isinstance(titik, list) and all(
                    isinstance(t, list) and len(t) == 2
                    and all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in t)
                    and -90 <= t[0] <= 90 and -180 <= t[1] <= 180
                    for t in titik)
            except ValueError:
                valid = False
            if not valid:
                raise ValidationError('Koordinat %s tidak valid.' % rec.name)
            if len(titik) < TITIK_MIN[rec.jenis]:
                raise ValidationError('%s %s minimal terdiri dari %d titik.'
                                      % (dict(JENIS_BENTUK)[rec.jenis], rec.name, TITIK_MIN[rec.jenis]))

    # ── Kunci rencana: sama dengan pos ────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('warna'):
                vals['warna'] = WARNA_BAWAAN.get(vals.get('jenis') or 'rute')
        self.env['taktikal.giat'].browse({v['giat_id'] for v in vals_list if v.get('giat_id')}) \
            ._cek_rencana_bisa_diubah()
        return super().create(vals_list)

    def write(self, vals):
        # Mengubah garisnya saja boleh selama giat belum berlangsung, walaupun giat sudah Siap
        ubah_saat_siap = self.giat_id._cek_ubah_letak(vals, KOLOM_LETAK)
        if 'giat_id' in vals and any(rec.giat_id.id != vals['giat_id'] for rec in self):
            raise UserError('Rute/area tidak bisa dipindah ke giat lain.')
        result = super().write(vals)
        for giat in ubah_saat_siap:
            nama = ', '.join(self.filtered(lambda b: b.giat_id == giat).mapped('name'))
            giat.sudo().message_post(body='Rute/area diubah: %s' % nama)
        return result

    @api.ondelete(at_uninstall=False)
    def _cek_hapus(self):
        self.giat_id._cek_rencana_bisa_diubah()
