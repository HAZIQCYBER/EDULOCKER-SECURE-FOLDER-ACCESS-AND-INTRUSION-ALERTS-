import json
import os
import shutil
import tkinter as tk
import customtkinter as ctk
import re
import threading
import time
from customtkinter import CTkInputDialog
from tkinter import filedialog, messagebox
from customtkinter import CTkImage
from PIL import Image, ImageTk  # IMPORTANT: need ImageTk for .iconphoto

import sys, os

# Fix encoding for Windows
if sys.platform == 'win32':
    try:
        import io
        if hasattr(sys.stdout, 'buffer') and sys.stdout.buffer is not None:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    except Exception:
        # Fallback: just set encoding without buffer manipulation
        pass

COLORS = {
    "bg": "#0D1117",
    "panel": "#161B22",
    "text": "#E6EDF3",
    "muted": "#8B949E",
    "cyan": "#06B6D4",
    "indigo": "#4F46E5",
    "indigoH": "#4338CA",
    "border": "#30363D",
    "error": "#EF4444",
    "success": "#22C55E"
}

from utils import (
    init_db, migrate_legacy, migrate_legacy_data, init_reset_tokens_table,
    hash_password, derive_fernet_key, zip_folder, unzip_folder,
    encrypt_file, decrypt_file, load_users, save_user,
    log_failed_attempt, count_failed_attempts, clear_failed_attempts,
    is_user_disabled, log_event, log_unlock_event,
    get_folder_size, update_locked_data, mark_file_unlocked,
    authenticate_user, register_user
)

from email_alert import send_alert_email
from reset_password import open_ctk_send_token_window
from lock_manager import is_account_locked, lock_account, unlock_account
from registercode import (
    generate_verification_code, 
    send_verification_email, 
    resend_verification_code, 
    verify_code,
    RESEND_COOLDOWN_SECONDS
)
from locked_at import cleanup_old_locked_files

# Fallback for CTkInputDialog if needed
try:
    from customtkinter import CTkInputDialog
except Exception:
    from tkinter import simpledialog as CTkInputDialog  # fallback alias

def resource_path(relative_path: str) -> str:
    """Dapatkan path fail untuk development & bila build jadi .exe"""
    if hasattr(sys, "_MEIPASS"):   # kalau run dari exe
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


