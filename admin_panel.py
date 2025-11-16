import os
import hashlib
import json
import smtplib
import sqlite3
import sys
from email.message import EmailMessage
import customtkinter as ctk
import sys

# Fix encoding for Windowsi
if sys.platform == 'win32':
    try:
        import io
        if hasattr(sys.stdout, 'buffer') and sys.stdout.buffer is not None:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    except Exception:
        # Fallback: just set encoding without buffer manipulation
        pass
from tkinter import messagebox
from datetime import datetime
from tkinter import ttk
from utils import backup_db

def resource_path(relative_path: str) -> str:
    """Get path for development & when built as .exe"""
    if hasattr(sys, "_MEIPASS"):   # if running from exe
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


# ==========================
# BRAND / THEME (GUI ONLY) — matches user app
# ==========================
# Email config will be stored in fixed Data location
from utils import EMAIL_CONFIG_JSON
EMAIL_CONFIG_FILE = EMAIL_CONFIG_JSON

ADMIN_COLORS = {
    "bg":      "#0D1117",  # window background
    "panel":   "#161B22",  # main panels
    "card":    "#161B22",  # cards/sections
    "header":  "#161B22",
    "border":  "#30363D",
    "text":    "#E6EDF3",
    "muted":   "#8B949E",
    "cyan":    "#06B6D4",
    "indigo":  "#4F46E5",
    "indigoH": "#4338CA",
    "danger":  "#EF4444",
    "success": "#22C55E",
}

# ==========================
# DB HELPERS (unchanged)
# ==========================
def _connect():
    from utils import _connect as utils_connect
    return utils_connect()

