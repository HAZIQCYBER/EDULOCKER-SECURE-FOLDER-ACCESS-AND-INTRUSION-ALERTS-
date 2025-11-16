import os
import json
import random
import string
import smtplib
import re

import customtkinter as ctk
from tkinter import messagebox
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from utils import _connect, backup_db, hash_password  # use your existing helpers

# ================== Config ==================
from utils import app_data_path
RESET_TOKEN_FILE = app_data_path("reset_tokens.txt")
SENDER_EMAIL     = "kl2311015296@student.uptm.edu.my"
SENDER_PASSWORD  = "xfzj thfs qqwd jopl"   # use an app password

# ================== Helpers ==================
def _center(win, w=400, h=240):
    try:
        win.update_idletasks()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        x, y = int((sw - w) / 2), int((sh - h) / 2)
        win.geometry(f"{w}x{h}+{x}+{y}")
    except Exception:
        win.geometry(f"{w}x{h}")

def load_users():
    """Read users from your SQLite DB (student_id, password_hash, email)."""
    users = {}
    conn = None
    try:
        conn = _connect()
        cur = conn.cursor()
        cur.execute("SELECT student_id, password_hash, email FROM users")
        for sid, pwd_hash, email in cur.fetchall():
            users[sid] = {"password_hash": pwd_hash, "email": email}
    except Exception:
        pass
    finally:
        try:
            if conn:
                conn.close()
        except Exception:
            pass
    return users

# --- token store (simple file) ---
def load_tokens():
    tokens = {}
    if os.path.exists(RESET_TOKEN_FILE):
        with open(RESET_TOKEN_FILE, "r", encoding="utf-8") as f:
            for line in f:
                if ":" in line:
                    user, token = line.strip().split(":", 1)
                    tokens[user] = token
    return tokens

def save_tokens(tokens):
    with open(RESET_TOKEN_FILE, "w", encoding="utf-8") as f:
        for user, token in tokens.items():
            f.write(f"{user}:{token}\n")

def save_token(username, token):
    tokens = load_tokens()
    tokens[username] = token
    save_tokens(tokens)

def remove_token(username):
    tokens = load_tokens()
    if username in tokens:
        del tokens[username]
        save_tokens(tokens)

def generate_token(length=8):
    chars = string.ascii_letters + string.digits
    return ''.join(random.choice(chars) for _ in range(length))

def send_reset_email(to_email: str, token: str, username: str) -> bool:
    """Plain text email (no attachments). Returns True/False."""
    subject = "EduLocker - Your Password Reset Token"
    body = (
        f"Hi {username},\n\n"
        f"You requested to reset your EduLocker password.\n"
        f"Your recovery token is: {token}\n\n"
        f"If you did not request this, please ignore this email.\n\n"
        f"Regards,\nEduLocker Security System"
    )

    msg = MIMEMultipart()
    msg["From"] = SENDER_EMAIL
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    try:
        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(SENDER_EMAIL, SENDER_PASSWORD)
        server.sendmail(SENDER_EMAIL, to_email, msg.as_string())
        server.quit()
        return True
    except Exception as e:
        print("Email failed:", e)
        return False

# ================== UI: Send Token ==================
def open_ctk_send_token_window():
    win = ctk.CTkToplevel()
    win.title("Send Reset Token")
    win.resizable(False, False)
    _center(win, 420, 210)
    try:
        win.grab_set(); win.focus_force(); win.lift()
    except Exception:
        pass

    F_TITLE = ctk.CTkFont(family="Segoe UI", size=16, weight="bold")
    F_TEXT  = ctk.CTkFont(family="Segoe UI", size=12)
    F_SMALL = ctk.CTkFont(family="Segoe UI", size=11)

    card = ctk.CTkFrame(win, corner_radius=14)
    card.pack(expand=True, fill="both", padx=14, pady=14)
    card.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(card, text="Reset Password", font=F_TITLE).grid(row=0, column=0, pady=(8, 2))
    ctk.CTkLabel(card, text="Enter your username to receive a recovery token.", font=F_SMALL)\
        .grid(row=1, column=0, pady=(0, 10))

    row = ctk.CTkFrame(card, fg_color="transparent")
    row.grid(row=2, column=0, sticky="ew", padx=14)
    row.grid_columnconfigure(0, weight=1)

    username_entry = ctk.CTkEntry(row, width=280, font=F_TEXT, placeholder_text="e.g. AM2311XXXXXX")
    username_entry.grid(row=0, column=0, sticky="ew")

    status = ctk.CTkLabel(card, text="", font=F_SMALL, text_color="#EF4444", anchor="center", justify="center")
    status.grid(row=3, column=0, sticky="ew", padx=16, pady=(6, 0))

    btns = ctk.CTkFrame(card, fg_color="transparent"); btns.grid(row=4, column=0, pady=(12, 6))
    send_btn = ctk.CTkButton(btns, text="Send Token", width=120)
    cancel_btn = ctk.CTkButton(btns, text="Cancel", width=110, fg_color="transparent", border_width=1)
    send_btn.pack(side="left", padx=6); cancel_btn.pack(side="left", padx=6)

    def set_busy(b):
        try:
            send_btn.configure(state=("disabled" if b else "normal"))
            cancel_btn.configure(state=("disabled" if b else "normal"))
            win.configure(cursor="watch" if b else "")
            win.update_idletasks()
        except Exception:
            pass

    def do_send():
        status.configure(text="", text_color="#EF4444")
        username = username_entry.get().strip()
        if not username:
            status.configure(text="Please enter a username.")
            return

        users = load_users()
        if username not in users:
            status.configure(text="Username not found.")
            return

        email = (users[username].get("email") or "").strip()
        if not email:
            status.configure(text="No email associated with this user.")
            return

        set_busy(True)
        try:
            token = generate_token()
            save_token(username, token)
            ok = send_reset_email(email, token, username)
            if ok:
                try:
                    messagebox.showinfo("Success", f"Reset token sent to {email}")
                except Exception:
                    pass
                win.destroy()
                open_ctk_reset_password_window()
            else:
                status.configure(text="Failed to send email. Please try again.")
        except Exception as e:
            status.configure(text=f"Error: {e}")
        finally:
            set_busy(False)

    send_btn.configure(command=do_send)
    cancel_btn.configure(command=win.destroy)

    win.bind("<Return>", lambda e: do_send())
    win.bind("<Escape>", lambda e: win.destroy())
    username_entry.focus()

