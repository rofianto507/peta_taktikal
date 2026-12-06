{
    'name': 'Peta Taktikal',
    'version': '19.0.1.0.0',
    'summary': 'Giat pengamanan, pos dengan radius check-in, dan kehadiran personel',
    'description': """
Peta Taktikal - perencanaan dan pemantauan giat pengamanan.

Admin satwil (Polda, Polres, Polsek) menyusun giat beserta pos, radius check-in, dan personel.
Di lapangan, petugas memilih giat aktif dan pos terdekat, lalu mencatat kehadiran anggota.

Tahap A: satwil, satker, master personel, peran, dan hak akses.
""",
    'category': 'Tools',
    'author': 'Cv Sel Studio',
    'website': 'https://selstudio.id',
    'depends': ['base', 'web', 'mail'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'security/rules.xml',
        'data/satwil_diy.xml',
        'data/wilayah_diy.xml',
        'data/satker.xml',
        'data/lokasi_kategori.xml',
        'data/sequence.xml',
        'views/wilayah_views.xml',
        'views/lokasi_views.xml',
        'views/satker_views.xml',
        'views/personel_views.xml',
        'views/res_users_views.xml',
        'views/laporan_giat.xml',
        'views/laporan_satwil.xml',
        'views/satwil_views.xml',
        'views/giat_views.xml',
        'views/dokumentasi_views.xml',
        'views/ponsel_templates.xml',
        'views/dashboard_views.xml',
        'views/pengaturan_views.xml',
        'views/menu.xml',
    ],
    # Leaflet tidak dimasukkan ke bundel; dimuat widget peta hanya bila belum tersedia
    'assets': {
        'web.assets_backend': [
            'peta_taktikal/static/src/peta_pos/peta_pos.css',
            'peta_taktikal/static/src/peta_pos/peta_pos.xml',
            'peta_taktikal/static/src/peta_pos/peta_pos.js',
            'peta_taktikal/static/src/dokumentasi/dokumentasi.css',
            'peta_taktikal/static/src/dokumentasi/putar_video.xml',
            'peta_taktikal/static/src/dokumentasi/putar_video.js',
            'peta_taktikal/static/src/peta_dasar.js',
            'peta_taktikal/static/src/peta_tema.css',
            'peta_taktikal/static/src/lokasi_lapisan.css',
            'peta_taktikal/static/src/lokasi_lapisan.js',
            'peta_taktikal/static/src/peta_wilayah/peta_wilayah.css',
            'peta_taktikal/static/src/peta_wilayah/peta_wilayah.xml',
            'peta_taktikal/static/src/peta_wilayah/peta_wilayah.js',
            'peta_taktikal/static/src/peta_giat/peta_giat.css',
            'peta_taktikal/static/src/peta_giat/peta_giat.xml',
            'peta_taktikal/static/src/peta_giat/peta_giat.js',
            'peta_taktikal/static/src/dashboard/dashboard.css',
            'peta_taktikal/static/src/dashboard/dashboard.xml',
            'peta_taktikal/static/src/dashboard/dashboard_grafik.js',
            'peta_taktikal/static/src/dashboard/dashboard.js',
        ],
        'web.report_assets_common': [
            'peta_taktikal/static/src/laporan/laporan.css',
        ],
    },
    'demo': [
        'demo/00_users.xml',
        'demo/01_personel.xml',
        'demo/02_cerita.xml',
        'demo/03_lokasi.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
