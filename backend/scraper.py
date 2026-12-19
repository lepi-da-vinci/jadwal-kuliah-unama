import re

import mysql.connector
from bs4 import BeautifulSoup

# Dictionary pembantu untuk konversi bulan ke format angka
BULAN_DICT = {
    "Januari": "01", "Februari": "02", "Maret": "03", "April": "04",
    "Mei": "05", "Juni": "06", "Juli": "07", "Agustus": "08",
    "September": "09", "Oktober": "10", "November": "11", "Desember": "12",
    "January": "01", "February": "02", "March": "03", "May": "05",
    "June": "06", "July": "07", "August": "08", "October": "10", "December": "12",
    "Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04", "Jun": "06", "Jul": "07",
    "Aug": "08", "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12"
}

HARI_DICT = {
    0: "Senin", 1: "Selasa", 2: "Rabu", 3: "Kamis", 4: "Jumat", 5: "Sabtu", 6: "Minggu"
}

import os
import time
import hashlib
import collections
from datetime import datetime, timedelta, date
from dotenv import load_dotenv

load_dotenv(override=False)

try:
    import performance_optimizer as perf_opt
except ImportError:
    try:
        from backend import performance_optimizer as perf_opt
    except ImportError:
        perf_opt = None

_last_working_db_port = None
_last_working_db_pwd = None

def get_db():
    global _last_working_db_port, _last_working_db_pwd
    if perf_opt is not None:
        conn = perf_opt.get_pooled_db()
        if conn is not None:
            return conn

    is_docker = os.path.exists("/.dockerenv")
    pwd = os.getenv("DB_PASSWORD", "")
    host = os.getenv("DB_HOST", "db" if is_docker else "127.0.0.1")
    if is_docker and host in ["127.0.0.1", "localhost"]:
        host = "db"
    configured_port = int(os.getenv("DB_PORT", 3306 if is_docker else 3307))
    if is_docker and configured_port == 3307:
        configured_port = 3306
    user = os.getenv("DB_USER", "root")
    db_name = os.getenv("DB_NAME", "db_jadwal_kuliah")

    if _last_working_db_port is not None and _last_working_db_pwd is not None:
        try:
            return mysql.connector.connect(
                host=host,
                port=_last_working_db_port,
                user=user,
                password=_last_working_db_pwd,
                database=db_name,
                connection_timeout=2
            )
        except mysql.connector.Error:
            _last_working_db_port = None
            _last_working_db_pwd = None

    ports_to_try = []
    if _last_working_db_port:
        ports_to_try.append(_last_working_db_port)
    for p in ([3306, 3307] if is_docker else [3306, configured_port, 3307]):
        if p not in ports_to_try:
            ports_to_try.append(p)

    passwords_to_try = [pwd]
    for p_word in ["", "123456", "root"]:
        if p_word not in passwords_to_try:
            passwords_to_try.append(p_word)

    last_err = None
    for p in ports_to_try:
        for p_word in passwords_to_try:
            try:
                conn = mysql.connector.connect(
                    host=host,
                    port=p,
                    user=user,
                    password=p_word,
                    database=db_name,
                    connection_timeout=2
                )
                _last_working_db_port = p
                _last_working_db_pwd = p_word
                return conn
            except mysql.connector.Error as err:
                last_err = err
                continue
    if last_err:
        raise last_err

