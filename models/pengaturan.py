"""Pengaturan Peta Taktikal: kunci API penyedia peta dasar.

Disimpan sebagai parameter sistem dan dikelola peran Administrator Peta Taktikal lewat formulir sendiri
(halaman Pengaturan standar Odoo hanya bisa disimpan Administrator sistem). Kunci peta dasar memang
terkirim ke browser karena ubin diminta langsung oleh browser; batasi kunci per domain di situs penyedia.
"""
from odoo import api, fields, models
from odoo.exceptions import AccessError

PARAM = {
    'kunci_maptiler': 'peta_taktikal.kunci_maptiler',
    'kunci_esri': 'peta_taktikal.kunci_esri',
    'kunci_thunderforest': 'peta_taktikal.kunci_thunderforest',
    'carto_aktif': 'peta_taktikal.carto_aktif',
}

OSM = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'
CARTO = OSM + ' &copy; <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>'
MAPTILER = ('&copy; <a href="https://www.maptiler.com/copyright/" target="_blank" rel="noopener">MapTiler</a> '
            + OSM)
THUNDERFOREST = ('&copy; <a href="https://www.thunderforest.com" target="_blank" rel="noopener">Thunderforest</a>, '
                 + OSM)
ESRI = 'Citra &copy; Esri, Maxar, Earthstar Geographics'


def _ubin(nama, url, attribution, max_zoom=19, **opsi):
    return {'nama': nama, 'url': url, 'opsi': dict(opsi, maxZoom=max_zoom, attribution=attribution)}


class Pengaturan(models.TransientModel):
    _name = 'taktikal.pengaturan'
    _description = 'Pengaturan Peta Taktikal'

    kunci_maptiler = fields.Char('Kunci API MapTiler')
    kunci_esri = fields.Char('Kunci API ArcGIS (Esri)')
    kunci_thunderforest = fields.Char('Kunci API Thunderforest')
    carto_aktif = fields.Boolean('Tampilkan peta CARTO')

    @api.model
    def _cek_admin(self):
        if not (self.env.su or self.env.user.has_group('peta_taktikal.group_admin')):
            raise AccessError('Pengaturan Peta Taktikal hanya untuk Administrator.')

    @api.model
    def _nilai(self):
        Param = self.env['ir.config_parameter'].sudo()
        nilai = {f: Param.get_param(p) or '' for f, p in PARAM.items()}
        # CARTO aktif bila belum pernah diatur
        nilai['carto_aktif'] = nilai['carto_aktif'] != '0'
        return nilai

    @api.model
    def default_get(self, fields_list):
        self._cek_admin()
        defaults = super().default_get(fields_list)
        defaults.update({k: v for k, v in self._nilai().items() if k in fields_list})
        return defaults

    def action_simpan(self):
        self._cek_admin()
        self.ensure_one()
        Param = self.env['ir.config_parameter'].sudo()
        for field, param in PARAM.items():
            if field == 'carto_aktif':
                Param.set_param(param, '1' if self.carto_aktif else '0')
            else:
                Param.set_param(param, (self[field] or '').strip() or False)
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'message': 'Pengaturan peta disimpan.', 'type': 'success',
                           'next': {'type': 'ir.actions.act_window_close'}}}

    @api.model
    def _daftar_peta_dasar(self):
        """Pilihan peta dasar untuk peta Leaflet: [{nama, url, opsi}]. Penyedia berkunci hanya muncul bila
        kuncinya diisi."""
        nilai = self._nilai()
        daftar = [_ubin('Jalan', 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', OSM)]
        if nilai['carto_aktif']:
            for nama, gaya in (('Terang', 'light_all'), ('Gelap', 'dark_all'), ('Voyager', 'rastertiles/voyager')):
                daftar.append(_ubin('CARTO ' + nama, 'https://{s}.basemaps.cartocdn.com/%s/{z}/{x}/{y}{r}.png' % gaya,
                                    CARTO, max_zoom=20, subdomains='abcd'))
        if nilai['kunci_esri']:
            # Layanan citra berkunci ArcGIS Location Platform
            daftar.append(_ubin('Satelit', 'https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/'
                                'MapServer/tile/{z}/{y}/{x}?token=' + nilai['kunci_esri'], ESRI))
        else:
            daftar.append(_ubin('Satelit', 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/'
                                'MapServer/tile/{z}/{y}/{x}', ESRI))
        daftar.append(_ubin('Topografi', 'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',
                            OSM + ', SRTM &copy; <a href="https://opentopomap.org" target="_blank" rel="noopener">'
                            'OpenTopoMap</a> (CC-BY-SA)', max_zoom=17))
        if nilai['kunci_maptiler']:
            kunci = '?key=' + nilai['kunci_maptiler']
            for nama, gaya, ext in (('Jalan', 'streets-v2', 'png'), ('Satelit', 'satellite', 'jpg'),
                                    ('Satelit + Label', 'hybrid', 'jpg'), ('Topografi', 'topo-v2', 'png')):
                daftar.append(_ubin('MapTiler ' + nama,
                                    'https://api.maptiler.com/maps/%s/256/{z}/{x}/{y}.%s%s' % (gaya, ext, kunci),
                                    MAPTILER, max_zoom=20))
        if nilai['kunci_thunderforest']:
            kunci = '?apikey=' + nilai['kunci_thunderforest']
            for nama, gaya in (('Transportasi', 'transport'), ('Luar Ruang', 'outdoors')):
                daftar.append(_ubin('Thunderforest ' + nama,
                                    'https://{s}.tile.thunderforest.com/%s/{z}/{x}/{y}.png%s' % (gaya, kunci),
                                    THUNDERFOREST, max_zoom=22))
        return daftar