class EduLockerApp:
    MAX_FOLDER_SIZE = 1 * 1024 * 1024 * 1024  # 1GB
    
    def __init__(self, root):
        self.root = root
        self.root.title("Edulocker (Secure Folder And Intrusion Alerts)")
        self.root.geometry("800x500")
        self.root.minsize(600, 400)

        # === Set window icon ===
        self.set_window_icon()

        # === Set global theme ===
        ctk.set_appearance_mode("dark")   # dark mode
        self.root.configure(fg_color="#0F1117")  # tukar background utama

        # === Main Frame ikut warna root ===
        self.main_frame = ctk.CTkFrame(
            master=self.root,
            fg_color="#0F1117"   # sama warna root → tak nampak kelabu
        )
        self.main_frame.grid(row=0, column=0, sticky="nsew")

        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

        # --- Load logo (safe) --- #
        logo_path = resource_path("LOGO.png")
        self.logo_ctk_image = None
        try:
            if os.path.exists(logo_path):
                logo_image = Image.open(logo_path).resize((100, 100))
                self.logo_ctk_image = ctk.CTkImage(light_image=logo_image,
                                                dark_image=logo_image,
                                                size=(100, 100))
        except Exception:
            self.logo_ctk_image = None  # fail gracefully

        if self.logo_ctk_image:
            self.logo_label = ctk.CTkLabel(self.main_frame, image=self.logo_ctk_image, text="")
            self.logo_label.place(x=40, y=40)
            self.logo_label.lift()
            
        
        # --- Users & font ---
        self.users = load_users()
        self.current_user = None
        self.password = None
        self.dynamic_font = ctk.CTkFont(family="Arial", size=16)
        self.root.bind("<Configure>", self.update_font_size)

        self.create_login_screen()
        
        # in-memory counters (default)
        self.locked_count = 0
        self.unlocked_count = 0
        
        # Auto-refresh job ID for cancellation
        self.refresh_job_id = None

        # load from file (persisted)
        self.load_counters()
        
    def set_window_icon(self):
        """Set the appropriate window icon based on the interface type"""
        try:
            # Determine if this is the user interface (main.py) or admin interface
            # Since this is main.py, it's the user interface
            icon_path = resource_path("EDULOCKER USER.ico")
            
            if os.path.exists(icon_path):
                self.root.iconbitmap(icon_path)
                print(f"[EduLocker] ✅ User interface icon loaded: {icon_path}")
            else:
                print(f"[EduLocker] ⚠️ Warning: User interface icon not found at {icon_path}")
                print("[EduLocker] 💡 Make sure 'EDULOCKER USER.ico' is in the same directory as main.py")
                
        except Exception as e:
            print(f"[EduLocker] ⚠️ Warning: Could not set window icon: {e}")
            print("[EduLocker] 💡 The application will continue without a custom icon")
        
    def save_counters(self):
        # Use fixed COUNTERS_JSON location - absolute path lockdown
        from utils import COUNTERS_JSON
        data = {
            "locked_count": self.locked_count,
        }
        with open(COUNTERS_JSON, "w") as f:
            json.dump(data, f)

    def load_counters(self):
        # Use fixed COUNTERS_JSON location - absolute path lockdown
        from utils import COUNTERS_JSON
        if os.path.exists(COUNTERS_JSON):
            try:
                with open(COUNTERS_JSON, "r") as f:
                    data = json.load(f)
                    self.locked_count = data.get("locked_count", 0)
            except json.JSONDecodeError:
                self.locked_count = 0
        else:
            self.locked_count = 0

    def update_font_size(self, event=None):
        width = self.root.winfo_width()
        size = max(12, int(width / 50))
        self.dynamic_font.configure(size=size)

    def clear_frame(self):
        for widget in self.main_frame.winfo_children():
            widget.destroy()
            
    def check_student_id_live(self, event=None):
        student_id = self.reg_student_id.get().strip()

        # Kalau kosong → sembunyikan status label
        if not student_id:
            self.id_status.grid_remove()
            return
        else:
            self.id_status.grid()

        # Semak dalam database (case-insensitive)
        self.users = load_users()
        existing_ids = [uid.lower() for uid in self.users.keys()]  # tukar semua ke huruf kecil

        if student_id.lower() in existing_ids:  # semak tanpa kira huruf besar/kecil
            self.id_status.configure(
                text="❌ ID already exists",
                text_color=self.COLORS.get("error", "#EF4444")
            )
        else:
            self.id_status.configure(
                text="✅ ID available",
                text_color=self.COLORS.get("success", "#22C55E")
            )
                
    def check_email_live(self, event=None):
        email = self.reg_email.get().strip()
        if not email:
            self.email_status.grid_remove()
            return
        else:
            self.email_status.grid()

        ok_format = re.match(r"^[^@]+@[^@]+\.[^@]+$", email)
        self.users = load_users()
        existing_emails = [u.get("email", "").lower() for u in self.users.values()]

        if not ok_format:
            self.email_status.configure(text="❌ Invalid email format", text_color=self.COLORS.get("error", "#EF4444"))
        elif email.lower() in existing_emails:
            self.email_status.configure(text="❌ Email already exists", text_color=self.COLORS.get("error", "#EF4444"))
        else:
            self.email_status.configure(text="✅ Email available", text_color=self.COLORS.get("success", "#22C55E"))
        
    # ---------------- Register ----------------
    def create_register_screen(self):
        self.clear_frame()

        # === Theme (local + store on self for reuse) ===
        COLORS = {
            "bg":      "#0D1117",
            "panel":   "#161B22",
            "text":    "#E6EDF3",
            "muted":   "#8B949E",
            "cyan":    "#06B6D4",
            "indigo":  "#4F46E5",
            "indigoH": "#4338CA",
            "border":  "#30363D",
            "error":   "#EF4444",
            "success": "#22C55E",
        }
        FONT = {
            "brand":  ctk.CTkFont(family="Segoe UI", size=28, weight="bold"),
            "tag":    ctk.CTkFont(family="Segoe UI", size=14),
            "label":  ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            "input":  ctk.CTkFont(family="Segoe UI", size=13),
            "btn":    ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            "small":  ctk.CTkFont(family="Segoe UI", size=14),
            "helper": ctk.CTkFont(family="Segoe UI", size=11, slant="italic"),
        }
        self.COLORS = COLORS
        self.FONT = FONT

        try:
            self.root.configure(fg_color="#0F1117")
        except Exception:
            pass

        # === Layout ===
        container = ctk.CTkFrame(self.main_frame, fg_color=COLORS["bg"])
        container.pack(expand=True, fill="both")
        container.grid_rowconfigure(0, weight=1)
        container.grid_columnconfigure((0, 1), weight=1)

        # Left panel
        left_panel = ctk.CTkFrame(container, fg_color=COLORS["panel"])
        left_panel.grid(row=0, column=0, sticky="nsew")
        left_panel.grid_rowconfigure(99, weight=1)

        if hasattr(self, "logo_ctk_image"):
            ctk.CTkLabel(left_panel, image=self.logo_ctk_image, text="").pack(pady=(60, 16))

        ctk.CTkLabel(left_panel, text="EDULOCKER", font=FONT["brand"], text_color=COLORS["cyan"]).pack()
        ctk.CTkLabel(left_panel, text="Create Your Secure Account", font=FONT["tag"], text_color=COLORS["text"]).pack(pady=(6, 0))
        ctk.CTkLabel(left_panel, text="© 2025 HAZIQZ", font=FONT["small"], text_color=COLORS["muted"]).pack(side="bottom", pady=20)

        # Right panel
        right_panel = ctk.CTkFrame(container, fg_color=COLORS["bg"])
        right_panel.grid(row=0, column=1, sticky="nsew")
        right_panel.grid_columnconfigure(0, weight=1)
        right_panel.grid_rowconfigure(99, weight=1)

        form = ctk.CTkFrame(right_panel, fg_color=COLORS["panel"], corner_radius=12)
        form.place(relx=0.5, rely=0.5, anchor="center")
        form.grid_columnconfigure(0, weight=1)

        # --- Register Form UI (Clean & Organized) ---

        # --- Title & Subtitle ---
        ctk.CTkLabel(
            form,
            text="REGISTER NEW USER",
            font=FONT["label"],
            text_color=COLORS["cyan"]
        ).grid(row=0, column=0, pady=(20, 2))

        ctk.CTkLabel(
            form,
            text="Enter your details to proceed",
            font=FONT["small"],
            text_color=COLORS["muted"]
        ).grid(row=1, column=0, pady=(0, 12))

        # --- Student ID ---
        ctk.CTkLabel(
            form,
            text="USERNAME",
            font=FONT["label"],
            text_color=COLORS["muted"]
        ).grid(row=2, column=0, sticky="w", padx=20, pady=(0, 4))

        self.reg_student_id = ctk.CTkEntry(
            form,
            placeholder_text="Enter your Username",
            width=320,
            font=FONT["input"],
            border_color=COLORS["border"]
        )
        self.reg_student_id.grid(row=3, column=0, padx=20, pady=(0, 2), sticky="ew")

        # --- Live Student ID Status ---
        self.id_status = ctk.CTkLabel(
            form,
            text="",
            font=FONT["helper"],
            text_color=COLORS["error"]
        )
        self.id_status.grid(row=4, column=0, sticky="w", padx=22, pady=(0, 8))
        self.id_status.grid_remove()

        # Bind untuk semak Student ID live
        self.reg_student_id.bind("<KeyRelease>", self.check_student_id_live)

        # --- Password ---
        ctk.CTkLabel(
            form,
            text="PASSWORD",
            font=FONT["label"],
            text_color=COLORS["muted"]
        ).grid(row=5, column=0, sticky="w", padx=20, pady=(0, 4))

        pw_row = ctk.CTkFrame(form, fg_color="transparent")
        pw_row.grid(row=6, column=0, sticky="ew", padx=16, pady=(0, 4))
        pw_row.grid_columnconfigure(0, weight=1)

        self.reg_password = ctk.CTkEntry(
            pw_row,
            placeholder_text="Create a strong password",
            show="*",
            width=280,
            font=FONT["input"],
            border_color=COLORS["border"]
        )
        self.reg_password.grid(row=0, column=0, sticky="ew", padx=(4, 6))

        # --- Show Password Toggle ---
        self.show_password_var = ctk.BooleanVar(value=False)
        def toggle_password_visibility():
            self.reg_password.configure(show="" if self.show_password_var.get() else "*")

        ctk.CTkCheckBox(
            pw_row,
            text="Show",
            variable=self.show_password_var,
            command=toggle_password_visibility,
            checkbox_width=16,
            checkbox_height=16
        ).grid(row=0, column=1, sticky="e")

        # --- Password Strength ---
        self.pass_status = ctk.CTkLabel(
            form,
            text="",
            font=FONT["helper"],
            text_color=COLORS["error"]
        )
        self.pass_status.grid(row=7, column=0, sticky="w", padx=20, pady=(0, 4))
        self.pass_status.grid_remove()

        self.pass_meter = ctk.CTkProgressBar(form)
        self.pass_meter.set(0)
        self.pass_meter.grid(row=8, column=0, sticky="ew", padx=20, pady=(0, 8))
        self.pass_meter.grid_remove()

        # Live typing → update strength
        self.reg_password.bind("<KeyRelease>", self.check_password_strength)

        # --- Email ---
        ctk.CTkLabel(
            form,
            text="EMAIL",
            font=FONT["label"],
            text_color=COLORS["muted"]
        ).grid(row=9, column=0, sticky="w", padx=20, pady=(0, 4))

        self.reg_email = ctk.CTkEntry(
            form,
            placeholder_text="Enter your email address",
            width=320,
            font=FONT["input"],
            border_color=COLORS["border"]
        )
        self.reg_email.grid(row=10, column=0, padx=20, pady=(0, 2), sticky="ew")

        # --- Email Status ---
        self.email_status = ctk.CTkLabel(
            form,
            text="",
            font=FONT["helper"],
            text_color=COLORS["error"]
        )
        self.email_status.grid(row=11, column=0, sticky="w", padx=20, pady=(0, 8))
        self.email_status.grid_remove()

        # Bind email live validation (format + duplicate check)
        self.reg_email.bind("<KeyRelease>", self.check_email_live)

        # --- Register ---
        ctk.CTkButton(form, text="REGISTER", command=self.register_user_action,
                    width=180, height=34, corner_radius=8,
                    font=FONT["btn"], fg_color=COLORS["indigo"], hover_color=COLORS["indigoH"],
                    text_color="white")\
            .grid(row=12, column=0, pady=(10, 6))

        # --- OR divider ---
        or_wrap = ctk.CTkFrame(form, fg_color="transparent")
        or_wrap.grid(row=13, column=0, sticky="ew", padx=20, pady=(2, 2))
        ctk.CTkLabel(or_wrap, text="──────────  OR  ──────────",
                    text_color=COLORS["muted"], font=FONT["small"]).pack()

        # --- Back to Login ---
        ctk.CTkButton(form, text="BACK TO LOGIN", command=self.create_login_screen,
                    width=180, height=32, corner_radius=8, font=FONT["btn"],
                    fg_color=COLORS["bg"], hover_color=COLORS["panel"],
                    text_color=COLORS["text"], border_width=1, border_color=COLORS["border"])\
            .grid(row=14, column=0, pady=(2, 10))

        # --- Status / error ---
        self.reg_status = ctk.CTkLabel(form, text="", text_color=COLORS["error"], font=FONT["small"])
        self.reg_status.grid(row=15, column=0, pady=(0, 10))

        # --- Footer ---
        ctk.CTkLabel(form, text="Secure • Private • Encrypted",
                    font=FONT["small"], text_color=COLORS["cyan"])\
            .grid(row=16, column=0, pady=(0, 14))

   
    
    def check_password_strength(self, event=None):
        pwd = self.reg_password.get()

        # === Hide if empty ===
        if not pwd:
            self.pass_status.grid_remove()
            self.pass_meter.grid_remove()
            return
        else:
            self.pass_status.grid()
            self.pass_meter.grid()

        # === Rules ===
        has_len   = len(pwd) >= 8
        has_upper = bool(re.search(r"[A-Z]", pwd))
        has_lower = bool(re.search(r"[a-z]", pwd))
        has_digit = bool(re.search(r"[0-9]", pwd))
        has_spec  = bool(re.search(r"[^A-Za-z0-9]", pwd))  # any special char

        score = sum([has_len, has_upper, has_lower, has_digit, has_spec])
        if len(pwd) >= 12 and score == 5:
            score += 1  # bonus for 12+ strong

        self.pass_meter.set(min(score, 6) / 6.0)

        # === Colors & Messages ===
        colors = getattr(self, "COLORS", {"error": "red", "success": "green"})
        missing = []
        if not has_len:   missing.append("min 8 chars")
        if not has_upper: missing.append("uppercase")
        if not has_lower: missing.append("lowercase")
        if not has_digit: missing.append("digit")
        if not has_spec:  missing.append("special char")

        if missing:
            self.pass_status.configure(
                text="ERROR: Add: " + ", ".join(missing),
                text_color=colors.get("error", "#EF4444")
            )
        else:
            self.pass_status.configure(
                text="SUCCESS: Strong password",
                text_color=colors.get("success", "#22C55E")
            )


    def register_user_action(self):
        student_id = self.reg_student_id.get().strip()
        password   = self.reg_password.get().strip()
        email      = self.reg_email.get().strip()

        # Reload latest users
        self.users = load_users()

        if not student_id or not password or not email:
            self.reg_status.configure(text="Please fill all fields.")
            return

        if student_id in self.users:
            self.reg_status.configure(text="Student ID already exists.")
            return

        # Password policy — ANY special character
        if (len(password) < 8 or
            not re.search(r"[A-Z]", password) or
            not re.search(r"[a-z]", password) or
            not re.search(r"[0-9]", password) or
            not re.search(r"[^A-Za-z0-9]", password)):
            self.reg_status.configure(text="Password must include uppercase, lowercase, digit & special character")
            return
        
        # Safety: prevent duplicate email before verification flow
        existing_emails = [u.get("email", "").lower() for u in self.users.values()]
        if email.lower() in existing_emails:
            self.reg_status.configure(text="Email already registered.")
            return

        # --- Double confirm before sending email ---
        confirm = messagebox.askyesno(
            "Confirm Email",
            "Please make sure your email address is real and accessible.\n\n"
            "You will receive a verification code to this email.\n\n"
            "Do you want to continue?"
        )
        if not confirm:
            self.reg_status.configure(text="Registration cancelled by user.")
            return

        # Verification - code is generated and stored inside send_verification_email
        verification_code = generate_verification_code()
        if not send_verification_email(email, verification_code):
            self.reg_status.configure(text="Failed to send verification email.")
            return

        # Open verification window with resend functionality
        # Note: We don't pass the code to the window - verification uses JSON storage
        verification_result = self.open_verification_window(email)
        if not verification_result:
            self.reg_status.configure(text="Registration cancelled. Verification incomplete.")
            return

        # Register
        if register_user(student_id, password, email):
            self.users[student_id] = {'password_hash': hash_password(password), 'email': email}
            self.show_popup("info", "Success", "Registered successfully! Please login.")
            self.create_login_screen()
        else:
            # Check if it's due to duplicate email or student_id
            from utils import _connect
            try:
                conn = _connect()
                c = conn.cursor()
                c.execute("SELECT 1 FROM users WHERE email=?", (email,))
                if c.fetchone():
                    conn.close()
                    messagebox.showerror("Registration Failed", "Email already registered. Please use a different email.")
                    return
                # If not email, it's likely duplicate student_id
                conn.close()
            except Exception:
                pass
            messagebox.showerror("Registration Failed", "Registration failed. Student ID or email may already exist.")


    # ---------------- Login ----------------
    def create_login_screen(self):
        self.clear_frame()


        COLORS = {
            "bg":      "#0D1117",
            "panel":   "#161B22",
            "text":    "#E6EDF3",
            "muted":   "#8B949E",
            "cyan":    "#06B6D4",
            "indigo":  "#4F46E5",
            "indigoH": "#4338CA",
            "border":  "#30363D",
            "error":   "#EF4444",
        }
        FONT = {
            "brand":  ctk.CTkFont(family="Segoe UI", size=28, weight="bold"),
            "tag":    ctk.CTkFont(family="Segoe UI", size=14),
            "label":  ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            "input":  ctk.CTkFont(family="Segoe UI", size=13),
            "btn":    ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            "small":  ctk.CTkFont(family="Segoe UI", size=14),
        }

        try:
            self.root.configure(fg_color="#0F1117")
        except Exception:
            pass

        # === Layout penuh: kiri branding, kanan borang ===
        container = ctk.CTkFrame(self.main_frame, fg_color=COLORS["bg"])
        container.pack(expand=True, fill="both")
        container.grid_rowconfigure(0, weight=1)
        # pastikan dua panel sentiasa seimbang
        container.grid_columnconfigure(0, weight=1, uniform="cols")
        container.grid_columnconfigure(1, weight=1, uniform="cols")

        # --- Panel kiri (branding) ---
        left_panel = ctk.CTkFrame(container, fg_color=COLORS["panel"])
        left_panel.grid(row=0, column=0, sticky="nsew")
        left_panel.grid_rowconfigure(99, weight=1)

        if hasattr(self, "logo_ctk_image"):
            ctk.CTkLabel(left_panel, image=self.logo_ctk_image, text="").pack(pady=(60, 16))

        ctk.CTkLabel(left_panel, text="EDULOCKER", font=FONT["brand"], text_color=COLORS["cyan"]).pack()
        ctk.CTkLabel(left_panel, text="(Secure Folder And Intrusion Alerts)", font=FONT["tag"], text_color=COLORS["text"]).pack(pady=(6, 0))
        ctk.CTkLabel(left_panel, text="© 2025 HAZIQZ", font=FONT["small"], text_color=COLORS["muted"]).pack(side="bottom", pady=20)

        # --- Panel kanan (FORM LOGIN) ---
        right_panel = ctk.CTkFrame(container, fg_color=COLORS["bg"])
        right_panel.grid(row=0, column=1, sticky="nsew")
        right_panel.grid_columnconfigure(0, weight=1)
        right_panel.grid_rowconfigure(99, weight=1)

        form = ctk.CTkFrame(right_panel, fg_color=COLORS["panel"], corner_radius=12)
        form.place(relx=0.5, rely=0.5, anchor="center")
        form.grid_columnconfigure(0, weight=1)

        # --- Title & subtitle (SAMAKAN dgn register) ---
        ctk.CTkLabel(
            form, text="LOGIN TO CONTINUE",
            font=FONT["label"], text_color=COLORS["cyan"]
        ).grid(row=0, column=0, pady=(12, 2))   # lebih dekat atas

        ctk.CTkLabel(
            form, text="Enter your details to proceed",
            font=FONT["small"], text_color=COLORS["muted"]
        ).grid(row=1, column=0, pady=(0, 16))   # spacing bawah subtitle lebih luas

        # --- USERNAME (SAMA) ---
        ctk.CTkLabel(
            form, text="USERNAME",
            font=FONT["label"], text_color=COLORS["muted"]
        ).grid(row=2, column=0, sticky="w", padx=20, pady=(0, 4))

        self.login_student_id = ctk.CTkEntry(
            form, placeholder_text="Enter your Username",
            width=320, font=FONT["input"], border_color=COLORS["border"]
        )
        self.login_student_id.grid(row=3, column=0, padx=20, pady=(0, 10), sticky="ew")

        # --- PASSWORD (SAMA layout dgn register) ---
        ctk.CTkLabel(
            form, text="PASSWORD",
            font=FONT["label"], text_color=COLORS["muted"]
        ).grid(row=4, column=0, sticky="w", padx=20, pady=(0, 4))

        pw_row = ctk.CTkFrame(form, fg_color="transparent")
        pw_row.grid(row=5, column=0, sticky="ew", padx=16, pady=(0, 8))  # ⬅ sama dgn register
        pw_row.grid_columnconfigure(0, weight=1)

        self.login_password = ctk.CTkEntry(
            pw_row, placeholder_text="Create a strong password",
            show="*", width=280,  # ⬅ sama dgn register
            font=FONT["input"], border_color=COLORS["border"]
        )
        self.login_password.grid(row=0, column=0, sticky="ew", padx=(4, 6))  # ⬅ sama dgn register

        self.login_show_password_var = ctk.BooleanVar(value=False)
        def toggle_login_password():
            self.login_password.configure(show="" if self.login_show_password_var.get() else "*")

        ctk.CTkCheckBox(
            pw_row, text="Show",
            variable=self.login_show_password_var,
            command=toggle_login_password,
            checkbox_width=16, checkbox_height=16
        ).grid(row=0, column=1, sticky="e")

        # --- Forgot Password (betul2 di BAWAH field password, ikut lebar field) ---
        forgot_pw = ctk.CTkLabel(
            pw_row, text="Forgot Password?",
            text_color=COLORS["text"], font=FONT["small"], cursor="hand2"
        )
        forgot_pw.grid(row=1, column=0, columnspan=2, sticky="e", padx=(4, 6), pady=(2, 0))
        forgot_pw.bind("<Button-1>", lambda e: open_ctk_send_token_window())

        # --- LOGIN button (row selepas password block) ---
        ctk.CTkButton(
            form, text="LOGIN", command=self.login_user,
            width=180, height=34, corner_radius=8,
            font=FONT["btn"], fg_color=COLORS["indigo"], hover_color=COLORS["indigoH"], text_color="white"
        ).grid(row=6, column=0, pady=(10, 6))

        # --- OR divider ---
        or_wrap = ctk.CTkFrame(form, fg_color="transparent")
        or_wrap.grid(row=7, column=0, sticky="ew", padx=20, pady=(2, 2))
        ctk.CTkLabel(
            or_wrap, text="──────────  OR  ──────────",
            text_color=COLORS["muted"], font=FONT["small"]
        ).pack()

        # --- REGISTER button (ghost) ---
        ctk.CTkButton(
            form, text="REGISTER NEW USER", command=self.create_register_screen,
            width=180, height=32, corner_radius=8, font=FONT["btn"],
            fg_color=COLORS["bg"], hover_color=COLORS["panel"],
            text_color=COLORS["text"], border_width=1, border_color=COLORS["border"]
        ).grid(row=8, column=0, pady=(4, 12))

        # --- Status / error ---
        self.login_status = ctk.CTkLabel(form, text="", text_color=COLORS["error"], font=FONT["small"])
        self.login_status.grid(row=9, column=0, pady=(0, 10))

        ctk.CTkLabel(
            form, text="Secure • Private • Encrypted",
            font=FONT["small"], text_color=COLORS["cyan"]
        ).grid(row=99, column=0, pady=(30, 20), sticky="s")


    # ---------------- Login ----------------
    def login_user(self):
   
        student_id = ""
        password = ""
        try:
            student_id = self.login_student_id.get().strip()
            password   = self.login_password.get().strip()
        except Exception:

            student_id = getattr(self, "last_login_student_id", "").strip()
            password   = getattr(self, "last_login_password", "").strip()

        if not student_id or not password:
            try:
                self.login_status.configure(text="Please enter Student ID and Password.")
            except Exception:
                pass
            return

        try:
            self.users = load_users() 
        except Exception:

            self.users = getattr(self, "users", {})

        # ====== (lockout) ======
        try:
            if 'is_account_locked' in globals() and callable(is_account_locked) and is_account_locked(student_id):
                try:
                    log_event("system", f"Login failed for {student_id} - Account is currently locked")
                except Exception:
                    pass
                try:
                    log_failed_attempt(student_id, password)
                except Exception:
                    pass
            
                try:
                    self.open_ctk_token_prompt(student_id)
                except Exception:
                    pass
                return
        except Exception:
           
            pass

        # ====== Student ID======
        if student_id not in self.users:
            try:
                self.login_status.configure(text="Student ID not found.")
                log_event("system", f"Login failed for {student_id} - Student ID does not exist")
                log_failed_attempt(student_id, password)
            except Exception:
                pass
            return

        # ====== account disabled with admin======
        try:
            if 'is_user_disabled' in globals() and callable(is_user_disabled) and is_user_disabled(student_id):
                try:
                    self.login_status.configure(text="Your account has been disabled by the admin.")
                    log_event("system", f"Login failed for {student_id} - Account disabled by admin")
                    log_failed_attempt(student_id, password)
                except Exception:
                    pass
                return
        except Exception:
            pass

        # ====== Password verify (local hash compare only) ======
        ok = False
        try:
            user_rec = self.users.get(student_id)
            if user_rec:
                stored_hash = user_rec.get('password_hash')
                if stored_hash and stored_hash == hash_password(password):
                    ok = True
        except Exception as e:
            ok = False
            try:
                log_event("system", f"Password verify error for {student_id}: {e}")
            except Exception:
                pass

        # ====== If password incorrect ======
        if not ok:
            try:
                self.login_status.configure(text="Incorrect password.")
            except Exception:
                pass

            # (Optional but safer) don't log plaintext password
            try:
                # log_failed_attempt(student_id, password)   # ← avoid logging plaintext
                log_failed_attempt(student_id, "***")        # ← mask instead
            except Exception:
                pass
            try:
                log_event("system", f"Login failed for {student_id} - Incorrect password")
            except Exception:
                pass
            try:
                log_failed_attempt(student_id, password)
            except Exception:
                pass

            # Count failed attempts; trigger lockout if attempts >= 3
            attempts = 0
            try:
                attempts = count_failed_attempts(student_id)
            except Exception:
                attempts = 0

            if attempts >= 3:
                # Lock & email (no PDF)
                try:
                    import secrets
                    user_email = self.users.get(student_id, {}).get('email', '').strip()
                    recovery_token = secrets.token_hex(4)

                    try:
                        lock_account(student_id, duration_minutes=60, recovery_token=recovery_token)
                        log_event("system", f"Account {student_id} locked after {attempts} consecutive failed login attempts")
                    except Exception as e:
                        log_event("system", f"Failed to lock account {student_id}: {e}")

                    try:
                        if user_email:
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
                        else:
                            log_event("email", f"No email for {student_id}. Recovery token: {recovery_token}")
                    except Exception as e:
                        log_event("email", f"Failed to send alert email to {user_email}: {e}")

                    try:
                        clear_failed_attempts(student_id)
                    except Exception:
                        pass

                    try:
                        if user_email:
                            self.show_popup("warning", "Account Locked", "Your account is locked. A recovery token has been sent to your email.")
                        else:
                            self.show_popup("warning", "Account Locked", "Your account is locked. Use this token to unlock:\n\n" + recovery_token)
                    except Exception:
                        pass
                except Exception:
                    pass

            # ALWAYS stop here on failure (regardless of attempts count)
            return


        # ====== LOGIN Success ======
        try:
            clear_failed_attempts(student_id)
        except Exception:
            pass

        self.current_user = student_id
        self.password = password 
        try:
            self.login_status.configure(text="")
        except Exception:
            pass

        try:
            self.create_lock_unlock_screen()
        except Exception:
            pass


    def open_ctk_token_prompt(self, student_id):
        # --- Palette / fonts (reuse app theme if available) ---
        COLORS = getattr(self, "COLORS", {
            "bg":      "#0D1117",
            "panel":   "#161B22",
            "text":    "#E6EDF3",
            "muted":   "#8B949E",
            "cyan":    "#06B6D4",
            "indigo":  "#4F46E5",
            "indigoH": "#4338CA",
            "border":  "#30363D",
            "error":   "#EF4444",
            "success": "#22C55E",
        })
        F_TITLE  = ctk.CTkFont(family="Segoe UI", size=16, weight="bold")
        F_TEXT   = ctk.CTkFont(family="Segoe UI", size=12)
        F_SMALL  = ctk.CTkFont(family="Segoe UI", size=11)

        # --- Window ---
        token_window = ctk.CTkToplevel(self.root)
        token_window.title("Enter Recovery Token")
        try:
            token_window.configure(fg_color=COLORS["bg"])
            token_window.transient(self.root)
            token_window.grab_set()
        except Exception:
            pass

        # Center
        def _center(win, w=420, h=240):
            try:
                win.update_idletasks()
                sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
                x, y = int((sw - w) / 2), int((sh - h) / 2)
                win.geometry(f"{w}x{h}+{x}+{y}")
            except Exception:
                win.geometry("420x240")
        _center(token_window)

        # --- Card ---
        card = ctk.CTkFrame(token_window, fg_color=COLORS["panel"], corner_radius=14)
        card.pack(expand=True, fill="both", padx=14, pady=14)
        card.grid_columnconfigure(0, weight=1)

        # Header
        ctk.CTkLabel(card, text="ACCOUNT LOCKED", font=F_TITLE, text_color=COLORS["cyan"]).grid(row=0, column=0, pady=(14, 4))
        ctk.CTkLabel(
            card,
            text=f"Student ID: {student_id}\nEnter your recovery token to unlock.",
            font=F_SMALL, text_color=COLORS["muted"], justify="center"
        ).grid(row=1, column=0, pady=(0, 10))

        # Entry row
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.grid(row=2, column=0, sticky="ew", padx=16)
        row.grid_columnconfigure(0, weight=1)

        token_entry = ctk.CTkEntry(
            row, placeholder_text="e.g. a3f9b2c1",
            width=260, font=F_TEXT, border_color=COLORS["border"]
        )
        token_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        show_var = ctk.BooleanVar(value=True)  # tokens are not super secret; show by default
        def toggle_show():
            token_entry.configure(show="" if show_var.get() else "•")
        ctk.CTkCheckBox(row, text="Show", variable=show_var, command=toggle_show,
                        checkbox_width=16, checkbox_height=16).grid(row=0, column=1, sticky="e")
        toggle_show()  # apply initial state

        # Inline status line (for gentle hints)
        status = ctk.CTkLabel(card, text="", font=F_SMALL, text_color=COLORS["error"])
        status.grid(row=3, column=0, sticky="w", padx=16, pady=(6, 0))

        # Buttons
        btns = ctk.CTkFrame(card, fg_color="transparent")
        btns.grid(row=4, column=0, pady=(12, 16))

        def submit_token():
            token = token_entry.get().strip()
            if not token:
                status.configure(text="Please enter the token.")
                return
            try:
                if unlock_account(student_id, token):
                    self.show_popup("info", "Unlocked", "Token accepted. You can now login.")
                    # reflect on login screen if available
                    try:
                        self.login_status.configure(text="Account unlocked. Please login again.")
                    except Exception:
                        pass
                    token_window.destroy()
                else:
                    status.configure(text="Invalid recovery token.")
                    self.show_popup("error", "Invalid", "Invalid recovery token.")
            except Exception as e:
                status.configure(text=f"Error: {e}")

        ctk.CTkButton(
            btns, text="Unlock", command=submit_token, width=120, height=36,
            corner_radius=10, fg_color=COLORS["indigo"], hover_color=COLORS["indigoH"],
            text_color="white", font=ctk.CTkFont("Segoe UI", 12, "bold")
        ).pack(side="left", padx=6)

        ctk.CTkButton(
            btns, text="Cancel", command=token_window.destroy, width=110, height=36,
            corner_radius=10, fg_color=COLORS["bg"], hover_color=COLORS["panel"],
            text_color=COLORS["text"], border_width=1, border_color=COLORS["border"],
            font=ctk.CTkFont("Segoe UI", 12)
        ).pack(side="left", padx=6)

        # Key bindings
        token_window.bind("<Return>", lambda e: submit_token())
        token_window.bind("<Escape>", lambda e: token_window.destroy())
        token_entry.focus()


    # ---------------- Lock/Unlock ----------------
    def create_lock_unlock_screen(self):
        self.clear_frame()

        # === Wrapper (single background for whole view) ===
        BG = "#0F1117"
        container = ctk.CTkFrame(self.main_frame, fg_color=BG)
        container.pack(expand=True, fill="both", padx=0, pady=0)
        # We'll use three columns: [left | divider | right]
        container.grid_columnconfigure(0, weight=0)  # left fixed width
        container.grid_columnconfigure(1, weight=0)  # divider
        container.grid_columnconfigure(2, weight=1)  # right expands
        container.grid_rowconfigure(0, weight=1)

        # === Accent tokens ===
        ACCENT_CYAN = "#06B6D4"
        TEXT_MAIN   = "#E6EDF3"
        TEXT_SOFT   = "#FCFCFC"
        DIVIDER_CLR = "#95B3F5"   # subtle divider, still same vibe

        # ======================================================
        # Left panel (transparent; same BG as container)
        # ======================================================
        left_panel = ctk.CTkFrame(
            container,
            fg_color="transparent",
            corner_radius=0,
            width=260
        )
        left_panel.grid(row=0, column=0, sticky="nsw", padx=(0, 16))
        left_panel.grid_propagate(False)           # keep width 260
        left_panel.grid_rowconfigure(4, weight=1)  # spacer
        left_panel.grid_columnconfigure(0, weight=1)

        # Branding
        branding = ctk.CTkFrame(left_panel, fg_color="transparent")
        branding.grid(row=0, column=0, sticky="ew", pady=(20, 10))
        if hasattr(self, "logo_ctk_image"):
            ctk.CTkLabel(branding, image=self.logo_ctk_image, text="").pack()

        ctk.CTkLabel(
            branding,
            text="EDULOCKER",
            font=ctk.CTkFont(family="Consolas", size=18, weight="bold"),
            text_color=TEXT_MAIN
        ).pack(pady=(8, 0))

        ctk.CTkLabel(
            branding,
            text="SECURE FILE ACCESS",
            font=ctk.CTkFont(family="Consolas", size=12),
            text_color=ACCENT_CYAN
        ).pack(pady=(2, 0))

        # Divider line (inside left panel — optional, can remove)
        ctk.CTkFrame(left_panel, fg_color=DIVIDER_CLR, height=2).grid(
            row=1, column=0, sticky="ew", padx=0, pady=(16, 14)
        )

        user_email = self.users.get(self.current_user, {}).get("email", "No Email")

        # Font untuk user info (bold)
        info_font = ctk.CTkFont(family="Consolas", size=12 )

        ctk.CTkLabel(
            left_panel,
            text=f"USER: {self.current_user}",
            font=info_font,
            text_color=TEXT_MAIN
        ).grid(row=2, column=0, sticky="w", padx=20, pady=(0, 6))

        ctk.CTkLabel(
            left_panel,
            text=f"EMAIL: {user_email}",
            font=info_font,
            text_color=TEXT_MAIN
        ).grid(row=3, column=0, sticky="w", padx=20)

        # Spacer
        ctk.CTkFrame(left_panel, fg_color="transparent").grid(row=4, column=0, sticky="nsew")

        # Footer tagline
        ctk.CTkLabel(
            left_panel,
            text="SECURE • PRIVATE • ENCRYPTED",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color=ACCENT_CYAN
        ).grid(row=5, column=0, sticky="s", pady=(0, 12))

        # ======================================================
        # Vertical divider (between left and right) — same scheme
        # ======================================================
        v_div = ctk.CTkFrame(container, fg_color=DIVIDER_CLR, width=2)
        v_div.grid(row=0, column=1, sticky="ns", padx=(0, 16))
        v_div.grid_propagate(False)

        # ======================================================
        # Right panel (transparent; same BG as container)
        # ======================================================
        right_panel = ctk.CTkFrame(
            container,
            fg_color="transparent",
            corner_radius=0
        )
        right_panel.grid(row=0, column=2, sticky="nsew", padx=(0, 0))
        right_panel.grid_rowconfigure(99, weight=1)

        # Section title
        ctk.CTkLabel(
            right_panel,
            text="FILE SECURITY CENTER",
            font=ctk.CTkFont(family="Consolas", size=18, weight="bold"),
            text_color=ACCENT_CYAN
        ).pack(pady=(24, 16))

        # === Mini Dashboard (kemas) ===
        DASH_BORDER   = "#95B3F5"
        CARD_BG       = "#0E1220"
        TITLE_MUTED   = "#9CA3AF"
        NUM_LOCKED    = "#FACC15"  # gold

        dashboard = ctk.CTkFrame(
            right_panel,
            fg_color="transparent",
            border_width=2,
            border_color=DASH_BORDER,
            corner_radius=12
        )
        dashboard.pack(padx=20, pady=(0, 20), fill="x")
        dashboard.grid_columnconfigure((0, 1), weight=1)  # cuma 2 kolum

        # Locked card
        locked_frame = ctk.CTkFrame(dashboard, fg_color=CARD_BG, corner_radius=12)
        locked_frame.grid(row=0, column=0, sticky="nsew", padx=6, pady=10)
        ctk.CTkLabel(
            locked_frame, text="LOCKED",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color=TITLE_MUTED
        ).pack(pady=(10, 2))
        self.metric_locked = ctk.CTkLabel(
            locked_frame, text="0",
            font=ctk.CTkFont(family="Consolas", size=26, weight="bold"),
            text_color=NUM_LOCKED
        )
        self.metric_locked.pack(pady=(0, 12))

        # Tip card
        alerts = ctk.CTkFrame(dashboard, fg_color=CARD_BG, corner_radius=12)
        alerts.grid(row=0, column=1, sticky="nsew", padx=6, pady=10)
        ctk.CTkLabel(
            alerts, text="TIP OF THE DAY",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color=TITLE_MUTED
        ).pack(pady=(10, 2))

        self.metric_alerts = ctk.CTkLabel(
            alerts, text="Loading…",
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=TEXT_MAIN, wraplength=260, justify="left"
        )
        self.metric_alerts.pack(fill="x", padx=12, pady=(0, 12))

        # refresh nilai
        self.update_dashboard()
        
        # Start auto-refresh loop for dashboard synchronization
        self.start_auto_refresh()

        # --- Button style ---
        btn_style = dict(width=200, height=40, corner_radius=10, font=ctk.CTkFont(family="Consolas", size=13, weight="bold"))

        # Lock
        ctk.CTkButton(
            right_panel,
            text="LOCK FOLDER",
            command=self.lock_folder,
            fg_color="#4F46E5",   # indigo
            hover_color="#4338CA",
            text_color="white",
            **btn_style
        ).pack(pady=10)

        # Unlock
        ctk.CTkButton(
            right_panel,
            text="UNLOCK FOLDER",
            command=self.unlock_folder,
            fg_color="#22C55E",   # green
            hover_color="#16A34A",
            text_color="white",
            **btn_style
        ).pack(pady=10)

        # Logout
        ctk.CTkButton(
            right_panel,
            text="LOGOUT",
            command=self.logout,
            fg_color="#F43F5E",   # red
            hover_color="#E11D48",
            text_color="white",
            **btn_style
        ).pack(pady=(28, 20))

    def open_verification_window(self, email):
        """
        Open verification window with resend code functionality - Refined UI.
        Code is stored in JSON and verified server-side - never displayed in GUI.
        Returns True if verification successful, False if cancelled/closed.
        """
        import threading
        import time
        
        verification_window = ctk.CTkToplevel(self.root)
        verification_window.title("EduLocker – Email Verification")
        verification_window.geometry("430x330")
        verification_window.transient(self.root)
        verification_window.grab_set()
        
        # EduLocker theme colors
        THEME_COLORS = {
            "bg": "#0D1117",
            "panel": "#161B22",
            "border": "#30363D",
            "cyan": "#06B6D4",
            "cyan_hover": "#0891B2",
            "green": "#22C55E",
            "green_hover": "#16A34A",
            "text": "#E6EDF3",
            "muted": "#8B949E",
            "error": "#EF4444",
            "success": "#22C55E",
        }
        
        verification_window.configure(fg_color=THEME_COLORS["bg"])
        
        # Center window
        verification_window.update_idletasks()
        sw = verification_window.winfo_screenwidth()
        sh = verification_window.winfo_screenheight()
        x = int((sw - 430) / 2)
        y = int((sh - 330) / 2)
        verification_window.geometry(f"430x330+{x}+{y}")
        
        # Main frame with border
        frame = ctk.CTkFrame(
            verification_window,
            fg_color=THEME_COLORS["panel"],
            corner_radius=14,
            border_color=THEME_COLORS["border"],
            border_width=2
        )
        frame.pack(expand=True, fill="both", padx=20, pady=20)
        
        # Verification tracking (no code stored here - verified via JSON)
        verification_success = {"value": False}
        expiry_timer_active = {"value": True}
        
        # Header
        ctk.CTkLabel(
            frame,
            text="Email Verification",
            font=ctk.CTkFont("Segoe UI", 18, "bold"),
            text_color=THEME_COLORS["cyan"]
        ).pack(pady=(12, 6))
        
        ctk.CTkLabel(
            frame,
            text=f"A 6-digit code was sent to:\n{email}",
            font=ctk.CTkFont("Segoe UI", 12),
            text_color=THEME_COLORS["text"],
            justify="center"
        ).pack(pady=(0, 10))
        
        # Code entry
        code_entry = ctk.CTkEntry(
            frame,
            placeholder_text="Enter your code",
            width=220,
            height=36,
            font=ctk.CTkFont("Segoe UI", 13),
            justify="center"
        )
        code_entry.pack(pady=(0, 8))
        code_entry.focus()
        
        # Status label
        status_label = ctk.CTkLabel(
            frame,
            text="",
            font=ctk.CTkFont("Segoe UI", 11),
            text_color=THEME_COLORS["text"],
            justify="center"
        )
        status_label.pack(pady=(0, 4))
        
        # Progress bar for 2-minute countdown
        progress_bar = ctk.CTkProgressBar(frame, width=280, height=8)
        progress_bar.pack(pady=(6, 10))
        progress_bar.set(1.0)
        
        # Cooldown timer tracking
        cooldown_active = {"value": False}
        
        def start_cooldown():
            """Start 60-second cooldown timer on resend button."""
            cooldown_active["value"] = True
            resend_btn.configure(state="disabled")
            seconds = RESEND_COOLDOWN_SECONDS
            
            def tick():
                nonlocal seconds
                if seconds > 0 and cooldown_active["value"] and verification_window.winfo_exists():
                    resend_btn.configure(text=f"Resend Code ({seconds}s)")
                    seconds -= 1
                    verification_window.after(1000, tick)
                else:
                    if verification_window.winfo_exists():
                        resend_btn.configure(text="Resend Code", state="normal")
                        cooldown_active["value"] = False
            
            tick()
        
        def countdown_timer():
            """2-minute expiry countdown with progress bar."""
            total_seconds = 120  # 2 minutes
            remaining = total_seconds
            
            def update_progress():
                nonlocal remaining
                while remaining > 0 and expiry_timer_active["value"] and verification_window.winfo_exists():
                    progress = remaining / total_seconds
                    verification_window.after(0, lambda p=progress: progress_bar.set(p))
                    time.sleep(1)
                    remaining -= 1
                
                if remaining == 0 and expiry_timer_active["value"] and verification_window.winfo_exists():
                    verification_window.after(0, lambda: status_label.configure(
                        text="⚠️ Code expired. Please request a new one.",
                        text_color=THEME_COLORS["error"]
                    ))
                    verification_window.after(0, lambda: resend_btn.configure(state="normal"))
            
            threading.Thread(target=update_progress, daemon=True).start()
        
        def resend_action():
            """Handle resend code button click."""
            if cooldown_active["value"]:
                return
            
            status_label.configure(text="Sending new code...", text_color=THEME_COLORS["muted"])
            verification_window.update()
            
            result = resend_verification_code(email)
            
            # Error messages (strings that start with error indicators)
            if isinstance(result, str) and result.startswith("Please wait"):
                status_label.configure(text=result, text_color=THEME_COLORS["error"])
                return
            elif isinstance(result, str) and "Rate limit" in result:
                status_label.configure(text=result, text_color=THEME_COLORS["error"])
                return
            elif isinstance(result, str) and ("error" in result.lower() or "failed" in result.lower() or "invalid" in result.lower()):
                status_label.configure(text=result, text_color=THEME_COLORS["error"])
                return
            elif result is None:
                status_label.configure(text="Failed to send code. Please try again.", text_color=THEME_COLORS["error"])
                return
            elif isinstance(result, str) and result.isdigit() and len(result) == 6:
                # This is a verification code - DO NOT DISPLAY IT
                # Success - code sent (stored in JSON, never shown to user)
                status_label.configure(
                    text="📧 New code sent!",
                    text_color=THEME_COLORS["success"]
                )
                code_entry.delete(0, "end")
                code_entry.focus()
                
                # Reset progress bar and countdown
                expiry_timer_active["value"] = False
                progress_bar.set(1.0)
                expiry_timer_active["value"] = True
                countdown_timer()
                start_cooldown()
            else:
                # Success - result is the new code (stored in JSON, not displayed)
                status_label.configure(
                    text="📧 New code sent!",
                    text_color=THEME_COLORS["success"]
                )
                code_entry.delete(0, "end")
                code_entry.focus()
                
                # Reset progress bar and countdown
                expiry_timer_active["value"] = False
                progress_bar.set(1.0)
                expiry_timer_active["value"] = True
                countdown_timer()
                start_cooldown()
        
        def verify():
            """Handle verify button click."""
            entered_code = code_entry.get().strip()
            
            if not entered_code:
                status_label.configure(text="Please enter the verification code.", text_color=THEME_COLORS["error"])
                return
            
            if len(entered_code) != 6 or not entered_code.isdigit():
                status_label.configure(text="Please enter a valid 6-digit code.", text_color=THEME_COLORS["error"])
                return
            
            # Use verify_code function from registercode (code returned but never displayed)
            success, message, _ = verify_code(email, entered_code)
            
            if success:
                status_label.configure(text="✅ Verified successfully!", text_color=THEME_COLORS["success"])
                verification_success["value"] = True
                expiry_timer_active["value"] = False
                verification_window.after(1200, verification_window.destroy)
                return True
            else:
                status_label.configure(text=message, text_color=THEME_COLORS["error"])
                code_entry.delete(0, "end")
                code_entry.focus()
                return False
        
        def cancel():
            """Handle cancel button click."""
            expiry_timer_active["value"] = False
            verification_window.destroy()
        
        # Verify button (Green)
        verify_btn = ctk.CTkButton(
            frame,
            text="Verify",
            fg_color=THEME_COLORS["green"],
            hover_color=THEME_COLORS["green_hover"],
            text_color="white",
            width=160,
            height=38,
            corner_radius=10,
            font=ctk.CTkFont("Segoe UI", 13, "bold"),
            command=verify
        )
        verify_btn.pack(pady=(4, 6))
        
        # Resend button (Cyan)
        resend_btn = ctk.CTkButton(
            frame,
            text="Resend Code",
            fg_color=THEME_COLORS["cyan"],
            hover_color=THEME_COLORS["cyan_hover"],
            text_color="white",
            width=160,
            height=38,
            corner_radius=10,
            font=ctk.CTkFont("Segoe UI", 13, "bold"),
            command=resend_action
        )
        resend_btn.pack(pady=(4, 8))
        
        # Key bindings
        verification_window.bind("<Return>", lambda e: verify())
        verification_window.bind("<Escape>", lambda e: cancel())
        
        # Start countdown and cooldown
        countdown_timer()
        start_cooldown()
        
        # Wait for window to close
        verification_window.wait_window()
        
        return verification_success["value"]

    def show_popup(self, kind, title, message):
        """Safely show messagebox popups on the main Tk thread"""
        def show():
            try:
                if kind == "info":
                    messagebox.showinfo(title, message, parent=self.root)
                elif kind == "error":
                    messagebox.showerror(title, message, parent=self.root)
                else:
                    messagebox.showwarning(title, message, parent=self.root)
            except Exception as e:
                print(f"Popup error: {e}")
        
        # Ensure popup runs on main thread
        self.root.after(0, show)

    def start_auto_refresh(self):
        """Start the auto-refresh loop for dashboard synchronization"""
        self.refresh_job_id = self.root.after(3000, self.refresh_dashboard)

    def refresh_dashboard(self):
        """Auto-refresh dashboard every 3 seconds to stay synchronized with CLI actions"""
        try:
            # === Update locked count from database for current user ===
            if hasattr(self, "metric_locked") and self.current_user:
                try:
                    from utils import _connect
                    conn = _connect()
                    c = conn.cursor()
                    c.execute("SELECT COUNT(*) FROM locked_files WHERE student_id=? AND status='locked'", (self.current_user,))
                    locked_count = c.fetchone()[0]
                    conn.close()
                    self.metric_locked.configure(text=str(locked_count))
                except Exception as e:
                    # Fallback to local counter if DB query fails
                    self.metric_locked.configure(text=str(getattr(self, "locked_count", 0)))
                    print(f"[Dashboard Refresh Error] {e}")

            # === Replace alerts metric with Tip of the Day ===
            if hasattr(self, "metric_alerts"):  
                tips = [
                        "TIP: Always lock your folder before leaving the lab.",
                        "TIP: Use strong passwords with numbers and symbols.",
                        "TIP: Never share your EduLocker password with others.",
                        "TIP: Backup your important files regularly.",
                        "TIP: Logout after finishing your work in the lab.",
                        "SECURITY: Keep your EduLocker password confidential.",
                        "PASSWORD: Avoid using the same password for multiple systems.",
                        "THINK: Think before you click — beware of suspicious links or attachments.",
                        "SECURITY: Don't leave your computer unattended while logged in.",
                        "SECURITY: Keep your antivirus and security tools up to date.",
                        "BACKUP: Store backups on secure external drives or cloud storage.",
                        "FILE: Double-check before unlocking folders in public computers.",
                        "FIREWALL: Do not disable your system firewall.",
                        "AUTHORIZED: Use EduLocker only on authorized computers.",
                        "REPORT: Report any suspicious activity to your lab supervisor immediately.",
                        "UPDATE: Use the latest version of EduLocker for better security.",
                        "ORGANIZE: Keep your files organized to prevent accidental deletion.",
                        "ID: Ensure your Student ID is entered correctly before locking files.",
                        "SAVE: Save your work frequently — data loss can happen anytime.",
                        "PRIVACY: Avoid storing personal data on shared lab PCs.",
                        "EDUCATION: EduLocker is designed to protect your academic work — use it wisely.",
                        "SYSTEM: Don't modify or move the Data folder manually.",
                        "WIFI: Avoid connecting to unknown Wi-Fi networks while using EduLocker.",
                        "SHARE: Encourage your classmates to use EduLocker for safer file management.",
                        "REMEMBER: Security is a habit, not a feature.",
                        "UNIQUE: Each lock is unique — only the rightful owner can unlock.",
                        "TIP: If your folder is missing, check the 'SecuredByEduLocker' directory.",
                        "COMPRESSED: Compressed folders are automatically encrypted — do not rename them.",
                        "LOGS: EduLocker logs every lock/unlock action for your protection.",
                        "CLEAN: Keep your workspace clean — a tidy system is a secure system.",
                ]
                import random
                tip = random.choice(tips)
                self.metric_alerts.configure(
                    text=tip,
                    text_color="#E6EDF3",
                    wraplength=300,
                    justify="left",
                    font=("Consolas", 11)   # 👈 kecil & comel
                )
        except Exception as e:
            print(f"[Dashboard Refresh Error] {e}")
        
        # Schedule next refresh in 3 seconds
        self.refresh_job_id = self.root.after(3000, self.refresh_dashboard)

    def update_dashboard(self):
        """Manual dashboard update (immediate refresh)"""
        try:
            # === Update locked count from database for current user ===
            if hasattr(self, "metric_locked") and self.current_user:
                try:
                    from utils import _connect
                    conn = _connect()
                    c = conn.cursor()
                    c.execute("SELECT COUNT(*) FROM locked_files WHERE student_id=? AND status='locked'", (self.current_user,))
                    locked_count = c.fetchone()[0]
                    conn.close()
                    self.metric_locked.configure(text=str(locked_count))
                except Exception as e:
                    # Fallback to local counter if DB query fails
                    self.metric_locked.configure(text=str(getattr(self, "locked_count", 0)))

            # === Replace alerts metric with Tip of the Day ===
            if hasattr(self, "metric_alerts"):  
                tips = [
                    "TIP: Always lock your folder before leaving the lab.",
                    "TIP: Use strong passwords with numbers and symbols.",
                    "TIP: Never share your EduLocker password with others.",
                    "TIP: Backup your important files regularly.",
                    "TIP: Logout after finishing your work in the lab."
                ]
                import random
                tip = random.choice(tips)
                self.metric_alerts.configure(
                    text=tip,
                    text_color="#E6EDF3",
                    wraplength=300,
                    justify="left",
                    font=("Consolas", 11)   # 👈 kecil & comel
                )
        except Exception as e:
            print(f"[Dashboard Update Error] {e}")

    
    def lock_folder(self):
        folder = filedialog.askdirectory(title="Select Folder to Lock")
        if not folder:
            return

        def worker():
            try:
                from utils import lock_cli
                new_path = lock_cli(folder, self.password, self.current_user)
                self.show_popup("info", "Success", f"Folder locked!\nSaved at:\n{new_path}")
                # Update dashboard from database instead of local counter
                self.root.after(0, self.update_dashboard)
            except Exception as e:
                from utils import log_event
                log_event("lock", f"Error: {e}")
                self.show_popup("error", "Error", str(e))

        threading.Thread(target=worker, daemon=True).start()


    
    def _strip_timestamp_suffix(self, name: str) -> str:
        """
        Remove a trailing _YYYYMMDD_HHMMSS if present.
        E.g. 'MyFolder_20250926_153012' -> 'MyFolder'
        """
        import re
        return re.sub(r"_(\d{8}_\d{6})$", "", name)


    def unlock_folder(self):
        """GUI unlock that uses the same backend as CLI unlock."""
        from utils import unlock_cli

        locked_file = filedialog.askopenfilename(
            title="Select Locked File (.locked)",
            filetypes=[("Locked Files", "*.locked")]
        )
        if not locked_file or not locked_file.endswith(".locked"):
            self.show_popup("error", "Error", "Please select a valid .locked file")
            return

        def worker():
            try:
                from utils import unlock_cli
                import os
                print("DEBUG: Starting GUI unlock via CLI logic...")

                # Normalize path to match CLI and database format
                normalized_file = os.path.normpath(locked_file)

                extract_to = unlock_cli(normalized_file, self.password, self.current_user)
                print("DEBUG: GUI unlock success! Extracted to:", extract_to)

                # Notify success safely
                self.show_popup("info", "Success", f"Folder unlocked successfully!\nRestored to:\n{extract_to}")
                try:
                    log_unlock_event(extract_to, self.current_user or "?", "unlocked successfully")
                except Exception:
                    pass

                # Refresh dashboard
                self.root.after(0, self.update_dashboard)

            except PermissionError as e:
                print("DEBUG: PermissionError in GUI unlock:", e)
                self.show_popup("error", "Access Denied", str(e))
                try:
                    log_unlock_event(locked_file, self.current_user or "?", f"unlock failed - {str(e)}")
                except Exception:
                    pass

            except Exception as e:
                print("DEBUG: Error in GUI unlock:", e)
                self.show_popup("error", "Error", f"Unlock failed:\n{e}\n\nCheck if file path matches database.")
                try:
                    log_unlock_event(locked_file, self.current_user or "?", f"unlock failed - {str(e)}")
                except Exception:
                    pass

        # Run in background thread to avoid GUI freezing
        threading.Thread(target=worker, daemon=True).start()

    # ---------------- Logout ----------------
    def logout(self):
        self.current_user = None
        self.password = None
        # Stop auto-refresh when user logs out
        try:
            self.root.after_cancel(self.refresh_job_id)
        except:
            pass
        self.create_login_screen()
        
        
