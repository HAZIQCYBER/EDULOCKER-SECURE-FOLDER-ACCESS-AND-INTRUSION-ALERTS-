import sys
import tkinter as tk
from main import EduLockerApp  # Import kelas dari main.py

def main():
    root = tk.Tk()
    app = EduLockerApp(root)
    
    # Optional: Automatically go to login screen
    app.create_login_screen()

    # Optional: Auto-pass .locked file path if clicked from OS (e.g., via sys.argv)
    if len(sys.argv) > 1:
        locked_file = sys.argv[1]
        print(f"User tried to open: {locked_file}")  # You can auto-pass this to unlock logic if needed

    root.mainloop()

if __name__ == "__main__":
    main()
