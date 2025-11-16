import os
import json
import random
import string
import smtplib
import tempfile
import datetime
import re
from tkinter import messagebox
import customtkinter as ctk
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from utils import app_data_path
USER_DATA_FILE = app_data_path("users.json")
RESET_TOKEN_FILE = app_data_path("reset_tokens.txt")

# =========================
# SMTP / Email credentials
# (Use environment variables for safety; fall back to your provided ones)
# =========================
SMTP_HOST = os.getenv("EDULOCKER_SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("EDULOCKER_SMTP_PORT", "587"))
FROM_EMAIL = os.getenv("EDULOCKER_EMAIL", "kl2311015296@student.uptm.edu.my")
FROM_PASSWORD = os.getenv("EDULOCKER_EMAIL_APP_PASSWORD", "xfzj thfs qqwd jopl")  # Gmail App Password recommended


# =========================
# Helpers
# =========================
def generate_token(length: int = 8) -> str:
    """Generate a simple alphanumeric token."""
    chars = string.ascii_letters + string.digits
    return ''.join(random.choice(chars) for _ in range(length))


def save_token(username: str, token: str) -> None:
    """Append token to a simple text file store."""
    with open(RESET_TOKEN_FILE, "a", encoding="utf-8") as f:
        f.write(f"{username}:{token}\n")


def load_users() -> dict:
    """Load users from JSON; return {} on error."""
    if not os.path.exists(USER_DATA_FILE):
        return {}
    try:
        with open(USER_DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def valid_email_format(email: str) -> bool:
    """Basic format validation (not MX/Live check)."""
    return re.match(r"^[^@]+@[^@]+\.[^@]+$", email or "") is not None


def send_reset_email(to_email: str, token: str, username: str) -> bool:
    """
    Send a plain-text password reset token email (no PDF).
    Returns True if sent successfully, else False.
    """
    subject = "EduLocker Password Reset Token"
    body = (
        f"Hi {username},\n\n"
        f"You requested to reset your EduLocker password.\n"
        f"Your recovery token is: {token}\n\n"
        "Steps:\n"
        "1) Open EduLocker\n"
        "2) Click 'Forgot Password'\n"
        "3) Enter your username and the token above\n"
        "4) Set a new password\n\n"
        "If you did not request this, you can ignore this email.\n\n"
        "Regards,\nEduLocker Security System"
    )

    try:
        msg = MIMEMultipart()
        msg["From"] = FROM_EMAIL
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        server = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
        server.starttls()
        server.login(FROM_EMAIL, FROM_PASSWORD)
        server.send_message(msg)
        server.quit()
        return True
    except Exception as e:
        print("Failed to send email:", e)
        return False


# =========================
# CTk send-token window
# =========================
def open_ctk_send_token_window():
    def center(win, w=350, h=200):
        try:
            win.update_idletasks()
            sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
            x, y = int((sw - w) / 2), int((sh - h) / 2)
            win.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            pass

    def send_token():
        username = entry_username.get().strip()
        if not username:
            messagebox.showerror("Error", "Please enter a username.")
            return

        users = load_users()
        if username not in users:
            messagebox.showerror("Error", "Username not found.")
            return

        user_email = users[username].get("email", "").strip()
        if not user_email:
            messagebox.showerror("Error", "No email associated with this user.")
            return
        if not valid_email_format(user_email):
            messagebox.showerror("Error", f"Email looks invalid: {user_email}")
            return

        token = generate_token()
        save_token(username, token)

        sent = send_reset_email(user_email, token, username)
        if sent:
            messagebox.showinfo("Success", f"Reset token sent to {user_email}")
            window.destroy()
        else:
            messagebox.showerror("Error", "Failed to send reset email. Please try again later.")

    window = ctk.CTkToplevel()
    window.title("Send Reset Token")
    window.resizable(False, False)
    try:
        window.grab_set()
        window.transient()
    except Exception:
        pass
    center(window, 360, 200)

    ctk.CTkLabel(window, text="Enter Username", font=("Segoe UI", 14, "bold")).pack(pady=(14, 6))
    entry_username = ctk.CTkEntry(window, width=260, placeholder_text="e.g. AM2311XXXXXX")
    entry_username.pack(pady=(0, 8))

    ctk.CTkButton(window, text="Send Reset Token", command=send_token).pack(pady=10)
