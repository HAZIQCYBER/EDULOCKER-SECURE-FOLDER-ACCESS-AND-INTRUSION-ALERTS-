import random
import string
import re
import smtplib
import socket
import json
import hashlib
import os
from datetime import datetime, timedelta, timezone
from tkinter import messagebox
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
# Try to import timezone libraries with fallback
# Note: zoneinfo requires tzdata package which may not be available in EXE bundles
MYT_TZ = None
MYT_OFFSET_HOURS = 8  # MYT is UTC+8

try:
    import pytz  # type: ignore
    MYT_TZ = pytz.timezone("Asia/Kuala_Lumpur")
except (ImportError, Exception):
    try:
        from zoneinfo import ZoneInfo
        MYT_TZ = ZoneInfo("Asia/Kuala_Lumpur")
    except (ImportError, Exception, ModuleNotFoundError):
        # Fallback: Manual offset (UTC+8 for MYT) - Use this in EXE if tzdata not available
        MYT_TZ = None

from utils import app_data_path
from utils import log_email_event

SENDER_EMAIL = "kl2311015296@student.uptm.edu.my"
SENDER_PASSWORD = "mzrf cvzy fvgr zvub"

# Verification settings
VERIFICATION_TTL_MINUTES = 2
RESEND_COOLDOWN_SECONDS = 60
MAX_RESENDS_PER_HOUR = 3

# JSON storage path
VERIFICATION_CODES_FILE = app_data_path("verification_codes.json")


def generate_verification_code(length=6):
    return ''.join(random.choices(string.digits, k=length))


def _hash_code(code):
    """Hash verification code using SHA-256."""
    return hashlib.sha256(code.encode('utf-8')).hexdigest()


