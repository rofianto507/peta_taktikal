"""Data dashboard pemantauan. Semua angka dihitung di server dengan hak akun sendiri, sehingga cakupan
satwil (akun beserta jajarannya) mengikuti record rule yang sama dengan backend."""
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import AccessError

from .giat import BUKA_SEBELUM

ZONA = pytz.timezone('Asia/Jakarta')
PERIODE = {'berlangsung': 'Sedang berlangsung', 'hari_ini': 'Hari ini', '7_hari': '7 hari', '30_hari': '30 hari'}
PERAN_DASHBOARD = ('group_pimpinan', 'group_admin_satwil', 'group_admin')


def utc(nilai):
    return fields.Datetime.to_string(nilai) if nilai else ''


def persen(hadir, total):
    return round(100.0 * hadir / total, 1) if total else 0.0


class Dashboard(models.AbstractModel):
    _name = 'taktikal.dashboard'
    _description = 'Dashboard Peta Taktikal'

    @api.model
    def _cek_akses(self):
        user = self.env.user
        if self.env.su or not any(user.has_group('peta_taktikal.%s' % peran) for peran in PERAN_DASHBOARD):
            raise AccessError('Dashboard hanya untuk Pimpinan, Admin Satwil, dan Administrator.')
        return user

    @api.model
    def _satwil_cakupan(self):
        user = self._cek_akses()
        Satwil = self.env['taktikal.satwil']
        if user.taktikal_satwil_id:
            return Satwil.search([('id', 'child_of', user.taktikal_satwil_id.id)])
        if user.has_group('peta_taktikal.group_admin'):
            return Satwil.search([])
        return Satwil

    @api.model
    def _label_cakupan(self, cakupan):
        """Nama cakupan akun untuk pilihan satwil teratas, mis. "Polresta Sleman dan jajaran"."""
        satwil = self.env.user.taktikal_satwil_id
        if not satwil:
            return 'Semua satwil' if cakupan else 'Tanpa satwil'
        return '%s dan jajaran' % satwil.name if len(cakupan) > 1 else satwil.name

    @api.model
    def pilihan(self):
        cakupan = self._satwil_cakupan()
        # Satwil akun sendiri sudah diwakili pilihan teratas (seluruh cakupan), jadi tidak diulang
        bawahan = cakupan - self.env.user.taktikal_satwil_id
        return {
            'periode': [[k, v] for k, v in PERIODE.items()],
            'cakupan': self._label_cakupan(cakupan),
            'satwil': [{'id': s.id, 'nama': s.complete_name, 'tingkat': s.tingkat} for s in bawahan],
        }

    @api.model
    def _domain_periode(self, periode, now=None):
        now = now or fields.Datetime.now()
        if periode == 'berlangsung':
            # Termasuk giat yang jendela check-in-nya sudah dibuka
            return [('waktu_mulai', '<=', now + BUKA_SEBELUM), ('waktu_selesai', '>=', now)]
        hari = {'hari_ini': 1, '7_hari': 7, '30_hari': 30}.get(periode)
        if not hari:
            raise AccessError('Periode tidak dikenal.')
        hari_ini = pytz.utc.localize(now).astimezone(ZONA).date()
        awal = ZONA.localize(datetime.combine(hari_ini - timedelta(days=hari - 1), time.min))
        akhir = ZONA.localize(datetime.combine(hari_ini + timedelta(days=1), time.min))
        # Giat yang jadwalnya beririsan dengan rentang hari (WIB)
        return [('waktu_mulai', '<', akhir.astimezone(pytz.utc).replace(tzinfo=None)),
                ('waktu_selesai', '>=', awal.astimezone(pytz.utc).replace(tzinfo=None))]

    @api.model
    def data(self, periode='berlangsung', satwil_id=False, giat_id=False):
        cakupan = self._satwil_cakupan()
        domain = [('state', '=', 'siap'), ('active', '=', True)] + self._domain_periode(periode)
        if satwil_id:
            if int(satwil_id) not in cakupan.ids:
                raise AccessError('Satwil di luar cakupan akun.')
            domain.append(('satwil_id', 'child_of', int(satwil_id)))
        semua_giat = self.env['taktikal.giat'].search(domain, order='waktu_mulai, id')
        giat = semua_giat.filtered(lambda g: g.id == int(giat_id)) if giat_id else semua_giat

        pos = giat.pos_ids
        terakhir = dict(self.env['taktikal.checkin']._read_group(
            [('pos_id', 'in', pos.ids)], ['pos_id'], ['waktu:max']))
        data_pos = []
        for p in pos:
            anggota = p.anggota_ids
            hadir = anggota.filtered('hadir')
            waktu = terakhir.get(p)
            if not waktu:
                status = 'belum'
            elif anggota and len(hadir) == len(anggota):
                status = 'lengkap'
            else:
                status = 'sebagian'
            data_pos.append({
                'id': p.id, 'nama': p.name, 'giat_id': p.giat_id.id, 'giat': p.giat_id.name,
                'latitude': p.latitude, 'longitude': p.longitude, 'radius_m': p.radius_m,
                'anggota': len(anggota), 'hadir': len(hadir), 'status': status,
                'checkin_terakhir': utc(waktu),
                # Anggota pos ini memang boleh dilihat akun; personel BKO dari satwil lain dibaca dengan
                # sudo hanya untuk nama dan NRP-nya
                'belum_hadir': [{'nama': ' '.join(filter(None, [a.personel_id.pangkat, a.personel_id.name])),
                                 'nrp': a.personel_id.nrp} for a in (anggota - hadir).sudo()],
            })

        rekap = {}
        for g in giat:
            baris = rekap.setdefault(g.satwil_id, {'giat': 0, 'pos': 0, 'personel': 0, 'hadir': 0})
            baris['giat'] += 1
            baris['pos'] += g.jumlah_pos
            baris['personel'] += g.jumlah_personel
            baris['hadir'] += g.jumlah_hadir
        tahap = dict(giat._fields['tahap']._description_selection(self.env))
        personel = sum(g.jumlah_personel for g in giat)
        hadir = sum(g.jumlah_hadir for g in giat)
        return {
            'waktu_server': utc(fields.Datetime.now()),
            'kartu': {'giat': len(giat), 'pos': len(pos), 'personel': personel, 'hadir': hadir,
                      'persen': persen(hadir, personel)},
            'pilihan_giat': [{'id': g.id, 'nama': '%s · %s' % (g.code, g.name)} for g in semua_giat],
            'pos': data_pos,
            'rekap': sorted(({'satwil_id': s.id, 'satwil': s.complete_name, **b,
                              'persen': persen(b['hadir'], b['personel'])} for s, b in rekap.items()),
                            key=lambda b: b['satwil']),
            'giat': [{'id': g.id, 'kode': g.code, 'nama': g.name, 'satwil': g.satwil_id.name,
                      'tahap': tahap.get(g.tahap, ''), 'mulai': utc(g.waktu_mulai), 'selesai': utc(g.waktu_selesai),
                      'pos': g.jumlah_pos, 'personel': g.jumlah_personel, 'hadir': g.jumlah_hadir,
                      'persen': persen(g.jumlah_hadir, g.jumlah_personel)} for g in giat],
        }
