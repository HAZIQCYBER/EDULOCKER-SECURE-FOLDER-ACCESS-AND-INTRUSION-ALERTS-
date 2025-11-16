#!/usr/bin/env python3
"""
Build script for EduLocker User Application
Creates: Edulocker Secure Folder And Intrusion Alerts.exe
"""

import os
import sys
import subprocess
import shutil

def build_user_app():
    """Build the main EduLocker user application."""
    print("Building EduLocker User Application...")
    
    # Clean previous build
    if os.path.exists("dist"):
        print("Cleaning previous build...")
        shutil.rmtree("dist", ignore_errors=True)
    
    if os.path.exists("build"):
        print("Cleaning build cache...")
        shutil.rmtree("build", ignore_errors=True)
    
    # PyInstaller command for main application
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--windowed",
        "--name=Edulocker Secure Folder And Intrusion Alerts",
        "--icon=EDULOCKER USER.ico",
        "--add-data=EDULOCKER USER.ico;.",
        "--add-data=LOGO.png;.",
        "--hidden-import=cryptography",
        "--hidden-import=cryptography.fernet",
        "--hidden-import=cryptography.hazmat.primitives.kdf.pbkdf2",
        "--hidden-import=cryptography.hazmat.primitives",
        "--hidden-import=cryptography.hazmat.backends",
        "--hidden-import=reportlab",
        "--hidden-import=reportlab.lib.pagesizes",
        "--hidden-import=reportlab.pdfgen.canvas",
        "--hidden-import=reportlab.lib.units",
        "--hidden-import=reportlab.lib.colors",
        "--hidden-import=customtkinter",
        "--hidden-import=PIL",
        "--hidden-import=PIL.Image",
        "--hidden-import=PIL.ImageTk",
        "main.py"
    ]
    
    print("Running PyInstaller...")
    print("Command:", " ".join(cmd))
    
    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        print("Build successful!")
        print("Output:", result.stdout)
        return True
    except subprocess.CalledProcessError as e:
        print("Build failed!")
        print("Error:", e.stderr)
        return False

if __name__ == "__main__":
    success = build_user_app()
    if success:
        print("\nSUCCESS: EduLocker User Application built successfully!")
        print("Output: dist/Edulocker Secure Folder And Intrusion Alerts.exe")
    else:
        print("\nERROR: Build failed!")
        sys.exit(1)
