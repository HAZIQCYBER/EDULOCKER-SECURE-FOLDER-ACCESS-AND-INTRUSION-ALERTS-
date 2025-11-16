#database.py
import sqlite3
from utils import app_data_path

DB_FILE = app_data_path("edulocker.db")

def create_tables():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()

    # Table untuk users
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            student_id TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            email TEXT NOT NULL,
            is_disabled INTEGER DEFAULT 0
        )
    ''')

    # Table untuk locked files
    c.execute('''
        CREATE TABLE IF NOT EXISTS locked_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT,
            file_path TEXT NOT NULL,
            lock_date TEXT,
            status TEXT DEFAULT 'locked',
            FOREIGN KEY (student_id) REFERENCES users(student_id)
        )
    ''')

    # Table untuk reset tokens
    c.execute('''
        CREATE TABLE IF NOT EXISTS reset_tokens (
            token TEXT PRIMARY KEY,
            student_id TEXT,
            created_at TEXT,
            FOREIGN KEY (student_id) REFERENCES users(student_id)
        )
    ''')

    # Table untuk logs
    c.execute('''
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT,
            description TEXT,
            timestamp TEXT
        )
    ''')

    conn.commit()
    conn.close()

if __name__ == "__main__":
    create_tables()
    print("Database & tables created successfully!")
