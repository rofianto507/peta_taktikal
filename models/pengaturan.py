"""Pengaturan Peta Taktikal: kunci API penyedia peta dasar.

Diisi di halaman Pengaturan Odoo (tab Peta Taktikal, hanya Administrator sistem) dan disimpan sebagai
parameter sistem. Kunci peta dasar memang terkirim ke browser karena ubin diminta langsung oleh browser;
batasi kunci per domain di situs penyedia.
"""
from odoo import api, fields, models

PARAM_MAPTILER = 'peta_taktikal.kunci_maptiler'
PARAM_ESRI = 'peta_taktikal.kunci_esri'
PARAM_THUNDERFOREST = 'peta_taktikal.kunci_thunderforest'
# '0' bila dimatikan; belum diatur berarti aktif
PARAM_CARTO = 'peta_taktikal.carto_aktif'

OSM = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'
CARTO = OSM + ' &copy; <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>'
MAPTILER = ('&copy; <a href="https://www.maptiler.com/copyright/" target="_blank" rel="noopener">MapTiler</a> '
            + OSM)
THUNDERFOREST = ('&copy; <a href="https://www.thunderforest.com" target="_blank" rel="noopener">Thunderforest</a>, '
                 + OSM)
ESRI = 'Citra &copy; Esri, Maxar, Earthstar Geographics'


def _ubin(nama, url, attribution, max_zoom=19, **opsi):
    return {'nama': nama, 'url': url, 'opsi': dict(opsi, maxZoom=max_zoom, attribution=attribution)}


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    taktikal_kunci_maptiler = fields.Char('Kunci API MapTiler', config_parameter=PARAM_MAPTILER)
    taktikal_kunci_esri = fields.Char('Kunci API ArcGIS', config_parameter=PARAM_ESRI)
    taktikal_kunci_thunderforest = fields.Char('Kunci API Thunderforest', config_parameter=PARAM_THUNDERFOREST)
    taktikal_carto_aktif = fields.Boolean('Peta CARTO')

    @api.model
    def get_values(self):
        res = super().get_values()
        res['taktikal_carto_aktif'] = self.env['ir.config_parameter'].sudo().get_param(PARAM_CARTO) != '0'
        return res

    def set_values(self):
        super().set_values()
        self.env['ir.config_parameter'].sudo().set_param(PARAM_CARTO, '1' if self.taktikal_carto_aktif else '0')


class PetaDasar(models.AbstractModel):
    _name = 'taktikal.pengaturan'
    _description = 'Peta Dasar Peta Taktikal'

    @api.model
    def _daftar_peta_dasar(self):
        """Pilihan peta dasar untuk peta Leaflet: [{nama, url, opsi}]. Penyedia berkunci hanya muncul bila
        kuncinya diisi."""
        Param = self.env['ir.config_parameter'].sudo()
        kunci_maptiler = (Param.get_param(PARAM_MAPTILER) or '').strip()
        kunci_esri = (Param.get_param(PARAM_ESRI) or '').strip()
        kunci_thunderforest = (Param.get_param(PARAM_THUNDERFOREST) or '').strip()

        daftar = [_ubin('Jalan', 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', OSM)]
        if Param.get_param(PARAM_CARTO) != '0':
            for nama, gaya in (('Terang', 'light_all'), ('Gelap', 'dark_all'), ('Voyager', 'rastertiles/voyager')):
                daftar.append(_ubin('CARTO ' + nama, 'https://{s}.basemaps.cartocdn.com/%s/{z}/{x}/{y}{r}.png' % gaya,
                                    CARTO, max_zoom=20, subdomains='abcd'))
        if kunci_esri:
            # Layanan citra berkunci ArcGIS Location Platform
            daftar.append(_ubin('Satelit', 'https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/'
                                'MapServer/tile/{z}/{y}/{x}?token=' + kunci_esri, ESRI))
        else:
            daftar.append(_ubin('Satelit', 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/'
                                'MapServer/tile/{z}/{y}/{x}', ESRI))
        daftar.append(_ubin('Topografi', 'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',
                            OSM + ', SRTM &copy; <a href="https://opentopomap.org" target="_blank" rel="noopener">'
                            'OpenTopoMap</a> (CC-BY-SA)', max_zoom=17))
        if kunci_maptiler:
            for nama, gaya, ext in (('Jalan', 'streets-v2', 'png'), ('Satelit', 'satellite', 'jpg'),
                                    ('Satelit + Label', 'hybrid', 'jpg'), ('Topografi', 'topo-v2', 'png')):
                daftar.append(_ubin('MapTiler ' + nama, 'https://api.maptiler.com/maps/%s/256/{z}/{x}/{y}.%s?key=%s'
                                    % (gaya, ext, kunci_maptiler), MAPTILER, max_zoom=20))
        if kunci_thunderforest:
            for nama, gaya in (('Transportasi', 'transport'), ('Luar Ruang', 'outdoors')):
                daftar.append(_ubin('Thunderforest ' + nama, 'https://{s}.tile.thunderforest.com/%s/{z}/{x}/{y}.png'
                                    '?apikey=%s' % (gaya, kunci_thunderforest), THUNDERFOREST, max_zoom=22))
        return daftar
