from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Satu akun hanya boleh punya satu peran Peta Taktikal
PERAN = ('group_petugas', 'group_pimpinan', 'group_admin_satwil', 'group_admin')
# Peran yang cakupan datanya ditentukan satwil akun
PERAN_BERSATWIL = ('group_petugas', 'group_pimpinan', 'group_admin_satwil')


class ResUsers(models.Model):
    _inherit = 'res.users'

    # Awalan taktikal_ mencegah tabrakan dengan modul lain di database yang sama
    taktikal_satwil_id = fields.Many2one('taktikal.satwil', string='Satwil (Peta Taktikal)', index=True,
                                         ondelete='restrict')

    # Menentukan cakupan data, jadi sengaja TIDAK masuk SELF_WRITEABLE_FIELDS
    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + ['taktikal_satwil_id']

    def _get_invalidation_fields(self):
        # Record rule bergantung pada satwil akun dan hasilnya disimpan di cache per pengguna
        return super()._get_invalidation_fields() | {'taktikal_satwil_id'}

    @api.constrains('group_ids', 'taktikal_satwil_id')
    def _taktikal_check_peran(self):
        self._taktikal_cek_peran()

    def _taktikal_cek_peran(self):
        def grup(nama):
            # Saat instalasi, sebagian grup bisa jadi belum dibuat
            return self.env.ref('peta_taktikal.%s' % nama, raise_if_not_found=False) or self.env['res.groups']

        peran = {nama: grup(nama) for nama in PERAN}
        for user in self.sudo():
            dimiliki = [nama for nama, g in peran.items() if g and g in user.all_group_ids]
            if len(dimiliki) > 1:
                raise ValidationError('%s: satu pengguna hanya boleh punya satu peran Peta Taktikal.' % user.name)
            if set(dimiliki) & set(PERAN_BERSATWIL) and not user.taktikal_satwil_id:
                raise ValidationError('%s: peran ini wajib punya satwil Peta Taktikal.' % user.name)
