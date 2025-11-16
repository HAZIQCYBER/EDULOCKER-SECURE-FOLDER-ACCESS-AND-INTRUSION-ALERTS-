# =========================================================
# utils.py — SQLite + Auto Backup/Restore (Final Stable Version)
# =========================================================

import os
import sys
import json

# Fix encoding for Windows
if sys.platform == 'win32':
    try:
        import io
        if hasattr(sys.stdout, 'buffer') and sys.stdout.buffer is not None:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    except Exception:
        # Fallback: just set encoding without buffer manipulation
        pass
import re
import zipfile
import shutil
import hashlib
import base64
import sqlite3
from datetime import datetime
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.backends import default_backend

# For PDF creation
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch
from reportlab.lib import colors


# ================== DB PATHS & SETTINGS ==================

# CONSISTENT DATA RESOLVER - Always use AppData for consistency
def app_data_path(filename: str) -> str:
    """Use one consistent EduLocker data directory in user's AppData."""
    base_dir = os.path.join(os.environ["APPDATA"], "EduLocker")
    os.makedirs(base_dir, exist_ok=True)
    return os.path.join(base_dir, filename)

# Define all data paths using the consistent AppData location
DB_PATH = app_data_path("users.db")
BACKUP_PATH = app_data_path("edulocker_backup.db")
LOGS_DIR = app_data_path("logs")
COUNTERS_JSON = app_data_path("counters.json")
LOCKED_JSON = app_data_path("locked_data.json")
UNAUTH_JSON = app_data_path("unauthorized_logins.json")
EMAIL_CONFIG_JSON = app_data_path("email_config.json")

# Key data files for consistency
RESET_TOKENS_PATH = app_data_path("reset_tokens.json")
LOCKED_ACCOUNTS_PATH = app_data_path("locked_accounts.json")
LOG_PATH = app_data_path("intrusion_logs.json")

# Legacy APPDATA reference for compatibility
APPDATA = os.path.dirname(DB_PATH)
DB_TIMEOUT = 10  # seconds

print(f"[EduLocker] Using consistent database at: {DB_PATH}")


