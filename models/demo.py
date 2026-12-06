"""Cerita demo: beberapa giat dengan tahap berbeda, dibuat relatif terhadap waktu pemasangan.

Dipanggil dari demo/02_cerita.xml setiap modul dipasang atau di-upgrade (hanya pada database dengan data
demo). Tiap cerita dibuat hanya bila belum ada; data yang sudah ada (termasuk check-in hasil uji) tidak
dihapus. Cerita baru yang ditambahkan di sini ikut dibuat pada upgrade berikutnya.
"""
import base64
import io
import json
from datetime import datetime, time, timedelta

import pytz
from PIL import Image, ImageDraw

from odoo import api, fields, models

PARAM_GIAT = 'peta_taktikal.cerita_giat_ids'
WIB = pytz.timezone('Asia/Jakarta')
# Urutan cerita; empat pertama tercatat dengan format lama (daftar id) pada database yang sudah ada
CERITA = ('laga', 'vip', 'kampus', 'draf', 'unras', 'babarsari',
          'operasi', 'rapat', 'konser', 'jumat', 'cfd', 'prambanan', 'beringharjo')
# Contoh rute/area per cerita: (nama, jenis, keterangan, titik). Ditambahkan sekali per cerita;
# cerita yang sudah mendapat contoh dicatat agar contoh yang dihapus tidak muncul lagi.
PARAM_BENTUK = 'peta_taktikal.cerita_bentuk'
# Simpang Jl. Margo Utomo–Abu Bakar Ali, ke selatan, lalu ke timur di Jl. Kleringan
RUTE_PENGALIHAN = [[-7.787843, 110.366613], [-7.789692, 110.366398], [-7.789543, 110.368930]]
BENTUK = {
    'laga': [
        ('Ring 1 Stadion', 'area', 'Area steril di sekeliling stadion.',
         [[-7.7480, 110.4165], [-7.7480, 110.4210], [-7.7530, 110.4210], [-7.7530, 110.4165]]),
        ('Jalur Keluar Suporter', 'rute', 'Arah keluar suporter tamu menuju Jalan Raya Tajem.',
         [[-7.7497, 110.4183], [-7.7485, 110.4170], [-7.7470, 110.4150], [-7.7460, 110.4120]]),
    ],
    'vip': [
        ('Rute Kunjungan VIP', 'rute', 'Malioboro sampai Titik Nol Kilometer.',
         [[-7.7925, 110.3660], [-7.7960, 110.3659], [-7.7988, 110.3656], [-7.8013, 110.3647]]),
        ('Area Steril Titik Nol', 'area', False,
         [[-7.8005, 110.3638], [-7.8005, 110.3658], [-7.8022, 110.3658], [-7.8022, 110.3638]]),
    ],
    'kampus': [
        ('Kawasan Kampus', 'area', 'Batas pengamanan kegiatan kampus.',
         [[-7.7680, 110.3730], [-7.7680, 110.3850], [-7.7790, 110.3850], [-7.7790, 110.3730]]),
    ],
    'draf': [
        ('Rute Patroli Gejayan–Babarsari', 'rute', 'Patroli bermotor malam tahun baru.',
         [[-7.7745, 110.3900], [-7.7770, 110.3950], [-7.7790, 110.4050], [-7.7766, 110.4140]]),
    ],
    'unras': [
        ('Area Aksi Massa', 'area', 'Batas massa aksi di depan gedung DPRD.',
         [[-7.7895, 110.3652], [-7.7895, 110.3668], [-7.7915, 110.3668], [-7.7915, 110.3652]]),
        ('Jalur Pengalihan Arus', 'rute', False,
         RUTE_PENGALIHAN),
    ],
    'babarsari': [
        ('Rute Patroli Seturan–Babarsari', 'rute', False,
         [[-7.7700, 110.4090], [-7.7730, 110.4100], [-7.7766, 110.4140], [-7.7790, 110.4160]]),
    ],
    'operasi': [
        ('Ruas Operasi Ring Road Utara', 'rute', 'Dari Simpang Kentungan sampai Simpang Condongcatur.',
         [[-7.7571, 110.3817], [-7.7576, 110.3870], [-7.7581, 110.3915], [-7.7585, 110.3945]]),
    ],
    'rapat': [
        ('Area Steril Gedung DPRD', 'area', 'Batas pengamanan selama rapat paripurna.',
         [[-7.7898, 110.3652], [-7.7898, 110.3680], [-7.7916, 110.3680], [-7.7916, 110.3652]]),
    ],
    'konser': [
        ('Area Stadion Mandala Krida', 'area', 'Batas area steril konser.',
         [[-7.7995, 110.3915], [-7.7995, 110.3950], [-7.8020, 110.3950], [-7.8020, 110.3915]]),
        ('Jalur Evakuasi Penonton', 'rute', 'Dari pintu utara menuju Jalan Kenari.',
         [[-7.7997, 110.3930], [-7.7985, 110.3925], [-7.7972, 110.3920]]),
    ],
    'jumat': [
        ('Area Masjid Gedhe Kauman', 'area', False,
         [[-7.8045, 110.3633], [-7.8045, 110.3650], [-7.8060, 110.3650], [-7.8060, 110.3633]]),
        ('Jalur Jamaah dari Alun-alun Utara', 'rute', False,
         [[-7.8030, 110.3645], [-7.8040, 110.3642], [-7.8050, 110.3640]]),
    ],
    'cfd': [
        ('Ruas Jalan Sehat Kaliurang', 'rute', 'Ruas yang ditutup untuk kendaraan bermotor.',
         [[-7.7690, 110.3790], [-7.7600, 110.3800], [-7.7500, 110.3815]]),
    ],
    'beringharjo': [
        ('Area Pasar Beringharjo', 'area', 'Batas pengamanan kawasan pasar.',
         [[-7.7978, 110.3647], [-7.7978, 110.3668], [-7.7996, 110.3668], [-7.7996, 110.3647]]),
    ],
    'prambanan': [
        ('Kawasan Candi Prambanan', 'area', 'Batas pengamanan kawasan wisata.',
         [[-7.7505, 110.4880], [-7.7505, 110.4930], [-7.7550, 110.4930], [-7.7550, 110.4880]]),
    ],
}