# ======== CLI + ENTRY POINT (REPLACE FROM HERE TO END) ========
import sys, argparse, os, shutil, tempfile, json, time
import customtkinter as ctk
from PIL import Image

MAX_FOLDER_SIZE_CLI = 1 * 1024 * 1024 * 1024  # 1GB

def prompt_login_for_cli():
    """
    Papar login mini bila dipanggil dari CLI/context menu.
    Return (True, student_id, password) kalau ok; (False, None, None) kalau batal/gagal.
    """
    print("[EduLocker] Opening mini login window...")

    COLORS = {
        "bg": "#0D1117", "panel": "#161B22", "text": "#E6EDF3", "muted": "#8B949E",
        "cyan": "#06B6D4", "indigo": "#4F46E5", "indigoH": "#4338CA",
        "border": "#30363D", "error": "#EF4444"
    }

    try:
        ctk.set_appearance_mode("dark")
    except Exception:
        pass

    ok = {"v": False}
    creds = {"sid": None, "pw": None}

    win = ctk.CTk()
    win.title("EduLocker Login")
    win.resizable(False, False)
    try:
        win.configure(fg_color=COLORS["bg"])
    except Exception:
        pass
    center_window(win, 500, 500)

    try:
        win.lift()
        win.focus_force()
        win.attributes("-topmost", True)
        win.after(300, lambda: win.attributes("-topmost", False))
    except Exception:
        pass

    def do_cancel():
        ok["v"] = False
        win.destroy()
    win.protocol("WM_DELETE_WINDOW", do_cancel)

    card = ctk.CTkFrame(win, fg_color=COLORS["panel"], corner_radius=14)
    card.pack(expand=True, fill="both", padx=14, pady=14)
    card.grid_columnconfigure(0, weight=1)

    # --- Logo (optional) ---
    try:
        logo_path = resource_path("LOGO.png")
        if os.path.exists(logo_path):
            lg = Image.open(logo_path).resize((100, 100))
            logo_img = ctk.CTkImage(light_image=lg, dark_image=lg, size=(100, 100))
            ctk.CTkLabel(card, image=logo_img, text="").grid(row=0, column=0, pady=(14, 4))
    except Exception:
        ctk.CTkLabel(card, text="").grid(row=0, column=0, pady=(6, 0))

    # --- Title ---
    ctk.CTkLabel(
        card, text="EDULOCKER AUTHENTICATION",
        font=ctk.CTkFont("Consolas", 14, "bold"), text_color=COLORS["cyan"]
    ).grid(row=1, column=0, pady=(0, 2))
    ctk.CTkLabel(
        card, text="Please sign in to continue",
        font=ctk.CTkFont("Segoe UI", 11), text_color=COLORS["muted"]
    ).grid(row=2, column=0, pady=(0, 10))

    fields = ctk.CTkFrame(card, fg_color="transparent")
    fields.grid(row=3, column=0, sticky="ew", padx=16)
    fields.grid_columnconfigure(0, weight=1)

    # Student ID
    ctk.CTkLabel(
        fields, text="USERNAME",
        font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=COLORS["muted"]
    ).grid(row=0, column=0, sticky="w", pady=(4, 2))
    sid_e = ctk.CTkEntry(
        fields, placeholder_text="e.g. AM2311015296",
        font=ctk.CTkFont("Segoe UI", 12), border_color=COLORS["border"]
    )
    sid_e.grid(row=1, column=0, sticky="ew")

    # Password
    ctk.CTkLabel(
        fields, text="PASSWORD",
        font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=COLORS["muted"]
    ).grid(row=2, column=0, sticky="w", pady=(8, 2))

    pw_row = ctk.CTkFrame(fields, fg_color="transparent")
    pw_row.grid(row=3, column=0, sticky="ew")
    pw_row.grid_columnconfigure(0, weight=1)

    pw_e = ctk.CTkEntry(
        pw_row, placeholder_text="Enter your password", show="*",
        font=ctk.CTkFont("Segoe UI", 12), border_color=COLORS["border"]
    )
    pw_e.grid(row=0, column=0, sticky="ew")

    show_var = ctk.BooleanVar(value=False)
    def toggle_pw():
        pw_e.configure(show="" if show_var.get() else "*")
    ctk.CTkCheckBox(
        pw_row, text="Show", variable=show_var, command=toggle_pw,
        checkbox_width=16, checkbox_height=16
    ).grid(row=0, column=1, padx=(8, 0), sticky="e")

    status = ctk.CTkLabel(fields, text="", text_color=COLORS["error"], font=ctk.CTkFont("Segoe UI", 10))
    status.grid(row=4, column=0, sticky="w", pady=(6, 0))

    # Buttons
    btns = ctk.CTkFrame(card, fg_color="transparent")
    btns.grid(row=4, column=0, pady=(12, 14))

    def do_login():
        sid = sid_e.get().strip()
        pw = pw_e.get().strip()
        if not sid or not pw:
            status.configure(text="Please enter Student ID and Password.")
            return
        try:
            users = load_users()
            if sid not in users:
                status.configure(text="Student ID not found.")
                return
            if authenticate_user(sid, pw):
                ok["v"] = True
                creds["sid"] = sid
                creds["pw"] = pw
                win.destroy()
            else:
                status.configure(text="Invalid credentials.")
        except Exception as e:
            status.configure(text=f"Auth error: {e}")
            print(f"[EduLocker] Auth error: {e}")

    ctk.CTkButton(
        btns, text="Login", command=do_login, width=120, height=36,
        corner_radius=10, fg_color=COLORS["indigo"], hover_color=COLORS["indigoH"],
        text_color="white", font=ctk.CTkFont("Segoe UI", 12, "bold")
    ).pack(side="left", padx=6)

    ctk.CTkButton(
        btns, text="Cancel", command=do_cancel, width=110, height=36,
        corner_radius=10, fg_color=COLORS["bg"], hover_color=COLORS["panel"],
        text_color=COLORS["text"], border_width=1, border_color=COLORS["border"],
        font=ctk.CTkFont("Segoe UI", 12)
    ).pack(side="left", padx=6)

    win.bind("<Return>", lambda e: do_login())
    win.bind("<Escape>", lambda e: do_cancel())
    sid_e.focus()

    win.mainloop()
    return ok["v"], creds["sid"], creds["pw"]

