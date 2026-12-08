# -*- coding: utf-8 -*-
"""
SISTEM PEMANTAUAN & VISUALISASI HAFALAN TAHFIDZ SANTRI  (versi NiceGUI)
Mukhamad Badrus Sholeh - Kelas A - UAS Pemrograman Komputer

Jalankan:
    pip install nicegui matplotlib numpy scipy
    python app.py
Lalu buka http://localhost:8080
"""
import csv
import io
import os
import sqlite3
import tempfile
from datetime import date, timedelta

from nicegui import ui

NAMA_DB = 'db_tahfidz_lengkap.db'
HALAMAN_PER_JUZ = 20.0


# ======================================================================
# DATABASE
# ======================================================================
def koneksi():
    conn = sqlite3.connect(NAMA_DB, timeout=30.0)
    conn.execute('PRAGMA journal_mode=WAL;')
    conn.execute('PRAGMA busy_timeout = 30000;')
    return conn


def inisialisasi_db():
    conn = koneksi()
    try:
        with conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS santri (
                kode TEXT PRIMARY KEY, nama TEXT, juz_awal REAL)''')
            conn.execute('''CREATE TABLE IF NOT EXISTS setoran (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tanggal TEXT, kode_santri TEXT, juz_ke INTEGER, halaman INTEGER)''')
    finally:
        conn.close()


def query(sql, params=()):
    conn = koneksi()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def jalankan(sql, params=()):
    conn = koneksi()
    try:
        with conn:
            conn.execute(sql, params)
    finally:
        conn.close()


# ======================================================================
# LOGIKA DATA
# ======================================================================
def data_rekap():
    rows = query('''
        SELECT s.kode, s.nama, s.juz_awal, COALESCE(SUM(st.halaman), 0)
        FROM santri s LEFT JOIN setoran st ON s.kode = st.kode_santri
        GROUP BY s.kode, s.nama, s.juz_awal ORDER BY s.kode''')
    return [{
        'kode': k, 'nama': n, 'juz_awal': ja, 'halaman': h,
        'total_juz': round(ja + h / HALAMAN_PER_JUZ, 2),
    } for k, n, ja, h in rows]


def filter_periode(mode):
    """Mengembalikan (judul, klausa WHERE, parameter)."""
    hari_ini = date.today()
    if mode == 'hari':
        return f'Hari Ini ({hari_ini.isoformat()})', 'WHERE st.tanggal = ?', (hari_ini.isoformat(),)
    if mode == 'minggu':
        awal = (hari_ini - timedelta(days=6)).isoformat()
        return f'Minggu Ini ({awal} s.d. {hari_ini.isoformat()})', 'WHERE st.tanggal >= ?', (awal,)
    if mode == 'bulan':
        bulan = hari_ini.strftime('%Y-%m')
        return f'Bulan Ini ({bulan})', 'WHERE st.tanggal LIKE ?', (f'{bulan}%',)
    return 'Semua Riwayat', '', ()


def data_setoran(mode):
    judul, where, params = filter_periode(mode)
    rows = query(f'''
        SELECT st.id, st.tanggal, s.kode, s.nama, st.juz_ke, st.halaman
        FROM setoran st JOIN santri s ON st.kode_santri = s.kode
        {where} ORDER BY st.tanggal DESC, st.id DESC''', params)
    return judul, [{
        'id': r[0], 'tanggal': r[1], 'kode': r[2], 'nama': r[3],
        'juz_ke': r[4], 'halaman': r[5],
    } for r in rows]


def data_grafik(mode):
    """Mengembalikan dict: labels, values, judul, xlabel, ylabel, file."""
    hari_ini = date.today()
    if mode == 'juz':
        rek = data_rekap()
        return dict(labels=[f"{r['kode']} - {r['nama'].split()[0]}" for r in rek],
                    values=[r['total_juz'] for r in rek],
                    judul='Perolehan Total Juz per Santri', xlabel='Santri',
                    ylabel='Total Perolehan (Juz)', file='grafik_perolehan_juz', warna='#2563EB')
    if mode == 'hari':
        tgl = hari_ini.isoformat()
        rows = query('''SELECT s.kode, s.nama, SUM(st.halaman) FROM setoran st
                        JOIN santri s ON st.kode_santri = s.kode WHERE st.tanggal = ?
                        GROUP BY s.kode, s.nama ORDER BY s.kode''', (tgl,))
        return dict(labels=[f'{r[0]} - {r[1].split()[0]}' for r in rows],
                    values=[r[2] for r in rows],
                    judul=f'Setoran Hari Ini ({tgl})', xlabel='Santri yang Setor',
                    ylabel='Jumlah Halaman', file=f'grafik_hari_ini_{tgl}', warna='#059669')
    if mode == 'minggu':
        awal = (hari_ini - timedelta(days=6)).isoformat()
        rows = query('''SELECT tanggal, SUM(halaman) FROM setoran WHERE tanggal >= ?
                        GROUP BY tanggal ORDER BY tanggal''', (awal,))
        return dict(labels=[r[0][5:] for r in rows], values=[r[1] for r in rows],
                    judul=f'Tren Setoran Minggu Ini ({awal} s.d. {hari_ini.isoformat()})',
                    xlabel='Tanggal', ylabel='Total Halaman',
                    file=f'grafik_minggu_ini_{hari_ini.isoformat()}', warna='#D97706')
    if mode == 'bulan':
        bulan = hari_ini.strftime('%Y-%m')
        rows = query('''SELECT tanggal, SUM(halaman) FROM setoran WHERE tanggal LIKE ?
                        GROUP BY tanggal ORDER BY tanggal''', (f'{bulan}%',))
        return dict(labels=[r[0][5:] for r in rows], values=[r[1] for r in rows],
                    judul=f'Tren Setoran Bulan Ini ({bulan})', xlabel='Tanggal',
                    ylabel='Total Halaman', file=f'grafik_bulan_ini_{bulan}', warna='#0D9488')
    rows = query('''SELECT tanggal, SUM(halaman) FROM setoran
                    GROUP BY tanggal ORDER BY tanggal''')
    return dict(labels=[r[0][5:] for r in rows], values=[r[1] for r in rows],
                judul='Tren Keseluruhan Riwayat Setoran Harian', xlabel='Tanggal',
                ylabel='Total Halaman', file='grafik_semua_riwayat', warna='#7C3AED')


def simpan_grafik_file(d):
    """Render grafik dengan matplotlib (cubic spline) -> PNG & PDF. Mengembalikan (png, pdf)."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    from scipy.interpolate import make_interp_spline

    x = np.arange(len(d['values']))
    y = np.array(d['values'], dtype=float)
    warna = d['warna']

    fig, ax = plt.subplots(figsize=(12, 4.8), dpi=150)
    ax.set_facecolor('#F8FAFC')
    if len(x) >= 4:
        xh = np.linspace(x.min(), x.max(), 300)
        yh = make_interp_spline(x, y, k=3)(xh)
    elif len(x) >= 2:
        xh = np.linspace(x.min(), x.max(), 200)
        yh = make_interp_spline(x, y, k=len(x) - 1)(xh)
    else:
        xh, yh = x, y
    ax.plot(xh, yh, color=warna, linewidth=2.6, label='Tren Melengkung')
    ax.fill_between(xh, yh, color=warna, alpha=0.12)
    ax.scatter(x, y, color=warna, edgecolor='white', linewidth=1.5, s=55, zorder=5, label='Data Aktual')
    for i, v in enumerate(y):
        ax.annotate(f'{v:g}', (x[i], y[i]), textcoords='offset points', xytext=(0, 9),
                    ha='center', fontsize=8.5, fontweight='bold', color='#1E293B')
    ax.set_title(d['judul'], fontsize=13, fontweight='bold', pad=14)
    ax.set_xlabel(d['xlabel']); ax.set_ylabel(d['ylabel'])
    ax.set_xticks(x); ax.set_xticklabels(d['labels'], rotation=40, ha='right', fontsize=9)
    ax.set_ylim(0, max(y) * 1.22 if max(y) > 0 else 10)
    ax.set_xlim(-0.4, len(x) - 0.6)
    ax.grid(axis='y', linestyle='--', alpha=0.45)
    ax.spines['top'].set_visible(False); ax.spines['right'].set_visible(False)
    ax.legend(loc='upper left')
    fig.tight_layout()

    folder = tempfile.mkdtemp()
    png = os.path.join(folder, d['file'] + '.png')
    pdf = os.path.join(folder, d['file'] + '.pdf')
    fig.savefig(png, dpi=300, bbox_inches='tight', facecolor='white')
    fig.savefig(pdf, bbox_inches='tight', facecolor='white')
    plt.close(fig)
    return png, pdf


async def baca_upload(e):
    """Membaca isi file upload (kompatibel NiceGUI 2.x dan 3.x)."""
    if hasattr(e, 'file'):
        raw = await e.file.read()
    else:
        raw = e.content.read()
    return raw.decode('utf-8-sig')


def baca_csv(teks):
    pemisah = ';' if ';' in teks.splitlines()[0] else ','
    return list(csv.DictReader(io.StringIO(teks), delimiter=pemisah))


# ======================================================================
# TAMPILAN
# ======================================================================
inisialisasi_db()

FONT_HTML = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
             '<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800'
             '&display=swap" rel="stylesheet">')

TEMA_CSS = '''
body {
  font-family: 'Plus Jakarta Sans', 'Inter', system-ui, sans-serif;
  background: linear-gradient(160deg, #F1F5FF 0%, #DDE7FB 55%, #E8EEFD 100%) fixed;
}
body.body--dark {
  background: linear-gradient(160deg, #0B1226 0%, #141B3A 55%, #0F1730 100%) fixed;
}

/* lingkaran dekoratif di latar */
.deco { position: fixed; border-radius: 50%; pointer-events: none; z-index: 0;
  background: linear-gradient(145deg, rgba(147,176,255,.55), rgba(255,255,255,.2));
  box-shadow: inset 0 0 0 10px rgba(255,255,255,.35), 0 20px 60px rgba(80,110,220,.15); }
.deco-1 { width: 360px; height: 360px; top: -170px; left: -150px; }
.deco-2 { width: 220px; height: 220px; top: 22%; right: -110px; }
.deco-3 { width: 420px; height: 420px; bottom: -230px; right: -140px; }
body.body--dark .deco {
  background: linear-gradient(145deg, rgba(79,104,214,.35), rgba(30,41,90,.1));
  box-shadow: inset 0 0 0 10px rgba(255,255,255,.04), 0 20px 60px rgba(0,0,0,.25); }

/* kartu kaca */
.q-card {
  background: rgba(255,255,255,.62) !important;
  backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px);
  border: 1px solid rgba(255,255,255,.9);
  border-radius: 28px !important;
  box-shadow: 0 14px 40px rgba(88,116,210,.16), inset 0 1px 0 rgba(255,255,255,.95) !important;
  padding: 22px;
}
body.body--dark .q-card {
  background: rgba(26,35,72,.55) !important;
  border-color: rgba(255,255,255,.07);
  box-shadow: 0 14px 40px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.06) !important;
}

