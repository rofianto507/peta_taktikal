from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

RADIUS_MIN_M, RADIUS_MAKS_M = 10, 5000
KOLOM_TITIK = {'latitude', 'longitude'}


class Pos(models.Model):
    """Pos dalam satu giat: titik lokasi, radius check-in, dan personel yang ditugaskan."""
    _name = 'taktikal.pos'
    _description = 'Pos Giat'
    _order = 'giat_id, sequence, id'

    giat_id = fields.Many2one('taktikal.giat', string='Giat', required=True, ondelete='cascade', index=True)
    giat_state = fields.Selection(related='giat_id.state', string='Status Giat')
    sequence = fields.Integer('Urutan', default=10)
    name = fields.Char('Nama Pos', required=True)
    tugas = fields.Char('Tugas', help='Mis. penjagaan, pengaturan lalu lintas, pengawalan, cadangan.')
    keterangan = fields.Text('Keterangan')
    latitude = fields.Float('Latitude', digits=(10, 6))
    longitude = fields.Float('Longitude', digits=(10, 6))
    radius_m = fields.Integer('Radius Check-in (m)', default=100, required=True)
    # Wilayah administrasi diisi otomatis dari titik pos
    desa_id = fields.Many2one('taktikal.desa', string='Desa/Kelurahan', compute='_compute_wilayah', store=True,
                              index=True)
    kecamatan_id = fields.Many2one('taktikal.kecamatan', string='Kecamatan', compute='_compute_wilayah',
                                   store=True, index=True)
    kabupaten_id = fields.Many2one('taktikal.kabupaten', string='Kabupaten/Kota', compute='_compute_wilayah',
                                   store=True, index=True)
    anggota_ids = fields.One2many('taktikal.anggota', 'pos_id', string='Anggota')
    personel_ids = fields.Many2many('taktikal.personel', string='Personel Ditugaskan',
                                    compute='_compute_personel_ids', inverse='_inverse_personel_ids')
    jumlah_anggota = fields.Integer('Personel', compute='_compute_jumlah')
    jumlah_hadir = fields.Integer('Hadir', compute='_compute_jumlah')

    @api.depends('anggota_ids.personel_id')
    def _compute_personel_ids(self):
        for rec in self:
            rec.personel_ids = rec.anggota_ids.personel_id

    def _inverse_personel_ids(self):
        Anggota = self.env['taktikal.anggota']
        for rec in self:
            dipilih = rec.personel_ids
            rec.anggota_ids.filtered(lambda a: a.personel_id not in dipilih).unlink()
            baru = dipilih - rec.anggota_ids.personel_id
            Anggota.create([{'pos_id': rec.id, 'personel_id': p.id} for p in baru])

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

    @api.depends('anggota_ids.hadir')
    def _compute_jumlah(self):
        for rec in self:
            rec.jumlah_anggota = len(rec.anggota_ids)
            rec.jumlah_hadir = len(rec.anggota_ids.filtered('hadir'))

    @api.constrains('radius_m')
    def _check_radius(self):
        for rec in self:
            if not RADIUS_MIN_M <= rec.radius_m <= RADIUS_MAKS_M:
                raise ValidationError('Radius check-in harus antara %d dan %d meter.' % (RADIUS_MIN_M, RADIUS_MAKS_M))

    @api.constrains('latitude', 'longitude')
    def _check_titik(self):
        for rec in self:
            if not (-90 <= rec.latitude <= 90 and -180 <= rec.longitude <= 180):
                raise ValidationError('Koordinat pos %s tidak valid.' % rec.name)

    # ── Rencana terkunci di luar Draf ────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        self.env['taktikal.giat'].browse({v['giat_id'] for v in vals_list if v.get('giat_id')}) \
            ._cek_rencana_bisa_diubah()
        return super().create(vals_list)

    def write(self, vals):
        # Menggeser titik saja boleh selama giat belum berlangsung, walaupun giat sudah Siap
        geser_saat_siap = self.giat_id._cek_ubah_letak(vals, KOLOM_TITIK)
        if 'giat_id' in vals and any(rec.giat_id.id != vals['giat_id'] for rec in self):
            raise UserError('Pos tidak bisa dipindah ke giat lain.')
        result = super().write(vals)
        # Perubahan titik setelah giat Siap dicatat di riwayat giat
        for giat in geser_saat_siap:
            nama = ', '.join(self.filtered(lambda p: p.giat_id == giat).mapped('name'))
            giat.sudo().message_post(body='Titik pos digeser: %s' % nama)
        return result

    @api.ondelete(at_uninstall=False)
    def _cek_hapus(self):
        self.giat_id._cek_rencana_bisa_diubah()
        if self.env['taktikal.checkin'].sudo().search_count([('pos_id', 'in', self.ids)], limit=1):
            raise UserError('Pos yang sudah memiliki check-in tidak dapat dihapus.')