def load_unauthorized_attempts():
    result = {}
    from utils import UNAUTH_JSON
    if not os.path.exists(UNAUTH_JSON):
        return result
    try:
        with open(UNAUTH_JSON, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if content:
                result = json.loads(content)
    except Exception:
        return {}
    return result

def log_event(log_type, message):
    # Use fixed LOGS_DIR location - absolute path lockdown
    from utils import LOGS_DIR
    os.makedirs(LOGS_DIR, exist_ok=True)
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    log_files = {
    "system": "system_log.txt",
    "lock": "lock_log.txt",
    "unlock": "unlock_log.txt",  # <-- Add this line
    "reset": "reset_log.txt",
    "email": "email_log.txt",
    "admin": "admin_log.txt"
    }
    filename = log_files.get(log_type.lower(), "general_log.txt")
    log_path = os.path.join(LOGS_DIR, filename)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {message}\n")


# ==========================
# APP
# ==========================
class AdminPanelApp:
    def __init__(self, root):
        self.root = root
        self.root.title("EduLocker Admin Panel")
        self.root.geometry("1000x700")
        self.root.minsize(900, 620)

        # === Set window icon ===
        self.set_window_icon()

        # Global CTk appearance
        ctk.set_appearance_mode("dark")
        try:
            self.root.configure(fg_color=ADMIN_COLORS["bg"])
        except Exception:
            pass

        self.show_login_screen()

    def set_window_icon(self):
        """Set the appropriate window icon based on the interface type"""
        try:
            # Determine if this is the user interface (main.py) or admin interface
            # Since this is admin_panel.py, it's the admin interface
            icon_path = resource_path("EduLocker Admin Logo.ico")
            
            if os.path.exists(icon_path):
                self.root.iconbitmap(icon_path)
                print(f"[EduLocker Admin] ✅ Admin interface icon loaded: {icon_path}")
            else:
                print(f"[EduLocker Admin] ⚠️ Warning: Admin interface icon not found at {icon_path}")
                print("[EduLocker Admin] 💡 Make sure 'EDULOCKER ADMIN.ico' is in the same directory as admin_panel.py")
                
        except Exception as e:
            print(f"[EduLocker Admin] ⚠️ Warning: Could not set window icon: {e}")
            print("[EduLocker Admin] 💡 The application will continue without a custom icon")

    # ---------------------------
    # LOGIN (GUI restyle)
    # ---------------------------
    def show_login_screen(self):
        self.root.configure(bg=ADMIN_COLORS["bg"])

        self.login_frame = ctk.CTkFrame(
            self.root, corner_radius=16,
            fg_color=ADMIN_COLORS["panel"],
            border_color=ADMIN_COLORS["border"], border_width=1
        )
        self.login_frame.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.65, relheight=0.65)

        ctk.CTkLabel(
            self.login_frame, text="Admin Access",
            font=("Segoe UI", 25, "bold"), text_color=ADMIN_COLORS["text"]
        ).pack(pady=(35, 15))

        ctk.CTkLabel(
            self.login_frame,
            text="Administrator Access Required",
            font=("Segoe UI", 14), text_color=ADMIN_COLORS["muted"]
        ).pack(pady=(0, 12))

        self.password_entry = ctk.CTkEntry(
            self.login_frame, placeholder_text="Enter Admin Password",
            show="*", height=42, width=360, font=("Segoe UI", 14),
            corner_radius=10, fg_color=ADMIN_COLORS["bg"], text_color=ADMIN_COLORS["text"],
            placeholder_text_color=ADMIN_COLORS["muted"],
            border_color=ADMIN_COLORS["border"], border_width=1
        )
        self.password_entry.pack(pady=(6, 16), padx=40)

        ctk.CTkButton(
            self.login_frame, text="Sign In", height=40, width=160,
            font=("Segoe UI", 14, "bold"), corner_radius=8,
            fg_color=ADMIN_COLORS["indigo"], hover_color=ADMIN_COLORS["indigoH"], text_color="white",
            command=self.verify_admin
        ).pack(pady=6)

        ctk.CTkLabel(
            self.login_frame, text="🔒 Authorized personnel only",
            font=("Segoe UI", 12, "italic"), text_color=ADMIN_COLORS["muted"]
        ).pack(side="bottom", pady=(12, 10))

    def verify_admin(self):
        entered_password = self.password_entry.get()
        if entered_password == "admin":
            log_event("admin", "Admin logged in successfully")
            self.login_frame.destroy()
            self.build_main_panel()
        else:
            log_event("admin", f"Failed admin login attempt using password: {entered_password}")
            messagebox.showerror("Access Denied", "Incorrect admin password.")

    # ---------------------------
    # MAIN PANEL (GUI restyle)
    # ---------------------------
    def build_main_panel(self):
        # Sidebar
        self.sidebar = ctk.CTkFrame(
            self.root, width=230, corner_radius=12,
            fg_color=ADMIN_COLORS["panel"],
            border_color=ADMIN_COLORS["border"], border_width=1
        )
        self.sidebar.pack(side="left", fill="y", padx=(10, 6), pady=10)

        # Content
        self.content_frame = ctk.CTkFrame(
            self.root, corner_radius=12,
            fg_color=ADMIN_COLORS["panel"],
            border_color=ADMIN_COLORS["border"], border_width=1
        )
        self.content_frame.pack(side="right", fill="both", expand=True, padx=(6, 10), pady=10)

        # Brand block
        ctk.CTkLabel(self.sidebar, text="EduLocker Admin",
                     font=("Segoe UI", 18, "bold"), text_color=ADMIN_COLORS["text"]).pack(pady=(16, 8))

        def nav_btn(text, cmd):
            return ctk.CTkButton(
                self.sidebar, text=text, command=cmd, height=36,
                font=("Segoe UI", 13, "bold"), corner_radius=8,
                fg_color=ADMIN_COLORS["bg"], hover_color="#0F172A",
                border_width=1, border_color=ADMIN_COLORS["border"],
                text_color=ADMIN_COLORS["text"]
            )

        # All neutral to look consistent
        nav_btn("Users", self.view_users).pack(pady=6, padx=14, fill="x")
        nav_btn("Disable / Enable", self.disable_user_gui).pack(pady=6, padx=14, fill="x")
        nav_btn("Logs", self.view_logs).pack(pady=6, padx=14, fill="x")
        nav_btn("Send Alert", self.send_alert_gui).pack(pady=6, padx=14, fill="x")

        ctk.CTkButton(
            self.sidebar, text="🔓 Logout", command=self.logout, height=36,
            font=("Segoe UI", 13, "bold"), corner_radius=8,
            fg_color=ADMIN_COLORS["danger"], hover_color="#C03535", text_color="#1E0B0B"
        ).pack(pady=(18, 10), padx=14, fill="x")

        # Top header strip
        topbar = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["header"],
            corner_radius=8, border_color=ADMIN_COLORS["border"], border_width=1
        )
        topbar.pack(fill="x", padx=12, pady=12)
        ctk.CTkLabel(topbar, text="Admin Panel",
                     font=("Segoe UI", 16, "bold"), text_color=ADMIN_COLORS["text"]).pack(side="left", padx=12, pady=10)
        ctk.CTkLabel(topbar, text="v1.0", font=("Segoe UI", 12, "bold"),
                     text_color=ADMIN_COLORS["bg"], fg_color=ADMIN_COLORS["cyan"],
                     corner_radius=6, padx=8, pady=4).pack(side="right", padx=12, pady=10)

        # Initial screen
        self.view_users()

    def logout(self):
        log_event("admin", "Admin logged out")
        if hasattr(self, "sidebar") and self.sidebar.winfo_exists():
            self.sidebar.destroy()
        if hasattr(self, "content_frame") and self.content_frame.winfo_exists():
            self.content_frame.destroy()
        self.show_login_screen()

    # ---------------------------
    # VIEW USERS (GUI restyle only)
    # ---------------------------
    def view_users(self):
        for widget in self.content_frame.winfo_children():
            widget.destroy()

        header = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["header"],
            corner_radius=8, border_color=ADMIN_COLORS["border"], border_width=1
        )
        header.pack(fill="x", padx=12, pady=(12, 8))
        ctk.CTkLabel(header, text="👥 Registered Users",
                     font=("Segoe UI", 18, "bold"), text_color=ADMIN_COLORS["text"]).pack(side="left", padx=12, pady=10)
        ctk.CTkLabel(header, text="READ-ONLY", font=("Segoe UI", 12, "bold"),
                     text_color=ADMIN_COLORS["bg"], fg_color=ADMIN_COLORS["indigo"],
                     corner_radius=6, padx=8, pady=4).pack(side="right", padx=12, pady=10)

        body = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["card"],
            corner_radius=10, border_color=ADMIN_COLORS["border"], border_width=1
        )
        body.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        user_textbox = ctk.CTkTextbox(
            body, width=760, height=360, font=("Consolas", 12),
            wrap="none", fg_color=ADMIN_COLORS["bg"], text_color=ADMIN_COLORS["text"],
            border_color=ADMIN_COLORS["border"], border_width=1
        )
        user_textbox.pack(padx=12, pady=12, fill="both", expand=True)

        users = []
        try:
            conn = _connect()
            c = conn.cursor()
            c.execute("SELECT student_id, password_hash, email FROM users ORDER BY student_id ASC")
            rows = c.fetchall()
            conn.close()

            if rows:
                for sid, pwhash, email in rows:
                    users.append(sid)
                    user_textbox.insert("end", f"👤 Student ID: {sid}\n")
                    user_textbox.insert("end", f"   📧 Email: {email}\n\n")
            else:
                user_textbox.insert("end", "No users found in database.\n")
        except Exception as e:
            user_textbox.insert("end", f"Error reading users: {e}\n")
            print(f"Database error: {e}")  # Debug print

        if not users:
            messagebox.showwarning("No Users", "No registered users found.")
            return

        # Reset Password panel
        actions = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["card"],
            corner_radius=10, border_color=ADMIN_COLORS["border"], border_width=1
        )
        actions.pack(fill="x", padx=12, pady=(0, 12))

        ctk.CTkLabel(actions, text="Reset Password",
                     font=("Segoe UI", 14, "bold"), text_color=ADMIN_COLORS["text"]).pack(side="left", padx=12, pady=10)

        self.selected_user = ctk.StringVar(value=users[0])
        ctk.CTkOptionMenu(
            actions, variable=self.selected_user, values=users, width=250,
            fg_color=ADMIN_COLORS["bg"], button_color=ADMIN_COLORS["indigo"], button_hover_color=ADMIN_COLORS["indigoH"],
            text_color=ADMIN_COLORS["text"]
        ).pack(side="left", padx=6, pady=8)

        self.new_pass_entry = ctk.CTkEntry(
            actions, placeholder_text="Enter new password", show="*", width=250,
            fg_color=ADMIN_COLORS["bg"], text_color=ADMIN_COLORS["text"],
            border_color=ADMIN_COLORS["border"], border_width=1
        )
        self.new_pass_entry.pack(side="left", padx=6, pady=8)

        ctk.CTkButton(
            actions, text="Reset Password", command=self.reset_user_password, width=160,
            fg_color=ADMIN_COLORS["indigo"], hover_color=ADMIN_COLORS["indigoH"], text_color="white",
            corner_radius=8, font=("Segoe UI", 13, "bold")
        ).pack(side="left", padx=8, pady=8)

    def reset_user_password(self):
        student_id = self.selected_user.get()
        new_password = self.new_pass_entry.get()
        if not student_id or not new_password:
            messagebox.showerror("Error", "Please select user and enter new password.")
            return

        new_hash = hashlib.sha256(new_password.encode()).hexdigest()
        try:
            conn = _connect()
            c = conn.cursor()
            c.execute("UPDATE users SET password_hash = ? WHERE student_id = ?", (new_hash, student_id))
            conn.commit()
            updated = c.rowcount
            backup_db()
            conn.close()
            if updated:
                messagebox.showinfo("Success", f"Password for '{student_id}' has been reset.")
                self.new_pass_entry.delete(0, "end")
                log_event("admin", f"Admin reset password for: {student_id}")
            else:
                messagebox.showerror("Error", "User not found or update failed.")
                log_event("admin", f"Admin attempted to reset password for '{student_id}', but user not found.")
        except Exception as e:
            messagebox.showerror("Error", f"Database error: {e}")
            log_event("admin", f"Admin failed to reset password for '{student_id}': {e}")

    # ---------------------------
    # LOGS (GUI restyle only)
    # ---------------------------
    def view_logs(self):
        for widget in self.content_frame.winfo_children():
            widget.destroy()

        header = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["header"],
            corner_radius=8, border_color=ADMIN_COLORS["border"], border_width=1
        )
        header.pack(fill="x", padx=12, pady=(12, 8))
        ctk.CTkLabel(header, text="📄 View Logs",
                     font=("Segoe UI", 18, "bold"), text_color=ADMIN_COLORS["text"]).pack(side="left", padx=12, pady=10)

        top_frame = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["card"],
            corner_radius=10, border_color=ADMIN_COLORS["border"], border_width=1
        )
        top_frame.pack(pady=(0, 8), fill="x", padx=12)

        self.log_type_var = ctk.StringVar(value="system")
        log_options = ["system", "lock", "unlock", "email", "admin"]
        ctk.CTkOptionMenu(
            top_frame, variable=self.log_type_var, values=log_options, width=180,
            command=self.on_log_type_change, fg_color=ADMIN_COLORS["bg"],
            button_color=ADMIN_COLORS["indigo"], button_hover_color=ADMIN_COLORS["indigoH"],
            text_color=ADMIN_COLORS["text"]
        ).pack(side="left", padx=12, pady=10)

        body = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["card"],
            corner_radius=10, border_color=ADMIN_COLORS["border"], border_width=1
        )
        body.pack(padx=12, pady=(0, 12), fill="both", expand=True)

        self.log_textbox = ctk.CTkTextbox(
            body, width=860, height=440, font=("Consolas", 12), wrap="none",
            fg_color=ADMIN_COLORS["bg"], text_color=ADMIN_COLORS["text"],
            border_color=ADMIN_COLORS["border"], border_width=1
        )
        self.log_textbox.pack(padx=12, pady=12, fill="both", expand=True)

        self.load_selected_log("system")

    def on_log_type_change(self, selected_type):
        self.load_selected_log(selected_type)

    def load_selected_log(self, log_type):
        self.log_textbox.delete("1.0", "end")
        log_map = {
            "system": "system_log.txt",
            "lock": "lock_log.txt",
            "unlock": "unlock_log.txt",
            "email": "email_log.txt",
            "admin": "admin_log.txt",
        }

        filename = log_map.get(log_type)
        if not filename:
            self.log_textbox.insert("end", "Invalid log type selected.\n")
            return
        from utils import LOGS_DIR
        path = os.path.join(LOGS_DIR, filename)
        self.log_textbox.insert("end", f"\n===== {filename} =====\n")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                self.log_textbox.insert("end", f.read())
        else:
            self.log_textbox.insert("end", "No logs found.\n")

    # ---------------------------
    # DISABLE / ENABLE (with Email column)
    # ---------------------------
    def _style_treeview_dark(self):
        """Dark style for ttk.Treeview matching user theme."""
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            "Treeview",
            background=ADMIN_COLORS["bg"],
            fieldbackground=ADMIN_COLORS["bg"],
            foreground=ADMIN_COLORS["text"],
            rowheight=26,
            borderwidth=0
        )
        style.configure(
            "Treeview.Heading",
            background=ADMIN_COLORS["panel"],
            foreground=ADMIN_COLORS["muted"],
            font=("Segoe UI", 10, "bold")
        )
        # Selection only (no grey per-row tone)
        style.map(
            "Treeview",
            background=[("selected", ADMIN_COLORS["indigoH"])],
            foreground=[("selected", ADMIN_COLORS["text"])],
        )
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    def disable_user_gui(self):
        for w in self.content_frame.winfo_children():
            w.destroy()

        header = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["header"],
            corner_radius=8, border_color=ADMIN_COLORS["border"], border_width=1
        )
        header.pack(fill="x", padx=12, pady=(12, 8))
        ctk.CTkLabel(
            header, text="🛡️ Disable / Enable User Account",
            font=("Segoe UI", 18, "bold"), text_color=ADMIN_COLORS["text"]
        ).pack(side="left", padx=12, pady=10)
        ctk.CTkLabel(
            header, text="ADMIN", font=("Segoe UI", 12, "bold"),
            text_color=ADMIN_COLORS["bg"], fg_color=ADMIN_COLORS["cyan"],
            corner_radius=6, padx=8, pady=4
        ).pack(side="right", padx=12, pady=10)

        self._style_treeview_dark()

        # Search bar
        bar = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["card"],
            corner_radius=10, border_color=ADMIN_COLORS["border"], border_width=1
        )
        bar.pack(fill="x", padx=12, pady=(0, 8))

        ctk.CTkLabel(bar, text="Search:", font=("Segoe UI", 12),
                     text_color=ADMIN_COLORS["muted"]).pack(side="left", padx=(12, 6), pady=10)
        self.user_search_var = ctk.StringVar(value="")
        search_entry = ctk.CTkEntry(
            bar, textvariable=self.user_search_var, width=320,
            placeholder_text="Type student ID or email…", fg_color=ADMIN_COLORS["bg"],
            text_color=ADMIN_COLORS["text"], border_color=ADMIN_COLORS["border"], border_width=1
        )
        search_entry.pack(side="left", pady=10)
        ctk.CTkButton(
            bar, text="Clear", width=90,
            command=lambda: (self.user_search_var.set(""), self._refresh_user_table()),
            fg_color=ADMIN_COLORS["indigo"], hover_color=ADMIN_COLORS["indigoH"], text_color="white",
            corner_radius=8, font=("Segoe UI", 12, "bold")
        ).pack(side="left", padx=8, pady=10)
        search_entry.bind("<KeyRelease>", lambda _e: self._refresh_user_table())

        # Table
        table_wrap = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["card"],
            corner_radius=10, border_color=ADMIN_COLORS["border"], border_width=1
        )
        table_wrap.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        self.user_table = ttk.Treeview(
            table_wrap, columns=("student_id", "email", "status", "action"),
            show="headings", selectmode="browse", height=16
        )
        self.user_table.heading("student_id", text="Student ID")
        self.user_table.heading("email", text="Email")
        self.user_table.heading("status", text="Status")
        self.user_table.heading("action", text="Action")

        self.user_table.column("student_id", width=220, anchor="w")
        self.user_table.column("email", width=280, anchor="w")
        self.user_table.column("status", width=110, anchor="center")
        self.user_table.column("action", width=110, anchor="center")

        vsb = ttk.Scrollbar(table_wrap, orient="vertical", command=self.user_table.yview)
        self.user_table.configure(yscrollcommand=vsb.set)

        self.user_table.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        vsb.pack(side="left", fill="y", padx=(0, 8), pady=8)

        # NO background tint — only colored text by status; ensure no bg override
        self.user_table.tag_configure("Disabled", foreground=ADMIN_COLORS["danger"], background="")
        self.user_table.tag_configure("Active",   foreground=ADMIN_COLORS["success"], background="")

        # Action handler (double-click on Action column)
        self.user_table.bind("<Double-1>", self._on_action_click)

        # Refresh button under table
        ctk.CTkButton(
            self.content_frame, text="↻ Refresh", width=160,
            command=self._force_reload_users, fg_color=ADMIN_COLORS["indigo"], hover_color=ADMIN_COLORS["indigoH"],
            text_color="white", corner_radius=8, font=("Segoe UI", 13, "bold")
        ).pack(pady=(0, 12))

        self._force_reload_users()

    def _force_reload_users(self):
        self._all_users_rows = self._fetch_users_with_status()
        self._refresh_user_table()

    def _fetch_users_with_status(self):
        """
        Returns list of tuples: [(student_id, email, status), ...]
        """
        rows = []
        try:
            conn = _connect()
            c = conn.cursor()
            c.execute("""
                SELECT u.student_id, u.email,
                       CASE WHEN du.student_id IS NOT NULL THEN 'Disabled' ELSE 'Active' END AS status
                FROM users u
                LEFT JOIN disabled_users du ON du.student_id = u.student_id
                ORDER BY u.student_id ASC
            """)
            rows = c.fetchall()
            conn.close()
        except Exception as e:
            messagebox.showerror("Error", f"DB error: {e}")
            log_event("admin", f"DB error while fetching users: {e}")
        return rows

    def _refresh_user_table(self):
        data = getattr(self, "_all_users_rows", []) or []
        q = (self.user_search_var.get() or "").strip().lower()
        if q:
            data = [r for r in data if q in str(r[0]).lower() or q in str(r[1] or "").lower()]

        for iid in self.user_table.get_children():
            self.user_table.delete(iid)

        if not data:
            self.user_table.insert("", "end", values=("No users found", "", "", ""))
            return

        for sid, email, status in data:
            action_text = "🔴 Disable" if status == "Active" else "🟢 Enable"
            self.user_table.insert(
                "", "end",
                values=(sid, email or "-", status, action_text),
                tags=(status,)
            )

    def _on_action_click(self, event):
        item_id = self.user_table.identify_row(event.y)
        col = self.user_table.identify_column(event.x)
        if not item_id or col != "#4":  # Only if Action column (now column #4)
            return

        values = self.user_table.item(item_id, "values")
        if not values:
            return

        student_id, email, status, action_text = values
        if not student_id or student_id == "No users found":
            return

        if action_text.startswith("🔴"):
            self._disable_user_single(student_id)
        elif action_text.startswith("🟢"):
            self._enable_user_single(student_id)

    def _disable_user_single(self, sid: str):
        if sid.lower() == "admin":
            messagebox.showerror("Error", "Cannot disable admin account.")
            log_event("admin", "Attempted to disable 'admin' account — action blocked")
            return
        try:
            conn = _connect()
            c = conn.cursor()
            c.execute("INSERT OR IGNORE INTO disabled_users (student_id) VALUES (?)", (sid,))
            conn.commit()
            backup_db()
            conn.close()
            log_event("admin", f"Admin disabled user account: {sid}")
            self._force_reload_users()
            messagebox.showinfo("Done", f"Disabled: {sid}")
        except Exception as e:
            messagebox.showerror("Error", f"DB error: {e}")
            log_event("admin", f"Failed to disable user {sid}: {e}")

    def _enable_user_single(self, sid: str):
        try:
            conn = _connect()
            c = conn.cursor()
            c.execute("DELETE FROM disabled_users WHERE student_id=?", (sid,))
            conn.commit()
            backup_db()
            conn.close()
            log_event("admin", f"Admin re-enabled user account: {sid}")
            self._force_reload_users()
            messagebox.showinfo("Done", f"Enabled: {sid}")
        except Exception as e:
            messagebox.showerror("Error", f"DB error: {e}")
            log_event("admin", f"Failed to enable user {sid}: {e}")

        # ---------------------------
    # EMAIL ALERT (modern table view)
    # ---------------------------
    def send_alert_gui(self):
        # Clear previous content
        for widget in self.content_frame.winfo_children():
            widget.destroy()

        # --- Header ---
        header = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["header"],
            corner_radius=8, border_color=ADMIN_COLORS["border"], border_width=1
        )
        header.pack(fill="x", padx=12, pady=(12, 8))

        ctk.CTkLabel(
            header, text="📧 Send Manual Alert Email",
            font=("Segoe UI", 18, "bold"), text_color=ADMIN_COLORS["text"]
        ).pack(side="left", padx=12, pady=10)

        ctk.CTkLabel(
            header, text="ADMIN", font=("Segoe UI", 12, "bold"),
            text_color=ADMIN_COLORS["bg"], fg_color=ADMIN_COLORS["cyan"],
            corner_radius=6, padx=8, pady=4
        ).pack(side="right", padx=12, pady=10)

        # --- Main Body ---
        body = ctk.CTkFrame(
            self.content_frame, fg_color=ADMIN_COLORS["card"],
            corner_radius=10, border_color=ADMIN_COLORS["border"], border_width=1
        )
        body.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # --- Search Bar ---
        bar = ctk.CTkFrame(
            body, fg_color=ADMIN_COLORS["card"],
            corner_radius=10, border_color=ADMIN_COLORS["border"], border_width=1
        )
        bar.pack(fill="x", padx=12, pady=(12, 8))

        ctk.CTkLabel(bar, text="Search:", font=("Segoe UI", 12),
                    text_color=ADMIN_COLORS["muted"]).pack(side="left", padx=(12, 6), pady=10)

        self.search_entry = ctk.CTkEntry(
            bar, width=320, placeholder_text="Type student ID or email…",
            fg_color=ADMIN_COLORS["bg"], text_color=ADMIN_COLORS["text"],
            border_color=ADMIN_COLORS["border"], border_width=1
        )
        self.search_entry.pack(side="left", pady=10)

        ctk.CTkButton(
            bar, text="Clear", width=90,
            command=lambda: (self.search_entry.delete(0, "end"), self.load_email_table()),
            fg_color=ADMIN_COLORS["indigo"], hover_color=ADMIN_COLORS["indigoH"],
            text_color="white", corner_radius=8, font=("Segoe UI", 12, "bold")
        ).pack(side="left", padx=8, pady=10)

        self.search_entry.bind("<KeyRelease>", self.filter_email_table)

        # --- Table Frame ---
        table_wrap = ctk.CTkFrame(
            body, fg_color=ADMIN_COLORS["card"],
            corner_radius=10, border_color=ADMIN_COLORS["border"], border_width=1
        )
        table_wrap.pack(fill="both", expand=False, padx=12, pady=(0, 8))

        # Table styling
        style = ttk.Style()
        style.theme_use("default")
        style.configure(
            "Custom.Treeview",
            background=ADMIN_COLORS["card"],
            fieldbackground=ADMIN_COLORS["card"],
            foreground=ADMIN_COLORS["text"],
            rowheight=28,
            font=("Segoe UI", 12),
            borderwidth=0
        )
        style.configure(
            "Custom.Treeview.Heading",
            background=ADMIN_COLORS["indigo"],
            foreground="white",
            font=("Segoe UI Semibold", 12),
            relief="flat"
        )
        style.map(
            "Custom.Treeview",
            background=[("selected", ADMIN_COLORS["indigoH"])],
            foreground=[("selected", "white")]
        )

        # Table + Scrollbar
        table_frame = ctk.CTkFrame(table_wrap, fg_color="transparent")
        table_frame.pack(padx=12, pady=(10, 6), fill="x")

        self.email_table = ttk.Treeview(
            table_frame, columns=("student_id", "email"),
            show="headings", height=8, style="Custom.Treeview"
        )
        self.email_table.heading("student_id", text="Student ID")
        self.email_table.heading("email", text="Email")
        self.email_table.column("student_id", width=200, anchor="center")
        self.email_table.column("email", width=400, anchor="w")

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.email_table.yview)
        self.email_table.configure(yscroll=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.email_table.pack(fill="x", expand=True)

        # --- Load data dari DB ---
        self.load_email_table()

        # --- Selected label ---
        self.selected_label = ctk.CTkLabel(
            body, text="Selected: None", text_color=ADMIN_COLORS["muted"],
            font=("Segoe UI", 12)
        )
        self.selected_label.pack(pady=(6, 8))

        self.email_table.bind("<ButtonRelease-1>", self.select_email_from_table)

        # --- Message Box ---
        msg_frame = ctk.CTkFrame(body, fg_color=ADMIN_COLORS["bg"], corner_radius=8)
        msg_frame.pack(padx=20, pady=8, fill="x")

        ctk.CTkLabel(
            msg_frame, text="Message Content", text_color=ADMIN_COLORS["muted"],
            font=("Segoe UI Semibold", 12)
        ).pack(anchor="w", padx=10, pady=(6, 2))

        self.email_msg_box = ctk.CTkTextbox(
            msg_frame, height=220, fg_color=ADMIN_COLORS["bg"],
            text_color=ADMIN_COLORS["text"], border_color=ADMIN_COLORS["border"],
            border_width=1, font=("Consolas", 12)
        )
        self.email_msg_box.pack(padx=10, pady=(0, 10), fill="x")

        # --- Send Button ---
        ctk.CTkButton(
            body, text="Send Alert", command=self.send_email_alert,
            fg_color=ADMIN_COLORS["indigo"], hover_color=ADMIN_COLORS["indigoH"],
            text_color="white", corner_radius=8, font=("Segoe UI", 13, "bold"), width=160
        ).pack(pady=(8, 16))

        self.selected_email = None


    def load_email_table(self):
        for row in self.email_table.get_children():
            self.email_table.delete(row)
        emails = self.get_user_emails_full()
        for sid, email in emails:
            self.email_table.insert("", "end", values=(sid, email))


    def get_user_emails_full(self):
        users = []
        try:
            conn = _connect()
            c = conn.cursor()
            c.execute("SELECT student_id, email FROM users WHERE email IS NOT NULL AND email != ''")
            users = c.fetchall()
            conn.close()
        except Exception:
            users = []
        return users


    def filter_email_table(self, event=None):
        search_text = self.search_entry.get().lower()
        for row in self.email_table.get_children():
            self.email_table.delete(row)
        for sid, email in self.get_user_emails_full():
            if search_text in sid.lower() or search_text in email.lower():
                self.email_table.insert("", "end", values=(sid, email))


    def select_email_from_table(self, event=None):
        selected = self.email_table.selection()
        if selected:
            values = self.email_table.item(selected[0], "values")
            self.selected_email = values[1]
            self.selected_label.configure(text=f"Selected: {self.selected_email}")


    def send_email_alert(self):
        recipient = self.selected_email
        message = self.email_msg_box.get("1.0", "end").strip()
        if not recipient or not message:
            messagebox.showerror("Error", "Please select a recipient and type a message.")
            return
        try:
            print(f"[DEBUG] Attempting to send email to {recipient}...")
            from utils import EMAIL_CONFIG_JSON
            
            # Create default config if it doesn't exist
            if not os.path.exists(EMAIL_CONFIG_JSON):
                self.create_default_email_config()
                
            # Read and parse JSON config with better error handling
            try:
                with open(EMAIL_CONFIG_JSON, "r", encoding="utf-8") as f:
                    config = json.load(f)
            except json.JSONDecodeError as e:
                messagebox.showerror(
                    "Configuration Error",
                    f"Email configuration file is corrupted.\n\nError: {e}\n\nPlease delete the config file and restart the application."
                )
                return
            except Exception as e:
                messagebox.showerror(
                    "Configuration Error",
                    f"Failed to read email configuration.\n\nError: {e}"
                )
                return
            sender_email = config.get("email")
            sender_password = config.get("password")

            if not sender_email or not sender_password:
                messagebox.showerror("Config Error", "Email configuration is missing or invalid.")
                return

            email = EmailMessage()
            email.set_content(message)
            email["Subject"] = "[EduLocker Alert] Manual Notification"
            email["From"] = sender_email
            email["To"] = recipient

            with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
                smtp.login(sender_email, sender_password)
                smtp.send_message(email)

            messagebox.showinfo("Success", f"Alert successfully sent to {recipient}.")
            log_event("email", f"Admin sent alert to {recipient}")
            print("[DEBUG] Email successfully sent.")

        except FileNotFoundError as e:
            messagebox.showerror(
                "Microsoft - Configuration Missing",
                f"Email configuration file not found.\n\nLocation:\n{EMAIL_CONFIG_JSON}\n\nPlease configure your email settings in the Admin Panel."
            )
            log_event("email", f"Config file not found: {e}")
        except smtplib.SMTPAuthenticationError:
            messagebox.showerror(
                "Authentication Error",
                "Login failed. Please use a Gmail App Password instead of your normal password."
            )
            log_event("email", f"SMTP Authentication failed for {recipient}")
        except Exception as e:
            messagebox.showerror("Failed", f"Error sending email: {e}")
            print(f"[DEBUG] SMTP send failed: {e}")
            log_event("email", f"Admin failed to send alert to {recipient}: {e}")

    def create_default_email_config(self):
        """Create a default email configuration file."""
        from utils import EMAIL_CONFIG_JSON
        import os
        
        default_config = {
            "email": "kl2311015296@student.uptm.edu.my",
            "password": "mlqm hlwb exnq cthy",
            "smtp_server": "smtp.gmail.com",
            "smtp_port": 587
        }
        
        try:
            os.makedirs(os.path.dirname(EMAIL_CONFIG_JSON), exist_ok=True)
            with open(EMAIL_CONFIG_JSON, "w") as f:
                json.dump(default_config, f, indent=4)
            print(f"[EduLocker Admin] Created default email config at: {EMAIL_CONFIG_JSON}")
        except Exception as e:
            print(f"[EduLocker Admin] Failed to create email config: {e}")


# ==========================
# MAIN
# ==========================
if __name__ == "__main__":
    root = ctk.CTk()
    app = AdminPanelApp(root)
    root.mainloop()
