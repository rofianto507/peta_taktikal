/** @odoo-module **/
// Susunan opsi grafik dashboard (ECharts). Hanya mengolah angka kiriman server.
// Tooltip memakai renderMode "richText" (digambar di kanvas, bukan HTML) agar nama pos
// buatan pengguna tidak pernah dibaca sebagai markup.

export const WARNA_STATUS = { belum: "#868e96", sebagian: "#e8590c", lengkap: "#2b8a3e" };
export const LABEL_STATUS = { belum: "Belum check-in", sebagian: "Sebagian hadir", lengkap: "Lengkap" };

const BIRU = "#12355b";
const HIJAU = WARNA_STATUS.lengkap;
const ABU = "#ced4da";
const TEKS = "#52606d";
const GARIS_BANTU = "#e6ecf0";
// Kanvas tidak mengenal "inherit": huruf harus disebut langsung
const HURUF = "system-ui, -apple-system, 'Segoe UI', Roboto, Arial, sans-serif";
const POS_MAKS = 10;

const GERAK = {
    animationDuration: 800,
    animationEasing: "cubicOut",
    animationDurationUpdate: 500,
    animationEasingUpdate: "cubicInOut",
};

function dasar() {
    return {
        ...GERAK,
        textStyle: { fontFamily: HURUF, color: TEKS },
        tooltip: { trigger: "axis", renderMode: "richText", confine: true },
    };
}

function sumbuAngka() {
    return { type: "value", minInterval: 1, splitLine: { lineStyle: { color: GARIS_BANTU } } };
}

function sumbuNama(nama, lebar) {
    return {
        type: "category",
        data: nama,
        axisTick: { show: false },
        axisLine: { lineStyle: { color: "#cbd2d9" } },
        axisLabel: { color: TEKS, width: lebar, overflow: "truncate", hideOverlap: true },
    };
}

// Check-in dan personel hadir per jam atau per hari
function opsiTren(tren) {
    const batang = (nama, data, warna) => ({
        name: nama, type: "bar", data: data, barMaxWidth: 22,
        itemStyle: { color: warna, borderRadius: [3, 3, 0, 0] },
    });
    return {
        ...dasar(),
        grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
        legend: { top: 0, right: 0, icon: "roundRect", itemHeight: 8 },
        xAxis: sumbuNama(tren.label),
        yAxis: sumbuAngka(),
        series: [batang("Check-in", tren.checkin, BIRU), batang("Personel hadir", tren.hadir, HIJAU)],
    };
}

// Donat jumlah pos per status, dengan total di tengah
function opsiStatus(pos) {
    const jumlah = { belum: 0, sebagian: 0, lengkap: 0 };
    for (const p of pos) {
        jumlah[p.status] += 1;
    }
    const kunci = ["lengkap", "sebagian", "belum"];
    return {
        ...GERAK,
        textStyle: { fontFamily: HURUF, color: TEKS },
        tooltip: { trigger: "item", renderMode: "richText", confine: true, formatter: "{b}: {c} pos ({d}%)" },
        title: {
            text: String(pos.length), subtext: "pos", left: "29.5%", top: "38%", textAlign: "center",
            textStyle: { fontFamily: HURUF, fontSize: 36, fontWeight: 700, color: BIRU },
            subtextStyle: { fontFamily: HURUF, fontSize: 12, color: TEKS },
            itemGap: 2,
        },
        legend: {
            orient: "vertical", left: "60%", top: "center", icon: "circle",
            itemWidth: 10, itemHeight: 10, itemGap: 12, textStyle: { color: TEKS },
            formatter: (nama) => nama + "  " + jumlah[kunci.find((k) => LABEL_STATUS[k] === nama)],
        },
        series: [{
            name: "Status pos", type: "pie", radius: ["54%", "82%"], center: ["30%", "50%"],
            avoidLabelOverlap: false, label: { show: false }, labelLine: { show: false },
            itemStyle: { borderColor: "#fff", borderWidth: 2 },
            data: kunci.map((k) => ({ name: LABEL_STATUS[k], value: jumlah[k], itemStyle: { color: WARNA_STATUS[k] } })),
        }],
    };
}

// Pos dengan kehadiran terendah lebih dulu: yang paling perlu perhatian berada di atas
function posTerurut(pos) {
    const persen = (p) => (p.anggota ? p.hadir / p.anggota : 1);
    return [...pos].sort((a, b) => persen(a) - persen(b) || b.anggota - a.anggota).slice(0, POS_MAKS);
}

function opsiPerPos(pos) {
    const baris = posTerurut(pos);
    const batang = (nama, data, warna, ujung) => ({
        name: nama, type: "bar", stack: "jumlah", data: data, barMaxWidth: 16,
        itemStyle: { color: warna, borderRadius: ujung },
    });
    return {
        ...dasar(),
        tooltip: { ...dasar().tooltip, axisPointer: { type: "shadow" } },
        grid: { left: 8, right: 16, top: 30, bottom: 4, containLabel: true },
        legend: { top: 0, right: 0, icon: "roundRect", itemHeight: 8 },
        xAxis: sumbuAngka(),
        // Dibalik agar urutan pertama berada paling atas
        yAxis: { ...sumbuNama(baris.map((p) => p.nama), 140), inverse: true },
        series: [
            batang("Hadir", baris.map((p) => p.hadir), HIJAU, [0, 0, 0, 0]),
            batang("Belum hadir", baris.map((p) => p.anggota - p.hadir), ABU, [0, 4, 4, 0]),
        ],
    };
}

// Tiap grafik mendaftar di sini; komponen utama tidak perlu mengenali jenisnya
export const GRAFIK = [
    {
        kode: "tren", lebar: true,
        judul: (data) => (data.tren.satuan === "jam" ? "Check-in dan Kehadiran per Jam" : "Check-in dan Kehadiran per Hari"),
        opsi: (data) => opsiTren(data.tren),
        kosong: (data) => !data.tren.checkin.some(Boolean) && !data.tren.hadir.some(Boolean),
    },
    {
        kode: "status", judul: () => "Status Pos",
        opsi: (data) => opsiStatus(data.pos),
        kosong: (data) => !data.pos.length,
    },
    {
        kode: "per_pos",
        judul: (data) => (data.pos.length > POS_MAKS
            ? "Kehadiran per Pos (" + POS_MAKS + " terendah)" : "Kehadiran per Pos"),
        opsi: (data) => opsiPerPos(data.pos),
        kosong: (data) => !data.pos.length,
    },
];
