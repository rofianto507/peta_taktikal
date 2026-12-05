from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain

JENIS_GIAT = [
    ('EVENT', 'Event / Keramaian'),
    ('UNRAS', 'Unjuk Rasa'),
    ('VIP', 'Pengawalan / Kunjungan VIP'),
    ('KEAGAMAAN', 'Hari Besar Keagamaan'),
    ('OPERASI', 'Operasi Kepolisian'),
    ('WISATA', 'Libur Panjang / Wisata'),
    ('LAINNYA', 'Lainnya'),
]
STATUS = [('draft', 'Draf'), ('siap', 'Siap'), ('batal', 'Dibatalkan')]
TAHAP = [('draf', 'Draf'), ('terjadwal', 'Terjadwal'), ('berlangsung', 'Berlangsung'),
         ('selesai', 'Selesai'), ('batal', 'Dibatalkan')]
# Check-in dibuka sebelum giat mulai dan ditutup saat giat selesai
BUKA_SEBELUM = timedelta(minutes=30)
# Field rencana hanya bisa diubah saat giat berstatus Draf
KOLOM_RENCANA = {'name', 'jenis', 'lokasi', 'waktu_mulai', 'waktu_selesai', 'keterangan', 'satwil_id', 'pos_ids',
                 'bentuk_ids'}


