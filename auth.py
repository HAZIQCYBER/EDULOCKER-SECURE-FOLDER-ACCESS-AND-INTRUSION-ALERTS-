# main.py
import customtkinter as ctk
from auth import register, login

class EduLockerApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("EduLocker Login")
        self.geometry("400x400")
        self.main_frame = ctk.CTkFrame(self)
        self.main_frame.pack(pady=20)
        self.create_login_screen()

    def create_login_screen(self):
        self.clear_frame()

        ctk.CTkLabel(self.main_frame, text="Login", font=("Arial", 20)).pack(pady=10)

        self.username_entry = ctk.CTkEntry(self.main_frame, placeholder_text="Username")
        self.username_entry.pack(pady=5)

        self.password_entry = ctk.CTkEntry(self.main_frame, placeholder_text="Password", show="*")
        self.password_entry.pack(pady=5)

        ctk.CTkButton(self.main_frame, text="Login", command=self.handle_login).pack(pady=5)
        ctk.CTkButton(self.main_frame, text="Register", command=self.create_register_screen).pack(pady=5)

        self.status_label = ctk.CTkLabel(self.main_frame, text="", text_color="red")
        self.status_label.pack(pady=5)

    def create_register_screen(self):
        self.clear_frame()

        ctk.CTkLabel(self.main_frame, text="Register", font=("Arial", 20)).pack(pady=10)

        self.reg_username_entry = ctk.CTkEntry(self.main_frame, placeholder_text="Username")
        self.reg_username_entry.pack(pady=5)

        self.reg_password_entry = ctk.CTkEntry(self.main_frame, placeholder_text="Password", show="*")
        self.reg_password_entry.pack(pady=5)

        ctk.CTkButton(self.main_frame, text="Register", command=self.handle_register).pack(pady=5)
        ctk.CTkButton(self.main_frame, text="Back to Login", command=self.create_login_screen).pack(pady=5)

        self.status_label = ctk.CTkLabel(self.main_frame, text="", text_color="red")
        self.status_label.pack(pady=5)

    def handle_login(self):
        username = self.username_entry.get().strip()
        password = self.password_entry.get().strip()
        success, msg = login(username, password)
        if success:
            self.status_label.configure(text="Login successful!", text_color="green")
            # You can proceed to your dashboard here
        else:
            self.status_label.configure(text=msg, text_color="red")

    def handle_register(self):
        username = self.reg_username_entry.get().strip()
        password = self.reg_password_entry.get().strip()
        success, msg = register(username, password)
        if success:
            self.status_label.configure(text=msg, text_color="green")
        else:
            self.status_label.configure(text=msg, text_color="red")

    def clear_frame(self):
        for widget in self.main_frame.winfo_children():
            widget.destroy()

if __name__ == "__main__":
    ctk.set_appearance_mode("System")
    ctk.set_default_color_theme("blue")
    app = EduLockerApp()
    app.mainloop()