# === INIT ===
def ensure_initialized():
    """Pastikan DB/struktur siap untuk CLI & GUI."""
    try:
        # First, migrate any legacy data to secure hidden location
        migrate_legacy_data()
        
        init_db()
        init_reset_tokens_table()
        migrate_legacy()
        cleanup_old_locked_files()
        
    except Exception as e:
        print(f"[EduLocker] init warning: {e}")

# === Helper: center window ===
def center_window(win, w=380, h=280):
    """Center the CTk window on screen."""
    win.update_idletasks()
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    x = int((sw - w) / 2)
    y = int((sh - h) / 2)
    win.geometry(f"{w}x{h}+{x}+{y}")

# =========================================================
# 🔐 CLI Unlock Authentication Window
# =========================================================
def prompt_unlock_for_cli(file_name: str = "Locked File"):
    """
    Papar mini window untuk CLI unlock authentication.
    Return (True, student_id, password) kalau berjaya, (False, None, None) kalau batal/gagal.
    """
    print(f"[EduLocker] Opening mini unlock window for {file_name}...")

    COLORS = {
        "bg":      "#0D1117",
        "panel":   "#161B22",
        "text":    "#E6EDF3",
        "muted":   "#8B949E",
        "cyan":    "#06B6D4",
        "indigo":  "#4F46E5",
        "indigoH": "#4338CA",
        "border":  "#30363D",
        "error":   "#EF4444",
    }

    try:
        ctk.set_appearance_mode("dark")
    except Exception:
        pass

    ok = {"v": False}
    creds = {"sid": None, "pw": None}

    win = ctk.CTk()
    win.title("EduLocker Unlock Verification")
    win.resizable(False, False)
    try:
        win.configure(fg_color=COLORS["bg"])
    except Exception:
        pass
    center_window(win, 500, 500)

    try:
        win.lift()
        win.focus_force()
        win.attributes("-topmost", True)
        win.after(300, lambda: win.attributes("-topmost", False))
    except Exception:
        pass

    def do_cancel():
        ok["v"] = False
        win.destroy()
    win.protocol("WM_DELETE_WINDOW", do_cancel)

    card = ctk.CTkFrame(win, fg_color=COLORS["panel"], corner_radius=14)
    card.pack(expand=True, fill="both", padx=14, pady=14)
    card.grid_columnconfigure(0, weight=1)

    # --- Optional Logo ---
    try:
        logo_path = resource_path("LOGO.png")
        if os.path.exists(logo_path):
            lg = Image.open(logo_path).resize((100, 100))
            logo_img = ctk.CTkImage(light_image=lg, dark_image=lg, size=(100, 100))
            ctk.CTkLabel(card, image=logo_img, text="").grid(row=0, column=0, pady=(14, 4))
    except Exception:
        ctk.CTkLabel(card, text="").grid(row=0, column=0, pady=(6, 0))

    ctk.CTkLabel(card, text="EDULOCKER UNLOCK VERIFICATION",
        font=ctk.CTkFont("Consolas", 14, "bold"), text_color=COLORS["cyan"]).grid(row=1,column=0,pady=(0,2))
    ctk.CTkLabel(card, text=f"Please confirm your identity to unlock:\n{file_name}",
        font=ctk.CTkFont("Segoe UI",11), text_color=COLORS["muted"]).grid(row=2,column=0,pady=(0,10))

    fields = ctk.CTkFrame(card, fg_color="transparent")
    fields.grid(row=3,column=0,sticky="ew",padx=16)
    fields.grid_columnconfigure(0,weight=1)

    # ID
    ctk.CTkLabel(fields,text="USERNAME",
        font=ctk.CTkFont("Segoe UI",11,"bold"),text_color=COLORS["muted"]).grid(row=0,column=0,sticky="w",pady=(4,2))
    sid_e = ctk.CTkEntry(fields,placeholder_text="e.g. AM2311015296",
        font=ctk.CTkFont("Segoe UI",12),border_color=COLORS["border"])
    sid_e.grid(row=1,column=0,sticky="ew")

    # PW
    ctk.CTkLabel(fields,text="PASSWORD",
        font=ctk.CTkFont("Segoe UI",11,"bold"),text_color=COLORS["muted"]).grid(row=2,column=0,sticky="w",pady=(8,2))
    pw_row = ctk.CTkFrame(fields,fg_color="transparent")
    pw_row.grid(row=3,column=0,sticky="ew")
    pw_row.grid_columnconfigure(0,weight=1)

    pw_e = ctk.CTkEntry(pw_row,placeholder_text="Enter your password",show="*",
        font=ctk.CTkFont("Segoe UI",12),border_color=COLORS["border"])
    pw_e.grid(row=0,column=0,sticky="ew")

    show_var = ctk.BooleanVar(value=False)
    def toggle_pw():
        pw_e.configure(show="" if show_var.get() else "*")
    ctk.CTkCheckBox(pw_row,text="Show",variable=show_var,command=toggle_pw,
        checkbox_width=16,checkbox_height=16).grid(row=0,column=1,padx=(8,0),sticky="e")

    status = ctk.CTkLabel(fields,text="",text_color=COLORS["error"],font=ctk.CTkFont("Segoe UI",10))
    status.grid(row=4,column=0,sticky="w",pady=(6,0))

    btns = ctk.CTkFrame(card,fg_color="transparent")
    btns.grid(row=4,column=0,pady=(12,14))

    def do_verify():
        sid = sid_e.get().strip()
        pw  = pw_e.get().strip()
        if not sid or not pw:
            status.configure(text="Please enter Student ID and Password.")
            return
        try:
            users = load_users()
            if sid not in users:
                status.configure(text="Student ID not found.")
                return
            if authenticate_user(sid,pw):
                ok["v"]=True;creds["sid"]=sid;creds["pw"]=pw;win.destroy()
            else:
                status.configure(text="Invalid credentials.")
        except Exception as e:
            status.configure(text=f"Auth error: {e}")
            print(f"[EduLocker] Auth error: {e}")

    ctk.CTkButton(btns,text="Unlock",command=do_verify,width=120,height=36,
        corner_radius=10,fg_color=COLORS["indigo"],hover_color=COLORS["indigoH"],
        text_color="white",font=ctk.CTkFont("Segoe UI",12,"bold")).pack(side="left",padx=6)

    ctk.CTkButton(btns,text="Cancel",command=do_cancel,width=110,height=36,
        corner_radius=10,fg_color=COLORS["bg"],hover_color=COLORS["panel"],
        text_color=COLORS["text"],border_width=1,border_color=COLORS["border"],
        font=ctk.CTkFont("Segoe UI",12)).pack(side="left",padx=6)

    win.bind("<Return>",lambda e:do_verify())
    win.bind("<Escape>",lambda e:do_cancel())
    sid_e.focus()
    win.mainloop()
    return ok["v"],creds["sid"],creds["pw"]