def _apply_pragmas(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute("PRAGMA foreign_keys=ON;")
    except sqlite3.Error:
        pass


def _connect() -> sqlite3.Connection:
    """Open DB with WAL; auto-restore if corrupted."""
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    try:
        conn = sqlite3.connect(DB_PATH, timeout=DB_TIMEOUT, check_same_thread=False)
        _apply_pragmas(conn)
        return conn
    except sqlite3.DatabaseError:
        print("[!] Database corrupted. Restoring from backup...")
        if os.path.exists(BACKUP_PATH):
            shutil.copy2(BACKUP_PATH, DB_PATH)
            conn = sqlite3.connect(DB_PATH, timeout=DB_TIMEOUT, check_same_thread=False)
            _apply_pragmas(conn)
            return conn
        conn = sqlite3.connect(DB_PATH, timeout=DB_TIMEOUT, check_same_thread=False)
        _apply_pragmas(conn)
        return conn


def backup_db() -> None:
    """Atomic backup after every commit."""
    if os.path.exists(DB_PATH):
        tmp_path = BACKUP_PATH + ".tmp"
        shutil.copy2(DB_PATH, tmp_path)
        os.replace(tmp_path, BACKUP_PATH)
        print("[+] Database backup created ->", BACKUP_PATH)


def _commit_and_backup(conn: sqlite3.Connection) -> None:
    conn.commit()
    backup_db()


# ================== DB INITIALIZATION ==================

def init_db():
    """Create tables if not exist."""
    conn = _connect()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            student_id TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS failed_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT,
            password TEXT,
            timestamp TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS disabled_users (
            student_id TEXT PRIMARY KEY
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS locked_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT,
            path TEXT,
            status TEXT,        -- 'locked' / 'unlocked'
            locked_at TEXT,
            unlocked_at TEXT,
            salt TEXT          -- base64 encoded salt for key derivation
        )
    """)

    # Add salt column if it doesn't exist (for backward compatibility)
    try:
        c.execute("ALTER TABLE locked_files ADD COLUMN salt TEXT")
        print("[EduLocker] Added salt column to locked_files table")
    except sqlite3.OperationalError:
        # Column already exists, which is fine
        pass
    
    # Migrate existing users table to add UNIQUE constraint on email if needed
    _migrate_email_unique_constraint(conn, c)

    _commit_and_backup(conn)
    conn.close()


def _migrate_email_unique_constraint(conn, c):
    """
    Migrate existing users table to add UNIQUE constraint on email column.
    This is safe to run multiple times - it only recreates the table if needed.
    """
    try:
        # Check if UNIQUE constraint already exists by examining table schema
        c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'")
        result = c.fetchone()
        if result and result[0]:
            sql = result[0].upper()
            if 'EMAIL' in sql and ('UNIQUE' in sql or 'PRIMARY KEY' in sql.split('EMAIL')[1].split(',')[0]):
                # Constraint likely exists, try creating unique index as backup
                try:
                    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_unique ON users(email)")
                    print("[EduLocker] Email UNIQUE constraint/index exists")
                    return
                except sqlite3.OperationalError:
                    pass
        
        # Check for duplicates before adding constraint
        c.execute("SELECT email, COUNT(*) FROM users GROUP BY email HAVING COUNT(*) > 1")
        duplicates = c.fetchall()
        if duplicates:
            print(f"[EduLocker] WARNING: Found {len(duplicates)} duplicate emails. Cannot add UNIQUE constraint.")
            print("[EduLocker] Duplicate check in register_user() will prevent new duplicates.")
            return
        
        # No duplicates, safe to add UNIQUE constraint via index
        try:
            c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_unique ON users(email)")
            print("[EduLocker] Added UNIQUE index on email column")
        except sqlite3.OperationalError as e:
            if "UNIQUE constraint failed" not in str(e):
                print(f"[EduLocker] Could not add UNIQUE index: {e}")
    except Exception as e:
        print(f"[EduLocker] Migration check warning: {e}")


def init_reset_tokens_table():
    conn = _connect()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS reset_tokens (
            student_id TEXT PRIMARY KEY,
            token TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    _commit_and_backup(conn)
    conn.close()


def migrate_legacy_data():
    """Move old Data and reset_tokens into secure hidden folder within dist directory with proper structure."""
    import subprocess
    
    try:
        # Determine current directory (where EXE or script is located)
        if getattr(sys, 'frozen', False):
            current_dir = os.path.dirname(sys.executable)
        else:
            current_dir = os.path.dirname(os.path.abspath(__file__))
        
        # Get target directories with proper structure
        hidden_dir = os.path.join(current_dir, ".EduLockerData")
        logs_dir = os.path.join(hidden_dir, "Data", "Logs")
        os.makedirs(logs_dir, exist_ok=True)
        
        print(f"[EduLocker] Migrating data to local hidden folder: {hidden_dir}")
        print(f"[EduLocker] Using proper structure: Data/Logs/ for system files")
        
        # Move Data folder contents
        old_data_dir = os.path.join(current_dir, "Data")
        if os.path.exists(old_data_dir):
            print("[EduLocker] Moving Data folder contents...")
            for item in os.listdir(old_data_dir):
                src = os.path.join(old_data_dir, item)
                dst = os.path.join(hidden_dir, item)
                if not os.path.exists(dst):
                    if os.path.isdir(src):
                        shutil.copytree(src, dst)
                    else:
                        shutil.copy2(src, dst)
                    print(f"[EduLocker] Moved: {item}")
            # Remove old Data folder after successful migration
            shutil.rmtree(old_data_dir)
            print("[EduLocker] Removed old Data folder")
        
        # Move individual files - system files go to Data/Logs/, others to base
        system_files_to_logs = [
            "reset_tokens.txt",
            "reset_tokens", 
            "locked_accounts.json"
        ]
        
        other_files_to_base = [
            "config.json",
            "edulocker.db",
            "edulocker_backup.db",
            "counters.json",
            "locked_data.json",
            "unauthorized_logins.json",
            "email_config.json"
        ]
        
        # Move system files to Data/Logs/
        for filename in system_files_to_logs:
            old_file = os.path.join(current_dir, filename)
            if os.path.exists(old_file):
                dst_file = os.path.join(logs_dir, filename)
                if not os.path.exists(dst_file):
                    shutil.move(old_file, dst_file)
                    print(f"[EduLocker] Moved system file to Data/Logs/: {filename}")
        
        # Move other files to base directory
        for filename in other_files_to_base:
            old_file = os.path.join(current_dir, filename)
            if os.path.exists(old_file):
                dst_file = os.path.join(hidden_dir, filename)
                if not os.path.exists(dst_file):
                    shutil.move(old_file, dst_file)
                    print(f"[EduLocker] Moved: {filename}")
        
        # Hide target folder and its contents
        try:
            subprocess.run(["attrib", "+h", hidden_dir], shell=True, capture_output=True)
            subprocess.run(["attrib", "+h", os.path.join(hidden_dir, "*")], shell=True, capture_output=True)
            print("[EduLocker] Hidden folder secured")
        except Exception:
            pass
        
        print("[EduLocker] Data migration completed successfully")
        
    except Exception as e:
        print(f"[EduLocker] Migration warning: {e}")


def migrate_legacy():
    """Migrate any old files (optional; safe to run)."""
    # Check for legacy users.txt in current directory (for migration)
    if os.path.exists("users.txt"):
        with open("users.txt", "r", encoding="utf-8") as f, _connect() as conn:
            c = conn.cursor()
            for line in f:
                parts = line.strip().split(",")
                if len(parts) == 3:
                    sid, pw_hash, email = parts
                    c.execute("""
                        INSERT OR IGNORE INTO users (student_id, password_hash, email)
                        VALUES (?, ?, ?)
                    """, (sid, pw_hash, email))
            _commit_and_backup(conn)


def migrate_user_files(student_id, old_password):
    """
    Migrate legacy locked files from password-based encryption to master key encryption.
    This allows users to permanently convert old files to the new system.
    """
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT path, salt FROM locked_files WHERE student_id=? AND status='locked'", (student_id,))
    rows = c.fetchall()
    conn.close()

    migrated_count = 0
    failed_count = 0

    for locked_file, salt_b64 in rows:
        try:
            # Skip files already using master key (salt is NULL)
            if not salt_b64 or not salt_b64.strip():
                continue
                
            print(f"[Migration] Converting {os.path.basename(locked_file)}...")
            
            # Decrypt with old password-based key
            salt = base64.b64decode(salt_b64.encode('utf-8'))
            f_old = derive_fernet_key(old_password, salt)
            zip_path = decrypt_file(locked_file, f_old)

            # Re-encrypt with master key
            f_new = get_master_fernet()
            encrypt_file(zip_path, f_new)

            # Update database to mark as migrated (set salt to NULL)
            with _connect() as conn2:
                c2 = conn2.cursor()
                c2.execute("UPDATE locked_files SET salt=NULL WHERE path=?", (locked_file,))
                _commit_and_backup(conn2)
            
            migrated_count += 1
            print(f"[Migration] Successfully migrated {os.path.basename(locked_file)}")
            
        except Exception as e:
            failed_count += 1
            log_event("migration", f"Migration failed for {locked_file}: {e}")
            print(f"[Migration] Failed to migrate {os.path.basename(locked_file)}: {e}")

    if migrated_count > 0:
        print(f"[Migration] Successfully migrated {migrated_count} files to master key system")
    if failed_count > 0:
        print(f"[Migration] Failed to migrate {failed_count} files")
    
    return migrated_count, failed_count


# ================== CRYPTO & FILE HELPERS ==================

def get_master_fernet():
    """
    Get or create a persistent master Fernet key for encryption/decryption.
    This ensures password changes don't break access to locked files.
    """
    import json, os
    from cryptography.fernet import Fernet
    
    cfg = app_data_path("config.json")
    if not os.path.exists(cfg):
        # Generate new master key
        key = Fernet.generate_key()
        with open(cfg, "w") as f:
            json.dump({"master_key": key.decode()}, f)
        print("[EduLocker] Created new master encryption key")
        return Fernet(key)
    else:
        try:
            with open(cfg, "r") as f:
                data = json.load(f)
            return Fernet(data["master_key"].encode())
        except Exception as e:
            raise ValueError(f"Failed to get master key: {e}")


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def derive_fernet_key(password: str, salt: bytes = None):
    """
    Derive a Fernet key from password and optional salt.
    If salt is provided, uses it for key derivation.
    If salt is None, generates a new salt and returns (fernet_key, salt).
    """
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.backends import default_backend
    
    if salt is None:
        # Generate new salt for new files
        salt = os.urandom(16)
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100000,
            backend=default_backend()
        )
        key = base64.urlsafe_b64encode(kdf.derive(password.encode()))
        return Fernet(key), salt
    else:
        # Use provided salt for existing files
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100000,
            backend=default_backend()
        )
        key = base64.urlsafe_b64encode(kdf.derive(password.encode()))
        return Fernet(key)


def derive_fernet_key_legacy(password: str) -> Fernet:
    """Legacy key derivation for backward compatibility with files locked before salt system"""
    digest = hashlib.sha256(password.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def get_folder_size(path):
    total_size = 0
    for dirpath, _, filenames in os.walk(path):
        for f in filenames:
            fp = os.path.join(dirpath, f)
            if os.path.exists(fp):
                total_size += os.path.getsize(fp)
    return total_size


def zip_folder(folder_path, zip_path):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
        for root, _, files in os.walk(folder_path):
            for file in files:
                full_path = os.path.join(root, file)
                relative_path = os.path.relpath(full_path, folder_path)
                zipf.write(full_path, relative_path)


def unzip_folder(zip_path, extract_to):
    with zipfile.ZipFile(zip_path, "r") as zipf:
        zipf.extractall(extract_to)


def resolve_duplicate_name(folder_path):
    base_dir = os.path.dirname(folder_path)
    name_only = os.path.basename(folder_path)
    new_path = folder_path
    if not os.path.exists(new_path):
        return new_path
    counter = 1
    while True:
        new_name = f"{name_only} ({counter})"
        new_path = os.path.join(base_dir, new_name)
        if not os.path.exists(new_path):
            return new_path
        counter += 1


def encrypt_file(file_path, fernet_key: Fernet):
    with open(file_path, "rb") as f:
        data = f.read()
    encrypted = fernet_key.encrypt(data)
    with open(file_path + ".locked", "wb") as f:
        f.write(encrypted)
    os.remove(file_path)


def decrypt_file(encrypted_path, fernet_key: Fernet):
    with open(encrypted_path, "rb") as f:
        data = f.read()
    decrypted = fernet_key.decrypt(data)
    original_zip = encrypted_path.replace(".locked", "")
    with open(original_zip, "wb") as f:
        f.write(decrypted)
    return original_zip


# ================== USER & AUTH ==================

def register_user(student_id, password, email) -> bool:
    pwd_hash = hash_password(password)
    try:
        with _connect() as conn:
            c = conn.cursor()
            # Check if email already exists
            c.execute("SELECT 1 FROM users WHERE email=?", (email,))
            if c.fetchone():
                print("[!] Registration failed: email already exists")
                return False
            
            c.execute("""
                INSERT INTO users (student_id, password_hash, email)
                VALUES (?, ?, ?)
            """, (student_id, pwd_hash, email))
            _commit_and_backup(conn)
        return True
    except sqlite3.IntegrityError:
        return False


def authenticate_user(student_id, password) -> bool:
    users = load_users()
    if student_id not in users:
        return False
    return users[student_id]["password_hash"] == hash_password(password)






def get_database_stats():
    """Get current database statistics for verification."""
    try:
        conn = _connect()
        c = conn.cursor()
        
        stats = {}
        
        # Count records in each table
        tables = ['users', 'locked_files', 'event_logs', 'failed_attempts', 'reset_tokens', 'disabled_users']
        for table in tables:
            try:
                c.execute(f"SELECT COUNT(*) FROM {table}")
                stats[table] = c.fetchone()[0]
            except sqlite3.OperationalError:
                stats[table] = "Table does not exist"
        
        conn.close()
        return stats
        
    except Exception as e:
        print(f"[EduLocker] Failed to get database stats: {e}")
        return None












def disable_user(student_id):
    with _connect() as conn:
        c = conn.cursor()
        c.execute("INSERT OR IGNORE INTO disabled_users (student_id) VALUES (?)", (student_id,))
        _commit_and_backup(conn)


def enable_user(student_id):
    with _connect() as conn:
        c = conn.cursor()
        c.execute("DELETE FROM disabled_users WHERE student_id=?", (student_id,))
        _commit_and_backup(conn)


def delete_user(student_id):
    with _connect() as conn:
        c = conn.cursor()
        c.execute("DELETE FROM users WHERE student_id = ?", (student_id,))
        c.execute("DELETE FROM failed_attempts WHERE student_id = ?", (student_id,))
        c.execute("DELETE FROM locked_files WHERE student_id = ?", (student_id,))
        c.execute("DELETE FROM reset_tokens WHERE student_id = ?", (student_id,))
        _commit_and_backup(conn)


def change_password(student_id, old_password, new_password) -> bool:
    """Change user password."""
    if not authenticate_user(student_id, old_password):
        return False
    
    new_hash = hash_password(new_password)
    with _connect() as conn:
        c = conn.cursor()
        c.execute("UPDATE users SET password_hash=? WHERE student_id=?", (new_hash, student_id))
        _commit_and_backup(conn)
    return True


def reset_password(student_id, new_password):
    """Reset user password (admin function)."""
    new_hash = hash_password(new_password)
    with _connect() as conn:
        c = conn.cursor()
        c.execute("UPDATE users SET password_hash=? WHERE student_id=?", (new_hash, student_id))
        _commit_and_backup(conn)


def get_all_users():
    with _connect() as conn:
        c = conn.cursor()
        c.execute("SELECT student_id, email FROM users")
        return c.fetchall()


def load_users():
    users = {}
    with _connect() as conn:
        c = conn.cursor()
        c.execute("SELECT student_id, password_hash, email FROM users")
        rows = c.fetchall()
    for sid, pwd, email in rows:
        users[sid] = {"password_hash": pwd, "email": email}
    return users


def save_user(student_id, pw_hash, email):
    with _connect() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT OR REPLACE INTO users (student_id, password_hash, email)
            VALUES (?, ?, ?)
        """, (student_id, pw_hash, email))
        _commit_and_backup(conn)