/* teks */
.neu-title { color: #0F172A; letter-spacing: -.02em; }
body.body--dark .neu-title { color: #F1F5F9; }
.neu-sub { color: #64748B; font-size: .7rem; font-weight: 600; letter-spacing: .12em; text-transform: uppercase; }
body.body--dark .neu-sub { color: #94A3B8; }

/* logo, ikon, tombol tema */
.neu-logo { width: 64px; height: 64px; border-radius: 22px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: linear-gradient(145deg, #3B82F6, #4338CA);
  box-shadow: 0 12px 28px rgba(67,56,202,.35), inset 0 2px 0 rgba(255,255,255,.35); }
.neu-icon { width: 52px; height: 52px; border-radius: 18px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  box-shadow: 0 10px 22px rgba(67,56,202,.28), inset 0 2px 0 rgba(255,255,255,.35); }
.neu-toggle { width: 48px; height: 48px; flex-shrink: 0;
  background: rgba(255,255,255,.75) !important; border: 1px solid #fff;
  border-radius: 16px !important; color: #1E1B4B !important;
  box-shadow: 0 8px 20px rgba(88,116,210,.22); }
body.body--dark .neu-toggle { background: rgba(255,255,255,.08) !important;
  border-color: rgba(255,255,255,.1); color: #E2E8F0 !important; }

/* tab berbentuk pil */
.q-tabs { background: rgba(255,255,255,.6); border: 1px solid rgba(255,255,255,.9);
  border-radius: 999px; padding: 6px;
  box-shadow: 0 10px 30px rgba(88,116,210,.14), inset 0 1px 0 #fff; }
body.body--dark .q-tabs { background: rgba(26,35,72,.55); border-color: rgba(255,255,255,.07); }
.q-tab { border-radius: 999px; min-height: 44px; padding: 0 22px; font-weight: 700; color: #64748B; }
.q-tab.q-tab--active { color: #fff !important;
  background: linear-gradient(135deg, #3B82F6, #4338CA);
  box-shadow: 0 8px 20px rgba(67,56,202,.35); }
.q-tab__indicator { display: none !important; }
.q-tab-panels { background: transparent !important; }
.q-tab-panel { display: flex; flex-direction: column; gap: 20px; padding: 20px 0 0 0 !important; }

/* input timbul-cekung */
.q-field--outlined .q-field__control { border-radius: 18px !important; background: rgba(238,243,255,.9); }
.q-field--outlined .q-field__control:before { border: 1px solid rgba(255,255,255,.95);
  border-radius: 18px; box-shadow: inset 0 2px 6px rgba(88,116,210,.18); }
.q-field--outlined .q-field__control:after { border-radius: 18px; }
.q-field--outlined:hover .q-field__control:before { border-color: rgba(37,99,235,.45); }
body.body--dark .q-field--outlined .q-field__control { background: rgba(255,255,255,.06); }
body.body--dark .q-field--outlined .q-field__control:before { border-color: rgba(255,255,255,.1);
  box-shadow: inset 0 2px 6px rgba(0,0,0,.35); }

/* tombol */
.q-btn { text-transform: none; font-weight: 700; letter-spacing: .01em; }
.q-btn.bg-primary { background: linear-gradient(135deg, #3B82F6 0%, #4338CA 100%) !important;
  border-radius: 999px; padding: 8px 22px; box-shadow: 0 10px 24px rgba(67,56,202,.38) !important; }
.q-btn--unelevated.bg-negative { border-radius: 999px; box-shadow: 0 10px 24px rgba(220,38,38,.3) !important; }
.q-btn--outline { border-radius: 999px; background: rgba(255,255,255,.55); }
body.body--dark .q-btn--outline { background: rgba(255,255,255,.05); }
.q-btn--flat.q-btn--rectangle { border-radius: 999px; }
.q-btn-toggle { border-radius: 999px; padding: 4px; background: rgba(255,255,255,.6);
  box-shadow: inset 0 2px 6px rgba(88,116,210,.15); }
.q-btn-toggle .q-btn { border-radius: 999px; box-shadow: none !important; padding: 6px 18px; }
.q-btn-toggle .q-btn.bg-primary { box-shadow: 0 8px 18px rgba(67,56,202,.35) !important; }
body.body--dark .q-btn-toggle { background: rgba(255,255,255,.06); }
body.body--dark .q-btn-toggle .q-btn.bg-white { background: transparent !important; color: #CBD5E1 !important; }

/* tabel */
.q-table__container { background: transparent !important; box-shadow: none !important; }
.q-table thead tr th { background: transparent !important; font-size: .68rem; font-weight: 700;
  letter-spacing: .12em; text-transform: uppercase; color: #64748B; }
.q-table tbody td { border-color: rgba(148,163,184,.25); }
.q-table tbody tr:hover td { background: rgba(99,131,255,.08); }
.q-table__bottom { border-top: none; }
.q-linear-progress { border-radius: 999px; }
.q-badge { border-radius: 999px; padding: 5px 10px; font-weight: 700; }

/* upload, menu, dialog */
.q-uploader { width: 100%; max-width: 100%; border-radius: 22px; border: 1px solid #fff;
  background: rgba(255,255,255,.55); box-shadow: 0 10px 28px rgba(88,116,210,.14); }
body.body--dark .q-uploader { background: rgba(26,35,72,.55); border-color: rgba(255,255,255,.07); }
.q-uploader__header { background: linear-gradient(135deg, #3B82F6, #4338CA) !important; }
.q-menu { border-radius: 20px !important; }
.q-dialog__backdrop { backdrop-filter: blur(6px); }
.q-notification { border-radius: 18px; }
'''

MODE_SETORAN = {'hari': 'Hari Ini', 'minggu': 'Minggu Ini', 'bulan': 'Bulan Ini', 'semua': 'Semua'}
MODE_GRAFIK = {
    'juz': '1. Perolehan Total Juz per Santri',
    'hari': '2. Setoran Hari Ini (per Santri)',
    'minggu': '3. Tren Setoran Minggu Ini',
    'bulan': '4. Tren Setoran Bulan Ini',
    'semua': '5. Tren Semua Riwayat',
}
state = {'mode_setoran': 'hari', 'mode_grafik': 'juz'}


WARNA_STAT = {
    'teal': ('#22D3EE', '#2563EB'),
    'blue': ('#3B82F6', '#4338CA'),
    'amber': ('#60A5FA', '#7C3AED'),
    'purple': ('#818CF8', '#6D28D9'),
}


def kartu_stat(ikon, judul, nilai, warna):
    dari, ke = WARNA_STAT.get(warna, ('#60A5FA', '#4338CA'))
    with ui.card().classes('flex-1 min-w-[200px]'):
        with ui.row().classes('items-center gap-4 no-wrap'):
            with ui.element('div').classes('neu-icon').style(
                    f'background: linear-gradient(135deg, {dari}, {ke});'):
                ui.icon(ikon, size='26px').classes('text-white')
            with ui.column().classes('gap-1'):
                ui.label(judul).classes('neu-sub')
                ui.label(str(nilai)).classes('text-3xl font-extrabold neu-title')


@ui.refreshable
def panel_dashboard():
    rek = data_rekap()
    total_setoran = query('SELECT COUNT(*) FROM setoran')[0][0]
    hari = date.today().isoformat()
    hal_hari = query('SELECT COALESCE(SUM(halaman),0) FROM setoran WHERE tanggal=?', (hari,))[0][0]
    santri_hari = query('SELECT COUNT(DISTINCT kode_santri) FROM setoran WHERE tanggal=?', (hari,))[0][0]

    with ui.row().classes('w-full gap-4 items-stretch'):
        kartu_stat('groups', 'Total Santri', len(rek), 'teal')
        kartu_stat('menu_book', 'Total Setoran', total_setoran, 'blue')
        kartu_stat('today', 'Halaman Hari Ini', hal_hari, 'amber')
        kartu_stat('how_to_reg', 'Santri Setor Hari Ini', santri_hari, 'purple')

    with ui.card().classes('w-full rounded-2xl shadow-sm'):
        ui.label('Rekap Perolehan Hafalan Santri').classes('text-lg font-semibold')
        if not rek:
            ui.label('Belum ada data santri. Tambahkan di tab Santri.').classes('text-gray-500')
            return
        kolom = [
            {'name': 'kode', 'label': 'Kode', 'field': 'kode', 'align': 'left', 'sortable': True},
            {'name': 'nama', 'label': 'Nama', 'field': 'nama', 'align': 'left', 'sortable': True},
            {'name': 'juz_awal', 'label': 'Juz Awal', 'field': 'juz_awal', 'sortable': True},
            {'name': 'halaman', 'label': 'Setoran (Hal)', 'field': 'halaman', 'sortable': True},
            {'name': 'total_juz', 'label': 'Total Juz', 'field': 'total_juz', 'sortable': True},
            {'name': 'progres', 'label': 'Progres (30 Juz)', 'field': 'total_juz', 'align': 'left'},
        ]
        t = ui.table(columns=kolom, rows=rek, row_key='kode',
                     pagination={'rowsPerPage': 10}).classes('w-full')
        t.add_slot('body-cell-progres', '''
            <q-td :props="props">
              <q-linear-progress rounded size="12px" color="primary"
                :value="Math.min(props.row.total_juz / 30, 1)" />
            </q-td>''')
        t.add_slot('body-cell-total_juz', '''
            <q-td :props="props"><q-badge color="primary" :label="props.row.total_juz + ' Juz'" /></q-td>''')


@ui.refreshable
def panel_santri():
    with ui.card().classes('w-full rounded-2xl shadow-sm'):
        ui.label('Tambah Santri (Manual)').classes('text-lg font-semibold')
        with ui.row().classes('w-full items-end gap-3'):
            kode = ui.input('Kode (mis. S01)').props('outlined dense')
            nama = ui.input('Nama Santri').props('outlined dense').classes('min-w-[260px]')
            juz = ui.number('Hafalan Awal (Juz)', value=0, min=0, max=30, step=0.5).props('outlined dense')

            def simpan():
                if not kode.value or not nama.value:
                    ui.notify('Kode dan nama wajib diisi', type='warning'); return
                try:
                    jalankan('INSERT INTO santri VALUES (?, ?, ?)',
                             (kode.value.strip(), nama.value.strip(), float(juz.value or 0)))
                except sqlite3.IntegrityError:
                    ui.notify(f'Kode {kode.value} sudah dipakai', type='negative'); return
                ui.notify('Santri berhasil ditambahkan', type='positive')
                refresh_semua()

            ui.button('Simpan', icon='save', on_click=simpan).props('color=primary unelevated')

    with ui.card().classes('w-full rounded-2xl shadow-sm'):
        ui.label('Impor dari CSV (kode,nama,juz_awal)').classes('text-lg font-semibold')

        async def impor(e):
            try:
                baris = baca_csv(await baca_upload(e))
                data = [(r['kode'].strip(), r['nama'].strip(), float(r['juz_awal'])) for r in baris]
                conn = koneksi()
                try:
                    with conn:
                        conn.executemany('INSERT OR IGNORE INTO santri VALUES (?, ?, ?)', data)
                finally:
                    conn.close()
                ui.notify(f'Berhasil memproses {len(data)} baris santri', type='positive')
                refresh_semua()
            except KeyError:
                ui.notify('Header CSV harus: kode,nama,juz_awal', type='negative')
            except Exception as ex:
                ui.notify(f'Gagal impor: {ex}', type='negative')

        ui.upload(label='Pilih / seret data_santri.csv', on_upload=impor, auto_upload=True) \
            .props('accept=.csv flat bordered').classes('w-full')

    with ui.card().classes('w-full rounded-2xl shadow-sm'):
        ui.label('Daftar Santri').classes('text-lg font-semibold')
        rek = data_rekap()
        kolom = [
            {'name': 'kode', 'label': 'Kode', 'field': 'kode', 'align': 'left', 'sortable': True},
            {'name': 'nama', 'label': 'Nama', 'field': 'nama', 'align': 'left', 'sortable': True},
            {'name': 'juz_awal', 'label': 'Juz Awal', 'field': 'juz_awal'},
            {'name': 'total_juz', 'label': 'Total Juz', 'field': 'total_juz', 'sortable': True},
        ]
        ui.table(columns=kolom, rows=rek, row_key='kode',
                 pagination={'rowsPerPage': 10}).classes('w-full')


@ui.refreshable
def panel_setoran():
    santri = query('SELECT kode, nama FROM santri ORDER BY kode')
    opsi = {k: f'{k} - {n}' for k, n in santri}

    with ui.card().classes('w-full rounded-2xl shadow-sm'):
        ui.label('Catat Setoran Baru').classes('text-lg font-semibold')
        with ui.row().classes('w-full items-end gap-3'):
            pilih = ui.select(opsi, label='Santri', with_input=True).props('outlined dense') \
                .classes('min-w-[260px]')
            tgl = ui.input('Tanggal', value=date.today().isoformat()).props('outlined dense type=date')
            juz = ui.number('Juz ke-', value=1, min=1, max=30, precision=0).props('outlined dense')
            hal = ui.number('Jumlah Halaman', value=1, min=1, precision=0).props('outlined dense')

            def simpan():
                if not pilih.value:
                    ui.notify('Pilih santri terlebih dahulu', type='warning'); return
                jalankan('INSERT INTO setoran (tanggal, kode_santri, juz_ke, halaman) VALUES (?,?,?,?)',
                         (tgl.value, pilih.value, int(juz.value), int(hal.value)))
                ui.notify('Setoran berhasil dicatat', type='positive')
                refresh_semua()

            ui.button('Simpan', icon='add', on_click=simpan).props('color=primary unelevated')

    with ui.card().classes('w-full rounded-2xl shadow-sm'):
        ui.label('Impor dari CSV (tanggal,kode_santri,juz_ke,halaman)').classes('text-lg font-semibold')

        async def impor(e):
            try:
                baris = baca_csv(await baca_upload(e))
                valid = {r[0] for r in query('SELECT kode FROM santri')}
                masuk, lewat = [], 0
                for r in baris:
                    k = r['kode_santri'].strip()
                    if k in valid:
                        masuk.append((r['tanggal'].strip(), k, int(r['juz_ke']), int(r['halaman'])))
                    else:
                        lewat += 1
                conn = koneksi()
                try:
                    with conn:
                        conn.executemany('INSERT INTO setoran (tanggal, kode_santri, juz_ke, halaman) '
                                         'VALUES (?,?,?,?)', masuk)
                finally:
                    conn.close()
                ui.notify(f'{len(masuk)} setoran masuk, {lewat} dilewati', type='positive')
                refresh_semua()
            except KeyError:
                ui.notify('Header CSV harus: tanggal,kode_santri,juz_ke,halaman', type='negative')
            except Exception as ex:
                ui.notify(f'Gagal impor: {ex}', type='negative')

        ui.upload(label='Pilih / seret data_setoran.csv', on_upload=impor, auto_upload=True) \
            .props('accept=.csv flat bordered').classes('w-full')

    judul, rows = data_setoran(state['mode_setoran'])
    with ui.card().classes('w-full rounded-2xl shadow-sm'):
        with ui.row().classes('w-full items-center justify-between'):
            ui.label(f'Riwayat Setoran - {judul}').classes('text-lg font-semibold')

            def ganti(e):
                state['mode_setoran'] = e.value
                panel_setoran.refresh()

            ui.toggle(MODE_SETORAN, value=state['mode_setoran'], on_change=ganti).props('unelevated no-caps toggle-color=primary color=white text-color=primary toggle-text-color=white')

        kolom = [
            {'name': 'id', 'label': 'ID', 'field': 'id', 'sortable': True},
            {'name': 'tanggal', 'label': 'Tanggal', 'field': 'tanggal', 'sortable': True, 'align': 'left'},
            {'name': 'kode', 'label': 'Kode', 'field': 'kode', 'align': 'left'},
            {'name': 'nama', 'label': 'Nama', 'field': 'nama', 'align': 'left', 'sortable': True},
            {'name': 'juz_ke', 'label': 'Juz', 'field': 'juz_ke'},
            {'name': 'halaman', 'label': 'Halaman', 'field': 'halaman', 'sortable': True},
            {'name': 'aksi', 'label': 'Aksi', 'field': 'id'},
        ]
        t = ui.table(columns=kolom, rows=rows, row_key='id',
                     pagination={'rowsPerPage': 10}).classes('w-full')
        t.add_slot('body-cell-aksi', '''
            <q-td :props="props">
              <q-btn flat dense round icon="edit" color="primary"
                     @click="() => $parent.$emit('edit', props.row)" />
              <q-btn flat dense round icon="delete" color="negative"
                     @click="() => $parent.$emit('hapus', props.row)" />
            </q-td>''')
        t.on('edit', lambda e: dialog_edit(e.args))
        t.on('hapus', lambda e: dialog_hapus(e.args))
        n_santri = len({r['kode'] for r in rows})
        ui.label(f'Santri yang setor: {n_santri} (total {len(rows)} setoran)').classes('text-sm text-gray-500')


def dialog_edit(row):
    with ui.dialog() as d, ui.card().classes('min-w-[340px] rounded-2xl'):
        ui.label(f"Edit Setoran #{row['id']} - {row['nama']}").classes('text-lg font-semibold')
        tgl = ui.input('Tanggal', value=row['tanggal']).props('outlined dense type=date').classes('w-full')
        juz = ui.number('Juz ke-', value=row['juz_ke'], min=1, max=30, precision=0).props('outlined dense').classes('w-full')
        hal = ui.number('Jumlah Halaman', value=row['halaman'], min=1, precision=0).props('outlined dense').classes('w-full')

        def simpan():
            jalankan('UPDATE setoran SET tanggal=?, juz_ke=?, halaman=? WHERE id=?',
                     (tgl.value, int(juz.value), int(hal.value), row['id']))
            d.close()
            ui.notify('Setoran diperbarui', type='positive')
            refresh_semua()

        with ui.row().classes('w-full justify-end'):
            ui.button('Batal', on_click=d.close).props('flat')
            ui.button('Simpan', on_click=simpan).props('color=primary unelevated')
    d.open()


def dialog_hapus(row):
    with ui.dialog() as d, ui.card().classes('rounded-2xl'):
        ui.label(f"Hapus setoran #{row['id']} ({row['nama']}, {row['halaman']} hal)?").classes('text-base')

        def hapus():
            jalankan('DELETE FROM setoran WHERE id=?', (row['id'],))
            d.close()
            ui.notify('Setoran dihapus', type='warning')
            refresh_semua()

        with ui.row().classes('w-full justify-end'):
            ui.button('Batal', on_click=d.close).props('flat')
            ui.button('Hapus', icon='delete', on_click=hapus).props('color=negative unelevated')
    d.open()


@ui.refreshable
def panel_grafik():
    d = data_grafik(state['mode_grafik'])

    with ui.card().classes('w-full rounded-2xl shadow-sm'):
        with ui.row().classes('w-full items-center justify-between'):
            def ganti(e):
                state['mode_grafik'] = e.value
                panel_grafik.refresh()

            ui.select(MODE_GRAFIK, value=state['mode_grafik'], label='Jenis grafik',
                      on_change=ganti).props('outlined dense').classes('min-w-[320px]')

            def unduh(jenis):
                if not d['values']:
                    ui.notify('Belum ada data pada periode ini', type='warning'); return
                png, pdf = simpan_grafik_file(d)
                ui.download.file(png if jenis == 'png' else pdf)

            with ui.row().classes('gap-2'):
                ui.button('Unduh PNG', icon='image', on_click=lambda: unduh('png')).props('outline color=primary')
                ui.button('Unduh PDF', icon='picture_as_pdf', on_click=lambda: unduh('pdf')).props('outline color=primary')

        if not d['values']:
            with ui.column().classes('w-full items-center py-16 gap-2'):
                ui.icon('insights', size='56px').classes('text-gray-400')
                ui.label('Belum ada data pada periode yang dipilih.').classes('text-gray-500')
            return

        ui.echart({
            'title': {'text': d['judul'], 'left': 'center', 'textStyle': {'color': '#64748B', 'fontWeight': 700}},
            'tooltip': {'trigger': 'axis'},
            'grid': {'left': 50, 'right': 30, 'bottom': 70, 'top': 60},
            'xAxis': {'type': 'category', 'data': d['labels'], 'name': d['xlabel'],
                      'nameLocation': 'middle', 'nameGap': 55, 'axisLabel': {'rotate': 35}},
            'yAxis': {'type': 'value', 'name': d['ylabel']},
            'series': [{
                'type': 'line', 'smooth': True, 'data': d['values'], 'symbolSize': 9,
                'lineStyle': {'width': 3, 'color': d['warna']},
                'itemStyle': {'color': d['warna']},
                'areaStyle': {'opacity': 0.15, 'color': d['warna']},
                'label': {'show': True, 'position': 'top', 'fontWeight': 'bold'},
            }],
        }).classes('w-full h-[460px]')


def refresh_semua():
    panel_dashboard.refresh()
    panel_santri.refresh()
    panel_setoran.refresh()
    panel_grafik.refresh()


@ui.page('/')
def halaman_utama():
    ui.colors(primary='#2563EB')
    dark = ui.dark_mode()
    ui.add_head_html(FONT_HTML)
    ui.add_css(TEMA_CSS)

    for kls in ('deco-1', 'deco-2', 'deco-3'):
        ui.element('div').classes(f'deco {kls}')

    with ui.column().classes('w-full max-w-6xl mx-auto p-4 md:p-8 gap-6') \
            .style('position: relative; z-index: 1;'):
        with ui.row().classes('w-full items-center justify-between no-wrap'):
            with ui.row().classes('items-center gap-4 no-wrap'):
                with ui.element('div').classes('neu-logo'):
                    ui.icon('auto_stories', size='34px').classes('text-white')
                with ui.column().classes('gap-1'):
                    ui.label('Sistem Pemantauan Tahfidz Santri') \
                        .classes('text-2xl md:text-3xl font-extrabold neu-title')
                    ui.label("Pencatatan, rekap, dan visualisasi hafalan Al-Qur'an").classes('neu-sub')

            tombol = ui.button(icon='dark_mode').props('flat round').classes('neu-toggle')

            def ganti_tema():
                dark.value = not dark.value
                tombol.props(f"icon={'light_mode' if dark.value else 'dark_mode'}")

            tombol.on_click(ganti_tema)

        with ui.tabs().classes('w-full').props('align=left inline-label no-caps indicator-color=transparent') as tabs:
            t1 = ui.tab('Dashboard', icon='dashboard')
            t2 = ui.tab('Santri', icon='groups')
            t3 = ui.tab('Setoran', icon='menu_book')
            t4 = ui.tab('Grafik', icon='show_chart')
        with ui.tab_panels(tabs, value=t1).classes('w-full bg-transparent'):
            with ui.tab_panel(t1).classes('p-0'):
                panel_dashboard()
            with ui.tab_panel(t2).classes('p-0'):
                panel_santri()
            with ui.tab_panel(t3).classes('p-0'):
                panel_setoran()
            with ui.tab_panel(t4).classes('p-0'):
                panel_grafik()


if __name__ in {'__main__', '__mp_main__'}:
    ui.run(
        title='Tahfidz Santri',
        host='0.0.0.0',
        port=int(os.environ.get('PORT', '8080')),
        reload=False,
        favicon='📖',
    )