# =========================================================
# CLI Lock (Universal Data Resolver Version)
# =========================================================

# CLI reliability patch - Universal data resolver imports
from utils import app_data_path, _connect, log_event, get_folder_size, zip_folder, unzip_folder, encrypt_file, decrypt_file, derive_fernet_key, update_locked_data
from utils import app_data_path as data_path
LOCKED_DATA_JSON = app_data_path("locked_data.json")

def cli_lock(folder_path: str) -> int:
    import os
    ensure_initialized()

    folder_path = os.path.abspath(folder_path)
    if not os.path.isdir(folder_path):
        print(f"[EduLocker] ERROR: Folder not found: {folder_path}")
        return 1

    ok, student_id, password = prompt_login_for_cli()
    if not ok:
        print("[EduLocker] Cancelled.")
        return 3

    try:
        print(f"[EduLocker] LOCKING: {os.path.basename(folder_path)} ...")
        
        from utils import lock_cli
        new_path = lock_cli(folder_path, password, student_id)
        
        print(f"[EduLocker] SUCCESS: Locked: {folder_path}")
        print(f"[EduLocker] Saved at: {new_path}")
        return 0

    except Exception as e:
        log_event("lock", f"[CLI] Lock failed '{folder_path}' by {student_id}: {e}")
        print(f"[EduLocker] ERROR: Lock failed: {e}")
        return 2