# ================== FAILED ATTEMPTS ==================

def log_failed_attempt(student_id, password):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _connect() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT INTO failed_attempts (student_id, password, timestamp)
            VALUES (?, ?, ?)
        """, (student_id, password, timestamp))
        _commit_and_backup(conn)


def count_failed_attempts(student_id):
    with _connect() as conn:
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM failed_attempts WHERE student_id=?", (student_id,))
        return c.fetchone()[0]


def clear_failed_attempts(student_id):
    with _connect() as conn:
        c = conn.cursor()
        c.execute("DELETE FROM failed_attempts WHERE student_id=?", (student_id,))
        _commit_and_backup(conn)


def is_user_disabled(student_id):
    with _connect() as conn:
        c = conn.cursor()
        c.execute("SELECT 1 FROM disabled_users WHERE student_id=?", (student_id,))
        return c.fetchone() is not None


# ================== LOGGING ==================

def log_event(log_type, message):
    # Use fixed LOGS_DIR location - absolute path lockdown
    os.makedirs(LOGS_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_files = {
        "system": "system_log.txt",
        "lock": "lock_log.txt",
        "unlock": "unlock_log.txt",
        "reset": "reset_log.txt",
        "email": "email_log.txt",
        "admin": "admin_log.txt"
    }
    filename = log_files.get(log_type.lower(), "general_log.txt")
    log_path = os.path.join(LOGS_DIR, filename)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {message}\n")


def log_unlock_event(folder_path: str, student_id: str, status: str):
    """Write unlock events to unlock_log.txt in LOGS_DIR.
    Each line format:
    [YYYY-MM-DD HH:MM:SS] Folder '<path>' <status> by <student_id>
    Example status strings from callers:
      - "unlocked successfully"
      - "unlock failed - Invalid password"
    """
    os.makedirs(LOGS_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_path = os.path.join(LOGS_DIR, "unlock_log.txt")
    line = f"[{timestamp}] Folder '{folder_path}' {status} by {student_id}"
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def log_email_event(recipient: str, subject: str, status: str):
    """
    Log every email event (sent or failed) to email_log.txt
    """
    from datetime import datetime
    os.makedirs(LOGS_DIR, exist_ok=True)
    log_path = os.path.join(LOGS_DIR, "email_log.txt")
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
                f"To: {recipient} | Subject: {subject} | Status: {status}\n")


# ================== LOCKED FILES MANAGEMENT ==================

def update_locked_data(student_id, locked_path, salt=None):
    folder_name = os.path.basename(locked_path).replace(".locked", "")
    with _connect() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT INTO locked_files (student_id, path, status, locked_at, unlocked_at, salt)
            VALUES (?, ?, 'locked', ?, NULL, ?)
        """, (student_id, locked_path, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), salt))
        _commit_and_backup(conn)


