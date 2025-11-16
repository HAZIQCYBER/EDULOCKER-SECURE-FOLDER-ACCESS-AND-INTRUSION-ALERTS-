import json
import time
import os
from utils import app_data_path

LOCK_FILE = app_data_path("locked_accounts.json")

def load_locked_accounts():
    if os.path.exists(LOCK_FILE):
        with open(LOCK_FILE, "r") as f:
            return json.load(f)
    return {}

def save_locked_accounts(data):
    with open(LOCK_FILE, "w") as f:
        json.dump(data, f)

def is_account_locked(student_id):
    data = load_locked_accounts()
    if student_id in data:
        expiry = data[student_id]['expires_at']
        if time.time() < expiry:
            return True
        else:
            # auto unlock after time passed
            del data[student_id]
            save_locked_accounts(data)
    return False

def lock_account(student_id, duration_minutes=60, recovery_token=None):
    data = load_locked_accounts()
    data[student_id] = {
        'expires_at': time.time() + (duration_minutes * 60),
        'token': recovery_token
    }
    save_locked_accounts(data)

def unlock_account(student_id, token):
    data = load_locked_accounts()
    if student_id in data and data[student_id]['token'] == token:
        del data[student_id]
        save_locked_accounts(data)
        return True
    return False