def init_db_schema():
    """Memastikan seluruh tabel dan master data dasar tersedia saat startup (terutama di Docker)"""
    try:
        conn = get_db()
        cursor = conn.cursor(buffered=True)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS dosen (
                id_dosen INT AUTO_INCREMENT PRIMARY KEY,
                nama_dosen VARCHAR(150) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS mata_kuliah (
                kode_mk VARCHAR(50) PRIMARY KEY,
                nama_mk VARCHAR(150) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ruangan (
                id_ruangan INT AUTO_INCREMENT PRIMARY KEY,
                kampus VARCHAR(50) NOT NULL,
                nama_ruangan VARCHAR(50) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS jadwal (
                id_jadwal INT AUTO_INCREMENT PRIMARY KEY,
                tanggal DATE NOT NULL,
                hari VARCHAR(20) NOT NULL,
                jam TIME NOT NULL,
                id_dosen INT,
                kode_mk VARCHAR(50),
                nama_mk VARCHAR(150),
                kelas VARCHAR(50),
                id_ruangan INT,
                status_jadwal VARCHAR(50) DEFAULT 'OnSchedule',
                metode_pembelajaran ENUM('TM', 'OL', 'CC') DEFAULT 'TM',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (id_dosen) REFERENCES dosen(id_dosen) ON DELETE SET NULL,
                FOREIGN KEY (kode_mk) REFERENCES mata_kuliah(kode_mk) ON DELETE SET NULL,
                FOREIGN KEY (id_ruangan) REFERENCES ruangan(id_ruangan) ON DELETE SET NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS jadwal_temp (
                id_jadwal INT AUTO_INCREMENT PRIMARY KEY,
                tanggal DATE NOT NULL,
                hari VARCHAR(20) NOT NULL,
                jam TIME NOT NULL,
                id_dosen INT,
                kode_mk VARCHAR(50),
                nama_mk VARCHAR(150),
                kelas VARCHAR(50),
                id_ruangan INT,
                status_jadwal VARCHAR(50) DEFAULT 'OnSchedule',
                metode_pembelajaran VARCHAR(50) DEFAULT 'TM',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS log_scraping_engine (
                id INT AUTO_INCREMENT PRIMARY KEY,
                timestamp DATETIME NOT NULL,
                engine VARCHAR(60) NOT NULL,
                target_url VARCHAR(255) NULL,
                target_tanggal VARCHAR(20) NULL,
                http_status INT NULL,
                status VARCHAR(50) NOT NULL,
                pesan TEXT NULL,
                durasi_ms INT DEFAULT 0,
                jumlah_data INT DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_engine_time (timestamp)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS notifikasi_lab (
                id INT AUTO_INCREMENT PRIMARY KEY,
                tanggal DATE NOT NULL,
                tipe_notif VARCHAR(50) NOT NULL,
                pesan TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        # Migrasi kolom tabel jadwal
        try:
            cursor.execute("ALTER TABLE jadwal ADD COLUMN nama_mk VARCHAR(150) AFTER kode_mk")
        except Exception:
            pass
        try:
            cursor.execute("ALTER TABLE jadwal ADD COLUMN kelas VARCHAR(50) AFTER nama_mk")
        except Exception:
            pass
        try:
            cursor.execute("ALTER TABLE jadwal MODIFY COLUMN metode_pembelajaran ENUM('TM', 'OL', 'CC') DEFAULT 'TM'")
        except Exception:
            pass

        # Migrasi kolom tabel status_operasional_lab untuk Timer AC
        for col_sql in [
            "ALTER TABLE status_operasional_lab ADD COLUMN timer_on TIME NULL",
            "ALTER TABLE status_operasional_lab ADD COLUMN timer_off TIME NULL",
            "ALTER TABLE status_operasional_lab ADD COLUMN timer_aktif VARCHAR(20) DEFAULT 'none'"
        ]:
            try:
                cursor.execute(col_sql)
            except Exception:
                pass
        
        # ─── MASTER SEMESTER & MIGRATION ────────────────────────────
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS semester (
                id_semester INT AUTO_INCREMENT PRIMARY KEY,
                nama_semester VARCHAR(50) UNIQUE NOT NULL,
                is_active TINYINT(1) DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        cursor.execute("INSERT IGNORE INTO semester (nama_semester, is_active) VALUES ('Genap 2025', 1)")

        try:
            cursor.execute("ALTER TABLE jadwal ADD COLUMN semester VARCHAR(50) DEFAULT 'Genap 2025'")
            cursor.execute("ALTER TABLE jadwal ADD INDEX idx_jadwal_semester (semester)")
        except Exception:
            pass
        try:
            cursor.execute("ALTER TABLE jadwal_temp ADD COLUMN semester VARCHAR(50) DEFAULT 'Genap 2025'")
        except Exception:
            pass
        try:
            cursor.execute("ALTER TABLE notifikasi_lab ADD COLUMN semester VARCHAR(50) DEFAULT 'Genap 2025'")
        except Exception:
            pass
        try:
            cursor.execute("UPDATE jadwal SET semester = 'Genap 2025' WHERE semester IS NULL OR semester = ''")
            cursor.execute("UPDATE jadwal_temp SET semester = 'Genap 2025' WHERE semester IS NULL OR semester = ''")
            cursor.execute("UPDATE notifikasi_lab SET semester = 'Genap 2025' WHERE semester IS NULL OR semester = ''")
        except Exception:
            pass
        # ─────────────────────────────────────────────────────────────

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS asisten_lab (
                id_aslab INT AUTO_INCREMENT PRIMARY KEY,
                nama_aslab VARCHAR(150) NOT NULL,
                no_wa VARCHAR(50) NOT NULL,
                id_ruangan INT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (id_ruangan) REFERENCES ruangan(id_ruangan) ON DELETE SET NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        try:
            cursor.execute("ALTER TABLE asisten_lab ADD COLUMN wa_lid VARCHAR(100) NULL")
        except Exception:
            pass
        try:
            cursor.execute("ALTER TABLE asisten_lab ADD COLUMN role VARCHAR(20) DEFAULT 'aslab'")
        except Exception:
            pass
        try:
            cursor.execute("ALTER TABLE asisten_lab ADD COLUMN kampus_tugas VARCHAR(50) NULL")
        except Exception:
            pass
        try:
            cursor.execute("ALTER TABLE asisten_lab MODIFY COLUMN no_wa VARCHAR(50) NULL DEFAULT ''")
        except Exception:
            pass

        try:
            cursor.execute("SELECT COUNT(*) as cnt FROM asisten_lab")
            row_cnt = cursor.fetchone()
            cnt_val = (row_cnt.get("cnt", 0) if isinstance(row_cnt, dict) else row_cnt[0]) if row_cnt else 0
            if cnt_val == 0:
                default_aslab_kontak = [
                    ('Isodorus Bakti Pangestu', 'Thehok', 4),
                    ('Ahmad Idris', 'Thehok', 2),
                    ('Delvio Pasha', 'Thehok', 1),
                    ('Bayu Zaidan Azizi', 'Thehok', 11),
                    ('Rezky Cahya Gandana', 'Thehok', 17),
                    ('Andi Noor', 'Thehok', 3),
                    ('Zuan Vivaldi', 'Thehok', 7),
                    ('Trio Prananda', 'Thehok', 38),
                    ('Rafli Maulana', 'Thehok', 30),
                    ('Dwi Cahya Medika', 'Kobar', 10),
                    ('Iqbal Prasetyo', 'Kobar', 6),
                    ('M. Ghalih. M', 'Kobar', 28),
                    ('Haykal Wais Alqorni', 'Kobar', 13),
                    ('M.Raffi Pra Diestyawan', 'Kobar', 31),
                    ('Muhammad Reza Fahlevi', 'Kobar', None),
                ]
                for nama, kmp, id_r in default_aslab_kontak:
                    cursor.execute("""
                        INSERT INTO asisten_lab (nama_aslab, no_wa, kampus_tugas, role, id_ruangan)
                        VALUES (%s, '', %s, 'aslab', %s)
                    """, (nama, kmp, id_r))
                conn.commit()
                print("[DB] Auto-seeded default asisten_lab contacts.")
        except Exception as e:
            print(f"[DB] Seed asisten_lab error: {e}")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS absensi_master_aslab (
                id_aslab INT AUTO_INCREMENT PRIMARY KEY,
                nama_aslab VARCHAR(100) NOT NULL UNIQUE,
                kampus_tugas VARCHAR(50) NOT NULL DEFAULT 'Thehok',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        try:
            cursor.execute("SELECT COUNT(*) as cnt FROM absensi_master_aslab")
            row_aslab_cnt = cursor.fetchone()
            if row_aslab_cnt and (row_aslab_cnt.get("cnt", 0) if isinstance(row_aslab_cnt, dict) else row_aslab_cnt[0]) == 0:
                default_aslabs = [
                    ("Dwi Cahya Medika", "Kobar"),
                    ("Iqbal Prasetyo", "Kobar"),
                    ("M. Ghalih. M", "Kobar"),
                    ("Haykal Wais Alqorni", "Kobar"),
                    ("M.Raffi Pra Diestyawan", "Kobar"),
                    ("Muhammad Reza Fahlevi", "Kobar"),
                    ("Isodorus Bakti Pangestu", "Thehok"),
                    ("Ahmad Idris", "Thehok"),
                    ("Delvio Pasha", "Thehok"),
                    ("Bayu Zaidan Azizi", "Thehok"),
                    ("Rezky Cahya Gandana", "Thehok"),
                    ("Andi Noor", "Thehok"),
                    ("Zuan Vivaldi", "Thehok"),
                    ("Trio Prananda", "Thehok"),
                    ("Rafli Maulana", "Thehok"),
                    ("Farrel Algazel", "Thehok"),
                    ("Yeremias Laga", "Thehok"),
                ]
                cursor.executemany("INSERT INTO absensi_master_aslab (nama_aslab, kampus_tugas) VALUES (%s, %s)", default_aslabs)
                conn.commit()
        except Exception:
            pass

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS absensi_aslab (
                id_absensi INT AUTO_INCREMENT PRIMARY KEY,
                id_aslab INT NULL,
                nama_aslab VARCHAR(150) NOT NULL,
                kampus VARCHAR(50) NOT NULL,
                nomor_lab VARCHAR(50) NOT NULL,
                tanggal DATE NOT NULL,
                jam_masuk VARCHAR(20) NOT NULL,
                nama_dosen VARCHAR(150) NOT NULL,
                nama_mk VARCHAR(200) NOT NULL,
                kode_kelas VARCHAR(50) NOT NULL,
                status_perkuliahan ENUM('Tatap Muka', 'Online', 'Cancel') NOT NULL DEFAULT 'Tatap Muka',
                keterangan TEXT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (id_aslab) REFERENCES absensi_master_aslab(id_aslab) ON DELETE SET NULL,
                INDEX idx_absensi_tgl (tanggal),
                INDEX idx_absensi_lab (nomor_lab),
                INDEX idx_absensi_aslab (id_aslab)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        # Pastikan relasi FK terpisah total dari tabel kontak asisten_lab
        try:
            cursor.execute("ALTER TABLE absensi_aslab DROP FOREIGN KEY absensi_aslab_ibfk_1")
            cursor.execute("ALTER TABLE absensi_aslab ADD CONSTRAINT fk_absensi_master_aslab FOREIGN KEY (id_aslab) REFERENCES absensi_master_aslab (id_aslab) ON DELETE SET NULL")
        except Exception:
            pass

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS absensi_master_lab (
                id_lab_opsi INT AUTO_INCREMENT PRIMARY KEY,
                nama_lab VARCHAR(50) NOT NULL UNIQUE,
                kampus VARCHAR(50) NOT NULL DEFAULT 'Thehok',
                urutan INT DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        try:
            cursor.execute("SELECT COUNT(*) as cnt FROM absensi_master_lab")
            row_cnt = cursor.fetchone()
            if row_cnt and (row_cnt.get("cnt", 0) if isinstance(row_cnt, dict) else row_cnt[0]) == 0:
                default_labs = [
                    ("1.5 Kobar", "Kobar", 1),
                    ("1.6 Kobar", "Kobar", 2),
                    ("1.7 Kobar", "Kobar", 3),
                    ("1.8 Kobar", "Kobar", 4),
                    ("1.9 Kobar", "Kobar", 5),
                    ("1.3 Thehok", "Thehok", 6),
                    ("1.4 Thehok", "Thehok", 7),
                    ("1.5 Thehok", "Thehok", 8),
                    ("2.7 Thehok", "Thehok", 9),
                    ("3.1 Thehok", "Thehok", 10),
                    ("3.2 Thehok", "Thehok", 11),
                    ("3.4 Thehok", "Thehok", 12),
                    ("4.1 Thehok", "Thehok", 13),
                    ("4.3 Thehok", "Thehok", 14),
                    ("Lab S2", "Thehok", 15)
                ]
                cursor.executemany("INSERT INTO absensi_master_lab (nama_lab, kampus, urutan) VALUES (%s, %s, %s)", default_labs)
                conn.commit()
        except Exception:
            pass



        cursor.execute("""
            CREATE TABLE IF NOT EXISTS log_notifikasi_perubahan (
                id_log INT AUTO_INCREMENT PRIMARY KEY,
                tanggal_kuliah DATE NOT NULL,
                jam TIME NOT NULL,
                id_ruangan INT NOT NULL,
                nama_mk VARCHAR(150),
                kelas VARCHAR(50),
                tipe_perubahan ENUM('CC', 'OL', 'TM', 'PINDAH_MASUK', 'PINDAH_KELUAR', 'TAMBAHAN') NOT NULL,
                ruang_asal_tujuan VARCHAR(100) NULL,
                no_wa_tujuan VARCHAR(50) NOT NULL,
                status_kirim ENUM('PENDING', 'SENT', 'FAILED', 'CIRCUIT_BREAK', 'SKIPPED_FUTURE') DEFAULT 'PENDING',
                pesan_terkirim TEXT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                fingerprint_event VARCHAR(64) UNIQUE,
                FOREIGN KEY (id_ruangan) REFERENCES ruangan(id_ruangan) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS kurikulum_mata_kuliah (
                id_kurikulum INT AUTO_INCREMENT PRIMARY KEY,
                prodi VARCHAR(20) NOT NULL,
                nama_prodi VARCHAR(100) NOT NULL,
                tahun_kurikulum VARCHAR(10) NOT NULL,
                semester_label VARCHAR(50) NOT NULL,
                semester_angka INT NULL,
                status_mk ENUM('Wajib', 'Pilihan') DEFAULT 'Wajib',
                kategori_mk VARCHAR(50) NULL,
                kode_mk VARCHAR(50) NOT NULL,
                nama_mk VARCHAR(150) NOT NULL,
                sks INT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uq_prodi_tahun_kode (prodi, tahun_kurikulum, kode_mk),
                INDEX idx_prodi_tahun_sem (prodi, tahun_kurikulum, semester_angka),
                INDEX idx_kode_mk (kode_mk),
                INDEX idx_nama_mk (nama_mk)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS kurikulum_perubahan (
                id_perubahan INT AUTO_INCREMENT PRIMARY KEY,
                prodi VARCHAR(20) NOT NULL,
                aspek_perubahan VARCHAR(150) NOT NULL,
                kurikulum_2024 TEXT NOT NULL,
                kurikulum_2025 TEXT NOT NULL,
                catatan_dampak TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_perubahan_prodi (prodi)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS log_sent_notifications (
                notif_key VARCHAR(191) PRIMARY KEY,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_sent_at (sent_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        
        cursor.execute("SELECT COUNT(*) FROM ruangan")
        if cursor.fetchone()[0] == 0:
            default_rooms = [
                ('Thehok', 'Gedung Pasca, Lab. B2.3'), ('Thehok', 'Labor 1.3'), ('Thehok', 'Labor 1.4'),
                ('Thehok', 'Labor 1.5'), ('Thehok', 'Labor 2.7'), ('Thehok', 'Labor 3.2'),
                ('Thehok', 'Labor 4.1'), ('Thehok', 'Labor Cisco 4.3'), ('Thehok', 'Labor 3.1'),
                ('Thehok', 'Labor 3.4'), ('Thehok', 'Gedung Pasca, R. B1.3'), ('Thehok', 'Gedung Pasca, R. B3.4'),
                ('Thehok', 'R. 1.6'), ('Thehok', 'R. 1.7'), ('Thehok', 'R. 2.10'),
                ('Thehok', 'R. 3.10'), ('Thehok', 'R. 3.5'), ('Thehok', 'R. 3.6'),
                ('Thehok', 'R. 3.7'), ('Thehok', 'R. 3.8'), ('Thehok', 'R. 3.9'),
                ('Thehok', 'R. 4.2'), ('Thehok', 'R. 4.5'), ('Thehok', 'R. 4.6'),
                ('Thehok', 'R. 4.7'), ('Thehok', 'R. 4.8'),
                ('Kobar', 'Labor 1.1'), ('Kobar', 'Labor 1.2'), ('Kobar', 'Labor 2.1'),
                ('Kobar', 'Labor 2.2'), ('Kobar', 'Labor 3.1'), ('Kobar', 'Labor 3.2'),
                ('Kobar', 'R. 1.1'), ('Kobar', 'R. 1.2'), ('Kobar', 'R. 2.1'),
                ('Kobar', 'R. 2.2'), ('Kobar', 'R. 3.1'), ('Kobar', 'R. 3.2')
            ]
            cursor.executemany("INSERT INTO ruangan (kampus, nama_ruangan) VALUES (%s, %s)", default_rooms)
            conn.commit()

        # Pastikan Labor 3.4 dan Labor 3.1 (Thehok) selalu terdaftar sebagai Lab SK
        for sk_room in [('Thehok', 'Labor 3.4'), ('Thehok', 'Labor 3.1')]:
            cursor.execute("SELECT id_ruangan FROM ruangan WHERE nama_ruangan = %s AND kampus = %s", (sk_room[1], sk_room[0]))
            if not cursor.fetchone():
                cursor.execute("INSERT INTO ruangan (kampus, nama_ruangan) VALUES (%s, %s)", sk_room)
                conn.commit()
            
        # ─── TABEL CADANGAN PERMANEN (KEBAL RESET & PERSISTEN) ──────
        ensure_permanent_table_exists(cursor)
        try:
            cursor.execute("SELECT COUNT(*) FROM jadwal_permanent")
            if cursor.fetchone()[0] == 0:
                cursor.execute("""
                    INSERT IGNORE INTO jadwal_permanent (
                        tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester
                    )
                    SELECT 
                        tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester
                    FROM jadwal
                    WHERE tanggal IS NOT NULL;
                """)
                conn.commit()
                print("[Database] Initial seeding jadwal_permanent dari tabel jadwal selesai!")
        except Exception as e_seed:
            print(f"[Database] Info seeding permanent: {e_seed}")
        # ─────────────────────────────────────────────────────────────

        # ─── TABEL KONFIGURASI SISTEM DINAMIS, TRUE ADMIN, & AUDIT LOG ───
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS konfigurasi_sistem (
                kunci VARCHAR(100) PRIMARY KEY,
                nilai TEXT NOT NULL,
                keterangan VARCHAR(255) NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        default_configs = [
            ("scraper_primary_url", "https://baak.unama.ac.id/jadwal-kuliah1?search=1", "URL utama scraper BAAK UNAMA"),
            ("scraper_fallback_urls", "https://baak.unama.ac.id/jadwal-kuliah?search=1", "URL cadangan scraper BAAK (dipisahkan koma)"),
            ("scraper_auto_midnight", "1", "Aktifkan full scrape otomatis jam 12 malam (1=Aktif, 0=Nonaktif)"),
            ("scraper_sync_interval_min", "15", "Interval auto-sync jadwal hari ini pada jam operasional (menit)"),
            ("scraper_max_pages_full", "300", "Batas maksimum halaman saat full scrape seluruh semester"),
            ("auto_backup_daily", "1", "Aktifkan auto-backup SQL harian dengan retensi 7 hari (1=Aktif, 0=Nonaktif)")
        ]
        cursor.executemany(
            "INSERT IGNORE INTO konfigurasi_sistem (kunci, nilai, keterangan) VALUES (%s, %s, %s)",
            default_configs
        )

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS admin_users (
                id_admin INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(60) UNIQUE NOT NULL,
                password_hash VARCHAR(255) NOT NULL,
                master_hash VARCHAR(255) NULL,
                role ENUM('SUPER_ADMIN', 'KOORDINATOR') DEFAULT 'SUPER_ADMIN',
                nama_lengkap VARCHAR(100) DEFAULT 'Administrator',
                last_login TIMESTAMP NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("SELECT COUNT(*) FROM admin_users")
        if cursor.fetchone()[0] == 0:
            env_admin_pass = os.getenv("ADMIN_PASSWORD", "unama123").strip()
            env_master_pass = os.getenv("MASTER_PASSWORD", "makannasipadangdepangang!").strip()
            p_hash = hashlib.sha256(("unama_salt_v1:" + env_admin_pass).encode("utf-8")).hexdigest()
            m_hash = hashlib.sha256(("unama_master_v1:" + env_master_pass).encode("utf-8")).hexdigest()
            cursor.execute(
                "INSERT IGNORE INTO admin_users (username, password_hash, master_hash, role, nama_lengkap) VALUES (%s, %s, %s, %s, %s)",
                ("admin", p_hash, m_hash, "SUPER_ADMIN", "Super Administrator")
            )
            cursor.execute(
                "INSERT IGNORE INTO admin_users (username, password_hash, master_hash, role, nama_lengkap) VALUES (%s, %s, %s, %s, %s)",
                ("koordinator", p_hash, None, "KOORDINATOR", "Koordinator Aslab & Asmot")
            )

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS log_audit_admin (
                id_audit INT AUTO_INCREMENT PRIMARY KEY,
                waktu TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                username VARCHAR(60) NOT NULL,
                role VARCHAR(30) DEFAULT 'SUPER_ADMIN',
                aksi VARCHAR(120) NOT NULL,
                detail TEXT NULL,
                ip_address VARCHAR(60) NULL,
                INDEX idx_waktu (waktu)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        # Pastikan kolom is_locked tersedia di tabel jadwal untuk fitur Lock Override Admin
        cursor.execute("SHOW COLUMNS FROM jadwal LIKE 'is_locked'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE jadwal ADD COLUMN is_locked TINYINT(1) DEFAULT 0")

        # ─── TABEL HARI LIBUR & TANGGAL MERAH (NON-ADMIN ACCESSIBLE) ───
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS hari_libur (
                id_libur INT AUTO_INCREMENT PRIMARY KEY,
                tanggal DATE NOT NULL,
                keterangan VARCHAR(255) NOT NULL,
                kategori VARCHAR(40) DEFAULT 'KEGIATAN_KAMPUS',
                kampus VARCHAR(30) DEFAULT 'Semua',
                created_by VARCHAR(60) DEFAULT 'Tim Operasional',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uniq_libur_tgl_kampus (tanggal, kampus),
                INDEX idx_libur_tanggal (tanggal)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        # Auto-seed Tanggal Merah Nasional Indonesia 2026 & 2027 (sekali saja saat pertama kali inisialisasi)
        cursor.execute("SELECT nilai FROM konfigurasi_sistem WHERE kunci = 'holidays_seeded_v1' LIMIT 1")
        if not cursor.fetchone():
            national_holidays_2026_2027 = [
                # 2026
                ("2026-01-01", "Tahun Baru 2026 Masehi", "TANGGAL_MERAH", "Semua"),
                ("2026-01-16", "Isra Mikraj Nabi Muhammad SAW", "TANGGAL_MERAH", "Semua"),
                ("2026-02-17", "Tahun Baru Imlek 2577 Kongzili", "TANGGAL_MERAH", "Semua"),
                ("2026-03-19", "Hari Suci Nyepi Tahun Baru Saka 1948", "TANGGAL_MERAH", "Semua"),
                ("2026-03-20", "Hari Raya Idul Fitri 1447 Hijriah", "TANGGAL_MERAH", "Semua"),
                ("2026-03-21", "Hari Raya Idul Fitri 1447 Hijriah", "TANGGAL_MERAH", "Semua"),
                ("2026-04-03", "Wafat Yesus Kristus", "TANGGAL_MERAH", "Semua"),
                ("2026-04-05", "Hari Kebangkitan Yesus Kristus (Paskah)", "TANGGAL_MERAH", "Semua"),
                ("2026-05-01", "Hari Buruh Internasional", "TANGGAL_MERAH", "Semua"),
                ("2026-05-14", "Kenaikan Yesus Kristus", "TANGGAL_MERAH", "Semua"),
                ("2026-05-27", "Hari Raya Idul Adha 1447 Hijriah", "TANGGAL_MERAH", "Semua"),
                ("2026-05-31", "Hari Raya Waisak 2570 BE", "TANGGAL_MERAH", "Semua"),
                ("2026-06-01", "Hari Lahir Pancasila", "TANGGAL_MERAH", "Semua"),
                ("2026-06-16", "Tahun Baru Islam 1448 Hijriah", "TANGGAL_MERAH", "Semua"),
                ("2026-08-17", "Hari Kemerdekaan Republik Indonesia", "TANGGAL_MERAH", "Semua"),
                ("2026-08-25", "Maulid Nabi Muhammad SAW", "TANGGAL_MERAH", "Semua"),
                ("2026-12-25", "Hari Raya Natal", "TANGGAL_MERAH", "Semua"),
                # 2027
                ("2027-01-01", "Tahun Baru 2027 Masehi", "TANGGAL_MERAH", "Semua"),
                ("2027-01-05", "Isra Mikraj Nabi Muhammad SAW", "TANGGAL_MERAH", "Semua"),
                ("2027-02-06", "Tahun Baru Imlek 2578 Kongzili", "TANGGAL_MERAH", "Semua"),
                ("2027-03-09", "Hari Suci Nyepi Tahun Baru Saka 1949", "TANGGAL_MERAH", "Semua"),
                ("2027-03-10", "Hari Raya Idul Fitri 1448 Hijriah", "TANGGAL_MERAH", "Semua"),
                ("2027-03-11", "Hari Raya Idul Fitri 1448 Hijriah", "TANGGAL_MERAH", "Semua"),
                ("2027-03-26", "Wafat Yesus Kristus", "TANGGAL_MERAH", "Semua"),
                ("2027-03-28", "Hari Kebangkitan Yesus Kristus (Paskah)", "TANGGAL_MERAH", "Semua"),
                ("2027-05-01", "Hari Buruh Internasional", "TANGGAL_MERAH", "Semua"),
                ("2027-05-06", "Kenaikan Yesus Kristus", "TANGGAL_MERAH", "Semua"),
                ("2027-05-16", "Hari Raya Idul Adha 1448 Hijriah", "TANGGAL_MERAH", "Semua"),
                ("2027-05-20", "Hari Raya Waisak 2571 BE", "TANGGAL_MERAH", "Semua"),
                ("2027-06-01", "Hari Lahir Pancasila", "TANGGAL_MERAH", "Semua"),
                ("2027-06-06", "Tahun Baru Islam 1449 Hijriah", "TANGGAL_MERAH", "Semua"),
                ("2027-08-15", "Maulid Nabi Muhammad SAW", "TANGGAL_MERAH", "Semua"),
                ("2027-08-17", "Hari Kemerdekaan Republik Indonesia", "TANGGAL_MERAH", "Semua"),
                ("2027-12-25", "Hari Raya Natal", "TANGGAL_MERAH", "Semua"),
            ]
            cursor.executemany(
                "INSERT IGNORE INTO hari_libur (tanggal, keterangan, kategori, kampus, created_by) VALUES (%s, %s, %s, %s, 'Sistem')",
                national_holidays_2026_2027
            )
            cursor.execute(
                "INSERT IGNORE INTO konfigurasi_sistem (kunci, nilai, keterangan) VALUES ('holidays_seeded_v1', '1', 'Penanda seeding awal tanggal merah nasional')"
            )
        # ─────────────────────────────────────────────────────────────

        # Selaraskan otomatis kelas TM eksisting yang mengisi slot kosong (OL/CC) menjadi 'Tambahan'
        try:
            mark_override_extra_classes(cursor, "jadwal")
            mark_override_extra_classes(cursor, "jadwal_permanent")
        except Exception:
            pass

        conn.commit()
        cursor.close()
        conn.close()
        print("[Database] Skema tabel & master data berhasil divalidasi!")
    except Exception as e:
        print(f"[Database] Info skema: {e}")


def get_holidays_for_date(tanggal_str: str, conn=None, cursor=None):
    """Mengembalikan daftar record hari libur untuk tanggal tertentu (format YYYY-MM-DD)."""
    if not tanggal_str:
        return []
    should_close = False
    if not conn or not cursor:
        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        should_close = True
    try:
        cursor.execute(
            "SELECT id_libur, tanggal, keterangan, kategori, kampus, created_by FROM hari_libur WHERE tanggal = %s ORDER BY id_libur ASC",
            (str(tanggal_str)[:10],)
        )
        rows = cursor.fetchall()
        out = []
        for r in rows:
            if isinstance(r, dict):
                item = dict(r)
            else:
                item = {
                    "id_libur": r[0], "tanggal": r[1], "keterangan": r[2],
                    "kategori": r[3], "kampus": r[4], "created_by": r[5]
                }
            item["tanggal"] = str(item["tanggal"])[:10]
            out.append(item)
        return out
    except Exception:
        return []
    finally:
        if should_close:
            try:
                cursor.close()
                conn.close()
            except Exception:
                pass


def is_campus_holiday(tanggal_str: str, kampus: str = None, holidays_on_date=None, conn=None, cursor=None):
    """
    Memeriksa apakah tanggal (dan kampus opsional) merupakan hari libur.
    Jika libur, mengembalikan dict info libur; jika tidak, mengembalikan None.
    """
    rows = holidays_on_date if holidays_on_date is not None else get_holidays_for_date(tanggal_str, conn=conn, cursor=cursor)
    if not rows:
        return None
    target_k = (kampus or "").strip().lower()
    for r in rows:
        rk = (r.get("kampus") or "Semua").strip().lower()
        if rk in ("semua", "all", ""):
            return r
        if target_k and (target_k in rk or rk in target_k):
            return r
    return None


def list_all_holidays():
    """Mengembalikan seluruh daftar hari libur / tanggal merah urut tanggal."""
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT id_libur, tanggal, keterangan, kategori, kampus, created_by, created_at
            FROM hari_libur
            ORDER BY tanggal ASC, id_libur ASC
        """)
        rows = cursor.fetchall()
        for r in rows:
            r["tanggal"] = str(r["tanggal"])[:10]
            if r.get("created_at") and hasattr(r["created_at"], "strftime"):
                r["created_at"] = r["created_at"].strftime("%Y-%m-%d %H:%M:%S")
            else:
                r["created_at"] = str(r.get("created_at") or "")
        return rows
    finally:
        cursor.close()
        conn.close()


def add_holiday_entries(
    tanggal_mulai: str = None,
    keterangan: str = "",
    kategori: str = "KEGIATAN_KAMPUS",
    kampus: str = "Semua",
    tanggal_akhir: str = None,
    created_by: str = "Tim Operasional",
    tanggal_list: list = None,
):
    """Menambahkan 1 hari libur, daftar multi-tanggal acak (tanggal_list), atau rentang (tanggal_mulai s/d tanggal_akhir)."""
    target_dates = []
    if tanggal_list and isinstance(tanggal_list, (list, tuple)) and len(tanggal_list) > 0:
        seen = set()
        for raw_t in tanggal_list:
            if not raw_t or not str(raw_t).strip():
                continue
            d_obj = datetime.strptime(str(raw_t).strip()[:10], "%Y-%m-%d").date()
            d_str = d_obj.strftime("%Y-%m-%d")
            if d_str not in seen:
                seen.add(d_str)
                target_dates.append(d_str)
        target_dates.sort()
        if not target_dates:
            raise ValueError("Pilih minimal satu tanggal yang valid.")
        if len(target_dates) > 60:
            raise ValueError("Maksimal 60 tanggal libur sekaligus.")
    else:
        if not tanggal_mulai or not str(tanggal_mulai).strip():
            raise ValueError("Tanggal libur wajib diisi.")
        d_start = datetime.strptime(tanggal_mulai.strip()[:10], "%Y-%m-%d").date()
        d_end = datetime.strptime(tanggal_akhir.strip()[:10], "%Y-%m-%d").date() if (tanggal_akhir and tanggal_akhir.strip()) else d_start
        if d_end < d_start:
            d_start, d_end = d_end, d_start
        if (d_end - d_start).days > 60:
            raise ValueError("Rentang tanggal libur maksimal 60 hari sekaligus.")
        curr = d_start
        while curr <= d_end:
            target_dates.append(curr.strftime("%Y-%m-%d"))
            curr += timedelta(days=1)

    kat = (kategori or "KEGIATAN_KAMPUS").strip().upper()
    if kat not in ("TANGGAL_MERAH", "KEGIATAN_KAMPUS", "CUTI_BERSAMA"):
        kat = "KEGIATAN_KAMPUS"
    kmp = (kampus or "Semua").strip()
    if kmp.lower() in ("semua", "all", ""):
        kmp = "Semua"
    elif "kobar" in kmp.lower():
        kmp = "Kobar"
    elif "thehok" in kmp.lower():
        kmp = "Thehok"

    ket = (keterangan or "").strip()
    if not ket:
        raise ValueError("Keterangan libur wajib diisi (contoh: Wisuda UNAMA).")

    conn = get_db()
    cursor = conn.cursor()
    saved_dates = []
    try:
        for tgl_s in target_dates:
            cursor.execute(
                """
                INSERT INTO hari_libur (tanggal, keterangan, kategori, kampus, created_by)
                VALUES (%s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE keterangan = VALUES(keterangan), kategori = VALUES(kategori), created_by = VALUES(created_by)
                """,
                (tgl_s, ket, kat, kmp, (created_by or "Tim Operasional")[:60])
            )
            saved_dates.append(tgl_s)
        conn.commit()
        return saved_dates
    finally:
        cursor.close()
        conn.close()


def delete_holiday_entry(id_libur: int):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM hari_libur WHERE id_libur = %s", (int(id_libur),))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()
        conn.close()


def get_active_semester(conn=None, cursor=None):
    """Mengambil nama semester yang sedang aktif dari database (default: 'Genap 2025')."""
    should_close = False
    if not conn or not cursor:
        conn = get_db()
        cursor = conn.cursor(buffered=True)
        should_close = True
    try:
        cursor.execute("SELECT nama_semester FROM semester WHERE is_active = 1 LIMIT 1")
        row = cursor.fetchone()
        if row:
            if isinstance(row, dict):
                return str(row.get('nama_semester', 'Genap 2025')).strip()
            return str(row[0]).strip()
        return "Genap 2025"
    except Exception as e:
        print(f"[Semester] Error get active semester: {e}")
        return "Genap 2025"
    finally:
        if should_close:
            cursor.close()
            conn.close()


def ensure_semester_exists(nama_semester, set_active=False, conn=None, cursor=None):
    """Memastikan nama semester terdaftar di tabel master semester."""
    if not nama_semester:
        return
    nama_semester = str(nama_semester).strip()
    should_close = False
    if not conn or not cursor:
        conn = get_db()
        cursor = conn.cursor(buffered=True)
        should_close = True
    try:
        cursor.execute("INSERT IGNORE INTO semester (nama_semester, is_active) VALUES (%s, 0)", (nama_semester,))
        if set_active:
            cursor.execute("UPDATE semester SET is_active = 0")
            cursor.execute("UPDATE semester SET is_active = 1 WHERE nama_semester = %s", (nama_semester,))
        conn.commit()
    except Exception as e:
        print(f"[Semester] Error ensure semester: {e}")
    finally:
        if should_close:
            cursor.close()
            conn.close()


def detect_semester_from_html(html_content):
    """
    Mendeteksi judul semester dari header portal BAAK UNAMA.
    Contoh: 'KELAS PERKULIAHAN GENAP 2025' -> 'Genap 2025'
            'KELAS PERKULIAHAN GANJIL 2026' -> 'Ganjil 2026'
    """
    if not html_content:
        return None
    try:
        # 1. Regex langsung pada teks HTML
        match = re.search(r'KELAS\s+PERKULIAHAN\s+([A-Za-z0-9\s/]+?)(?:<|\n|\r|\t|$)', html_content, re.IGNORECASE)
        if match:
            raw = match.group(1).strip()
            m_period = re.search(r'(GENAP|GANJIL|PENDEK)\s+(\d{4}(?:/\d{4})?)', raw, re.IGNORECASE)
            if m_period:
                return f"{m_period.group(1).title()} {m_period.group(2)}"
            if len(raw) <= 30 and any(c.isdigit() for c in raw):
                return raw.title()
                
        # 2. Parsing elemen header via BeautifulSoup
        soup = BeautifulSoup(html_content, 'html.parser')
        for el in soup.find_all(['h1', 'h2', 'h3', 'h4', 'div', 'span', 'b', 'strong', 'a']):
            txt = el.get_text(" ", strip=True)
            if 'KELAS PERKULIAHAN' in txt.upper():
                m_period = re.search(r'(GENAP|GANJIL|PENDEK)\s+(\d{4}(?:/\d{4})?)', txt, re.IGNORECASE)
                if m_period:
                    return f"{m_period.group(1).title()} {m_period.group(2)}"
    except Exception as e:
        print(f"[Detect Semester] Error parsing semester: {e}")
    return None


def parse_html_content(html_content, fallback_tanggal=None, target_semester=None):
    soup = BeautifulSoup(html_content, 'html.parser')
    rows = soup.find_all('tr', class_='table-content')
    if not rows:
        table = soup.find('table')
        if table:
            tbody = table.find('tbody')
            target = tbody if tbody else table
            rows = [tr for tr in target.find_all('tr') if len(tr.find_all('td')) >= 4]
    
    # Deteksi semester dari header HTML BAAK (Sumber kebenaran utama data BAAK!)
    detected_sem = detect_semester_from_html(html_content)
    final_sem = detected_sem or target_semester or get_active_semester()
    ensure_semester_exists(final_sem)

    hasil_scraping = []
    
    for row in rows:
        cols = row.find_all('td')
        if not cols or len(cols) < 4:
            continue
            
        # 1. Parsing Kolom TANGGAL (Jumat, 17 Juli 2026 08:00) atau (Jum'at, 24 Juli 2026 14:00)
        waktu_raw = cols[1].text.strip()
        hari, tanggal_db, jam = "", "", ""
        
        match_waktu = re.search(r"([^,]+),\s*(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})\s+(\d{2}:\d{2})", waktu_raw)
        if match_waktu:
            hari_raw, tgl, bln_text, thn, jam = match_waktu.groups()
            hari = hari_raw.strip()
            bln = BULAN_DICT.get(bln_text.capitalize(), BULAN_DICT.get(bln_text, "01"))
            tanggal_db = f"{thn}-{bln}-{tgl.zfill(2)}"
        else:
            match_iso = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})\s*(\d{2}:\d{2})?", waktu_raw)
            if match_iso:
                thn, bln, tgl, j = match_iso.groups()
                tanggal_db = f"{thn}-{bln.zfill(2)}-{tgl.zfill(2)}"
                jam = j or ""
            else:
                match_id = re.search(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})\s*(\d{2}:\d{2})?", waktu_raw)
                if match_id:
                    tgl, bln, thn, j = match_id.groups()
                    tanggal_db = f"{thn}-{bln.zfill(2)}-{tgl.zfill(2)}"
                    jam = j or ""
            
            if not jam:
                match_jam = re.search(r"(\d{2}:\d{2})", waktu_raw)
                if match_jam:
                    jam = match_jam.group(1)

        if not tanggal_db and fallback_tanggal:
            tanggal_db = fallback_tanggal
            
        if not hari and tanggal_db:
            try:
                dt = datetime.strptime(tanggal_db, "%Y-%m-%d")
                hari = HARI_DICT.get(dt.weekday(), "")
            except Exception:
                pass
            
        # 2. Parsing Kolom DOSEN & MATAKULIAH (Mendukung Tailwind modern BAAK, Bootstrap lama, dan Team Teaching)
        kode_mk, nama_mk, kelas = "", "", ""
        dosen_list = []

        divs = cols[2].find_all('div', recursive=False)
        if not divs:
            divs = cols[2].find_all('div')

        course_div = None
        if divs:
            # Cari div yang memuat '::' sebagai penanda spesifik mata kuliah & kelas
            for d in divs:
                d_text = re.sub(r'\s+', ' ', d.get_text(' ', strip=True))
                if '::' in d_text:
                    course_div = d
                    break

            if course_div:
                # Semua div selain div mata kuliah adalah nama dosen (termasuk bila dosen > 1 / team teaching)
                for d in divs:
                    if d is course_div:
                        continue
                    d_text = re.sub(r'\s+', ' ', d.get_text(' ', strip=True))
                    if d_text and d_text not in dosen_list:
                        dosen_list.append(d_text)

                c_text = re.sub(r'\s+', ' ', course_div.get_text(' ', strip=True))
                kode_mk, nama_mk = [x.strip() for x in c_text.split('::', 1)]
                kelas = kode_mk
            else:
                # Fallback jika tidak ditemukan tanda '::'
                if len(divs) >= 2:
                    for d in divs[:-1]:
                        d_text = re.sub(r'\s+', ' ', d.get_text(' ', strip=True))
                        if d_text and d_text not in dosen_list:
                            dosen_list.append(d_text)
                    nama_mk = re.sub(r'\s+', ' ', divs[-1].get_text(' ', strip=True))
                elif len(divs) == 1:
                    nama_mk = re.sub(r'\s+', ' ', divs[0].get_text(' ', strip=True))

        # Fallback multi-tag jika dosen_list masih belum terisi (format Bootstrap span.font-weight-bold / fw-bold / b / strong)
        if not dosen_list:
            dosen_els = cols[2].find_all(
                ['span', 'b', 'strong', 'div', 'p'],
                class_=lambda c: c and any(k in str(c) for k in ['font-weight-bold', 'fw-bold', 'font-semibold', 'text-slate-900', 'font-bold'])
            )
            if not dosen_els:
                dosen_els = cols[2].find_all(['b', 'strong', 'span'])

            for el in dosen_els:
                t = re.sub(r'\s+', ' ', el.get_text(' ', strip=True))
                if t and '::' not in t and t != nama_mk and t != kode_mk and t not in dosen_list:
                    dosen_list.append(t)

        nama_dosen = ", ".join(dosen_list).strip()
        
        # 3. Parsing Kolom RUANG (Kampus Kobar, Labor 1.9)
        ruang_raw = cols[3].text.strip()
        kampus, nama_ruangan = "", ""
        if "," in ruang_raw:
            parts = [x.strip() for x in ruang_raw.split(",")]
            kampus = parts[0]
            nama_ruangan = ", ".join(parts[1:])
        else:
            nama_ruangan = ruang_raw

        # Normalisasi kampus: hapus kata 'Kampus ' (cukup 'Thehok' atau 'Kobar')
        kampus = re.sub(r'\bKampus\s+', '', kampus, flags=re.I).strip()
        # Normalisasi ruang: 3.1 dan 3.4 S1 Thehok adalah Laboratorium SK (kecuali S2 / B3.4)
        if 'b3.4' not in nama_ruangan.lower() and not any(p in (kampus + " " + nama_ruangan).lower() for p in ['pasca', 's2']):
            nama_ruangan = re.sub(r'\b(?:(?:R\.|Ruang|Ruangan)\s*)?(?:Praktek|Labor|Lab)?\s*(3\.[14])\b', r'Labor \1', nama_ruangan, flags=re.I)
            
        # 4. Parsing Kolom STATUS (TM, OL, CC) - Abaikan catatan <sup>Updated By: ...</sup>
        status_raw = "OnSchedule (TM)"
        if len(cols) > 4:
            status_span = cols[4].find('span')
            if status_span and status_span.get_text(strip=True):
                status_raw = status_span.get_text(" ", strip=True)
            else:
                status_parts = [
                    str(s).strip() for s in cols[4].strings
                    if s.parent and s.parent.name != 'sup' and str(s).strip()
                ]
                status_raw = " ".join(status_parts) if status_parts else cols[4].get_text(" ", strip=True)
        status_lower = status_raw.lower()
        if re.search(r'\b(?:cc|cancel|batal)\b', status_lower):
            status_jadwal = "Cancel"
            metode = "CC"
        elif re.search(r'\b(?:ol|online|daring)\b', status_lower):
            status_jadwal = "Online"
            metode = "OL"
        else:
            # Default perkuliahan adalah Tatap Muka (TM) / OnSchedule
            status_jadwal = "OnSchedule"
            metode = "TM"

        hasil_scraping.append({
            "hari": hari,
            "tanggal": tanggal_db,
            "jam": jam,
            "dosen": nama_dosen,
            "kode_mk": kode_mk,
            "nama_mk": nama_mk,
            "kelas": kelas,
            "kampus": kampus,
            "ruangan": nama_ruangan,
            "status": status_jadwal,
            "metode": metode,
            "semester": final_sem
        })
        
    return hasil_scraping

_curriculum_sks_cache = None

def load_curriculum_sks_cache(conn=None):
    """Memuat pemetaan SKS kurikulum dari database ke memori untuk lookup super cepat."""
    global _curriculum_sks_cache
    cache_sem = {}
    cache_prodi = {}
    cache_name = {}
    close_at_end = False
    try:
        if conn is None:
            conn = get_db()
            close_at_end = True
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT prodi, nama_mk, sks, semester_angka FROM kurikulum_mata_kuliah")
        for row in cursor.fetchall():
            p = (row.get('prodi') or '').strip().upper()
            nm = (row.get('nama_mk') or '').strip().lower()
            sks = int(row.get('sks') or 3)
            sem_angka = row.get('semester_angka')
            if sem_angka is not None:
                try:
                    cache_sem[(nm, p, int(sem_angka))] = sks
                except (ValueError, TypeError):
                    pass
            # Prefer higher SKS (e.g. 3 SKS over 2 SKS) for general prodi lookup if conflicting
            if (nm, p) not in cache_prodi or sks >= 3:
                cache_prodi[(nm, p)] = sks
            if nm not in cache_name or sks >= 3:
                cache_name[nm] = sks
        cursor.close()
    except Exception as e:
        print(f"[Curriculum Cache Warning] {e}")
    finally:
        if close_at_end and conn and conn.is_connected():
            conn.close()
            
    _curriculum_sks_cache = {
        'sem': cache_sem,
        'prodi': cache_prodi,
        'name': cache_name
    }
    return _curriculum_sks_cache

def extract_prodi_from_kelas(kelas: str) -> str | None:
    """Mengekstrak kode program studi dari kode kelas (contoh: 04PS1 -> SI, 05PT4 -> TI, 02PK1 -> SK)."""
    if not kelas or not isinstance(kelas, str):
        return None
    m = re.search(r'\d{2}[A-Za-z]([A-Za-z])', kelas)
    if m:
        c = m.group(1).upper()
        if c == 'T': return 'TI'
        if c == 'S': return 'SI'
        if c == 'K': return 'SK'
        if c in ('M', 'W'): return 'MANAJEMEN'
        if c == 'A': return 'AKUNTANSI'
        if c == 'B': return 'BISNIS'
    return None

def extract_semester_from_kelas(kelas: str) -> int | None:
    """Mengekstrak semester mahasiswa dari kode kelas (contoh: 01PT7 -> 7, 02PS4 -> 4, 05SK6 -> 6)."""
    if not kelas or not isinstance(kelas, str):
        return None
    m = re.search(r'\d{2}[A-Za-z]{2}(\d+)', kelas.strip())
    if m:
        try:
            return int(m.group(1))
        except (ValueError, TypeError):
            pass
    return None

TWO_SKS_PATTERNS = [
    'pemrograman mobile', 'basic computer', 'bahasa inggris', 'kecakapan antar personal',
    'kecakapan antar personil', 'matematika diskrit', 'kewarganegaraan', 'pend. kewarganegaraan',
    'pendidikan kewarganegaraan', 'pend. pancasila', 'pendidikan pancasila', 'pendidikan agama',
    'komputer dan masyarakat', 'kalkulus', 'kewirausahaan', 'rekayasa perangkat lunak',
    'toefl', 'pengantar akuntansi', 'pengantar bisnis', 'pasar keuangan', 'hukum bisnis',
    'pengantar sistem komputer', 'socialpreneurship', 'knowledge management', 'analisa kinerja',
    'perilaku konsumen', 'praktikum', 'manajemen stratejik', 'manajemen strategik',
    'pengantar ekonomi', 'sistem digital', 'sistem informasi manajemen', 'strategi bisnis',
    'tata kelola sistem informasi', 'manajemen mutu', 'manajemen proyek tik',
    'pengantar teknologi informasi', 'pengantar audit', 'pengantar manajemen',
    'pengantar kewirausahaan', 'pengantar cloud', 'pengantar mekatronika',
    'etika profesi', 'komunikasi bisnis', 'logika matematika', 'aljabar linear',
    'arsitektur dan org', 'arsitektur dan organisasi', 'sistem operasi',
    'analisa numerik', 'teori bahasa dan automata', 'laboratorium kewirausahaan',
    'laboraturium kewirausahaan', 'analisis laporan keuangan', 'seni pentas',
    'dinamika kewirausahaan', 'kepemimpinan dan pengembangan organisasi'
]

def get_class_sks(nama_mk: str, kelas: str = None) -> int:
    """Mengembalikan bobot SKS dari suatu mata kuliah (2, 3, 4, dll) berdasarkan kurikulum."""
    if not nama_mk or not isinstance(nama_mk, str):
        return 3
    nm = nama_mk.strip().lower()
    
    global _curriculum_sks_cache
    if _curriculum_sks_cache is None:
        load_curriculum_sks_cache()
        
    prodi = extract_prodi_from_kelas(kelas)
    sem_num = extract_semester_from_kelas(kelas)
    if _curriculum_sks_cache:
        # 1. Cek kurikulum spesifik prodi DAN semester angka mahasiswa (misal: Manajemen Proyek 01PT7 -> Semester 7 -> 3 SKS)
        if prodi and sem_num is not None and (nm, prodi, sem_num) in _curriculum_sks_cache.get('sem', {}):
            return _curriculum_sks_cache['sem'][(nm, prodi, sem_num)]
        # 2. Cek kurikulum spesifik prodi
        if prodi and (nm, prodi) in _curriculum_sks_cache.get('prodi', {}):
            return _curriculum_sks_cache['prodi'][(nm, prodi)]
        # 3. Cek kurikulum nama umum
        if nm in _curriculum_sks_cache.get('name', {}):
            return _curriculum_sks_cache['name'][nm]
            
    # Pola kata kunci mata kuliah 2 SKS umum (lintas prodi)
    for pat in TWO_SKS_PATTERNS:
        if pat in nm:
            return 2
            
    # Proyek / Skripsi / Tugas Akhir
    if 'tugas akhir' in nm or 'skripsi' in nm:
        return 6
    if 'proyek penelitian' in nm or 'capstone' in nm:
        return 4
        
    return 3

def get_class_duration(nama_mk: str, kelas: str = None) -> int:
    """Mengembalikan durasi perkuliahan dalam menit berbasis SKS (2 SKS = 90 menit, 3 SKS = 135 menit)."""
    sks = get_class_sks(nama_mk, kelas)
    if sks == 2:
        return 90
    elif sks == 3:
        return 135
    elif sks == 4:
        return 180
    elif sks == 1:
        return 45
    elif sks == 6:
        return 270
    return sks * 45

def is_lab(nama_ruangan):
    if not nama_ruangan: return False
    name = nama_ruangan.lower()
    # Ruang S2 / Gedung Pasca B3.4 adalah ruang kelas biasa, bukan labor
    if 'b3.4' in name or ('pasca' in name and 'b2.3' not in name) or ('s2' in name and 'b2.3' not in name):
        return False
    # Ruang 3.1 dan 3.4 Thehok adalah Laboratorium SK
    if re.search(r'\b3\.[14]\b', name) and '3.10' not in name:
        return True
    if 'b2.3' in name:
        return True
    return 'lab' in name or 'cisco' in name or 'praktek' in name

def format_room_clean(room_name: str) -> str:
    if not room_name:
        return ""
    r = str(room_name).strip()
    # 3.1 dan 3.4 S1 Thehok adalah Laboratorium SK (kecuali S2 / Gedung Pasca B3.4 yang merupakan ruang kelas)
    if 'b3.4' not in r.lower() and 'pasca' not in r.lower() and 's2' not in r.lower():
        r = re.sub(r'\b(?:(?:R\.|Ruang|Ruangan)\s*)?(?:Praktek|Labor|Lab)?\s*(3\.[14])\b', r'Labor \1', r, flags=re.IGNORECASE)
    # Bersihkan prefix "Ruang " atau "R. " sebelum "R.", "Labor", "Lab", atau "Ruang"
    r = re.sub(r'^(?:(?:Ruang|R\.)\s+)+(?=R\b|R\.|Labor|Lab|Ruang)', '', r, flags=re.IGNORECASE)
    # Jika "Ruang 4.9" -> "R. 4.9"
    r = re.sub(r'^Ruang\s+(\d)', r'R. \1', r, flags=re.IGNORECASE)
    # Hapus kata "Kampus " di dalam kurung: misal (Kampus Thehok) -> (Thehok)
    r = re.sub(r'\(Kampus\s+(Thehok|Kobar)\)', r'(\1)', r, flags=re.IGNORECASE)
    return r

def extract_room_from_notification(pesan: str) -> str:
    if not pesan:
        return ""
    p = str(pesan).strip()
    m = re.search(r'JEDA(?:\s+[A-Z]+)?(?:\s*\([^)]*\))?:\s*(?:Ruang\s+)?([^\n\r:]+?)\s+kosong', p, re.I)
    if m:
        return format_room_clean(m.group(1).strip())
    m = re.search(r'dipindahkan\s+MASUK\s+ke\s+([^\n\r,]+?)(?:\s*\(sebelumnya|\.\s+[A-Z]|\.$|$)', p, re.I)
    if m:
        return format_room_clean(m.group(1).strip())
    m = re.search(r'dipindahkan\s+KELUAR\s+dari\s+([^\n\r,]+?)\s+ke\s+', p, re.I)
    if m:
        return format_room_clean(m.group(1).strip())
    # Format ruangan spesifik setelah kata 'di' atau 'ke' (mencegah salah tangkap kata 'di' pada nama mata kuliah)
    m = re.search(r'\b(?:di|ke)\s+((?:R\.\s*|Ruang\s*|Labor\s*|Lab\s*)\d+\.\d+(?:\s*\((?:Thehok|Kobar)\))?)', p, re.I)
    if m:
        return format_room_clean(m.group(1).strip())
    m = re.search(r'\b((?:R\.\s*|Ruang\s*|Labor\s*|Lab\s*)\d+\.\d+(?:\s*\((?:Thehok|Kobar)\))?)', p, re.I)
    if m:
        return format_room_clean(m.group(1).strip())
    m = re.search(r'\bdi\s+((?:R\.|Ruang|Labor|Lab|S2|Cisco)[^\n\r,]+?)\s+(?:pada|dialihkan|dibatalkan|kembali|\.\s+[A-Z]|\.$)', p, re.I)
    if m:
        return format_room_clean(m.group(1).strip())
    return ""

def extract_time_from_notification(pesan: str) -> str:
    if not pesan:
        return ""
    p = str(pesan)
    m = re.search(r'(?:jam|pada)\s+([0-2]?[0-9]:[0-5][0-9])', p, re.I)
    if m:
        return m.group(1)
    m_range = re.search(r'([0-2]?[0-9]:[0-5][0-9])\s*-\s*([0-2]?[0-9]:[0-5][0-9])', p)
    if m_range:
        return m_range.group(2)
    m_fall = re.search(r'\b([0-2]?[0-9]:[0-5][0-9])\b', p)
    if m_fall:
        return m_fall.group(1)
    return ""

def parse_time_to_minutes(time_str: str):
    if not time_str or ':' not in str(time_str):
        return None
    try:
        parts = str(time_str).strip().split(':')
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return None

def _parse_time_to_minutes(jam_val):
    if jam_val is None:
        return None
    if hasattr(jam_val, 'total_seconds'):
        return int(jam_val.total_seconds()) // 60
    if hasattr(jam_val, 'hour') and hasattr(jam_val, 'minute'):
        return jam_val.hour * 60 + jam_val.minute
    s = str(jam_val).strip()
    if ':' in s:
        try:
            parts = s.split(':')
            return int(parts[0]) * 60 + int(parts[1])
        except Exception:
            return None
    return None


def mark_override_extra_classes(cursor, table_name="jadwal_temp", target_date=None, target_semester=None):
    """
    Mendeteksi kelas Tatap Muka (TM) yang mengisi slot ruangan kosong karena jadwal reguler
    pada tanggal, ruangan, dan rentang jam yang sama berstatus Online (OL) atau Batal (CC).
    Otomatis menandai status_jadwal kelas TM tersebut menjadi 'Tambahan' agar konsisten
    di dashboard web maupun notifikasi WhatsApp.
    """
    if table_name not in ("jadwal_temp", "jadwal", "jadwal_permanent"):
        return 0
    pk_col = "id_temp" if table_name == "jadwal_temp" else ("id_jadwal" if table_name == "jadwal" else "id")
    conditions = ["id_ruangan IS NOT NULL", "jam IS NOT NULL"]
    params = []
    if target_date:
        conditions.append("tanggal = %s")
        params.append(target_date)
    if target_semester:
        conditions.append("semester = %s")
        params.append(target_semester)

    where_sql = " AND ".join(conditions)
    try:
        cursor.execute(f"""
            SELECT {pk_col}, tanggal, id_ruangan, jam, nama_mk, kelas, status_jadwal, metode_pembelajaran
            FROM {table_name}
            WHERE {where_sql}
        """, tuple(params))
        rows = cursor.fetchall()
    except Exception:
        return 0

    grouped = collections.defaultdict(list)
    for r in rows:
        if isinstance(r, dict):
            row_id = r.get(pk_col)
            tgl = str(r.get('tanggal') or '')[:10]
            id_r = r.get('id_ruangan')
            jam_v = r.get('jam')
            mk = r.get('nama_mk') or ''
            kls = r.get('kelas') or ''
            st = (r.get('status_jadwal') or '').strip()
            met = (r.get('metode_pembelajaran') or '').strip().upper()
        else:
            row_id, tgl_v, id_r, jam_v, mk, kls, st_v, met_v = r
            tgl = str(tgl_v or '')[:10]
            mk = mk or ''
            kls = kls or ''
            st = (st_v or '').strip()
            met = (met_v or '').strip().upper()

        start_m = _parse_time_to_minutes(jam_v)
        if start_m is None or not id_r:
            continue
        dur = get_class_duration(mk, kls)
        end_m = start_m + dur
        st_low = st.lower()
        is_non_phys = (
            met in ('OL', 'CC')
            or 'online' in st_low
            or 'daring' in st_low
            or 'cancel' in st_low
            or 'batal' in st_low
        )
        grouped[(tgl, id_r)].append({
            'id': row_id,
            'start': start_m,
            'end': end_m,
            'st_low': st_low,
            'is_non_phys': is_non_phys,
        })

    ids_to_mark = []
    for _, items in grouped.items():
        if len(items) < 2:
            continue
        non_phys_list = [x for x in items if x['is_non_phys']]
        if not non_phys_list:
            continue
        for item in items:
            if item['is_non_phys']:
                continue
            if any(k in item['st_low'] for k in ('tambahan', 'pengganti', 'perubahan', 'pindah', 'cancel', 'batal')):
                continue
            has_overlap_with_empty = any(
                (item['start'] < np_it['end']) and (np_it['start'] < item['end'])
                for np_it in non_phys_list
            )
            if has_overlap_with_empty:
                ids_to_mark.append(item['id'])

    if ids_to_mark:
        placeholders = ", ".join(["%s"] * len(ids_to_mark))
        cursor.execute(
            f"UPDATE {table_name} SET status_jadwal = 'Tambahan' WHERE {pk_col} IN ({placeholders})",
            tuple(ids_to_mark)
        )
    return len(ids_to_mark)


def calculate_and_save_gaps(conn, cursor, target_date, target_semester=None):
    sem_final = target_semester or get_active_semester(conn, cursor)
    cursor.execute("DELETE FROM notifikasi_lab WHERE tanggal = %s AND tipe_notif = 'JEDA' AND semester = %s", (target_date, sem_final))
    
    # Deteksi waktu saat ini jika target_date adalah hari ini
    now_dt = datetime.now()
    is_today = (target_date == now_dt.strftime('%Y-%m-%d'))
    current_min = (now_dt.hour * 60 + now_dt.minute) if is_today else -1

    cursor.execute("""
        SELECT j.jam, r.nama_ruangan, r.kampus, j.nama_mk, j.kelas
        FROM jadwal j
        JOIN ruangan r ON j.id_ruangan = r.id_ruangan
        WHERE j.tanggal = %s AND j.semester = %s 
          AND (j.metode_pembelajaran NOT IN ('CC', 'OL') OR j.metode_pembelajaran IS NULL)
          AND (j.status_jadwal NOT IN ('CC', 'Batal') OR j.status_jadwal IS NULL)
        ORDER BY r.nama_ruangan, j.jam
    """, (target_date, sem_final))
    schedules = cursor.fetchall()
    
    room_schedules = {}
    for row in schedules:
        if isinstance(row, dict):
            jam = row.get('jam')
            nama_ruangan = row.get('nama_ruangan')
            lokasi = row.get('kampus')
            nama_mk = row.get('nama_mk')
            kelas = row.get('kelas', '')
        else:
            jam, nama_ruangan, lokasi, nama_mk, kelas = row

        if not nama_ruangan or not jam: continue
        ruang_lengkap = f"{nama_ruangan} ({lokasi})" if lokasi else nama_ruangan
        if ruang_lengkap not in room_schedules:
            room_schedules[ruang_lengkap] = []
        
        # Support timedelta, time, or string time types
        if hasattr(jam, 'total_seconds'):
            total_seconds = int(jam.total_seconds())
            start_min = total_seconds // 60
        elif hasattr(jam, 'hour') and hasattr(jam, 'minute'):
            start_min = jam.hour * 60 + jam.minute
        elif isinstance(jam, str) and ':' in jam:
            parts = jam.split(':')
            start_min = int(parts[0]) * 60 + int(parts[1])
        else:
            continue

        end_min = start_min + get_class_duration(nama_mk, kelas)
        
        h = start_min // 60
        m = start_min % 60
        jam_str = f"{h:02d}:{m:02d}"
        
        room_schedules[ruang_lengkap].append({
            'jam': jam_str, 'nama_mk': nama_mk, 'start': start_min, 'end': end_min
        })
            
    # Track generated gap intervals per room to prevent duplicate notifications:
    # clean_room -> list of dict: {'start': int, 'end': int, 'has_note': bool, 'pesan': str}
    recorded_gaps = collections.defaultdict(list)

    # 1. Deteksi ruangan/lab yang memiliki kelas non-fisik (OL dan CC) di tanggal ini
    cursor.execute("""
        SELECT j.jam, r.nama_ruangan, r.kampus, j.nama_mk, j.kelas, j.metode_pembelajaran, j.status_jadwal
        FROM jadwal j
        JOIN ruangan r ON j.id_ruangan = r.id_ruangan
        WHERE j.tanggal = %s AND j.semester = %s
          AND (
            j.metode_pembelajaran IN ('OL', 'CC') 
            OR j.status_jadwal IN ('CC', 'Cancel', 'Batal')
          )
        ORDER BY r.nama_ruangan, j.jam
    """, (target_date, sem_final))
    non_phys_rows = cursor.fetchall()

    non_phys_by_room = {}
    for row in non_phys_rows:
        if isinstance(row, dict):
            jam = row.get('jam')
            nama_ruangan = row.get('nama_ruangan')
            lokasi = row.get('kampus')
            nama_mk = row.get('nama_mk')
            kelas = row.get('kelas', '')
            metode = row.get('metode_pembelajaran', '')
            status = row.get('status_jadwal', '')
        else:
            jam, nama_ruangan, lokasi, nama_mk, kelas, metode, status = row

        if not nama_ruangan or not jam: continue
        ruang_lengkap = f"{nama_ruangan} ({lokasi})" if lokasi else nama_ruangan

        if hasattr(jam, 'total_seconds'):
            start_min = int(jam.total_seconds()) // 60
        elif hasattr(jam, 'hour'):
            start_min = jam.hour * 60 + jam.minute
        elif isinstance(jam, str) and ':' in jam:
            parts = jam.split(':')
            start_min = int(parts[0]) * 60 + int(parts[1])
        else:
            continue

        end_min = start_min + get_class_duration(nama_mk, kelas)
        is_cc = (metode == 'CC' or str(status).lower() in ('cc', 'cancel', 'batal'))
        item_type = 'CC' if is_cc else 'OL'

        if ruang_lengkap not in non_phys_by_room:
            non_phys_by_room[ruang_lengkap] = []

        h = start_min // 60
        m = start_min % 60
        jam_str = f"{h:02d}:{m:02d}"

        non_phys_by_room[ruang_lengkap].append({
            'start': start_min,
            'end': end_min,
            'jam': jam_str,
            'nama_mk': nama_mk,
            'kelas': kelas,
            'type': item_type,
            'nama_ruangan': nama_ruangan,
            'lokasi': lokasi
        })

    # Generate JEDA untuk blok kelas OL / CC yang durasinya >= 90 menit terlebih dahulu (lebih detail karena ada catatan alasan)
    for room, item_list in non_phys_by_room.items():
        item_list = sorted(item_list, key=lambda x: x['start'])
        
        # Kelompokkan kelas non-fisik yang berurutan (jeda <= 30 menit antar kelas)
        blocks = []
        curr_block = [item_list[0]]
        for i in range(1, len(item_list)):
            prev = curr_block[-1]
            curr = item_list[i]
            if curr['start'] <= prev['end'] + 30:
                curr_block.append(curr)
            else:
                blocks.append(curr_block)
                curr_block = [curr]
        if curr_block:
            blocks.append(curr_block)

        clean_room = format_room_clean(room)
        is_lab_room = is_lab(clean_room)
        phys_scheds = room_schedules.get(room, [])

        for b in blocks:
            b_start = b[0]['start']
            b_end = b[-1]['end']
            
            # Jika target_date adalah hari ini dan jeda sudah selesai di masa lalu, JANGAN GENERATE!
            if is_today and b_end <= current_min:
                continue

            # Cek apakah blok ini tumpang tindih dengan kelas tatap muka fisik
            overlaps_tm = False
            for ps in phys_scheds:
                if not (b_end <= ps['start'] or b_start >= ps['end']):
                    overlaps_tm = True
                    break
            if overlaps_tm:
                continue

            gap_min = b_end - b_start
            if gap_min >= 90:
                hours = gap_min // 60
                mins = gap_min % 60
                dur_str = f"{hours} jam" + (f" {mins} mnt" if mins > 0 else "")
                tipe_jeda = "JEDA SINGKAT" if gap_min <= 120 else "JEDA PANJANG"
                sh = f"{b_start // 60:02d}:{b_start % 60:02d}"
                eh = f"{b_end // 60:02d}:{b_end % 60:02d}"

                has_ol = any(x['type'] == 'OL' for x in b)
                has_cc = any(x['type'] == 'CC' for x in b)
                if has_cc and not has_ol:
                    label = "Kuliah CC"
                elif has_cc and has_ol:
                    label = "Kuliah OL/CC"
                else:
                    label = "Kuliah OL"

                note = f" ({label}, lab siap digunakan)" if is_lab_room else f" ({label})"
                pesan = f"{tipe_jeda} ({dur_str}): {clean_room} kosong {sh} - {eh}{note}."
                
                cursor.execute("""
                    SELECT 1 FROM notifikasi_lab 
                    WHERE tanggal = %s AND semester = %s AND tipe_notif = 'JEDA' AND pesan = %s
                    LIMIT 1
                """, (target_date, sem_final, pesan))
                if not cursor.fetchone():
                    cursor.execute("INSERT INTO notifikasi_lab (tanggal, tipe_notif, pesan, semester) VALUES (%s, %s, %s, %s)", (target_date, 'JEDA', pesan, sem_final))
                
                recorded_gaps[clean_room].append({
                    'start': b_start, 'end': b_end, 'has_note': True, 'pesan': pesan
                })

    # 2. Generate JEDA dari jadwal fisik (Jeda Pagi & Jeda Antar Kelas)
    for room, scheds in room_schedules.items():
        if not scheds:
            continue
        scheds = sorted(scheds, key=lambda x: x['start'])
        clean_room = format_room_clean(room)
        is_lab_room = is_lab(clean_room)
        
        # A. Jeda Pagi: Jika kelas tatap muka pertama mulai >= 09:30 (jeda >= 90 menit dari jam operasional 08:00)
        first_cls = scheds[0]
        if first_cls['start'] - 480 >= 90:
            # Jika jeda pagi sudah selesai di masa lalu hari ini, jangan generate!
            if not (is_today and first_cls['start'] <= current_min):
                gap = first_cls['start'] - 480
                hours = gap // 60
                mins = gap % 60
                dur_str = f"{hours} jam" + (f" {mins} mnt" if mins > 0 else "")
                tipe_jeda = "JEDA SINGKAT" if gap <= 120 else "JEDA PANJANG"
                lab_note = f" (Buka Lab {first_cls['jam']})" if is_lab_room else ""
                pesan = f"{tipe_jeda} ({dur_str}): {clean_room} kosong 08:00 - {first_cls['jam']}{lab_note}."

                already_covered = any(
                    not (first_cls['start'] <= rg['start'] or 480 >= rg['end'])
                    for rg in recorded_gaps.get(clean_room, [])
                )
                if not already_covered:
                    cursor.execute("INSERT INTO notifikasi_lab (tanggal, tipe_notif, pesan, semester) VALUES (%s, %s, %s, %s)", (target_date, 'JEDA', pesan, sem_final))
                    recorded_gaps[clean_room].append({
                        'start': 480, 'end': first_cls['start'], 'has_note': False, 'pesan': pesan
                    })

        # B. Jeda Antar Kelas Fisik
        for i in range(len(scheds) - 1):
            curr = scheds[i]
            nxt = scheds[i+1]
            gap = nxt['start'] - curr['end']
            if gap >= 90:
                # Jika jeda antar kelas ini sudah selesai di masa lalu hari ini, jangan generate!
                if is_today and nxt['start'] <= current_min:
                    continue

                hours = gap // 60
                mins = gap % 60
                dur_str = f"{hours} jam" + (f" {mins} mnt" if mins > 0 else "")
                tipe_jeda = "JEDA SINGKAT" if gap <= 120 else "JEDA PANJANG"
                
                eh = curr['end'] // 60
                em = curr['end'] % 60
                end_str = f"{eh:02d}:{em:02d}"
                
                pesan = f"{tipe_jeda} ({dur_str}): {clean_room} kosong {end_str} - {nxt['jam']}."

                # Cek apakah interval ini sudah tercakup oleh notifikasi OL/CC yang lebih detail sebelumnya
                already_covered = any(
                    not (nxt['start'] <= rg['start'] or curr['end'] >= rg['end'])
                    for rg in recorded_gaps.get(clean_room, [])
                )
                if not already_covered:
                    cursor.execute("INSERT INTO notifikasi_lab (tanggal, tipe_notif, pesan, semester) VALUES (%s, %s, %s, %s)", (target_date, 'JEDA', pesan, sem_final))
                    recorded_gaps[clean_room].append({
                        'start': curr['end'], 'end': nxt['start'], 'has_note': False, 'pesan': pesan
                    })

    conn.commit()

def ensure_permanent_table_exists(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS jadwal_permanent (
            id_jadwal_permanent INT AUTO_INCREMENT PRIMARY KEY,
            tanggal DATE NOT NULL,
            hari VARCHAR(20) NOT NULL,
            jam TIME NOT NULL,
            id_dosen INT,
            kode_mk VARCHAR(50),
            nama_mk VARCHAR(150),
            kelas VARCHAR(50),
            id_ruangan INT,
            status_jadwal VARCHAR(50) DEFAULT 'OnSchedule',
            metode_pembelajaran ENUM('TM', 'OL', 'CC') DEFAULT 'TM',
            semester VARCHAR(50) DEFAULT 'Genap 2025',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            fingerprint VARCHAR(64) GENERATED ALWAYS AS (
                MD5(CONCAT_WS('#', tanggal, jam, COALESCE(id_ruangan, 0), COALESCE(kelas, ''), COALESCE(kode_mk, ''), COALESCE(nama_mk, ''), COALESCE(semester, '')))
            ) STORED UNIQUE,
            KEY idx_perm_dosen (id_dosen),
            KEY idx_perm_mk (kode_mk),
            KEY idx_perm_ruangan (id_ruangan),
            KEY idx_perm_semester (semester),
            KEY idx_perm_tgl_sem (tanggal, semester)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
    """)

def sync_temp_to_permanent(conn, cursor, target_semester=None):
    """
    Menyinkronkan dan mengarsipkan seluruh data dari jadwal_temp ke jadwal_permanent.
    Tabel jadwal_permanent kebal terhadap penghapusan dan menjaga keutuhan riwayat data.
    Menggunakan stored unique fingerprint untuk mencegah duplikasi sekaligus memperbarui status jika ada revisi.
    """
    try:
        ensure_permanent_table_exists(cursor)
        if target_semester:
            query = """
                INSERT INTO jadwal_permanent (
                    tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester
                )
                SELECT DISTINCT
                    tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester
                FROM jadwal_temp
                WHERE semester = %s AND tanggal IS NOT NULL
                ON DUPLICATE KEY UPDATE
                    status_jadwal = VALUES(status_jadwal),
                    metode_pembelajaran = VALUES(metode_pembelajaran),
                    id_dosen = VALUES(id_dosen),
                    id_ruangan = VALUES(id_ruangan),
                    nama_mk = VALUES(nama_mk),
                    updated_at = CURRENT_TIMESTAMP;
            """
            cursor.execute(query, (target_semester,))
        else:
            query = """
                INSERT INTO jadwal_permanent (
                    tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester
                )
                SELECT DISTINCT
                    tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester
                FROM jadwal_temp
                WHERE tanggal IS NOT NULL
                ON DUPLICATE KEY UPDATE
                    status_jadwal = VALUES(status_jadwal),
                    metode_pembelajaran = VALUES(metode_pembelajaran),
                    id_dosen = VALUES(id_dosen),
                    id_ruangan = VALUES(id_ruangan),
                    nama_mk = VALUES(nama_mk),
                    updated_at = CURRENT_TIMESTAMP;
            """
            cursor.execute(query)
        conn.commit()
    except Exception as e:
        print(f"[Permanent Sync Warning] Gagal arsip ke jadwal_permanent: {e}")

def create_temp_table(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS jadwal_temp (
            id_jadwal int(11) NOT NULL AUTO_INCREMENT,
            tanggal date NOT NULL,
            hari varchar(20) NOT NULL,
            jam time NOT NULL,
            id_dosen int(11) DEFAULT NULL,
            kode_mk varchar(50) DEFAULT NULL,
            nama_mk varchar(100) DEFAULT NULL,
            kelas varchar(20) DEFAULT NULL,
            id_ruangan int(11) DEFAULT NULL,
            status_jadwal varchar(50) DEFAULT NULL,
            metode_pembelajaran varchar(50) DEFAULT NULL,
            semester varchar(50) DEFAULT 'Genap 2025',
            PRIMARY KEY (id_jadwal)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """)
    try:
        cursor.execute("ALTER TABLE jadwal_temp ADD COLUMN semester varchar(50) DEFAULT 'Genap 2025'")
    except Exception:
        pass

def save_to_db(data, target_date=None, page="1", target_semester=None):
    try:
        conn = get_db()
        cursor = conn.cursor(buffered=True)
        create_temp_table(cursor)
        
        sem_default = target_semester or (data[0].get('semester') if data else None) or get_active_semester(conn, cursor)
        ensure_semester_exists(sem_default, conn=conn, cursor=cursor)

        # Hapus data temporary jika halaman 1 (hanya untuk semester terkait)
        if target_date and str(page) == "1":
            cursor.execute("DELETE FROM jadwal_temp WHERE tanggal = %s AND semester = %s", (target_date, sem_default))
        elif not target_date and str(page) == "1":
            cursor.execute("DELETE FROM jadwal_temp WHERE semester = %s", (sem_default,))
            
        for item in data:
            # Insert atau ignore dosen (dengan auto-healing jika data dosen hilang/kosong)
            raw_dosen = (item.get('dosen') or '').strip()
            if raw_dosen and raw_dosen != '-':
                cursor.execute("SELECT id_dosen FROM dosen WHERE nama_dosen = %s", (raw_dosen,))
                res = cursor.fetchone()
                if not res:
                    cursor.execute("INSERT INTO dosen (nama_dosen) VALUES (%s)", (raw_dosen,))
                    id_dosen = cursor.lastrowid
                else:
                    id_dosen = res[0]
            else:
                id_dosen = None

            # Fallback auto-healing dosen jika id_dosen kosong tetapi kelas tersedia
            if id_dosen is None and item.get('kelas'):
                sem_check = item.get('semester') or sem_default
                cursor.execute("""
                    SELECT id_dosen FROM jadwal 
                    WHERE kelas = %s AND id_dosen IS NOT NULL AND (semester = %s OR %s IS NULL)
                    LIMIT 1
                """, (item['kelas'], sem_check, sem_check))
                res_heal = cursor.fetchone()
                if not res_heal:
                    cursor.execute("""
                        SELECT id_dosen FROM jadwal_permanent 
                        WHERE kelas = %s AND id_dosen IS NOT NULL AND (semester = %s OR %s IS NULL)
                        LIMIT 1
                    """, (item['kelas'], sem_check, sem_check))
                    res_heal = cursor.fetchone()
                if res_heal:
                    id_dosen = res_heal[0]

            # Insert atau ignore mata_kuliah
            if item.get('kode_mk'):
                cursor.execute("SELECT kode_mk FROM mata_kuliah WHERE kode_mk = %s", (item['kode_mk'],))
                res = cursor.fetchone()
                if not res:
                    cursor.execute("INSERT INTO mata_kuliah (kode_mk, nama_mk) VALUES (%s, %s)", (item['kode_mk'], item.get('nama_mk', '')))
                kode_mk = item['kode_mk']
            else:
                kode_mk = None

            # Insert atau ignore ruangan
            if item.get('ruangan'):
                r_item = item['ruangan']
                # Pastikan ruang 3.1 dan 3.4 S1 Thehok selalu dicatat sebagai Laboratorium SK
                if 'b3.4' not in r_item.lower() and not any(p in (item.get('kampus', '') + " " + r_item).lower() for p in ['pasca', 's2']):
                    r_item = re.sub(r'\b(?:(?:R\.|Ruang|Ruangan)\s*)?(?:Praktek|Labor|Lab)?\s*(3\.[14])\b', r'Labor \1', r_item, flags=re.I)
                alt_ruangan = r_item.replace('Labor ', 'R. ') if 'Labor ' in r_item else r_item.replace('R. ', 'Labor ')
                cursor.execute("SELECT id_ruangan FROM ruangan WHERE (nama_ruangan = %s OR nama_ruangan = %s) AND kampus = %s", (r_item, alt_ruangan, item.get('kampus', '')))
                res = cursor.fetchone()
                if not res:
                    cursor.execute("INSERT INTO ruangan (kampus, nama_ruangan) VALUES (%s, %s)", (item.get('kampus', ''), r_item))
                    id_ruangan = cursor.lastrowid
                else:
                    id_ruangan = res[0]
            else:
                id_ruangan = None

            # Insert ke tabel jadwal_temp
            item_sem = item.get('semester') or sem_default
            tgl_final = item.get('tanggal') or target_date
            jam_final = item.get('jam') or "08:00"
            
            if tgl_final:
                query_jadwal = """
                    INSERT INTO jadwal_temp (tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
                cursor.execute(query_jadwal, (
                    tgl_final, item.get('hari', ''), jam_final, 
                    id_dosen, kode_mk, item.get('nama_mk', ''), item.get('kelas', ''), id_ruangan, 
                    item.get('status', 'OnSchedule'), item.get('metode', 'TM'), item_sem
                ))

        conn.commit()
        # Otomatis arsipkan data ke tabel permanen (kebal reset)
        sync_temp_to_permanent(conn, cursor, sem_default)
        print(f"Berhasil menyimpan {len(data)} jadwal ke database temporary & arsip permanen (Semester: {sem_default}).")
        
    except mysql.connector.Error as err:
        print(f"Error Database: {err}")
    finally:
        if 'conn' in locals() and conn.is_connected():
            cursor.close()
            conn.close()

NAMA_HARI_SCRAPER = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
NAMA_BULAN_SCRAPER = [
    "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember"
]

def format_tanggal_indo_scraper(tgl_val):
    """Format tanggal ke bahasa Indonesia manusiawi (contoh: Senin, 21 September 2026)."""
    try:
        if isinstance(tgl_val, (date, datetime)):
            d = tgl_val if isinstance(tgl_val, date) else tgl_val.date()
        else:
            d = datetime.strptime(str(tgl_val).strip(), "%Y-%m-%d").date()
        hari = NAMA_HARI_SCRAPER[d.weekday()]
        bulan = NAMA_BULAN_SCRAPER[d.month]
        return f"{hari}, {d.day} {bulan} {d.year}"
    except Exception:
        return str(tgl_val)

def dispatch_schedule_change_alerts(conn, cursor, detected_events):
    """
    Mengirimkan notifikasi WhatsApp otomatis kepada aslab/asmot yang ruangannya terdampak perubahan jadwal.
    Fitur & Proteksi:
    1. Safety Circuit Breaker: Jika >15 perubahan dalam 1 tanggal, hold WA blast (status CIRCUIT_BREAK).
    2. Quiet Hours Guard: Pada dini hari (00:00 - 06:59 WIB), notifikasi ditahan sebagai PENDING dan baru dikirim jam 07:00 pagi.
    3. Filter Perubahan Ruangan: Event PINDAH_MASUK & PINDAH_KELUAR TIDAK dikirim ke notifikasi chatbot WA.
    4. Jendela Waktu: Mencakup Hari Ini (H+0) hingga tanggal-tanggal mendatang (H+N) hasil scraper total malam hari.
    5. Deduplikasi: Berdasarkan fingerprint MD5 unik agar penerima tidak di-spam berulang kali.
    6. Strict 0 emoji format.
    """
    if not detected_events:
        return

    # Filter keluar perpindahan ruangan agar tidak dimunculkan di notifikasi chatbot WA
    filtered_events = [
        ev for ev in detected_events
        if ev.get('tipe_perubahan') not in ('PINDAH_MASUK', 'PINDAH_KELUAR')
    ]
    if not filtered_events:
        return

    events_by_date = collections.defaultdict(list)
    for ev in filtered_events:
        events_by_date[ev['tanggal']].append(ev)

    try:
        from zoneinfo import ZoneInfo
        now_wib = datetime.now(ZoneInfo("Asia/Jakarta"))
    except Exception:
        now_wib = datetime.utcnow() + timedelta(hours=7)
    today = now_wib.date()
    tomorrow = today + timedelta(days=1)
    is_quiet_hours = (now_wib.hour < 7)  # Jam 00:00 - 06:59 WIB ditahan hingga jam 07:00 pagi

    for t_date, ev_list in events_by_date.items():
        try:
            if isinstance(t_date, (date, datetime)):
                d_obj = t_date if isinstance(t_date, date) else t_date.date()
            else:
                d_obj = datetime.strptime(str(t_date).strip(), "%Y-%m-%d").date()
        except Exception:
            d_obj = None

        # 1. Circuit breaker guard (> 15 perubahan massal)
        is_circuit_break = len(ev_list) > 15
        if is_circuit_break:
            print(f"[Alert Circuit Breaker] Terdeteksi {len(ev_list)} perubahan pada tanggal {t_date}. Pengiriman WA ditahan demi keamanan.")

        # 2. Jendela waktu: Hari ini ke depan (>= today) pada jam tenang / full scrape; siang hari tetap tangkap perubahan mendatang
        is_active_window = (d_obj >= today) if d_obj else False

        for ev in ev_list:
            id_ruangan = ev.get('id_ruangan')
            if not id_ruangan:
                continue

            nama_ruang_ev = ev.get('nama_ruangan') or ''
            kampus_ev = ev.get('kampus') or ''
            # Abaikan gedung Pasca/S2 karena tidak dipegang Aslab/Asmot
            if 'pasca' in (nama_ruang_ev + ' ' + kampus_ev).lower() or 's2' in nama_ruang_ev.lower():
                continue

            cursor.execute("""
                SELECT id_aslab, nama_aslab, no_wa, wa_lid
                FROM asisten_lab
                WHERE id_ruangan = %s 
                  AND ((no_wa IS NOT NULL AND no_wa != '' AND no_wa != '-')
                    OR (wa_lid IS NOT NULL AND wa_lid != ''))
            """, (id_ruangan,))
            aslab_rows = cursor.fetchall()

            # Jika ruang kelas teori (bukan lab) dan belum ada penanggung jawab per ruangan, arahkan ke Asmot kampus terkait
            if not aslab_rows and not is_lab(nama_ruang_ev):
                cursor.execute("""
                    SELECT id_aslab, nama_aslab, no_wa, wa_lid
                    FROM asisten_lab
                    WHERE LOWER(role) = 'asmot'
                      AND (LOWER(kampus_tugas) = LOWER(%s) OR LOWER(kampus_tugas) = 'semua')
                      AND ((no_wa IS NOT NULL AND no_wa != '' AND no_wa != '-')
                        OR (wa_lid IS NOT NULL AND wa_lid != ''))
                """, (kampus_ev,))
                aslab_rows = cursor.fetchall()

            if not aslab_rows:
                aslab_targets = [(None, 'Sistem (Tanpa Aslab)', '-')]
            else:
                aslab_targets = []
                for row in aslab_rows:
                    t_target = row[3] if (row[3] and '@lid' in str(row[3])) else (row[2] or row[3] or '-')
                    aslab_targets.append((row[0], row[1], t_target))

            for id_aslab, nama_aslab, no_wa in aslab_targets:
                clean_no_wa = str(no_wa).strip()
                raw_fp = f"{t_date}_{ev['jam_str']}_{id_ruangan}_{ev.get('clean_kelas', '')}_{ev['tipe_perubahan']}_{ev.get('ruang_asal_tujuan') or ''}_{clean_no_wa}"
                fingerprint = hashlib.md5(raw_fp.encode('utf-8')).hexdigest()

                cursor.execute("SELECT id_log FROM log_notifikasi_perubahan WHERE fingerprint_event = %s LIMIT 1", (fingerprint,))
                if cursor.fetchone():
                    continue

                if d_obj == today:
                    hari_label = "Hari ini"
                elif d_obj == tomorrow:
                    hari_label = "Besok"
                else:
                    hari_label = format_tanggal_indo_scraper(d_obj or t_date)

                ruang_lengkap = format_room_clean(f"{ev['nama_ruangan']} ({ev['kampus']})" if ev.get('kampus') else ev['nama_ruangan'])
                dosen_str = ev.get('dosen') or '-'
                nama_mk = ev.get('nama_mk') or 'Mata Kuliah'
                kelas = ev.get('kelas') or '-'
                jam_str = ev.get('jam_str') or '00:00'
                ruang_asal_tujuan = ev.get('ruang_asal_tujuan') or ''

                tipe = ev['tipe_perubahan']
                if tipe == 'CC':
                    wa_text = (
                        f"*PEMBERITAHUAN PERUBAHAN JADWAL*\n"
                        f"Ruangan: {ruang_lengkap}\n"
                        f"Waktu: {hari_label} ({jam_str})\n\n"
                        f"Kelas *{nama_mk} ({kelas})* DIBATALKAN (CC) oleh dosen/BAAK.\n"
                        f"Status Ruangan: Ruangan kosong pada jam tersebut."
                    )
                elif tipe == 'OL':
                    wa_text = (
                        f"*PEMBERITAHUAN PERUBAHAN JADWAL*\n"
                        f"Ruangan: {ruang_lengkap}\n"
                        f"Waktu: {hari_label} ({jam_str})\n\n"
                        f"Kelas *{nama_mk} ({kelas})* dialihkan ke ONLINE (OL).\n"
                        f"Status Ruangan: Mahasiswa tidak menggunakan ruangan fisik."
                    )
                elif tipe == 'TM':
                    wa_text = (
                        f"*PEMBERITAHUAN PERUBAHAN JADWAL*\n"
                        f"Ruangan: {ruang_lengkap}\n"
                        f"Waktu: {hari_label} ({jam_str})\n\n"
                        f"Kelas *{nama_mk} ({kelas})* kembali TATAP MUKA (TM).\n"
                        f"Dosen: {dosen_str}\n"
                        f"Status Ruangan: Tolong persiapkan ruangan sesuai jadwal."
                    )
                elif tipe == 'TAMBAHAN':
                    wa_text = (
                        f"*PEMBERITAHUAN KELAS TAMBAHAN*\n"
                        f"Ruangan: {ruang_lengkap}\n"
                        f"Waktu: {hari_label} ({jam_str})\n\n"
                        f"Kelas TAMBAHAN: *{nama_mk} ({kelas})*.\n"
                        f"Dosen: {dosen_str}\n"
                        f"Status Ruangan: Ruangan akan digunakan, tolong persiapkan tepat waktu."
                    )
                else:
                    wa_text = (
                        f"*PEMBERITAHUAN PERUBAHAN JADWAL*\n"
                        f"Ruangan: {ruang_lengkap}\n"
                        f"Waktu: {hari_label} ({jam_str})\n\n"
                        f"Kelas *{nama_mk} ({kelas})* mengalami perubahan status ({tipe}).\n"
                        f"Dosen: {dosen_str}"
                    )

                if is_circuit_break:
                    status_kirim = 'CIRCUIT_BREAK'
                elif not is_active_window:
                    status_kirim = 'SKIPPED_FUTURE'
                elif clean_no_wa == '-' or not clean_no_wa:
                    status_kirim = 'FAILED'
                else:
                    status_kirim = 'PENDING'

                try:
                    cursor.execute("""
                        INSERT INTO log_notifikasi_perubahan 
                        (tanggal_kuliah, jam, id_ruangan, nama_mk, kelas, tipe_perubahan, ruang_asal_tujuan, no_wa_tujuan, status_kirim, pesan_terkirim, fingerprint_event)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        t_date, f"{jam_str}:00" if len(jam_str) == 5 else jam_str,
                        id_ruangan, nama_mk, kelas, tipe, ruang_asal_tujuan,
                        clean_no_wa, status_kirim, wa_text, fingerprint
                    ))
                    conn.commit()
                except Exception as db_err:
                    print(f"[Log Error] Gagal catat log perubahan jadwal: {db_err}")
                    continue

                # Seluruh pengiriman notifikasi WA ke Aslab/Asmot HANYA dilakukan pada HARI H (hari ini)
                # melalui check_and_notify_info_mase() (rekap wajib jam 07:00 WIB & perubahan realtime hari berjalan).
                # Perubahan untuk tanggal mendatang (> hari ini) cukup tersimpan sebagai PENDING di database
                # sampai harinya tiba, tidak perlu dikirimkan lebih awal ke Aslab maupun Asmot.

def compare_and_finalize_sync(target_date=None, target_semester=None):
    conn = get_db()
    cursor = conn.cursor(buffered=True)
    
    try:
        sem_final = target_semester
        if not sem_final:
            cursor.execute("SELECT semester FROM jadwal_temp WHERE semester IS NOT NULL AND semester != '' LIMIT 1")
            row = cursor.fetchone()
            sem_final = row[0] if row else get_active_semester(conn, cursor)
            
        ensure_semester_exists(sem_final, conn=conn, cursor=cursor)
        ensure_permanent_table_exists(cursor)

        if target_date:
            target_dates = [target_date]
        else:
            cursor.execute("SELECT DISTINCT tanggal FROM jadwal_temp WHERE semester = %s AND tanggal IS NOT NULL", (sem_final,))
            target_dates = [row[0].strftime('%Y-%m-%d') if hasattr(row[0], 'strftime') else str(row[0]) for row in cursor.fetchall()]
            
        for t_date in target_dates:
            if not t_date:
                continue

            # 1. Ambil data lama dari jadwal untuk semester ini (termasuk id_ruangan)
            cursor.execute("""
                SELECT j.jam, j.kode_mk, j.nama_mk, j.kelas, r.nama_ruangan, r.kampus, j.status_jadwal, j.metode_pembelajaran, d.nama_dosen, j.id_ruangan
                FROM jadwal j
                JOIN ruangan r ON j.id_ruangan = r.id_ruangan
                LEFT JOIN dosen d ON j.id_dosen = d.id_dosen
                WHERE j.tanggal = %s AND j.semester = %s
            """, (t_date, sem_final))
            old_schedules = cursor.fetchall()
            
            # Baseline guard:
            # Hanya anggap update komparasi jika data lama sudah merupakan baseline memadai (>= 15 kelas)
            is_baseline_valid = len(old_schedules) >= 15
            
            # 2. Ambil data baru dari jadwal_temp untuk semester ini (termasuk id_ruangan)
            cursor.execute("""
                SELECT j.jam, j.kode_mk, j.nama_mk, j.kelas, r.nama_ruangan, r.kampus, j.status_jadwal, j.metode_pembelajaran, d.nama_dosen, j.id_ruangan
                FROM jadwal_temp j
                JOIN ruangan r ON j.id_ruangan = r.id_ruangan
                LEFT JOIN dosen d ON j.id_dosen = d.id_dosen
                WHERE j.tanggal = %s AND j.semester = %s
            """, (t_date, sem_final))
            new_schedules = cursor.fetchall()
            
            # GUARD SAFETY CRITICAL: Jika jadwal_temp kosong untuk tanggal ini, JANGAN PERNAH hapus jadwal yang sudah ada!
            if not new_schedules:
                print(f"[Sync Guard] Tidak ada data di jadwal_temp untuk tanggal {t_date} ({sem_final}). Data jadwal lama TIDAK dihapus (Aman).")
                continue

            def make_item_dict(row):
                jam, kode_mk, nama_mk, kelas, nama_ruangan, lokasi, status, metode, dosen, id_ruangan = row
                if not jam:
                    jam_str = "00:00"
                else:
                    total_seconds = int(jam.total_seconds()) if hasattr(jam, 'total_seconds') else 0
                    h = total_seconds // 3600
                    m = (total_seconds % 3600) // 60
                    jam_str = f"{h:02d}:{m:02d}"

                clean_room = re.sub(r'\s+', ' ', (nama_ruangan or "").strip().lower())
                clean_room = re.sub(r'\bkampus\s+(thehok|kobar)\b', '', clean_room).replace('(thehok)', '').replace('(kobar)', '').strip()
                clean_kelas = re.sub(r'[^a-zA-Z0-9]', '', (kelas or kode_mk or "").strip()).lower()
                clean_mk = re.sub(r'[^a-zA-Z0-9]', '', (nama_mk or "").strip()).lower()

                return {
                    'jam': jam,
                    'jam_str': jam_str,
                    'kode_mk': kode_mk,
                    'nama_mk': nama_mk,
                    'kelas': kelas,
                    'clean_kelas': clean_kelas,
                    'nama_ruangan': nama_ruangan,
                    'clean_room': clean_room,
                    'lokasi': lokasi,
                    'status': status,
                    'metode': metode,
                    'dosen': dosen,
                    'id_ruangan': id_ruangan,
                    'clean_mk': clean_mk
                }

            detected_events = []

            # ─── TWO-PASS MATCHER ALGORITHM ───
            # PASS 1: Same Room Match (Status / Metode Changes)
            old_by_room_key = collections.defaultdict(list)
            for r in old_schedules:
                it = make_item_dict(r)
                old_by_room_key[(it['jam_str'], it['clean_room'], it['clean_kelas'])].append(it)

            unmatched_new = []
            for r in new_schedules:
                new_it = make_item_dict(r)
                room_key = (new_it['jam_str'], new_it['clean_room'], new_it['clean_kelas'])
                if old_by_room_key.get(room_key):
                    old_it = old_by_room_key[room_key].pop(0)
                    old_m = old_it['metode']
                    new_m = new_it['metode']
                    old_s = old_it['status']
                    new_s = new_it['status']
                    
                    if old_m != new_m or old_s != new_s:
                        if new_m == 'CC' or 'cancel' in (new_s or '').lower() or 'batal' in (new_s or '').lower():
                            tipe = 'CC'
                        elif new_m == 'OL' or 'online' in (new_s or '').lower() or 'daring' in (new_s or '').lower():
                            tipe = 'OL'
                        elif new_m == 'TM':
                            tipe = 'TM'
                        else:
                            tipe = 'TM'

                        ruang_lengkap = format_room_clean(f"{new_it['nama_ruangan']} ({new_it['lokasi']})" if new_it['lokasi'] else new_it['nama_ruangan'])
                        is_lab_target = is_lab(new_it['nama_ruangan'])

                        if new_m == 'OL':
                            note = "Lab tidak digunakan." if is_lab_target else "Ruangan kosong."
                            pesan = f"PERUBAHAN STATUS: Kelas {new_it['nama_mk']} ({new_it['kelas']}) jam {new_it['jam_str']} di {ruang_lengkap} dialihkan ke ONLINE (OL). {note}"
                        elif new_m == 'CC':
                            note = "Lab kosong." if is_lab_target else "Ruangan kosong."
                            pesan = f"PERUBAHAN STATUS: Kelas {new_it['nama_mk']} ({new_it['kelas']}) jam {new_it['jam_str']} di {ruang_lengkap} DIBATALKAN (CC). {note}"
                        elif new_m == 'TM':
                            note = "Tolong persiapkan dan buka lab sesuai jadwal." if is_lab_target else "Ruangan digunakan sesuai jadwal."
                            pesan = f"PERUBAHAN STATUS: Kelas {new_it['nama_mk']} ({new_it['kelas']}) jam {new_it['jam_str']} di {ruang_lengkap} kembali TATAP MUKA (TM). {note}"
                        else:
                            pesan = f"PERUBAHAN STATUS: Kelas {new_it['nama_mk']} ({new_it['kelas']}) di {ruang_lengkap} pada {new_it['jam_str']}. Status: {old_s} -> {new_s}."

                        # Hapus notifikasi perubahan sebelumnya untuk kelas & jam yang sama di ruangan ini agar tidak menumpuk
                        cursor.execute("""
                            DELETE FROM notifikasi_lab 
                            WHERE tanggal = %s AND (semester = %s OR semester IS NULL) 
                              AND tipe_notif IN ('PERUBAHAN', 'TAMBAHAN')
                              AND (pesan LIKE %s OR (pesan LIKE %s AND pesan LIKE %s))
                        """, (t_date, sem_final, f"%({new_it['kelas']})%{new_it['jam_str']}%", f"%{ruang_lengkap}%", f"%{new_it['jam_str']}%"))

                        cursor.execute("""
                            SELECT 1 FROM notifikasi_lab 
                            WHERE tanggal = %s AND semester = %s AND tipe_notif = 'PERUBAHAN' AND pesan = %s
                            LIMIT 1
                        """, (t_date, sem_final, pesan))
                        if not cursor.fetchone():
                            cursor.execute("INSERT INTO notifikasi_lab (tanggal, tipe_notif, pesan, semester) VALUES (%s, %s, %s, %s)", (t_date, 'PERUBAHAN', pesan, sem_final))

                        detected_events.append({
                            'tanggal': t_date,
                            'jam_str': new_it['jam_str'],
                            'id_ruangan': new_it['id_ruangan'],
                            'nama_ruangan': new_it['nama_ruangan'],
                            'kampus': new_it['lokasi'],
                            'nama_mk': new_it['nama_mk'],
                            'kelas': new_it['kelas'],
                            'dosen': new_it['dosen'],
                            'tipe_perubahan': tipe,
                            'ruang_asal_tujuan': None,
                            'clean_kelas': new_it['clean_kelas']
                        })
                else:
                    unmatched_new.append(new_it)

            # Kumpulkan sisa old_schedules yang belum cocok di Pass 1
            unmatched_old = []
            for k, items in old_by_room_key.items():
                unmatched_old.extend(items)

            # PASS 2: Cross-Room Match (Pindah Ruangan)
            old_by_class_key = collections.defaultdict(list)
            for old_it in unmatched_old:
                old_by_class_key[(old_it['jam_str'], old_it['clean_kelas'])].append(old_it)

            still_unmatched_new = []
            for new_it in unmatched_new:
                class_key = (new_it['jam_str'], new_it['clean_kelas'])
                candidates = old_by_class_key.get(class_key, [])

                matched_idx = -1
                for idx, cand in enumerate(candidates):
                    if cand['clean_room'] != new_it['clean_room']:
                        if (not cand['clean_mk'] or not new_it['clean_mk'] or 
                            cand['clean_mk'] in new_it['clean_mk'] or new_it['clean_mk'] in cand['clean_mk'] or 
                            cand['kode_mk'] == new_it['kode_mk']):
                            matched_idx = idx
                            break

                if matched_idx != -1:
                    old_it = candidates.pop(matched_idx)
                    ruang_asal_clean = format_room_clean(f"{old_it['nama_ruangan']} ({old_it['lokasi']})" if old_it['lokasi'] else old_it['nama_ruangan'])
                    ruang_tujuan_clean = format_room_clean(f"{new_it['nama_ruangan']} ({new_it['lokasi']})" if new_it['lokasi'] else new_it['nama_ruangan'])

                    # Event PINDAH_KELUAR (Ruangan Asal)
                    pesan_keluar = f"PINDAH RUANGAN: Kelas {old_it['nama_mk']} ({old_it['kelas']}) jam {old_it['jam_str']} dipindahkan KELUAR dari {ruang_asal_clean} ke {ruang_tujuan_clean}."
                    cursor.execute("""
                        DELETE FROM notifikasi_lab 
                        WHERE tanggal = %s AND (semester = %s OR semester IS NULL) 
                          AND tipe_notif IN ('PERUBAHAN', 'TAMBAHAN')
                          AND (pesan LIKE %s OR (pesan LIKE %s AND pesan LIKE %s))
                    """, (t_date, sem_final, f"%({old_it['kelas']})%{old_it['jam_str']}%", f"%{ruang_asal_clean}%", f"%{old_it['jam_str']}%"))

                    cursor.execute("""
                        SELECT 1 FROM notifikasi_lab WHERE tanggal = %s AND semester = %s AND tipe_notif = 'PERUBAHAN' AND pesan = %s LIMIT 1
                    """, (t_date, sem_final, pesan_keluar))
                    if not cursor.fetchone():
                        cursor.execute("INSERT INTO notifikasi_lab (tanggal, tipe_notif, pesan, semester) VALUES (%s, %s, %s, %s)", (t_date, 'PERUBAHAN', pesan_keluar, sem_final))

                    detected_events.append({
                        'tanggal': t_date,
                        'jam_str': old_it['jam_str'],
                        'id_ruangan': old_it['id_ruangan'],
                        'nama_ruangan': old_it['nama_ruangan'],
                        'kampus': old_it['lokasi'],
                        'nama_mk': old_it['nama_mk'],
                        'kelas': old_it['kelas'],
                        'dosen': old_it['dosen'],
                        'tipe_perubahan': 'PINDAH_KELUAR',
                        'ruang_asal_tujuan': ruang_tujuan_clean,
                        'clean_kelas': old_it['clean_kelas']
                    })

                    # Event PINDAH_MASUK (Ruangan Tujuan)
                    pesan_masuk = f"PINDAH RUANGAN: Kelas {new_it['nama_mk']} ({new_it['kelas']}) jam {new_it['jam_str']} dipindahkan MASUK ke {ruang_tujuan_clean} (sebelumnya di {ruang_asal_clean}). Dosen: {new_it['dosen'] or '-'}."
                    cursor.execute("""
                        DELETE FROM notifikasi_lab 
                        WHERE tanggal = %s AND (semester = %s OR semester IS NULL) 
                          AND tipe_notif IN ('PERUBAHAN', 'TAMBAHAN')
                          AND (pesan LIKE %s OR (pesan LIKE %s AND pesan LIKE %s))
                    """, (t_date, sem_final, f"%({new_it['kelas']})%{new_it['jam_str']}%", f"%{ruang_tujuan_clean}%", f"%{new_it['jam_str']}%"))

                    cursor.execute("""
                        SELECT 1 FROM notifikasi_lab WHERE tanggal = %s AND semester = %s AND tipe_notif = 'PERUBAHAN' AND pesan = %s LIMIT 1
                    """, (t_date, sem_final, pesan_masuk))
                    if not cursor.fetchone():
                        cursor.execute("INSERT INTO notifikasi_lab (tanggal, tipe_notif, pesan, semester) VALUES (%s, %s, %s, %s)", (t_date, 'PERUBAHAN', pesan_masuk, sem_final))

                    detected_events.append({
                        'tanggal': t_date,
                        'jam_str': new_it['jam_str'],
                        'id_ruangan': new_it['id_ruangan'],
                        'nama_ruangan': new_it['nama_ruangan'],
                        'kampus': new_it['lokasi'],
                        'nama_mk': new_it['nama_mk'],
                        'kelas': new_it['kelas'],
                        'dosen': new_it['dosen'],
                        'tipe_perubahan': 'PINDAH_MASUK',
                        'ruang_asal_tujuan': ruang_asal_clean,
                        'clean_kelas': new_it['clean_kelas']
                    })
                else:
                    still_unmatched_new.append(new_it)

            # PASS 3: Deteksi Kelas Tambahan Murni
            if is_baseline_valid and len(still_unmatched_new) <= 20:
                for new_it in still_unmatched_new:
                    # Tandai di jadwal_temp sebagai 'Tambahan' jika merupakan kelas Tatap Muka baru
                    if (new_it.get('metode') or '').upper() not in ('OL', 'CC'):
                        try:
                            cursor.execute("""
                                UPDATE jadwal_temp
                                SET status_jadwal = 'Tambahan'
                                WHERE tanggal = %s AND semester = %s AND id_ruangan = %s AND jam = %s
                                  AND UPPER(TRIM(COALESCE(kelas, ''))) = %s
                                  AND COALESCE(metode_pembelajaran, 'TM') NOT IN ('OL', 'CC')
                            """, (t_date, sem_final, new_it['id_ruangan'], new_it['jam'], (new_it.get('kelas') or '').strip().upper()))
                        except Exception:
                            pass

                    ruang_lengkap = format_room_clean(f"{new_it['nama_ruangan']} ({new_it['lokasi']})" if new_it['lokasi'] else new_it['nama_ruangan'])
                    pesan = f"Kelas TAMBAHAN: {new_it['nama_mk']} ({new_it['kelas']}) di {ruang_lengkap} pada {new_it['jam_str']}. Dosen: {new_it['dosen'] or '-'}."
                    cursor.execute("""
                        DELETE FROM notifikasi_lab 
                        WHERE tanggal = %s AND (semester = %s OR semester IS NULL) 
                          AND tipe_notif IN ('PERUBAHAN', 'TAMBAHAN')
                          AND (pesan LIKE %s OR (pesan LIKE %s AND pesan LIKE %s))
                    """, (t_date, sem_final, f"%({new_it['kelas']})%{new_it['jam_str']}%", f"%{ruang_lengkap}%", f"%{new_it['jam_str']}%"))

                    cursor.execute("""
                        SELECT 1 FROM notifikasi_lab 
                        WHERE tanggal = %s AND semester = %s AND tipe_notif = 'TAMBAHAN' AND pesan = %s
                        LIMIT 1
                    """, (t_date, sem_final, pesan))
                    if not cursor.fetchone():
                        cursor.execute("INSERT INTO notifikasi_lab (tanggal, tipe_notif, pesan, semester) VALUES (%s, %s, %s, %s)", (t_date, 'TAMBAHAN', pesan, sem_final))

                    detected_events.append({
                        'tanggal': t_date,
                        'jam_str': new_it['jam_str'],
                        'id_ruangan': new_it['id_ruangan'],
                        'nama_ruangan': new_it['nama_ruangan'],
                        'kampus': new_it['lokasi'],
                        'nama_mk': new_it['nama_mk'],
                        'kelas': new_it['kelas'],
                        'dosen': new_it['dosen'],
                        'tipe_perubahan': 'TAMBAHAN',
                        'ruang_asal_tujuan': None,
                        'clean_kelas': new_it['clean_kelas']
                    })

            # Otomatis kirim notifikasi WhatsApp cerdas & catat ke log_notifikasi_perubahan
            if detected_events:
                dispatch_schedule_change_alerts(conn, cursor, detected_events)

            # 4. Finalisasi Pindah Data untuk 1 tanggal (HANYA dieksekusi jika data baru valid dan ada)
            # Pertahankan jadwal yang dikunci manual oleh Admin (is_locked = 1) agar tidak tertimpa sinkronisasi BAAK
            locked_keys = set()
            try:
                cursor.execute("""
                    SELECT jam, kelas FROM jadwal
                    WHERE tanggal = %s AND semester = %s AND is_locked = 1
                """, (t_date, sem_final))
                for l_jam, l_kelas in cursor.fetchall():
                    locked_keys.add((str(l_jam), (l_kelas or '').strip().upper()))
            except Exception:
                pass

            for l_jam_str, l_kelas_up in locked_keys:
                if l_kelas_up:
                    cursor.execute(
                        "DELETE FROM jadwal_temp WHERE tanggal = %s AND semester = %s AND jam = %s AND UPPER(TRIM(kelas)) = %s",
                        (t_date, sem_final, l_jam_str, l_kelas_up)
                    )

            try:
                cursor.execute("DELETE FROM jadwal WHERE tanggal = %s AND semester = %s AND (is_locked = 0 OR is_locked IS NULL)", (t_date, sem_final))
            except Exception:
                cursor.execute("DELETE FROM jadwal WHERE tanggal = %s AND semester = %s", (t_date, sem_final))

            # Klasifikasikan otomatis kelas TM yang menimpa slot ruangan kosong (OL/CC) sebagai 'Tambahan'
            try:
                mark_override_extra_classes(cursor, "jadwal_temp", t_date, sem_final)
            except Exception:
                pass

            cursor.execute("""
                INSERT INTO jadwal (tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester)
                SELECT DISTINCT tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester
                FROM jadwal_temp WHERE tanggal = %s AND semester = %s
            """, (t_date, sem_final))

            # Selaraskan juga arsip permanen untuk tanggal ini agar ruangan lama yang berubah tidak tersisa sebagai duplikat
            cursor.execute("DELETE FROM jadwal_permanent WHERE tanggal = %s AND semester = %s", (t_date, sem_final))
            cursor.execute("""
                INSERT INTO jadwal_permanent (tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester)
                SELECT DISTINCT tanggal, hari, jam, id_dosen, kode_mk, nama_mk, kelas, id_ruangan, status_jadwal, metode_pembelajaran, semester
                FROM jadwal_temp WHERE tanggal = %s AND semester = %s
            """, (t_date, sem_final))

            cursor.execute("DELETE FROM jadwal_temp WHERE tanggal = %s AND semester = %s", (t_date, sem_final))
            calculate_and_save_gaps(conn, cursor, t_date, sem_final)

        # Auto-healing dosen (sekali per finalisasi semester agar hemat query saat full scrape)
        try:
            cursor.execute("""
                UPDATE jadwal j
                JOIN (
                    SELECT kelas, MAX(id_dosen) AS id_dosen, semester
                    FROM jadwal
                    WHERE id_dosen IS NOT NULL
                    GROUP BY kelas, semester
                ) valid ON j.kelas = valid.kelas AND j.semester = valid.semester
                SET j.id_dosen = valid.id_dosen
                WHERE j.id_dosen IS NULL AND j.semester = %s
            """, (sem_final,))
            cursor.execute("""
                UPDATE jadwal_permanent jp
                JOIN (
                    SELECT kelas, MAX(id_dosen) AS id_dosen, semester
                    FROM jadwal_permanent
                    WHERE id_dosen IS NOT NULL
                    GROUP BY kelas, semester
                ) valid ON jp.kelas = valid.kelas AND jp.semester = valid.semester
                SET jp.id_dosen = valid.id_dosen
                WHERE jp.id_dosen IS NULL AND jp.semester = %s
            """, (sem_final,))
        except Exception as e_heal:
            print(f"[Auto-Heal Dosen Notice] {e_heal}")

        # Bersihkan sisa data temp tanpa tanggal jika ada (menggunakan IS NULL yang aman untuk tipe DATE)
        cursor.execute("DELETE FROM jadwal_temp WHERE semester = %s AND tanggal IS NULL", (sem_final,))
                
        conn.commit()
    except mysql.connector.Error as err:
        print(f"Error Database Finalize: {err}")
    finally:
        if 'conn' in locals() and conn.is_connected():
            cursor.close()
            conn.close()

    # Setelah jadwal & notifikasi_lab ter-commit sempurna ke DB, segera picu check_and_notify_info_mase()
    # bila saat ini sudah masuk jam operasional (>= 07:00 WIB) agar notif perubahan mendadak (CC/OL/Tambahan/TM) langsung terkirim!
    try:
        try:
            from zoneinfo import ZoneInfo
            now_wib_fin = datetime.now(ZoneInfo("Asia/Jakarta"))
        except Exception:
            now_wib_fin = datetime.utcnow() + timedelta(hours=7)
        if now_wib_fin.hour >= 7:
            today_fin = now_wib_fin.strftime("%Y-%m-%d")
            if not target_date or str(target_date)[:10] == today_fin:
                try:
                    from backend.wa_notifier import check_and_notify_info_mase
                except Exception:
                    from wa_notifier import check_and_notify_info_mase
                check_and_notify_info_mase()
    except Exception as im_post_err:
        print(f"[Post-Finalize Info Mase Notice] {im_post_err}")

# ══════════════════════════════════════════════════════════════════
# LOGGING & MULTI-ENGINE SCRAPER UNAMA
# Mendukung: curl_cffi (Chrome TLS), cloudscraper, httpx, requests, Chrome Extension
# ══════════════════════════════════════════════════════════════════

def record_scraping_log(engine, target_url, target_tanggal, http_status, status, pesan, durasi_ms=0, jumlah_data=0):
    """Menyimpan riwayat pengujian / scraping per engine ke database."""
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO log_scraping_engine 
            (timestamp, engine, target_url, target_tanggal, http_status, status, pesan, durasi_ms, jumlah_data)
            VALUES (NOW(), %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            str(engine)[:60],
            str(target_url)[:255] if target_url else None,
            str(target_tanggal)[:20] if target_tanggal else None,
            http_status,
            str(status)[:50],
            str(pesan) if pesan else None,
            int(durasi_ms or 0),
            int(jumlah_data or 0)
        ))
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"[Scraper Log Error] Gagal mencatat log scraping ({engine}): {e}")

def get_scraping_engine_logs(limit=50):
    """Mengambil riwayat log scraping terbaru."""
    try:
        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        safe_limit = max(1, min(int(limit or 50), 200))
        cursor.execute(f"""
            SELECT id, timestamp, engine, target_url, target_tanggal, http_status, status, pesan, durasi_ms, jumlah_data
            FROM log_scraping_engine
            ORDER BY id DESC
            LIMIT {safe_limit}
        """)
        rows = cursor.fetchall()
        for r in rows:
            if r.get('timestamp') and hasattr(r['timestamp'], 'strftime'):
                r['timestamp'] = r['timestamp'].strftime('%Y-%m-%d %H:%M:%S')
            else:
                r['timestamp'] = str(r.get('timestamp') or '')
        cursor.close()
        conn.close()
        return rows
    except Exception as e:
        print(f"[Scraper Log Error] Gagal membaca log scraping: {e}")
        return []

def get_scraping_engine_summary():
    """Mengambil ringkasan status kesehatan terakhir setiap engine."""
    supported_engines = [
        "curl_cffi (Chrome TLS)",
        "cloudscraper (Cloudflare Bypass)",
        "httpx (HTTP/2)",
        "requests (Direct HTTP)",
        "Chrome Extension (Browser)"
    ]
    summary = {}
    try:
        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        for eng in supported_engines:
            cursor.execute("""
                SELECT id, timestamp, engine, target_url, target_tanggal, http_status, status, pesan, durasi_ms, jumlah_data
                FROM log_scraping_engine
                WHERE engine = %s
                ORDER BY id DESC
                LIMIT 1
            """, (eng,))
            row = cursor.fetchone()
            if row:
                if row.get('timestamp') and hasattr(row['timestamp'], 'strftime'):
                    row['timestamp'] = row['timestamp'].strftime('%Y-%m-%d %H:%M:%S')
                else:
                    row['timestamp'] = str(row.get('timestamp') or '')
                summary[eng] = row
            else:
                summary[eng] = {
                    "engine": eng,
                    "status": "IDLE",
                    "http_status": None,
                    "pesan": "Belum ada riwayat pengujian untuk engine ini.",
                    "durasi_ms": 0,
                    "jumlah_data": 0,
                    "timestamp": "-"
                }
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"[Scraper Summary Error] {e}")
        for eng in supported_engines:
            summary[eng] = {"engine": eng, "status": "UNKNOWN", "pesan": str(e), "timestamp": "-"}
    return summary

def clear_scraping_engine_logs():
    """Mengosongkan seluruh riwayat log engine scraping."""
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("TRUNCATE TABLE log_scraping_engine")
        conn.commit()
        cursor.close()
        conn.close()
        return True
    except Exception as e:
        print(f"[Scraper Log Clear Error] {e}")
        return False

BAAK_JADWAL_URL = "https://baak.unama.ac.id/jadwal-kuliah1?search=1"
BAAK_JADWAL_LEGACY_URL = "https://baak.unama.ac.id/jadwal-kuliah?search=1"

_scraper_config_cache = {"data": None, "ts": 0.0}

def normalize_baak_scraper_url(raw_url: str) -> str:
    """
    Menormalisasi URL BAAK yang di-paste pengguna (memastikan skema https,
    menghapus parameter sementara seperti page/tanggal/auto_close, dan memastikan search=1).
    """
    from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
    u = (raw_url or "").strip()
    if not u:
        return BAAK_JADWAL_URL
    if not u.startswith(("http://", "https://")):
        u = "https://" + u

    parsed = urlparse(u)
    path = parsed.path or "/jadwal-kuliah1"
    if path == "/":
        path = "/jadwal-kuliah1"
    qs = parse_qs(parsed.query, keep_blank_values=False)
    for k in ["page", "tanggal", "auto_close"]:
        qs.pop(k, None)
    qs["search"] = ["1"]
    clean_query = urlencode(qs, doseq=True)
    return urlunparse((parsed.scheme or "https", parsed.netloc, path, "", clean_query, ""))

def get_scraper_config(force_refresh: bool = False) -> dict:
    """Mengambil konfigurasi URL scraper dinamis dari database dengan cache ringan 5 detik."""
    now = time.time()
    if not force_refresh and _scraper_config_cache["data"] and (now - _scraper_config_cache["ts"] < 5.0):
        return dict(_scraper_config_cache["data"])

    cfg = {
        "scraper_primary_url": BAAK_JADWAL_URL,
        "scraper_fallback_urls": BAAK_JADWAL_LEGACY_URL,
        "scraper_auto_midnight": "1",
        "scraper_sync_interval_min": "15",
        "scraper_max_pages_full": "300",
        "auto_backup_daily": "1"
    }
    try:
        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT kunci, nilai FROM konfigurasi_sistem")
        for row in cursor.fetchall():
            k = row.get("kunci")
            v = row.get("nilai")
            if k and v is not None:
                cfg[k] = str(v).strip()
        cursor.close()
        conn.close()
    except Exception:
        pass

    _scraper_config_cache["data"] = cfg
    _scraper_config_cache["ts"] = now
    return dict(cfg)

def update_scraper_config(updates: dict) -> dict:
    """Menyimpan pembaruan konfigurasi scraper/sistem ke database konfigurasi_sistem."""
    conn = get_db()
    cursor = conn.cursor()
    try:
        for k, v in updates.items():
            val_str = str(v).strip()
            if k == "scraper_primary_url" and val_str:
                val_str = normalize_baak_scraper_url(val_str)
            cursor.execute(
                """
                INSERT INTO konfigurasi_sistem (kunci, nilai)
                VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE nilai = VALUES(nilai), updated_at = CURRENT_TIMESTAMP
                """,
                (k, val_str)
            )
        conn.commit()
    finally:
        cursor.close()
        conn.close()
    return get_scraper_config(force_refresh=True)

def record_admin_audit(username: str, role: str, aksi: str, detail: str = "", ip_address: str = "127.0.0.1"):
    """Mencatat jejak aktivitas Admin ke tabel log_audit_admin."""
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO log_audit_admin (username, role, aksi, detail, ip_address)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                str(username or "admin")[:60],
                str(role or "SUPER_ADMIN")[:30],
                str(aksi or "ACTION")[:120],
                str(detail or ""),
                str(ip_address or "127.0.0.1")[:60]
            )
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"[Audit Log Error] {e}")

def get_admin_audit_logs(limit: int = 80) -> list:
    """Mengambil riwayat aktivitas Admin terbaru."""
    try:
        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        safe_limit = max(1, min(int(limit or 80), 300))
        cursor.execute(
            f"""
            SELECT id_audit, waktu, username, role, aksi, detail, ip_address
            FROM log_audit_admin
            ORDER BY id_audit DESC
            LIMIT {safe_limit}
            """
        )
        rows = cursor.fetchall()
        for r in rows:
            if r.get("waktu") and hasattr(r["waktu"], "strftime"):
                r["waktu"] = r["waktu"].strftime("%Y-%m-%d %H:%M:%S")
            else:
                r["waktu"] = str(r.get("waktu") or "-")
        cursor.close()
        conn.close()
        return rows
    except Exception as e:
        print(f"[Audit Log Read Error] {e}")
        return []

def _build_baak_headers(referer=None):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        'Accept-Language': 'id,en-US;q=0.7,en;q=0.3',
        'Sec-Ch-Ua': '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
        'Sec-Ch-Ua-Mobile': '?0',
        'Sec-Ch-Ua-Platform': '"Windows"',
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'same-origin' if referer else 'none',
        'Sec-Fetch-User': '?1',
        'Upgrade-Insecure-Requests': '1'
    }
    if referer:
        headers['Referer'] = referer
    return headers

def _create_http_session(engine_key):
    """Membuat session HTTP persisten per engine agar cookie & koneksi tetap terjaga selama pagination."""
    if engine_key == 'curl_cffi':
        from curl_cffi import requests as cureq
        try:
            return cureq.Session(impersonate='chrome124')
        except Exception:
            return cureq.Session(impersonate='chrome120')
    elif engine_key == 'cloudscraper':
        import cloudscraper
        return cloudscraper.create_scraper(browser={'browser': 'chrome', 'platform': 'windows', 'mobile': False})
    elif engine_key == 'httpx':
        import httpx
        try:
            return httpx.Client(http2=True, timeout=12, follow_redirects=True)
        except Exception:
            return httpx.Client(http2=False, timeout=12, follow_redirects=True)
    elif engine_key == 'requests':
        import requests
        return requests.Session()
    return None

def _close_http_session(session):
    if session is None:
        return
    try:
        session.close()
    except Exception:
        pass

def _execute_http_engine(engine_key, url, timeout=12, session=None, referer=None):
    """
    Eksekutor terisolasi untuk satu HTTP engine.
    Mengembalikan tuple: (ok, status_code, html, error_msg, durasi_ms)
    """
    t0 = time.time()
    headers = _build_baak_headers(referer=referer)
    own_session = session is None

    try:
        if engine_key == 'curl_cffi':
            if session is not None:
                r = session.get(url, headers=headers, timeout=timeout, allow_redirects=True)
            else:
                from curl_cffi import requests as cureq
                try:
                    r = cureq.get(url, impersonate='chrome124', headers=headers, timeout=timeout, allow_redirects=True)
                except Exception:
                    r = cureq.get(url, impersonate='chrome120', headers=headers, timeout=timeout, allow_redirects=True)
            durasi = int((time.time() - t0) * 1000)
            return True, r.status_code, r.text, None, durasi

        elif engine_key == 'cloudscraper':
            s = session if session is not None else _create_http_session('cloudscraper')
            r = s.get(url, headers=headers, timeout=timeout, allow_redirects=True)
            durasi = int((time.time() - t0) * 1000)
            return True, r.status_code, r.text, None, durasi

        elif engine_key == 'httpx':
            import httpx
            if session is not None:
                r = session.get(url, headers=headers, timeout=timeout)
                durasi = int((time.time() - t0) * 1000)
                return True, r.status_code, r.text, None, durasi
            try:
                with httpx.Client(http2=True, timeout=timeout, follow_redirects=True) as client:
                    r = client.get(url, headers=headers)
                    durasi = int((time.time() - t0) * 1000)
                    return True, r.status_code, r.text, None, durasi
            except Exception:
                with httpx.Client(http2=False, timeout=timeout, follow_redirects=True) as client:
                    r = client.get(url, headers=headers)
                    durasi = int((time.time() - t0) * 1000)
                    return True, r.status_code, r.text, None, durasi

        elif engine_key == 'requests':
            if session is not None:
                r = session.get(url, headers=headers, timeout=timeout, allow_redirects=True)
            else:
                import requests
                r = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
            durasi = int((time.time() - t0) * 1000)
            return True, r.status_code, r.text, None, durasi

        else:
            return False, 0, "", f"Engine {engine_key} tidak dikenal", 0

    except Exception as e:
        durasi = int((time.time() - t0) * 1000)
        return False, 0, "", str(e), durasi
    finally:
        if own_session and engine_key == 'cloudscraper' and 's' in locals():
            _close_http_session(s)

def _classify_baak_response(ok, code, html, err):
    """Mengevaluasi status HTTP & isi halaman BAAK secara konsisten."""
    if not ok:
        return 'ERROR', f"Koneksi gagal: {err}"
    html_lower = (html or "").lower()
    if code == 200:
        if "challenge-running" in html_lower or "just a moment" in html_lower or "cf-turnstile" in html_lower:
            return 'CLOUDFLARE_CHALLENGE', 'Terdeteksi verifikasi Cloudflare Challenge / Turnstile.'
        if "403 forbidden" in html_lower or "penolakan akses" in html_lower or ("tengine" in html_lower and "403" in html_lower):
            return 'BLOCKED (403)', 'Penolakan akses (Tengine siakadv3 403 Forbidden).'
        if "too many requests" in html_lower or "rate limit" in html_lower:
            return 'BLOCKED (429)', 'Rate limit server BAAK terpicu (Too Many Requests).'
        return 'SUCCESS', f'Berhasil terhubung ke server BAAK UNAMA ({len(html or "")} bytes).'
    if code == 403:
        if "tengine" in html_lower:
            return 'BLOCKED (403)', 'Server BAAK UNAMA menolak akses (Tengine siakadv3 403 Forbidden).'
        return 'BLOCKED (403)', 'HTTP 403 Forbidden: Akses ke BAAK UNAMA ditolak oleh sistem keamanan server.'
    if code == 429:
        return 'BLOCKED (429)', 'HTTP 429 Too Many Requests: Rate limit BAAK aktif sementara.'
    return f'HTTP {code}', f'Server BAAK merespons dengan kode HTTP {code}.'

def validate_custom_scraper_url(custom_url: str, target_date: str = None) -> dict:
    """
    Menguji dan memvalidasi URL BAAK kustom (dry-run tanpa mengubah database).
    Mengembalikan preview hasil ekstraksi tabel untuk ditampilkan di UI Admin.
    """
    normalized = normalize_baak_scraper_url(custom_url)
    test_url = normalized
    if target_date:
        test_url += f"&tanggal={target_date}"

    engines = [
        ('curl_cffi', 'curl_cffi (Chrome TLS)'),
        ('cloudscraper', 'cloudscraper (Cloudflare Bypass)'),
        ('httpx', 'httpx (HTTP/2)'),
        ('requests', 'requests (Direct HTTP)')
    ]

    last_status = "ERROR"
    last_msg = "Tidak dapat terhubung ke URL."
    last_code = 0

    for eng_key, eng_name in engines:
        ok, code, html, err, durasi = _execute_http_engine(eng_key, test_url, timeout=10)
        st, msg = _classify_baak_response(ok, code, html, err)
        last_status, last_msg, last_code = st, msg, code
        if st == "SUCCESS":
            detected_sem = detect_semester_from_html(html) or get_active_semester()
            rows = parse_html_content(html, target_date, detected_sem)
            return {
                "status": "success",
                "valid": len(rows) > 0,
                "raw_url": custom_url,
                "normalized_url": normalized,
                "tested_url": test_url,
                "engine_used": eng_name,
                "http_status": code,
                "durasi_ms": durasi,
                "detected_semester": detected_sem,
                "row_count": len(rows),
                "sample_rows": rows[:5],
                "message": (
                    f"Link valid! Berhasil membaca {len(rows)} baris jadwal pada halaman 1 ({detected_sem}) via {eng_name}."
                    if rows else
                    f"Halaman berhasil dibuka ({code} OK via {eng_name}), tetapi ditemukan 0 baris tabel jadwal pada filter ini."
                )
            }

    return {
        "status": "error",
        "valid": False,
        "raw_url": custom_url,
        "normalized_url": normalized,
        "tested_url": test_url,
        "engine_used": "-",
        "http_status": last_code,
        "durasi_ms": 0,
        "detected_semester": None,
        "row_count": 0,
        "sample_rows": [],
        "message": f"Gagal memvalidasi URL ({last_status}): {last_msg}"
    }

def test_all_scraping_engines(target_date=None, custom_url=None):
    """
    Menjalankan pengujian (probe test) serentak PARALEL ke semua engine backend
    menggunakan ThreadPoolExecutor (selesai dalam hitungan detik).
    """
    import concurrent.futures

    cfg = get_scraper_config()
    base_url = normalize_baak_scraper_url(custom_url) if custom_url else cfg.get("scraper_primary_url", BAAK_JADWAL_URL)
    if target_date:
        base_url += f"&tanggal={target_date}"

    engines_to_test = [
        ('curl_cffi', 'curl_cffi (Chrome TLS)'),
        ('cloudscraper', 'cloudscraper (Cloudflare Bypass)'),
        ('httpx', 'httpx (HTTP/2)'),
        ('requests', 'requests (Direct HTTP)')
    ]

    def _test_one(eng_tuple):
        eng_key, eng_name = eng_tuple
        ok, code, html, err, durasi = _execute_http_engine(eng_key, base_url, timeout=12)
        status, pesan = _classify_baak_response(ok, code, html, err)

        record_scraping_log(eng_name, base_url, target_date, code, status, pesan, durasi, 0)
        return {
            "engine": eng_name,
            "engine_key": eng_key,
            "http_status": code,
            "status": status,
            "pesan": pesan,
            "durasi_ms": durasi
        }

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(_test_one, item) for item in engines_to_test]
        for f in concurrent.futures.as_completed(futures):
            try:
                results.append(f.result())
            except Exception as e:
                print(f"[Scraper Test Parallel Error] {e}")

    # Urutkan sesuai urutan engines_to_test
    order = {name: i for i, (_, name) in enumerate(engines_to_test)}
    results.sort(key=lambda x: order.get(x["engine"], 99))
    return results

def scrape_baak_direct(target_date=None, target_semester=None, custom_url=None):
    """
    Melakukan scraping data langsung dari BAAK UNAMA dengan Smart Multi-Engine Fallback:
    1. Mencoba curl_cffi (Chrome TLS impersonation)
    2. Mencoba cloudscraper (Bypass Cloudflare)
    3. Mencoba httpx (HTTP/2)
    4. Mencoba requests (Direct standard)
    Menggunakan URL dinamis dari konfigurasi_sistem (atau custom_url jika diberikan).
    """
    from urllib.parse import urljoin, urlparse, parse_qs, urlencode, urlunparse

    cfg = get_scraper_config()
    primary_cfg_url = normalize_baak_scraper_url(custom_url) if custom_url else cfg.get("scraper_primary_url", BAAK_JADWAL_URL)
    fallback_raw = cfg.get("scraper_fallback_urls", BAAK_JADWAL_LEGACY_URL)
    fallback_list = [normalize_baak_scraper_url(u) for u in fallback_raw.split(",") if u.strip()]
    if BAAK_JADWAL_LEGACY_URL not in fallback_list:
        fallback_list.append(BAAK_JADWAL_LEGACY_URL)

    base_url = primary_cfg_url
    if target_date:
        base_url += f"&tanggal={target_date}"

    try:
        cfg_max_pages = max(10, int(cfg.get("scraper_max_pages_full", 300)))
    except Exception:
        cfg_max_pages = 300

    # Daftar engine yang akan dicoba berurutan
    engines = [
        ('curl_cffi', 'curl_cffi (Chrome TLS)'),
        ('cloudscraper', 'cloudscraper (Cloudflare Bypass)'),
        ('httpx', 'httpx (HTTP/2)'),
        ('requests', 'requests (Direct HTTP)')
    ]

    chosen_engine = None
    chosen_session = None
    first_page_html = None
    first_page_url = base_url
    engine_failure_reasons = []

    # Tahap 1: Temukan engine yang dapat menembus halaman pertama tanpa 403/Challenge
    for eng_key, eng_name in engines:
        print(f"[Direct Scraper] Mencoba engine {eng_name} untuk halaman 1 ({base_url})...")
        session = None
        try:
            session = _create_http_session(eng_key)
        except Exception as e_sess:
            print(f"[Direct Scraper] Gagal membuat session {eng_name}: {e_sess}")
            session = None

        req_url = base_url
        ok, code, html, err, durasi = _execute_http_engine(eng_key, req_url, timeout=12, session=session)
        # Fallback ke daftar URL cadangan jika endpoint utama mengembalikan 404
        if ok and code == 404:
            for fb_base in fallback_list:
                fb_url = fb_base + (f"&tanggal={target_date}" if target_date else "")
                ok_fb, code_fb, html_fb, err_fb, dur_fb = _execute_http_engine(eng_key, fb_url, timeout=12, session=session)
                if ok_fb and code_fb == 200:
                    ok, code, html, err, durasi = ok_fb, code_fb, html_fb, err_fb, dur_fb
                    req_url = fb_url
                    break

        status, msg = _classify_baak_response(ok, code, html, err)
        if status != 'SUCCESS':
            _close_http_session(session)
            record_scraping_log(eng_name, req_url, target_date, code, status, msg, durasi, 0)
            engine_failure_reasons.append(f"{eng_name}: {msg}")
            continue

        # Jika lolos validasi, pertahankan session ini untuk pagination
        chosen_engine = (eng_key, eng_name)
        chosen_session = session
        first_page_html = html
        first_page_url = req_url
        print(f"[Direct Scraper] Engine {eng_name} BERHASIL terhubung! Melanjutkan pagination...")
        break

    # Jika semua engine backend gagal:
    if not chosen_engine:
        summary_err = "; ".join(engine_failure_reasons)
        print(f"[Direct Scraper] Seluruh engine backend gagal: {summary_err}")
        return False, 0, f"Seluruh engine scraping backend terblokir atau gagal dari server BAAK UNAMA. ({summary_err})"

    # Tahap 2: Lanjutkan pagination menggunakan chosen_engine + session persisten
    eng_key, eng_name = chosen_engine
    page = 1
    total_scraped = 0
    all_data = []
    sem_to_use = target_semester
    semester_ensured = False
    current_url = first_page_url
    max_pages = cfg_max_pages if not target_date else 50
    log_tgl_label = target_date or "ALL"

    try:
        while True:
            if page == 1:
                html = first_page_html
            else:
                # Jeda sopan antar-halaman agar tidak memicu WAF rate-limit BAAK
                time.sleep(0.35)
                if page == 2 or page % 25 == 0:
                    print(f"[Direct Scraper] [{eng_name}] Mengambil halaman {page}: {current_url}")
                status_pg, msg_pg, ok, code, html = None, "", False, 0, ""
                for attempt in range(2):
                    ok, code, html, err, durasi = _execute_http_engine(
                        eng_key, current_url, timeout=15, session=chosen_session, referer=prev_url
                    )
                    status_pg, msg_pg = _classify_baak_response(ok, code, html, err)
                    if status_pg == 'SUCCESS':
                        break
                    if attempt == 0:
                        time.sleep(1.5)
                if status_pg != 'SUCCESS':
                    print(f"[Direct Scraper] [{eng_name}] Halaman {page} berhenti ({status_pg}: {msg_pg})")
                    break

            detected = detect_semester_from_html(html)
            if detected:
                sem_to_use = detected
            elif not sem_to_use:
                sem_to_use = target_semester or get_active_semester()

            if sem_to_use and not semester_ensured:
                ensure_semester_exists(sem_to_use)
                semester_ensured = True

            data = parse_html_content(html, target_date, sem_to_use)
            if not data:
                print(f"[Direct Scraper] [{eng_name}] Tidak ada data baris pada halaman {page}.")
                break

            all_data.extend(data)
            save_to_db(data, target_date, str(page), sem_to_use)
            total_scraped += len(data)

            # Cek tombol pagination (mendukung Tailwind Laravel nav rel="next" maupun Bootstrap .pagination)
            soup = BeautifulSoup(html, 'html.parser')
            next_btn = (
                soup.find('a', rel='next')
                or soup.select_one('nav[aria-label*="Pagination"] a[rel="next"]')
                or soup.select_one('.pagination .next a')
                or soup.select_one('.page-item:last-child a')
            )
            if not next_btn:
                all_links = soup.select('nav a, .pagination a, .page-link')
                for a in all_links:
                    txt = a.get_text(strip=True).lower()
                    if 'next' in txt or 'selanjutnya' in txt or txt == '>':
                        next_btn = a
                        break

            next_href = next_btn.get('href') if next_btn else None
            if next_href and next_href != '#' and not next_href.startswith('javascript:'):
                prev_url = current_url
                next_full = urljoin(current_url, next_href)
                # Pastikan parameter search=1 dan tanggal tetap terjaga jika BAAK tidak menyertakannya
                parsed = urlparse(next_full)
                qs = parse_qs(parsed.query)
                if 'search' not in qs:
                    qs['search'] = ['1']
                if target_date and 'tanggal' not in qs:
                    qs['tanggal'] = [target_date]
                current_url = urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))
                page += 1
                if page > max_pages:
                    break
            else:
                break

        if total_scraped > 0:
            final_sem = sem_to_use or (all_data[0].get('semester') if all_data else None) or get_active_semester()
            compare_and_finalize_sync(target_date, final_sem)
            scope_txt = "Full Scrape Total" if not target_date else f"Tanggal {target_date}"
            succ_msg = f"Berhasil sinkronisasi {total_scraped} jadwal ({scope_txt}, {final_sem}) dari BAAK via {eng_name}."
            record_scraping_log(eng_name, first_page_url, log_tgl_label, 200, 'SUCCESS', succ_msg, 0, total_scraped)
            print(f"[Direct Scraper] {succ_msg}")
            return True, total_scraped, succ_msg
        else:
            msg = f"Tidak ada data jadwal ditemukan di BAAK untuk {log_tgl_label}."
            record_scraping_log(eng_name, first_page_url, log_tgl_label, 200, 'EMPTY', msg, 0, 0)
            return False, 0, msg

    except Exception as e:
        err_msg = f"Error saat pagination scraping: {e}"
        record_scraping_log(eng_name, first_page_url, log_tgl_label, 0, 'ERROR', err_msg, 0, 0)
        print(f"[Direct Scraper Error] {err_msg}")
        return False, 0, err_msg
    finally:
        _close_http_session(chosen_session)



