import sqlite3
import os

from utils import backup_db, app_data_path

DB_FILE = app_data_path("edulocker.db")
TXT_FILE = "users.txt"

def migrate_users():
    if not os.path.exists(TXT_FILE):
        print("No users.txt found, skipping migration.")
        return
    
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    
    # Pastikan table wujud
    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        student_id TEXT PRIMARY KEY,
        password_hash TEXT NOT NULL,
        email TEXT NOT NULL,
        disabled INTEGER DEFAULT 0
    )
    """)
    
    with open(TXT_FILE, "r") as f:
        for line in f:
            parts = line.strip().split(",")
            if len(parts) >= 3:
                student_id, password_hash, email = parts[:3]
                try:
                    c.execute("INSERT OR IGNORE INTO users (student_id, password_hash, email) VALUES (?, ?, ?)",
                              (student_id, password_hash, email))
                except Exception as e:
                    print("Error inserting:", e)
    
    conn.commit()
    backup_db()
    conn.close()
    print("Migration completed. Users moved to database.")

if __name__ == "__main__":
    migrate_users()
