# shared_functions.py
# Shared functions for both user and admin applications

import os
import sys
import json
import time
import tempfile
import shutil
import re
from typing import Tuple, Optional

# Import existing modules
from utils import (
    init_db, migrate_legacy, init_reset_tokens_table,
    hash_password, derive_fernet_key, zip_folder, unzip_folder,
    encrypt_file, decrypt_file, load_users, save_user,
    log_failed_attempt, count_failed_attempts, clear_failed_attempts,
    is_user_disabled, log_event, record_unauthorized_attempt,
    get_folder_size, update_locked_data, mark_file_unlocked,
    authenticate_user, register_user
)
from lock_manager import is_account_locked, lock_account, unlock_account
from locked_at import cleanup_old_locked_files

def resource_path(relative_path: str) -> str:
    """Get path for development & when built as .exe"""
    if hasattr(sys, "_MEIPASS"):   # if running from exe
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)

def ensure_initialized():
    """Ensure DB/structure is ready for CLI & GUI."""
    try:
        init_db()
        init_reset_tokens_table()
        migrate_legacy()
        cleanup_old_locked_files()
    except Exception as e:
        print(f"[EduLocker] init warning: {e}")

def normalize_locked_path(path: str) -> str:
    """
    Normalize locked file path for CLI operations.
    - Strips quotes from the path
    - Converts .locked.zip.enc → .zip.locked
    - Converts folder path → folder.zip.locked
    - Ensures absolute paths are handled correctly
    """
    # Strip quotes
    path = path.strip('"\'')
    
    # Convert legacy format
    if path.endswith('.locked.zip.enc'):
        path = path.replace('.locked.zip.enc', '.zip.locked')
    
    # If it's a folder path, convert to expected locked format
    if os.path.isdir(path):
        folder_name = os.path.basename(path.rstrip(os.sep))
        parent_dir = os.path.dirname(path)
        path = os.path.join(parent_dir, f"{folder_name}.zip.locked")
    
    # Ensure absolute path
    return os.path.abspath(path)

def perform_lock(folder_path: str, student_id: str, password: str) -> Tuple[bool, str]:
    """
    Perform folder lock operation.
    Returns (success, message)
    """
    try:
        folder_path = os.path.abspath(folder_path)
        if not os.path.isdir(folder_path):
            return False, f"Folder not found: {folder_path}"
        
        # Size check
        folder_size = get_folder_size(folder_path)
        MAX_FOLDER_SIZE = 1 * 1024 * 1024 * 1024  # 1GB
        if folder_size > MAX_FOLDER_SIZE:
            return False, "Folder size exceeds 1GB"
        
        # Create temp zip
        temp_dir = tempfile.gettempdir()
        folder_name = os.path.basename(folder_path.rstrip(os.sep))
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        zip_name = f"{folder_name}_{timestamp}.zip"
        zip_path = os.path.join(temp_dir, zip_name)
        
        # Zip folder
        zip_folder(folder_path, zip_path)
        
        # Remove original folder
        shutil.rmtree(folder_path, ignore_errors=True)
        
        # Encrypt zip
        fernet = derive_fernet_key(password)
        encrypt_file(zip_path, fernet)
        
        # Clean up temp zip
        if os.path.exists(zip_path):
            os.remove(zip_path)
        
        # Move to secured location
        desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
        secured_folder = os.path.join(desktop_path, "SecuredByEduLocker", student_id)
        os.makedirs(secured_folder, exist_ok=True)
        
        locked_file_path = zip_path + ".locked"
        new_path = os.path.join(secured_folder, os.path.basename(locked_file_path))
        shutil.move(locked_file_path, new_path)
        
        # Update metadata
        try:
            update_locked_data(student_id, new_path, original_name=folder_name, timestamp=timestamp)
        except TypeError:
            # fallback for old signature
            update_locked_data(student_id, new_path)
        
        log_event("lock", f"Folder '{folder_path}' locked by {student_id}")
        return True, f"Folder locked successfully. Saved at: {new_path}"
        
    except Exception as e:
        log_event("lock", f"Failed to lock folder '{folder_path}' by {student_id}: {e}")
        return False, f"Lock failed: {e}"