def _load_verification_codes():
    """Load verification codes from JSON file."""
    if os.path.exists(VERIFICATION_CODES_FILE):
        try:
            with open(VERIFICATION_CODES_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def _save_verification_codes(data):
    """Save verification codes to JSON file."""
    try:
        with open(VERIFICATION_CODES_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"Error saving verification codes: {e}")


def _get_current_code_record(email):
    """Get current active code record for email."""
    codes_db = _load_verification_codes()
    return codes_db.get(email, None)


def _utc_to_myt(utc_dt_str):
    """Convert UTC datetime string to MYT."""
    try:
        utc_dt = datetime.fromisoformat(utc_dt_str)
        if utc_dt.tzinfo is None:
            utc_dt = utc_dt.replace(tzinfo=timezone.utc)
        
        if MYT_TZ is not None:
            try:
                myt_dt = utc_dt.astimezone(MYT_TZ)
                return myt_dt.strftime("%Y-%m-%d %H:%M:%S")
            except (Exception, AttributeError):
                # Fallback to manual offset if timezone fails
                myt_dt = utc_dt + timedelta(hours=MYT_OFFSET_HOURS)
                return myt_dt.strftime("%Y-%m-%d %H:%M:%S")
        else:
            # Manual offset: UTC+8 for MYT
            myt_dt = utc_dt + timedelta(hours=MYT_OFFSET_HOURS)
            return myt_dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        # Ultimate fallback - just show UTC time with offset notation
        try:
            utc_dt = datetime.fromisoformat(utc_dt_str)
            if utc_dt.tzinfo is None:
                utc_dt = utc_dt.replace(tzinfo=timezone.utc)
            myt_dt = utc_dt + timedelta(hours=MYT_OFFSET_HOURS)
            return myt_dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return "N/A"


# ✅ Validate email format
def is_valid_email(email):
    return re.match(r"[^@]+@[^@]+\.[^@]+", email)


# ✅ Check domain (e.g., gmail.com) actually exists
def domain_exists(email):
    try:
        domain = email.split('@')[1]
        socket.gethostbyname(domain)
        return True
    except Exception:
        return False


def _send_email_with_code(email, code, is_resend=False):
    """Internal function to send email with code and timestamp."""
    if not is_valid_email(email):
        if not is_resend:
            messagebox.showerror("Invalid Email", "Please enter a valid email address format.")
        return False

    if not domain_exists(email):
        if not is_resend:
            messagebox.showerror("Invalid Domain", "The email domain does not exist. Please check again.")
        return False

    # Get current code record for timestamp
    record = _get_current_code_record(email)
    if record:
        issued_local = _utc_to_myt(record['issued_at'])
    else:
        # Current time in MYT (always use manual offset for reliability in EXE)
        issued_local = (datetime.now(timezone.utc) + timedelta(hours=MYT_OFFSET_HOURS)).strftime("%Y-%m-%d %H:%M:%S")

    subject = "Verification Code"
    body = f"""Hello,

You are registering for EduLocker.

Please use the following verification code to complete your registration:

VERIFICATION CODE: {code}

This code will expire in {VERIFICATION_TTL_MINUTES} minutes.
Time issued: {issued_local} (MYT)

If you did not request this, please ignore this email.

Regards,
EduLocker – Secure File Access and Intrusion Alerts for Educational Labs"""

    msg = MIMEMultipart()
    msg['From'] = SENDER_EMAIL
    msg['To'] = email
    msg['Subject'] = subject
    msg.attach(MIMEText(body, 'plain'))

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as server:
            server.starttls()
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            server.send_message(msg)

        if not is_resend:
            messagebox.showinfo("Email Sent", f"Verification code successfully sent to:\n{email}")
        try:
            log_email_event(email, subject, "Sent successfully")
        except Exception:
            pass
        return True

    except smtplib.SMTPRecipientsRefused:
        if not is_resend:
            messagebox.showerror("Email Failed", "The email address was refused by the server.")
        try:
            log_email_event(email, subject, "Failed - Recipients refused")
        except Exception:
            pass
    except smtplib.SMTPAuthenticationError:
        if not is_resend:
            messagebox.showerror("Email Failed", "Authentication failed for the sender email.")
        try:
            log_email_event(email, subject, "Failed - Authentication error")
        except Exception:
            pass
    except smtplib.SMTPConnectError:
        if not is_resend:
            messagebox.showerror("Email Failed", "Could not connect to the email server.")
        try:
            log_email_event(email, subject, "Failed - Connection error")
        except Exception:
            pass
    except Exception as e:
        if not is_resend:
            messagebox.showerror("Email Failed", f"Unexpected error:\n{e}")
        try:
            log_email_event(email, subject, f"Failed - {e}")
        except Exception:
            pass
    return False


# ✅ Send verification email with domain & format checking
def send_verification_email(email, code):
    """Generate and send first verification code. Store it in JSON."""
    if not is_valid_email(email):
        messagebox.showerror("Invalid Email", "Please enter a valid email address format.")
        return False

    if not domain_exists(email):
        messagebox.showerror("Invalid Domain", "The email domain does not exist. Please check again.")
        return False

    # Generate code if not provided
    if not code:
        code = generate_verification_code()

    # Hash the code before storing
    code_hash = _hash_code(code)
    
    # Calculate timestamps
    now_utc = datetime.now(timezone.utc)
    expires_at = now_utc + timedelta(minutes=VERIFICATION_TTL_MINUTES)
    
    # Load existing codes
    codes_db = _load_verification_codes()
    
    # Count resends in last hour
    one_hour_ago = now_utc - timedelta(hours=1)
    resend_count = 0
    for email_key, record in codes_db.items():
        if email_key == email:
            record_issued = datetime.fromisoformat(record['issued_at'])
            if record_issued > one_hour_ago:
                resend_count += 1
    
    # Store new code
    codes_db[email] = {
        'code_hash': code_hash,
        'code': code,  # Store plain code temporarily for verification
        'issued_at': now_utc.isoformat(),
        'expires_at': expires_at.isoformat(),
        'resend_count': resend_count + 1,
        'last_resend_at': now_utc.isoformat()
    }
    
    _save_verification_codes(codes_db)
    
    # Send email
    return _send_email_with_code(email, code, is_resend=False)


def resend_verification_code(email):
    """
    Resend verification code with cooldown and rate limiting.
    Returns success message or error message.
    """
    if not is_valid_email(email):
        return "Invalid email address."
    
    codes_db = _load_verification_codes()
    record = codes_db.get(email, None)
    
    now_utc = datetime.now(timezone.utc)
    
    # Check if there's an existing record
    if record:
        # Check cooldown (60 seconds)
        last_resend = datetime.fromisoformat(record.get('last_resend_at', record['issued_at']))
        time_since_last = (now_utc - last_resend).total_seconds()
        
        if time_since_last < RESEND_COOLDOWN_SECONDS:
            remaining = int(RESEND_COOLDOWN_SECONDS - time_since_last)
            return f"Please wait {remaining} seconds before resending."
        
        # Check if current code is still valid (not expired)
        expires_at = datetime.fromisoformat(record['expires_at'])
        if now_utc < expires_at:
            # Code still valid, allow resend but generate new code
            pass
        
        # Check rate limit (3 per hour)
        resend_count = record.get('resend_count', 0)
        if resend_count >= MAX_RESENDS_PER_HOUR:
            # Check if oldest resend was more than 1 hour ago
            one_hour_ago = now_utc - timedelta(hours=1)
            issued_at = datetime.fromisoformat(record['issued_at'])
            if issued_at > one_hour_ago:
                return f"Rate limit exceeded. Maximum {MAX_RESENDS_PER_HOUR} resends per hour."
    
    # Generate new code
    new_code = generate_verification_code()
    code_hash = _hash_code(new_code)
    
    # Count resends in last hour (check all records for this email)
    one_hour_ago = now_utc - timedelta(hours=1)
    recent_resends = 0
    
    # Check existing record for this email
    if record:
        # Count based on resend_count if within hour
        issued_at = datetime.fromisoformat(record.get('issued_at', '2000-01-01T00:00:00+00:00'))
        if issued_at > one_hour_ago:
            recent_resends = record.get('resend_count', 1)
    
    if recent_resends >= MAX_RESENDS_PER_HOUR:
        return f"Rate limit exceeded. Maximum {MAX_RESENDS_PER_HOUR} resends per hour."
    
    # Update record
    expires_at = now_utc + timedelta(minutes=VERIFICATION_TTL_MINUTES)
    codes_db[email] = {
        'code_hash': code_hash,
        'code': new_code,  # Store plain code temporarily
        'issued_at': now_utc.isoformat(),
        'expires_at': expires_at.isoformat(),
        'resend_count': recent_resends + 1,
        'last_resend_at': now_utc.isoformat()
    }
    
    _save_verification_codes(codes_db)
    
    # Send email (silently, no messagebox)
    if _send_email_with_code(email, new_code, is_resend=True):
        return new_code  # Return the new code for verification window
    else:
        return None  # Error sending


def verify_code(email, entered_code):
    """
    Verify the entered code against stored code.
    Returns (success: bool, message: str, code: str)
    """
    codes_db = _load_verification_codes()
    record = codes_db.get(email, None)
    
    if not record:
        return False, "No verification code found. Please request a new code.", None
    
    # Check expiry
    now_utc = datetime.now(timezone.utc)
    expires_at = datetime.fromisoformat(record['expires_at'])
    
    if now_utc > expires_at:
        return False, "Code has expired. Please request a new code.", None
    
    # Get stored code (plain text for comparison)
    stored_code = record.get('code', '')
    
    if entered_code.strip() == stored_code:
        # Verification successful - remove record
        codes_db.pop(email, None)
        _save_verification_codes(codes_db)
        return True, "Code verified successfully.", stored_code
    else:
        return False, "Incorrect verification code. Please try again.", None