def mark_file_unlocked(student_id, locked_file_path):
    try:
        conn = _connect()
        c = conn.cursor()
        c.execute("""
            UPDATE locked_files
            SET status = 'unlocked',
                unlocked_at = CURRENT_TIMESTAMP
            WHERE student_id = ? AND path = ?
        """, (student_id, locked_file_path))
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        print(f"[EduLocker] WARNING: DB unlock update failed: {e}")
        return False


# ================== PDF REPORT ==================

def _fetch_failed_attempt_lines(student_id):
    with _connect() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT password, timestamp
            FROM failed_attempts
            WHERE student_id=?
            ORDER BY id ASC
        """, (student_id,))
        rows = c.fetchall()
    return [f"[{ts}] Failed login attempt for '{student_id}' using password: '{pwd}'" for pwd, ts in rows]


def create_pdf_log(student_id, pdf_path, recovery_token=None):
    lines = _fetch_failed_attempt_lines(student_id)
    if not lines:
        return False
    cpdf = canvas.Canvas(pdf_path, pagesize=letter)
    width, height = letter
    logo_path = "institution_logo.png"
    logo_w, logo_h = 2.0 * inch, 2.0 * inch
    if os.path.exists(logo_path):
        cpdf.drawImage(logo_path, 40, height - 140, width=logo_w, height=logo_h, preserveAspectRatio=True)
    cpdf.setFont("Helvetica-Bold", 14)
    cpdf.drawString(40 + logo_w + 10, height - 50, "EduLocker - Intrusion Alert Report")
    cpdf.setFont("Helvetica", 12)
    cpdf.drawString(40 + logo_w + 10, height - 75, "Institution: UMPSA (University of Malaysia Pahang Al-Sultan Abdullah)")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cpdf.setFont("Helvetica", 12)
    cpdf.drawString(40 + logo_w + 10, height - 100, f"Date: {now}")
    cpdf.line(30, height - 120, width - 30, height - 120)
    cpdf.setFillColor(colors.red)
    cpdf.drawString(40, height - 160, f"ALERT: Multiple Failed Login Attempts Detected for {student_id}")
    y = height - 180
    if recovery_token:
        cpdf.setFont("Helvetica-Oblique", 10)
        for msg in [
            "Your account has been temporarily LOCKED for 1 hour.",
            "To unlock immediately, use your recovery token:",
            f"RECOVERY TOKEN: {recovery_token}"
        ]:
            cpdf.drawString(40, y, msg)
            y -= 18
        cpdf.setFillColor(colors.black)
        y -= 10
    cpdf.setFont("Helvetica-Oblique", 10)
    for line in lines:
        if y < 50:
            cpdf.showPage()
            y = height - 50
            cpdf.setFont("Helvetica-Oblique", 10)
        cpdf.drawString(40, y, line)
        y -= 18
    cpdf.line(30, 50, width - 30, 50)
    cpdf.drawCentredString(width / 2, 30, "Generated by EduLocker Security System")
    cpdf.save()
    return True


# ================== SHARED CLI/GUI FUNCTIONS ==================

import tempfile, shutil, time, os, re

def lock_cli(folder, password, student_id):
    """Shared logic for both CLI and GUI lock operation"""
    if not os.path.isdir(folder):
        raise Exception("Invalid folder selected.")

    folder_size = get_folder_size(folder)
    if folder_size > 1 * 1024 * 1024 * 1024:
        raise Exception("Folder exceeds 1GB limit.")

    temp_dir = tempfile.gettempdir()
    folder_name = os.path.basename(folder.rstrip(os.sep))
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    zip_name = f"{folder_name}_{timestamp}.zip"
    zip_path = os.path.join(temp_dir, zip_name)

    zip_folder(folder, zip_path)
    shutil.rmtree(folder)

    # Use master key for new encryption (password-independent)
    fernet = get_master_fernet()
    encrypt_file(zip_path, fernet)
    if os.path.exists(zip_path):
        os.remove(zip_path)

    desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
    secured_folder = os.path.join(desktop_path, "SecuredByEduLocker", student_id)
    os.makedirs(secured_folder, exist_ok=True)

    locked_file_path = zip_path + ".locked"
    new_path = os.path.join(secured_folder, os.path.basename(locked_file_path))
    shutil.move(locked_file_path, new_path)

    # Store with NULL salt to indicate master key encryption
    update_locked_data(student_id, new_path, None)
    log_event("lock", f"Folder '{folder}' locked by {student_id}")
    return new_path


def unlock_cli(locked_file, password, student_id):
    """Shared logic for both CLI and GUI unlock operation"""
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT student_id, salt FROM locked_files WHERE path=? AND status='locked'", (locked_file,))
    row = c.fetchone()
    conn.close()
    
    if not row:
        raise Exception("File not found in database or already unlocked.")
    
    owner, salt_b64 = row
    if owner != student_id:
        log_event("unlock", f"Unauthorized unlock attempt by {student_id} on {locked_file}")
        raise PermissionError(f"Access Denied: File belongs to {owner}.")

    # Try master key first (for new files), then fallback to password-based decryption
    try:
        # 1. Try master key (new encryption model)
        fernet = get_master_fernet()
        zip_path = decrypt_file(locked_file, fernet)
        print("[EduLocker] Unlocked using master key")
    except Exception:
        # 2. Fallback: old encryption with password+salt
        print("[EduLocker] Trying legacy password-based decryption...")
        if salt_b64 and salt_b64.strip():
            salt = base64.b64decode(salt_b64.encode('utf-8'))
            fernet = derive_fernet_key(password, salt)
        else:
            fernet = derive_fernet_key_legacy(password)
        zip_path = decrypt_file(locked_file, fernet)
        print("[EduLocker] Unlocked using legacy password-based key")

    base = os.path.basename(zip_path).rsplit(".zip", 1)[0]
    extract_name = re.sub(r"_(\d{8}_\d{6})$", "", base)
    parent_dir = os.path.dirname(locked_file)
    desired_path = os.path.join(parent_dir, extract_name)
    extract_to = resolve_duplicate_name(desired_path)
    os.makedirs(extract_to, exist_ok=True)

    unzip_folder(zip_path, extract_to)
    os.remove(zip_path)
    os.remove(locked_file)
    mark_file_unlocked(student_id, locked_file)

    log_event("unlock", f"Folder unlocked by {student_id} at {extract_to}")
    return extract_to
