"""Tes akses silang bila satu database juga memuat modul lain (PetaPantau, Guyub).

Ini satu-satunya tempat modul ini menyebut modul lain. Tidak ada dependensi:
bila modul itu tidak terpasang, pemeriksaannya dilewati.
"""
from odoo.tests import TransactionCase, new_test_user, tagged

OPERASI = ('read', 'write', 'create', 'unlink')
PERAN_TAKTIKAL = ('group_petugas', 'group_pimpinan', 'group_admin_satwil', 'group_admin')
# modul: (awalan model, grup-grup modul itu)
MODUL_LAIN = {
    'petapantau': ('petapantau.', ('group_admin', 'group_polres', 'group_polsek', 'group_subdit', 'group_viewer')),
    'jogja_guyub': ('guyub.', ('group_petugas', 'group_operator', 'group_pimpinan', 'group_posko', 'group_admin')),
}


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestBerdampingan(TransactionCase):

    def _terpasang(self):
        nama = self.env['ir.module.module'].sudo().search(
            [('name', 'in', list(MODUL_LAIN)), ('state', '=', 'installed')]).mapped('name')
        if not nama:
            self.skipTest('Tidak ada modul lain yang terpasang di database ini.')
        return nama

    def _model(self, awalan):
        """Model berdata (bukan abstrak/transient) milik satu modul."""
        return sorted(name for name in self.env.registry
                      if name.startswith(awalan) and not self.env[name]._abstract
                      and not self.env[name]._transient)

    def _pelanggaran(self, user, daftar_model):
        return ['%s: %s' % (model, operasi)
                for model in daftar_model for operasi in OPERASI
                if self.env[model].with_user(user).has_access(operasi)]

    def test_peran_taktikal_tidak_mengakses_data_modul_lain(self):
        satwil = self.env.ref('peta_taktikal.satwil_polda_diy')
        for modul in self._terpasang():
            daftar = self._model(MODUL_LAIN[modul][0])
            self.assertTrue(daftar, modul)
            for peran in PERAN_TAKTIKAL:
                user = new_test_user(self.env, login='uji.tk.%s.%s' % (modul, peran),
                                     groups='base.group_user,peta_taktikal.%s' % peran,
                                     taktikal_satwil_id=satwil.id)
                self.assertEqual(self._pelanggaran(user, daftar), [], '%s / %s' % (modul, peran))

    def test_peran_modul_lain_tidak_mengakses_data_taktikal(self):
        daftar = self._model('taktikal.')
        self.assertTrue(daftar)
        for modul in self._terpasang():
            tambahan = {}
            if modul == 'jogja_guyub':
                # Sebagian peran Guyub wajib punya instansi
                tambahan['guyub_instansi_id'] = self.env['guyub.instansi'].create(
                    {'name': 'Uji Berdampingan', 'pilar': 'POLRI', 'tingkat': 'DIY'}).id
            for peran in MODUL_LAIN[modul][1]:
                if not self.env.ref('%s.%s' % (modul, peran), raise_if_not_found=False):
                    continue
                user = new_test_user(self.env, login='uji.lain.%s.%s' % (modul, peran),
                                     groups='base.group_user,%s.%s' % (modul, peran), **tambahan)
                self.assertEqual(self._pelanggaran(user, daftar), [], '%s / %s' % (modul, peran))