def perform_unlock(locked_file_path: str, student_id: str, password: str) -> Tuple[bool, str]:
    """
    Perform file unlock operation.
    Returns (success, message)
    """
    try:
        locked_file_path = os.path.abspath(locked_file_path)
        if not (os.path.isfile(locked_file_path) and locked_file_path.endswith(".locked")):
            return False, f"Not a valid .locked file: {locked_file_path}"
        
        # Ownership check
        owner_ok = False
        if os.path.exists("locked_data.json"):
            with open("locked_data.json", "r") as f:
                data = json.load(f)
            for uid, entries in data.items():
                for entry in entries:
                    if entry.get("locked_file") == locked_file_path:
                        if uid == student_id:
                            owner_ok = True
                        break
        
        if not owner_ok:
            log_event("unlock", f"Access denied '{locked_file_path}' by {student_id}")
            return False, f"Access denied: File not owned by {student_id}"
        
        # Decrypt
        fernet = derive_fernet_key(password)
        zip_path = decrypt_file(locked_file_path, fernet)
        
        # Get base name and extract name
        base = os.path.basename(zip_path).rsplit(".zip", 1)[0]
        extract_name = re.sub(r"_(\d{8}_\d{6})$", "", base)
        
        # Try to get original name from metadata
        try:
            if os.path.exists("locked_data.json"):
                with open("locked_data.json", "r") as f:
                    meta = json.load(f)
                for entry in meta.get(student_id, []):
                    if entry.get("locked_file") == locked_file_path and entry.get("original_name"):
                        extract_name = entry["original_name"]
                        entry["status"] = "unlocked"
                with open("locked_data.json", "w") as f:
                    json.dump(meta, f, indent=4)
        except Exception:
            pass
        
        # Ensure unique folder name
        parent_dir = os.path.dirname(locked_file_path)
        def _unique_extract_dir(pdir: str, base_name: str) -> str:
            candidate = os.path.join(pdir, base_name)
            if not os.path.exists(candidate):
                return candidate
            i = 2
            while os.path.exists(os.path.join(pdir, f"{base_name} ({i})")):
                i += 1
            return os.path.join(pdir, f"{base_name} ({i})")
        
        extract_to = _unique_extract_dir(parent_dir, extract_name)
        
        # Create target folder
        try:
            os.makedirs(extract_to, exist_ok=True)
        except Exception:
            pass
        
        # Extract and cleanup
        unzip_folder(zip_path, extract_to)
        for p in (zip_path, locked_file_path):
            try:
                os.remove(p)
            except Exception:
                pass
        
        log_event("unlock", f"Folder '{extract_to}' unlocked by {student_id}")
        return True, f"Folder unlocked successfully at: {extract_to}"
        
    except Exception as e:
        log_event("unlock", f"Unlock failed '{locked_file_path}' by {student_id}: {e}")
        return False, f"Unlock failed: {e}"

def validate_credentials(student_id: str, password: str) -> Tuple[bool, str]:
    """
    Validate user credentials.
    Returns (is_valid, message)
    """
    try:
        users = load_users()
        if student_id not in users:
            return False, "Student ID not found"
        
        # Check if account is locked
        if is_account_locked(student_id):
            return False, "Account is currently locked"
        
        # Check if user is disabled
        if is_user_disabled(student_id):
            return False, "Account has been disabled by admin"
        
        # Verify password
        if not authenticate_user(student_id, password):
            # Log failed attempt
            log_failed_attempt(student_id, "***")  # mask password
            log_event("system", f"Login failed for {student_id} - Incorrect password")
            record_unauthorized_attempt(student_id)
            
            # Check for lockout
            attempts = count_failed_attempts(student_id)
            if attempts >= 3:
                # Lock account and send alert
                import secrets
                user_email = users.get(student_id, {}).get('email', '').strip()
                recovery_token = secrets.token_hex(4)
                
                try:
                    lock_account(student_id, duration_minutes=60, recovery_token=recovery_token)
                    log_event("system", f"Account {student_id} locked after {attempts} consecutive failed login attempts")
                except Exception as e:
                    log_event("system", f"Failed to lock account {student_id}: {e}")
                
                # Send email alert if available
                if user_email:
                    try:
                        from email_alert import send_alert_email
                        send_alert_email(
                            subject="EduLocker Alert: Multiple Failed Login Attempts",
                            body=(
                                f"There have been {attempts} failed login attempts for student ID: '{student_id}'.\n"
                                f"Your account has been locked for 60 minutes.\n\n"
                                f"Recovery token: {recovery_token}\n\n"
                                "Use this token in EduLocker to unlock your account from the recovery dialog."
                            ),
                            receiver_email=user_email
                        )
                        log_event("email", f"Alert email sent to {user_email} after multiple failed logins")
                    except Exception as e:
                        log_event("email", f"Failed to send alert email to {user_email}: {e}")
                
                try:
                    clear_failed_attempts(student_id)
                except Exception:
                    pass
                
                return False, "Account locked due to multiple failed attempts. Check your email for recovery token."
            
            return False, "Incorrect password"
        
        # Clear failed attempts on successful login
        clear_failed_attempts(student_id)
        return True, "Login successful"
        
    except Exception as e:
        log_event("system", f"Login error for {student_id}: {e}")
        return False, f"Login error: {e}"

def get_user_info(student_id: str) -> dict:
    """Get user information from database."""
    try:
        users = load_users()
        if student_id in users:
            return users[student_id]
        return {}
    except Exception:
        return {}

def is_admin_user(student_id: str) -> bool:
    """Check if user is admin."""
    return student_id.lower() == "admin"
