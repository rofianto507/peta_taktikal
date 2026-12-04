from odoo import fields, models


class Checkin(models.Model):
    """Riwayat check-in pos. Hanya dibuat server lewat aplikasi ponsel; tidak bisa diubah atau dihapus
    (tidak ada hak tulis, buat, maupun hapus untuk peran mana pun)."""
    _name = 'taktikal.checkin'
    _description = 'Riwayat Check-in Pos'
    _order = 'waktu desc, id desc'
    _rec_name = 'pos_id'

    pos_id = fields.Many2one('taktikal.pos', string='Pos', required=True, ondelete='restrict', index=True,
                             readonly=True)
    giat_id = fields.Many2one(related='pos_id.giat_id', store=True, index=True, string='Giat')
    user_id = fields.Many2one('res.users', string='Akun', required=True, ondelete='restrict', readonly=True)
    waktu = fields.Datetime('Waktu', required=True, readonly=True)
    latitude = fields.Float('Latitude', digits=(10, 6), readonly=True)
    longitude = fields.Float('Longitude', digits=(10, 6), readonly=True)
    akurasi_m = fields.Float('Akurasi GPS (m)', digits=(10, 1), readonly=True)
    jarak_m = fields.Float('Jarak ke Pos (m)', digits=(10, 1), readonly=True)
    jumlah_hadir = fields.Integer('Hadir', readonly=True)
    jumlah_anggota = fields.Integer('Anggota', readonly=True)
    jumlah_tambahan = fields.Integer('Tambahan', readonly=True)
    foto = fields.Image('Foto', max_width=1600, max_height=1600, attachment=True, readonly=True)
    catatan = fields.Char('Catatan', readonly=True)
    # Kunci kiriman dari ponsel: kiriman ulang (mis. sinyal putus) tidak membuat check-in ganda
    kunci = fields.Char('Kunci Kiriman', readonly=True, copy=False)

    _kunci_unik = models.Constraint('unique(user_id, kunci)', 'Kiriman ini sudah tercatat.')