# ================== UI: Reset Password ==================
def open_ctk_reset_password_window():
    win = ctk.CTkToplevel()
    win.title("Reset Password")
    win.resizable(False, False)
    _center(win, 440, 360)
    try:
        win.grab_set(); win.focus_force(); win.lift()
    except Exception:
        pass

    F_TITLE = ctk.CTkFont(family="Segoe UI", size=16, weight="bold")
    F_TEXT  = ctk.CTkFont(family="Segoe UI", size=12)
    F_SMALL = ctk.CTkFont(family="Segoe UI", size=11)

    card = ctk.CTkFrame(win, corner_radius=14)
    card.pack(expand=True, fill="both", padx=14, pady=14)
    card.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(card, text="Reset Password", font=F_TITLE).grid(row=0, column=0, pady=(8, 6))

    username_entry = ctk.CTkEntry(card, placeholder_text="Username", width=300, font=F_TEXT)
    token_entry    = ctk.CTkEntry(card, placeholder_text="Reset Token", width=300, font=F_TEXT)
    new_pw_entry   = ctk.CTkEntry(card, placeholder_text="New Password", show="*", width=300, font=F_TEXT, state="disabled")
    conf_pw_entry  = ctk.CTkEntry(card, placeholder_text="Confirm Password", show="*", width=300, font=F_TEXT, state="disabled")

    username_entry.grid(row=1, column=0, pady=(0, 6))
    token_entry.grid(row=2, column=0, pady=(0, 10))
    new_pw_entry.grid(row=3, column=0, pady=(0, 6))
    conf_pw_entry.grid(row=4, column=0, pady=(0, 10))

    # centered + full width
    status = ctk.CTkLabel(card, text="", font=F_SMALL, text_color="#EF4444", anchor="center", justify="center")
    status.grid(row=5, column=0, sticky="ew", padx=6, pady=(0, 4))

    btns = ctk.CTkFrame(card, fg_color="transparent"); btns.grid(row=6, column=0, pady=(4, 6))
    verify_btn = ctk.CTkButton(btns, text="Verify Token", width=140)
    reset_btn  = ctk.CTkButton(btns, text="Reset Password", width=160, state="disabled")
    verify_btn.pack(side="left", padx=6); reset_btn.pack(side="left", padx=6)

    def verify_token():
        status.configure(text="", text_color="#EF4444")
        username = username_entry.get().strip()
        token    = token_entry.get().strip()
        if not username or not token:
            status.configure(text="Enter username and token.")
            return
        tokens = load_tokens()
        if tokens.get(username) == token:
            status.configure(
                text="Token verified. You can set a new password.",
                text_color="#22C55E"
            )
            new_pw_entry.configure(state="normal")
            conf_pw_entry.configure(state="normal")
            reset_btn.configure(state="normal")
        else:
            status.configure(text="Invalid token or username.", text_color="#EF4444")

    def reset_password():
        status.configure(text="", text_color="#EF4444")
        username = username_entry.get().strip()
        pw1      = new_pw_entry.get()
        pw2      = conf_pw_entry.get()

        if pw1 != pw2:
            status.configure(text="Passwords do not match.")
            return

        # Strong password: 8+ chars, upper, lower, digit, ANY special char
        if len(pw1) < 8 or \
           not re.search(r"[A-Z]", pw1) or \
           not re.search(r"[a-z]", pw1) or \
           not re.search(r"[0-9]", pw1) or \
           not re.search(r"[^A-Za-z0-9]", pw1):
            status.configure(text="Weak password. Use upper, lower, digit, and special char.")
            return

        # Update DB with your utils.hash_password
        conn = None
        try:
            # Use the new reset_password function from utils.py which handles master key
            from utils import reset_password
            reset_password(username, pw1)
            
            remove_token(username)
            try:
                messagebox.showinfo("Success", "Password has been reset.\n\nNote: A new master key has been generated. Old folders locked with the previous password will no longer be accessible.")
            except Exception:
                pass
            win.destroy()
        except Exception as e:
            status.configure(text=f"Error: {e}")

    verify_btn.configure(command=verify_token)
    reset_btn.configure(command=reset_password)

    # Enter = verify first; after verified, Enter = reset
    win.bind("<Return>", lambda e: verify_token() if reset_btn.cget("state") == "disabled" else reset_password())
    win.bind("<Escape>", lambda e: win.destroy())
    username_entry.focus()
