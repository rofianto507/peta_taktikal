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
# Field rencana hanya bisa diubah saat giat berstatus Draf
KOLOM_RENCANA = {'name', 'jenis', 'lokasi', 'waktu_mulai', 'waktu_selesai', 'keterangan', 'satwil_id', 'pos_ids'}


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
    jumlah_pos = fields.Integer('Jumlah Pos', compute='_compute_rekap')
    jumlah_personel = fields.Integer('Personel Ditugaskan', compute='_compute_rekap')
    jumlah_hadir = fields.Integer('Personel Hadir', compute='_compute_rekap')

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
        self._ubah_status(('draft',), 'siap')

    def action_draft(self):
        # Tahap C: ditolak bila giat sudah memiliki check-in
        self._ubah_status(('siap',), 'draft')

    def action_batal(self):
        self._ubah_status(('draft', 'siap'), 'batal')