class Giat(models.Model):
    """Giat pengamanan: satu jadwal (mulai sampai selesai), berisi pos dan personel yang ditugaskan."""
    _name = 'taktikal.giat'
    _description = 'Giat Pengamanan'
    _inherit = ['mail.thread']
    _order = 'waktu_mulai desc, id desc'
    _rec_names_search = ['name', 'code']

    code = fields.Char('Kode', readonly=True, copy=False, default='Baru', index=True)
    name = fields.Char('Nama Giat', required=True, tracking=True)
    jenis = fields.Selection(JENIS_GIAT, string='Jenis Giat', required=True, default='EVENT', tracking=True)
    lokasi = fields.Char('Lokasi / Sasaran', tracking=True)
    waktu_mulai = fields.Datetime('Mulai', required=True, tracking=True)
    waktu_selesai = fields.Datetime('Selesai', required=True, tracking=True)
    keterangan = fields.Text('Keterangan')
    satwil_id = fields.Many2one('taktikal.satwil', string='Satwil Penyelenggara', required=True, index=True,
                                tracking=True, ondelete='restrict')
    state = fields.Selection(STATUS, string='Status', default='draft', required=True, readonly=True, copy=False,
                             tracking=True, index=True)
    tahap = fields.Selection(TAHAP, string='Tahap', compute='_compute_tahap', search='_search_tahap')
    active = fields.Boolean('Aktif', default=True, copy=False, tracking=True)

    pos_ids = fields.One2many('taktikal.pos', 'giat_id', string='Pos')
    bentuk_ids = fields.One2many('taktikal.bentuk', 'giat_id', string='Rute & Area')
    # Wilayah yang dicakup giat, dari wilayah pos-posnya
    kecamatan_ids = fields.Many2many('taktikal.kecamatan', string='Kecamatan', compute='_compute_wilayah',
                                     store=True)
    kabupaten_ids = fields.Many2many('taktikal.kabupaten', string='Kabupaten/Kota', compute='_compute_wilayah',
                                     store=True)
    wilayah = fields.Char('Wilayah', compute='_compute_wilayah_ringkas')
    jumlah_pos = fields.Integer('Jumlah Pos', compute='_compute_rekap')
    jumlah_personel = fields.Integer('Personel Ditugaskan', compute='_compute_rekap')
    jumlah_hadir = fields.Integer('Personel Hadir', compute='_compute_rekap')
    checkin_ids = fields.One2many('taktikal.checkin', 'giat_id', string='Riwayat Check-in')
    dokumentasi_ids = fields.One2many('taktikal.dokumentasi', 'giat_id', string='Dokumentasi')
    jumlah_dokumentasi = fields.Integer('Jumlah Dokumentasi', compute='_compute_jumlah_dokumentasi')
    titik_bisa_digeser = fields.Boolean('Titik Pos Bisa Digeser', compute='_compute_titik_bisa_digeser')

    # ── Wilayah ──────────────────────────────────────────────────────────
    @api.depends('pos_ids.kecamatan_id', 'pos_ids.kabupaten_id')
    def _compute_wilayah(self):
        for rec in self:
            rec.kecamatan_ids = rec.pos_ids.kecamatan_id
            rec.kabupaten_ids = rec.pos_ids.kabupaten_id

    @api.depends('kecamatan_ids', 'kabupaten_ids')
    def _compute_wilayah_ringkas(self):
        # Mis. "Kec. Depok, Kec. Mlati (Sleman); Kec. Gondokusuman (Kota Yogyakarta)"
        for rec in self:
            bagian = []
            for kabupaten in rec.kabupaten_ids.sorted('kode'):
                kecamatan = rec.kecamatan_ids.filtered(lambda k: k.kabupaten_id == kabupaten).sorted('kode')
                if kecamatan:
                    bagian.append('%s (%s)' % (', '.join('Kec. %s' % k.name for k in kecamatan), kabupaten.name))
                else:
                    bagian.append(kabupaten.name)
            rec.wilayah = '; '.join(bagian)

    # ── Tahap dan rekap ──────────────────────────────────────────────────
    @api.depends('state', 'waktu_mulai', 'waktu_selesai')
    def _compute_tahap(self):
        now = fields.Datetime.now()
        for rec in self:
            if rec.state == 'batal':
                rec.tahap = 'batal'
            elif rec.state == 'draft':
                rec.tahap = 'draf'
            elif rec.waktu_selesai and now > rec.waktu_selesai:
                rec.tahap = 'selesai'
            elif rec.waktu_mulai and now >= rec.waktu_mulai:
                rec.tahap = 'berlangsung'
            else:
                rec.tahap = 'terjadwal'

    def _search_tahap(self, operator, value):
        if operator != 'in':
            return NotImplemented
        now = fields.Datetime.now()
        domain = {
            'batal': [('state', '=', 'batal')],
            'draf': [('state', '=', 'draft')],
            'selesai': [('state', '=', 'siap'), ('waktu_selesai', '<', now)],
            'berlangsung': [('state', '=', 'siap'), ('waktu_mulai', '<=', now), ('waktu_selesai', '>=', now)],
            'terjadwal': [('state', '=', 'siap'), ('waktu_mulai', '>', now)],
        }
        return Domain.OR(domain[tahap] for tahap in value if tahap in domain)

    def _titik_bisa_digeser(self, now=None):
        """Titik pos boleh digeser saat Draf, atau saat Siap selama check-in belum dibuka
        (sebelum giat berlangsung). Rencana lain tetap terkunci di luar Draf."""
        self.ensure_one()
        now = now or fields.Datetime.now()
        if self.state == 'draft':
            return True
        return self.state == 'siap' and self.active and now < self.waktu_mulai - BUKA_SEBELUM

    @api.depends('state', 'active', 'waktu_mulai')
    def _compute_titik_bisa_digeser(self):
        now = fields.Datetime.now()
        for rec in self:
            rec.titik_bisa_digeser = bool(rec.waktu_mulai) and rec._titik_bisa_digeser(now)

    @api.depends('dokumentasi_ids')
    def _compute_jumlah_dokumentasi(self):
        for rec in self:
            rec.jumlah_dokumentasi = len(rec.dokumentasi_ids)

    @api.depends('pos_ids.anggota_ids.hadir')
    def _compute_rekap(self):
        for rec in self:
            anggota = rec.sudo().pos_ids.anggota_ids
            rec.jumlah_pos = len(rec.pos_ids)
            rec.jumlah_personel = len(anggota)
            rec.jumlah_hadir = len(anggota.filtered('hadir'))

    # ── Validasi ─────────────────────────────────────────────────────────
    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)
        if 'satwil_id' in fields_list and not defaults.get('satwil_id'):
            defaults['satwil_id'] = self.env.user.taktikal_satwil_id.id or False
        return defaults

    @api.constrains('waktu_mulai', 'waktu_selesai')
    def _check_waktu(self):
        for rec in self:
            if rec.waktu_mulai and rec.waktu_selesai and rec.waktu_selesai <= rec.waktu_mulai:
                raise ValidationError('Waktu selesai harus setelah waktu mulai.')

    def _cek_rencana_bisa_diubah(self):
        """Rencana (data giat, pos, anggota) hanya bisa diubah saat Draf.
        Sudo dilewatkan: aplikasi ponsel (tahap C) mencatat kehadiran pada giat yang sudah Siap."""
        if self.env.su:
            return
        terkunci = self.sudo().filtered(lambda g: g.state != 'draft')
        if terkunci:
            raise UserError('Giat %s berstatus %s. Kembalikan ke Draf untuk mengubah rencana.'
                            % (terkunci[0].name, dict(STATUS)[terkunci[0].state]))

    def _cek_ubah_letak(self, vals, kolom_letak):
        """Dipakai write pos dan rute/area: semuanya hanya bisa diubah saat Draf, kecuali letaknya
        (kolom_letak) yang boleh diubah selama titik bisa digeser.
        Mengembalikan giat Siap yang letak isinya berubah, untuk dicatat di riwayat giat."""
        if vals and vals.keys() <= kolom_letak and all(g._titik_bisa_digeser() for g in self.sudo()):
            return self.filtered(lambda g: g.state == 'siap')
        self._cek_rencana_bisa_diubah()
        return self.browse()

    # ── Create / write ───────────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not self.env.su and vals.get('state', 'draft') != 'draft':
                raise UserError('Giat baru selalu dibuat sebagai Draf.')
            if not vals.get('code') or vals['code'] == 'Baru':
                vals['code'] = self.env['ir.sequence'].sudo().next_by_code('taktikal.giat') or 'Baru'
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if 'state' in vals:
                raise UserError('Status giat hanya bisa diubah lewat tombol.')
            if KOLOM_RENCANA & vals.keys():
                self._cek_rencana_bisa_diubah()
        result = super().write(vals)
        if 'satwil_id' in vals:
            # Record rule diperiksa terhadap data sebelum diubah; giat tidak boleh dipindah ke luar cakupan
            self.flush_recordset()
            self.check_access('write')
        return result

    # ── Alur status ──────────────────────────────────────────────────────
    def _ubah_status(self, dari, ke):
        self.check_access('write')
        for rec in self:
            if rec.state not in dari:
                raise UserError('Giat %s berstatus %s; langkah ini tidak bisa dilakukan.'
                                % (rec.name, dict(STATUS)[rec.state]))
        self.sudo().write({'state': ke})

    def action_siapkan(self):
        for rec in self:
            if not rec.pos_ids:
                raise UserError('Giat %s: tambahkan minimal satu pos sebelum disiapkan.' % rec.name)
            tanpa_titik = rec.pos_ids.filtered(lambda p: not (p.latitude and p.longitude))
            if tanpa_titik:
                raise UserError('Pos berikut belum punya titik lokasi: %s' % ', '.join(tanpa_titik.mapped('name')))
            tanpa_garis = rec.bentuk_ids.filtered(lambda b: not b.koordinat)
            if tanpa_garis:
                raise UserError('Rute/area berikut belum digambar di peta: %s'
                                % ', '.join(tanpa_garis.mapped('name')))
        self._ubah_status(('draft',), 'siap')

    def action_draft(self):
        for rec in self:
            if rec.sudo().checkin_ids:
                raise UserError('Giat %s sudah memiliki check-in, tidak dapat dikembalikan ke Draf.' % rec.name)
        self._ubah_status(('siap',), 'draft')

    def action_batal(self):
        self._ubah_status(('draft', 'siap'), 'batal')

    # ── Jendela check-in ─────────────────────────────────────────────────
    def _jendela_checkin(self, now=None):
        """(boleh, pesan) check-in untuk saat ini."""
        self.ensure_one()
        now = now or fields.Datetime.now()
        if self.state != 'siap' or not self.active:
            return False, 'Giat tidak aktif.'
        if now < self.waktu_mulai - BUKA_SEBELUM:
            return False, 'Check-in dibuka 30 menit sebelum giat dimulai.'
        if now > self.waktu_selesai:
            return False, 'Giat sudah selesai.'
        return True, ''