def cli_unlock(locked_file_path: str) -> int:
    import os, re
    ensure_initialized()

    locked_file_path = os.path.abspath(locked_file_path)
    if not os.path.isfile(locked_file_path):
        print(f"[EduLocker] ERROR: File not found: {locked_file_path}")
        return 1
    if not re.search(r"\.locked(\.zip\.enc)?$", locked_file_path):
        print(f"[EduLocker] WARNING: Not a valid EduLocker file: {locked_file_path}")
        return 1

    ok, student_id, password = prompt_unlock_for_cli(os.path.basename(locked_file_path))
    if not ok:
        print("[EduLocker] Cancelled by user.")
        return 3

    try:
        print(f"[EduLocker] UNLOCKING: {os.path.basename(locked_file_path)} ...")
        
        from utils import unlock_cli
        extract_to = unlock_cli(locked_file_path, password, student_id)
        
        print(f"[EduLocker] SUCCESS: Folder successfully unlocked at: {extract_to}")
        return 0

    except PermissionError as e:
        print(f"[EduLocker] ERROR: {str(e)}")
        return 5
    except Exception as e:
        print(f"[EduLocker] ERROR: Unlock failed: {e}")
        log_event("unlock", f"[CLI] Unlock failed '{locked_file_path}' by {student_id}: {e}")
        return 2

