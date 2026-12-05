"""Tes tampilan di browser (Chrome headless): dashboard dan aplikasi ponsel tampil tanpa galat JavaScript,
dan data berisi HTML tampil sebagai teks (tidak dijalankan).

Galat di konsol browser membuat tes gagal. Bila Chrome tidak tersedia, Odoo melewati tes ini.
"""
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged

NAMA_JAHIL = '<img src=x onerror="window.taktikalDisusupi=1">Pos <b>Jahil</b>'

# Menunggu elemen muncul; galat dilempar ke console.error sehingga tes gagal
TUNGGU = """
const tunggu = async (pilih, berapa = 150) => {
    for (let i = 0; i < berapa; i++) {
        const el = document.querySelector(pilih);
        if (el) { return el; }
        await new Promise((r) => setTimeout(r, 100));
    }
    throw new Error('Tidak muncul: ' + pilih);
};
const pastikan = (syarat, pesan) => { if (!syarat) { throw new Error(pesan); } };
"""


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestTampilan(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Satwil = cls.env['taktikal.satwil']
        polda = Satwil.create({'name': 'Polda Tampil', 'tingkat': 'POLDA'})
        cls.polres = Satwil.create({'name': 'Polres Tampil', 'tingkat': 'POLRES', 'parent_id': polda.id})
        personel = cls.env['taktikal.personel'].create(
            [{'nrp': '5000000%d' % i, 'name': 'Tampil %d' % i, 'satwil_id': cls.polres.id} for i in (1, 2)])
        mulai = fields.Datetime.now() - timedelta(hours=1)
        cls.giat = cls.env['taktikal.giat'].create({
            'name': 'Giat <i>Tampil</i>', 'satwil_id': cls.polres.id,
            'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=4),
            'pos_ids': [(0, 0, {'name': NAMA_JAHIL, 'latitude': -7.78, 'longitude': 110.37,
                                'personel_ids': [(6, 0, personel.ids)]})]})
        cls.giat.sudo().write({'state': 'siap'})
        for login, peran in (('uji.t.pimpinan', 'group_pimpinan'), ('uji.t.petugas', 'group_petugas')):
            new_test_user(cls.env, login=login, groups='base.group_user,peta_taktikal.%s' % peran,
                          taktikal_satwil_id=cls.polres.id)

    def test_dashboard(self):
        kode = TUNGGU + """
(async () => {
    await tunggu('.taktikal-kartu-nilai');
    const nilai = [...document.querySelectorAll('.taktikal-kartu-nilai')].map((e) => e.textContent.trim());
    pastikan(nilai.join('|') === '1|1|2|0%%', 'Kartu angka: ' + nilai.join('|'));
    const peta = await tunggu('.taktikal-dasbor-peta.leaflet-container');
    pastikan(peta.getBoundingClientRect().width > 300, 'Lebar peta ' + peta.getBoundingClientRect().width);
    const penanda = await tunggu('.taktikal-dasbor-peta path.leaflet-interactive');
    penanda.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    const judul = await tunggu('.taktikal-popup-judul');
    pastikan(judul.textContent === %(nama)s, 'Judul popup: ' + judul.textContent);
    pastikan(!judul.querySelector('b, img') && !window.taktikalDisusupi, 'HTML di nama pos ikut dijalankan');
    pastikan(document.querySelectorAll('.taktikal-popup li').length === 2, 'Daftar belum hadir');
    const giat = document.querySelectorAll('.taktikal-tabel')[1].querySelector('tbody button strong');
    pastikan(giat.textContent === 'Giat <i>Tampil</i>' && !giat.querySelector('i'), 'Nama giat di tabel');
    console.log('test successful');
})().catch((e) => console.error(e.message));
""" % {'nama': repr(NAMA_JAHIL)}
        self.browser_js('/odoo/action-peta_taktikal.action_taktikal_dashboard', kode, login='uji.t.pimpinan')

    def test_aplikasi_ponsel(self):
        kode = TUNGGU + """
(async () => {
    const kartu = await tunggu('.taktikal-kartu');
    const judul = kartu.querySelector('.taktikal-kartu-judul');
    pastikan(judul.textContent === 'Giat <i>Tampil</i>' && !judul.querySelector('i'), 'Nama giat: ' + judul.innerHTML);
    kartu.click();
    const pos = await tunggu('.taktikal-daftar .taktikal-kartu');
    const namaPos = pos.querySelector('.taktikal-kartu-judul');
    pastikan(namaPos.textContent === %(nama)s && !namaPos.querySelector('b, img'), 'Nama pos');
    pos.click();
    await tunggu('.taktikal-anggota-baris');
    pastikan(document.querySelectorAll('.taktikal-anggota-baris').length === 2, 'Jumlah anggota');
    const peta = await tunggu('.taktikal-peta.leaflet-container');
    pastikan(peta.getBoundingClientRect().width > 200, 'Lebar peta check-in');
    // Tanpa GPS dan foto, tombol kirim harus nonaktif
    pastikan(document.querySelector('.taktikal-tombol-utama').disabled, 'Tombol kirim seharusnya nonaktif');
    pastikan(!window.taktikalDisusupi, 'HTML di nama pos ikut dijalankan');
    console.log('test successful');
})().catch((e) => console.error(e.message));
""" % {'nama': repr(NAMA_JAHIL)}
        self.browser_js('/taktikal', kode, login='uji.t.petugas')
