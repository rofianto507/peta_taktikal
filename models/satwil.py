from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .satwil_pimpinan import sebutan_jabatan

TAHAP_GIAT = [('draf', 'Draf'), ('terjadwal', 'Terjadwal'), ('berlangsung', 'Berlangsung'),
              ('selesai', 'Selesai'), ('batal', 'Dibatalkan')]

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

    # ── Profil ──
    pimpinan_ids = fields.One2many('taktikal.satwil.pimpinan', 'satwil_id', string='Riwayat Pimpinan')
    kepala_id = fields.Many2one('taktikal.personel', string='Kepala', compute='_compute_pimpinan')
    wakil_id = fields.Many2one('taktikal.personel', string='Wakil', compute='_compute_pimpinan')
    sebutan_kepala = fields.Char(compute='_compute_pimpinan')
    sebutan_wakil = fields.Char(compute='_compute_pimpinan')
    foto = fields.Image('Foto / Logo', max_width=1024, max_height=1024)
    telepon = fields.Char('Telepon')
    hotline = fields.Char('Hotline / WhatsApp')
    email = fields.Char('Email')
    situs = fields.Char('Situs Web')
    latitude = fields.Float('Latitude Markas', digits=(10, 6))
    longitude = fields.Float('Longitude Markas', digits=(10, 6))
    # Ringkasan giat yang diselenggarakan satwil ini beserta jajarannya
    giat_draf = fields.Integer('Draf', compute='_compute_ringkasan_giat')
    giat_terjadwal = fields.Integer('Terjadwal', compute='_compute_ringkasan_giat')
    giat_berlangsung = fields.Integer('Berlangsung', compute='_compute_ringkasan_giat')
    giat_selesai = fields.Integer('Selesai', compute='_compute_ringkasan_giat')
    giat_batal = fields.Integer('Dibatalkan', compute='_compute_ringkasan_giat')
    giat_total = fields.Integer('Total Giat', compute='_compute_ringkasan_giat')
    kehadiran_rata = fields.Float('Rata-rata Kehadiran (%)', digits=(5, 1), compute='_compute_ringkasan_giat',
                                  help='Personel hadir dibanding personel ditugaskan pada giat yang sudah selesai.')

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

    @api.depends('name', 'tingkat', 'pimpinan_ids.personel_id', 'pimpinan_ids.tanggal_mulai',
                 'pimpinan_ids.tanggal_selesai')
    def _compute_pimpinan(self):
        for rec in self:
            menjabat = rec.pimpinan_ids.filtered('menjabat')
            rec.kepala_id = menjabat.filtered(lambda p: p.jabatan == 'kepala')[:1].personel_id
            rec.wakil_id = menjabat.filtered(lambda p: p.jabatan == 'wakil')[:1].personel_id
            rec.sebutan_kepala = sebutan_jabatan(rec, 'kepala')
            rec.sebutan_wakil = sebutan_jabatan(rec, 'wakil')

    def _domain_giat(self):
        self.ensure_one()
        return [('satwil_id', 'child_of', self.id)]

    def _compute_ringkasan_giat(self):
        # Mengikuti hak akses akun: hanya giat yang memang boleh dilihat yang dihitung
        Giat = self.env['taktikal.giat']
        Anggota = self.env['taktikal.anggota']
        for rec in self:
            if not rec.id:
                rec.update(dict.fromkeys(['giat_draf', 'giat_terjadwal', 'giat_berlangsung', 'giat_selesai',
                                          'giat_batal', 'giat_total', 'kehadiran_rata'], 0))
                continue
            domain = rec._domain_giat()
            jumlah = {t: Giat.search_count(domain + [('tahap', 'in', [t])]) for t, _ in TAHAP_GIAT}
            rec.giat_draf = jumlah['draf']
            rec.giat_terjadwal = jumlah['terjadwal']
            rec.giat_berlangsung = jumlah['berlangsung']
            rec.giat_selesai = jumlah['selesai']
            rec.giat_batal = jumlah['batal']
            rec.giat_total = sum(jumlah.values())
            selesai = Giat.search(domain + [('tahap', 'in', ['selesai'])])
            ditugaskan = Anggota.sudo().search_count([('giat_id', 'in', selesai.ids)]) if selesai else 0
            hadir = Anggota.sudo().search_count([('giat_id', 'in', selesai.ids), ('hadir', '=', True)]) \
                if ditugaskan else 0
            rec.kehadiran_rata = round(100.0 * hadir / ditugaskan, 1) if ditugaskan else 0.0

    def action_lihat_giat(self):
        self.ensure_one()
        tahap = self.env.context.get('tahap_giat')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Giat %s' % self.name,
            'res_model': 'taktikal.giat',
            'view_mode': 'list,form,calendar',
            'domain': self._domain_giat() + ([('tahap', 'in', [tahap])] if tahap else []),
            'context': {'default_satwil_id': self.id},
        }

    @api.constrains('latitude', 'longitude')
    def _check_markas(self):
        for rec in self:
            if not (-90 <= rec.latitude <= 90 and -180 <= rec.longitude <= 180):
                raise ValidationError('Koordinat markas %s tidak valid.' % rec.name)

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