def _foto(judul):
    """Foto contoh sederhana (JPEG) bertuliskan nama pos."""
    gambar = Image.new('RGB', (800, 600), (52, 73, 94))
    tulis = ImageDraw.Draw(gambar)
    tulis.rectangle((40, 40, 760, 560), outline=(236, 240, 241), width=6)
    tulis.text((80, 260), 'FOTO CONTOH', fill=(236, 240, 241))
    tulis.text((80, 300), judul, fill=(189, 195, 199))
    keluaran = io.BytesIO()
    gambar.save(keluaran, format='JPEG', quality=80)
    return base64.b64encode(keluaran.getvalue())


class Demo(models.AbstractModel):
    _name = 'taktikal.demo'
    _description = 'Cerita Demo Peta Taktikal'

    @api.model
    def _ref(self, xmlid):
        return self.env.ref('peta_taktikal.' + xmlid, raise_if_not_found=False)

    @api.model
    def _personel(self, *kode):
        hasil = self.env['taktikal.personel']
        for k in kode:
            hasil |= self._ref('demo_personel_' + k) or hasil.browse()
        return hasil

    @api.model
    def _cerita_tercatat(self):
        """{kunci cerita: id giat} untuk cerita yang giatnya masih ada."""
        mentah = self.env['ir.config_parameter'].sudo().get_param(PARAM_GIAT) or ''
        if mentah.startswith('{'):
            tercatat = json.loads(mentah)
        else:
            # Format lama: daftar id berurutan dari empat cerita pertama
            tercatat = dict(zip(CERITA, (int(i) for i in mentah.split(',') if i.isdigit())))
        Giat = self.env['taktikal.giat'].sudo().with_context(active_test=False)
        return {k: v for k, v in tercatat.items() if Giat.browse(v).exists()}

    @api.model
    def _giat(self, satwil, nama, jenis, lokasi, mulai, jam, pos, state='siap'):
        """pos: daftar (nama, tugas, lat, lng, radius, personel)."""
        giat = self.env['taktikal.giat'].sudo().create({
            'name': nama, 'jenis': jenis, 'lokasi': lokasi, 'satwil_id': satwil.id,
            'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=jam),
            'pos_ids': [(0, 0, {'sequence': i, 'name': n, 'tugas': t, 'latitude': lat, 'longitude': lng,
                                'radius_m': r, 'personel_ids': [(6, 0, p.ids)]})
                        for i, (n, t, lat, lng, r, p) in enumerate(pos)]})
        giat.write({'state': state})
        return giat

    @api.model
    def _checkin(self, pos, user, waktu, hadir, tambahan=None, catatan=False):
        """Catat check-in seperti aplikasi ponsel: tandai hadir, tambahkan personel lapangan, simpan riwayat."""
        Anggota = self.env['taktikal.anggota'].sudo()
        catat = {'hadir': True, 'waktu_hadir': waktu, 'dicatat_oleh_id': user.id}
        pos.anggota_ids.filtered(lambda a: a.personel_id in hadir).write(catat)
        if tambahan:
            Anggota.create([dict(catat, pos_id=pos.id, personel_id=p.id, sumber='tambahan') for p in tambahan])
        self.env['taktikal.checkin'].sudo().create({
            'pos_id': pos.id, 'user_id': user.id, 'waktu': waktu,
            'latitude': pos.latitude + 0.0002, 'longitude': pos.longitude - 0.0001,
            'akurasi_m': 12.0, 'jarak_m': 24.5,
            'jumlah_hadir': len(hadir) + len(tambahan or []), 'jumlah_anggota': len(pos.anggota_ids),
            'jumlah_tambahan': len(tambahan or []), 'foto': _foto(pos.name), 'catatan': catatan,
        })

    @api.model
    def _muat_cerita(self):
        satwil = {k: self._ref(x) for k, x in (
            ('polda', 'satwil_polda_diy'), ('sleman', 'satwil_polresta_sleman'),
            ('yogya', 'satwil_polresta_yogyakarta'), ('depok', 'satwil_polsek_34_04_07'))}
        user = {k: self._ref('demo_user_' + k) for k in ('petugas_sleman', 'petugas_depok', 'admin_polda')}
        if not all(satwil.values()) or not all(user.values()):
            return

        now = fields.Datetime.now().replace(second=0, microsecond=0)
        now -= timedelta(minutes=now.minute % 15)
        hari_ini = datetime.now(WIB).date()

        def jam_wib(tanggal, jam, menit=0):
            return WIB.localize(datetime.combine(tanggal, time(jam, menit))).astimezone(pytz.utc).replace(tzinfo=None)

        c = {'satwil': satwil, 'user': user, 'now': now, 'hari_ini': hari_ini, 'jam_wib': jam_wib,
             'P': self._personel}
        tercatat = self._cerita_tercatat()
        for kunci in CERITA:
            if kunci not in tercatat:
                tercatat[kunci] = getattr(self, '_cerita_' + kunci)(c).id
        self.env['ir.config_parameter'].sudo().set_param(PARAM_GIAT, json.dumps(tercatat))
        self._muat_bentuk(tercatat)

    @api.model
    def _muat_bentuk(self, tercatat):
        """Tambahkan contoh rute/area ke giat cerita yang belum pernah mendapatkannya."""
        Param = self.env['ir.config_parameter'].sudo()
        sudah = set(json.loads(Param.get_param(PARAM_BENTUK) or '[]'))
        Bentuk = self.env['taktikal.bentuk'].sudo()
        for kunci, daftar in BENTUK.items():
            if kunci in sudah or kunci not in tercatat:
                continue
            Bentuk.create([{'giat_id': tercatat[kunci], 'sequence': i, 'name': nama, 'jenis': jenis,
                            'keterangan': ket, 'koordinat': json.dumps(titik)}
                           for i, (nama, jenis, ket, titik) in enumerate(daftar)])
            sudah.add(kunci)
        Param.set_param(PARAM_BENTUK, json.dumps(sorted(sudah)))
        # Contoh yang dibuat sebelum warna bawaan disimpan
        Bentuk._isi_warna_kosong()

    # ── Cerita ───────────────────────────────────────────────────────────
    @api.model
    def _cerita_laga(self, c):
        """Berlangsung (Polresta Sleman): pos lengkap, sebagian (BKO Polda belum hadir), dan belum check-in."""
        P, now = c['P'], c['now']
        laga = self._giat(
            c['satwil']['sleman'], 'Pengamanan Laga Sepak Bola Stadion Maguwoharjo', 'EVENT',
            'Stadion Maguwoharjo, Depok, Sleman', now - timedelta(hours=1), 5, [
                ('Pos Pintu Utama', 'Penjagaan dan pemeriksaan penonton', -7.749700, 110.418300, 100,
                 P('sleman_02', 'sleman_03', 'sleman_04')),
                ('Pos Tribun Selatan', 'Pengamanan tribun', -7.751800, 110.419200, 100,
                 P('sleman_05', 'sleman_06', 'polda_05', 'polda_06')),
                ('Pos Simpang Jalan Raya Tajem', 'Pengaturan lalu lintas', -7.747000, 110.415000, 150,
                 P('sleman_07', 'mlati_01', 'mlati_02')),
            ])
        pintu, tribun, _tajem = laga.pos_ids
        self._checkin(pintu, c['user']['petugas_sleman'], now - timedelta(minutes=80),
                      P('sleman_02', 'sleman_03', 'sleman_04'), tambahan=P('sleman_01'),
                      catatan='Kabagops ikut memantau di pintu utama.')
        self._checkin(tribun, c['user']['petugas_sleman'], now - timedelta(minutes=55), P('sleman_05', 'sleman_06'),
                      catatan='Personel BKO Dalmas Polda masih dalam perjalanan.')
        return laga

    @api.model
    def _cerita_vip(self, c):
        """Selesai kemarin (Polda DIY): semua pos lengkap."""
        P, kemarin = c['P'], c['hari_ini'] - timedelta(days=1)
        vip = self._giat(
            c['satwil']['polda'], 'Pengamanan Kunjungan Tamu VIP di Malioboro', 'VIP',
            'Kawasan Malioboro, Kota Yogyakarta', c['jam_wib'](kemarin, 9), 4, [
                ('Pos Titik Nol Kilometer', 'Penjagaan rute', -7.801300, 110.364700, 100,
                 P('polda_03', 'polda_04', 'polda_07')),
                ('Pos Pasar Beringharjo', 'Penjagaan rute', -7.798800, 110.365500, 100,
                 P('polda_02', 'polda_08', 'gondokusuman_01')),
            ])
        for i, pos in enumerate(vip.pos_ids):
            self._checkin(pos, c['user']['admin_polda'], c['jam_wib'](kemarin, 8, 30 + i * 10),
                          pos.anggota_ids.personel_id)
        return vip

    @api.model
    def _cerita_kampus(self, c):
        """Terjadwal besok (Polsek Depok)."""
        P = c['P']
        return self._giat(
            c['satwil']['depok'], 'Pengamanan Kegiatan Kampus di Caturtunggal', 'EVENT',
            'Kawasan UGM, Caturtunggal, Depok', c['jam_wib'](c['hari_ini'] + timedelta(days=1), 7), 5, [
                ('Pos Bundaran UGM', 'Pengaturan lalu lintas', -7.776800, 110.376200, 100,
                 P('depok_02', 'depok_04', 'depok_05')),
                ('Pos Gerbang Lembah UGM', 'Penjagaan', -7.770300, 110.382600, 100, P('depok_03', 'depok_06')),
            ])

    @api.model
    def _cerita_draf(self, c):
        """Draf (Polsek Depok): malam tahun baru berikutnya."""
        P, hari_ini = c['P'], c['hari_ini']
        tahun_baru = datetime(hari_ini.year, 12, 31).date()
        if tahun_baru <= hari_ini:
            tahun_baru = tahun_baru.replace(year=tahun_baru.year + 1)
        return self._giat(
            c['satwil']['depok'], 'Rencana Pengamanan Malam Tahun Baru', 'LAINNYA',
            'Jalan Gejayan dan Babarsari, Depok', c['jam_wib'](tahun_baru, 20), 7, [
                ('Pos Simpang Gejayan', 'Pengaturan lalu lintas', -7.774500, 110.390000, 100, P('depok_04')),
                ('Pos Jalan Babarsari', 'Patroli', -7.776600, 110.414000, 200, P('depok_05')),
            ], state='draft')

    @api.model
    def _cerita_unras(self, c):
        """Berlangsung (Polresta Yogyakarta): unjuk rasa di DPRD DIY dengan BKO Polda; satu pos lengkap."""
        P, now = c['P'], c['now']
        unras = self._giat(
            c['satwil']['yogya'], 'Pengamanan Unjuk Rasa di Kantor DPRD DIY', 'UNRAS',
            'Jalan Malioboro, Kota Yogyakarta', now - timedelta(minutes=45), 4, [
                ('Pos Depan Gedung DPRD', 'Pengamanan massa aksi', -7.790500, 110.366000, 100,
                 P('polda_02', 'polda_03', 'polda_04')),
                ('Pos Simpang Abu Bakar Ali', 'Pengalihan arus lalu lintas', -7.787800, 110.367600, 120,
                 P('polda_07', 'polda_08', 'gondokusuman_01')),
            ])
        depan, _simpang = unras.pos_ids
        self._checkin(depan, c['user']['admin_polda'], now - timedelta(minutes=50),
                      P('polda_02', 'polda_03', 'polda_04'), catatan='Massa aksi sekitar 150 orang.')
        return unras

    @api.model
    def _cerita_babarsari(self, c):
        """Berlangsung (Polsek Depok): patroli kawasan Babarsari; satu pos sebagian, satu belum check-in."""
        P, now = c['P'], c['now']
        patroli = self._giat(
            c['satwil']['depok'], 'Patroli Kawasan Babarsari dan Seturan', 'OPERASI',
            'Babarsari dan Seturan, Caturtunggal, Depok', now - timedelta(minutes=30), 3, [
                ('Pos Jalan Seturan Raya', 'Patroli dan penjagaan', -7.770000, 110.409000, 150,
                 P('depok_03', 'depok_06')),
                ('Pos Simpang Babarsari', 'Pengaturan lalu lintas', -7.776600, 110.414000, 150,
                 P('depok_04', 'depok_05')),
            ])
        seturan, _babarsari = patroli.pos_ids
        self._checkin(seturan, c['user']['petugas_depok'], now - timedelta(minutes=20), P('depok_03'),
                      catatan='Satu personel menyusul.')
        return patroli

    # ── Cerita satu minggu ke depan (terjadwal) ──────────────────────────
    @api.model
    def _cerita_operasi(self, c):
        """Terjadwal +2 hari (Polsek Depok): operasi lalu lintas."""
        P = c['P']
        return self._giat(
            c['satwil']['depok'], 'Operasi Lalu Lintas Pra-Nataru di Ring Road Utara', 'OPERASI',
            'Ring Road Utara, Condongcatur, Depok', c['jam_wib'](c['hari_ini'] + timedelta(days=2), 7), 6, [
                ('Pos Simpang Kentungan', 'Pemeriksaan kendaraan', -7.757100, 110.381700, 150,
                 P('depok_02', 'depok_03')),
                ('Pos Simpang Condongcatur', 'Pengaturan lalu lintas', -7.758500, 110.394500, 150,
                 P('depok_04', 'depok_05')),
            ])

    @api.model
    def _cerita_rapat(self, c):
        """Draf +3 hari (Polresta Yogyakarta): rapat paripurna DPRD."""
        P = c['P']
        return self._giat(
            c['satwil']['yogya'], 'Rencana Pengamanan Rapat Paripurna DPRD DIY', 'LAINNYA',
            'Gedung DPRD DIY, Jalan Malioboro, Kota Yogyakarta',
            c['jam_wib'](c['hari_ini'] + timedelta(days=3), 9), 4, [
                ('Pos Gerbang Utama DPRD', 'Pemeriksaan tamu', -7.790500, 110.366000, 100, P('gondokusuman_01')),
                ('Pos Simpang Abu Bakar Ali', 'Pengaturan lalu lintas', -7.787800, 110.367600, 120,
                 P('polda_07')),
            ], state='draft')

    @api.model
    def _cerita_konser(self, c):
        """Terjadwal +4 hari (Polresta Yogyakarta): konser di Stadion Mandala Krida dengan BKO Polda."""
        P = c['P']
        return self._giat(
            c['satwil']['yogya'], 'Pengamanan Konser Musik di Stadion Mandala Krida', 'EVENT',
            'Stadion Mandala Krida, Kota Yogyakarta', c['jam_wib'](c['hari_ini'] + timedelta(days=4), 18), 6, [
                ('Pos Pintu Utama', 'Pemeriksaan penonton', -7.800800, 110.392600, 100, P('polda_02', 'polda_03')),
                ('Pos Parkir Timur', 'Pengaturan parkir', -7.800400, 110.394800, 100, P('polda_04')),
                ('Pos Jalan Kenari', 'Pengaturan lalu lintas', -7.797800, 110.392000, 150, P('gondokusuman_01')),
            ])

    @api.model
    def _cerita_jumat(self, c):
        """Terjadwal +5 hari (Polresta Yogyakarta): salat Jumat akbar."""
        P = c['P']
        return self._giat(
            c['satwil']['yogya'], 'Pengamanan Salat Jumat Akbar di Masjid Gedhe Kauman', 'KEAGAMAAN',
            'Masjid Gedhe Kauman, Kota Yogyakarta', c['jam_wib'](c['hari_ini'] + timedelta(days=5), 11), 2, [
                ('Pos Masjid Gedhe', 'Pengamanan jamaah', -7.805200, 110.364000, 80, P('polda_05')),
                ('Pos Alun-alun Utara', 'Pengaturan lalu lintas dan parkir', -7.803100, 110.364500, 100,
                 P('polda_06')),
            ])

    @api.model
    def _cerita_cfd(self, c):
        """Terjadwal +6 hari (Polresta Sleman): jalan sehat dan hari bebas kendaraan."""
        P = c['P']
        return self._giat(
            c['satwil']['sleman'], 'Pengamanan Jalan Sehat dan Hari Bebas Kendaraan di Jalan Kaliurang', 'EVENT',
            'Jalan Kaliurang, Sleman', c['jam_wib'](c['hari_ini'] + timedelta(days=6), 5, 30), 4, [
                ('Pos Simpang Pogung', 'Penutupan dan pengalihan arus', -7.766000, 110.377000, 100,
                 P('sleman_02', 'sleman_03')),
                ('Pos Bundaran Monjali', 'Pengaturan lalu lintas', -7.750000, 110.369000, 120,
                 P('sleman_04', 'sleman_05')),
            ])

    @api.model
    def _cerita_prambanan(self, c):
        """Terjadwal +7 hari (Polresta Sleman): wisata akhir pekan di Candi Prambanan."""
        P = c['P']
        return self._giat(
            c['satwil']['sleman'], 'Pengamanan Wisata Akhir Pekan Kawasan Candi Prambanan', 'WISATA',
            'Candi Prambanan, Prambanan, Sleman', c['jam_wib'](c['hari_ini'] + timedelta(days=7), 8), 8, [
                ('Pos Gerbang Candi Prambanan', 'Pengamanan pengunjung', -7.752000, 110.491500, 100,
                 P('sleman_06', 'sleman_07')),
                ('Pos Area Parkir', 'Pengaturan parkir', -7.754000, 110.489000, 120, P('mlati_01', 'mlati_02')),
            ])

    @api.model
    def _cerita_beringharjo(self, c):
        """Terjadwal +1 hari (Polresta Yogyakarta): pengamanan pasar jelang akhir tahun."""
        P = c['P']
        return self._giat(
            c['satwil']['yogya'], 'Pengamanan Pasar Beringharjo Jelang Akhir Tahun', 'WISATA',
            'Pasar Beringharjo, Kota Yogyakarta', c['jam_wib'](c['hari_ini'] + timedelta(days=1), 8), 8, [
                ('Pos Pintu Selatan Pasar', 'Pengamanan pengunjung', -7.799300, 110.365900, 100, P('polda_08')),
                ('Pos Jalan Pabringan', 'Pengaturan lalu lintas dan parkir', -7.798500, 110.366500, 100,
                 P('gondokusuman_01')),
            ])