# =========================================================
# Dashboard auto-sync for CLI or GUI operations
# =========================================================
def notify_dashboard_update(change=0):
    """
    Update dashboard counters when CLI operations complete.
    Works even if GUI app_instance is not running.
    """
    try:
        from main import app_instance
    except ImportError:
        app_instance = None

    try:
        # =============================================
        # If GUI is running -> update live counters
        # =============================================
        if app_instance is not None:
            if hasattr(app_instance, "locked_count"):
                app_instance.locked_count = max(0, app_instance.locked_count + change)
            if hasattr(app_instance, "save_counters"):
                app_instance.save_counters()
            if hasattr(app_instance, "update_dashboard"):
                app_instance.update_dashboard()
            print(f"[EduLocker] 🔁 Dashboard updated (GUI mode, {change:+})")
            return

        # =============================================
        # 🧩 Fallback: CLI mode update (no GUI active)
        # =============================================
        import os, json
        from utils import DASHBOARD_JSON  # make sure you have path for dashboard data

        if not os.path.exists(DASHBOARD_JSON):
            data = {"locked_count": 0, "unlocked_count": 0}
        else:
            with open(DASHBOARD_JSON, "r") as f:
                data = json.load(f)

        if change > 0:
            data["locked_count"] = data.get("locked_count", 0) + change
        elif change < 0:
            data["unlocked_count"] = data.get("unlocked_count", 0) + abs(change)

        with open(DASHBOARD_JSON, "w") as f:
            json.dump(data, f, indent=4)

        print(f"[EduLocker] Dashboard synced (CLI mode, {change:+})")

    except Exception as e:
        print(f"[EduLocker] WARNING: Dashboard sync error: {e}")

# =========================================================
def main():
    try:
        ensure_initialized()
    except Exception as e:
        print(f"[EduLocker] init warning: {e}")

    root = ctk.CTk()
    app = EduLockerApp(root)
    root.mainloop()


def run_gui():
    main()


# ====== ENTRY POINT ======
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--lock", metavar="FOLDER")
    parser.add_argument("--unlock", metavar="LOCKED_FILE")
    parser.add_argument("--login-test", action="store_true")
    args, _ = parser.parse_known_args()


    if args.lock:
        raise SystemExit(cli_lock(args.lock))
    if args.unlock:
        raise SystemExit(cli_unlock(args.unlock))
    if args.login_test:
        ok, sid, pw = prompt_login_for_cli()
        print("Result:", ok, sid, pw)
        raise SystemExit(0)

    run_gui()
