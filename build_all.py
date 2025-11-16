#!/usr/bin/env python3
"""
Build script for both EduLocker User Application and Admin Panel
Creates executables in dist/ and copies to desktop
"""

import os
import sys
import subprocess
import shutil

def build_user_app():
    """Build the main EduLocker user application."""
    print("\n" + "="*60)
    print("Building EduLocker User Application...")
    print("="*60)
    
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
    
    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        print("[SUCCESS] User Application built successfully!")
        return True
    except subprocess.CalledProcessError as e:
        print("[ERROR] User Application build failed!")
        print("Error:", e.stderr)
        return False

def build_admin_panel():
    """Build the EduLocker Admin Panel."""
    print("\n" + "="*60)
    print("Building EduLocker Admin Panel...")
    print("="*60)
    
    # PyInstaller command for admin panel
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--windowed",
        "--name=EduLocker Admin Panel",
        "--icon=EduLocker Admin Logo.ico",
        "--add-data=EduLocker Admin Logo.ico;.",
        "--hidden-import=cryptography",
        "--hidden-import=cryptography.fernet",
        "--hidden-import=customtkinter",
        "--hidden-import=PIL",
        "--hidden-import=PIL.Image",
        "--hidden-import=PIL.ImageTk",
        "admin_panel.py"
    ]
    
    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        print("[SUCCESS] Admin Panel built successfully!")
        return True
    except subprocess.CalledProcessError as e:
        print("[ERROR] Admin Panel build failed!")
        print("Error:", e.stderr)
        return False

def copy_to_desktop():
    """Copy both EXEs to desktop."""
    print("\n" + "="*60)
    print("Copying EXEs to Desktop...")
    print("="*60)
    
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    dist_dir = "dist"
    
    user_exe = os.path.join(dist_dir, "Edulocker Secure Folder And Intrusion Alerts.exe")
    admin_exe = os.path.join(dist_dir, "EduLocker Admin Panel.exe")
    
    try:
        # Copy User Application
        if os.path.exists(user_exe):
            dest_user = os.path.join(desktop, "Edulocker Secure Folder And Intrusion Alerts.exe")
            shutil.copy2(user_exe, dest_user)
            print(f"[OK] User Application copied to Desktop")
        else:
            print(f"[ERROR] User EXE not found: {user_exe}")
            return False
        
        # Copy Admin Panel
        if os.path.exists(admin_exe):
            dest_admin = os.path.join(desktop, "EduLocker Admin Panel.exe")
            shutil.copy2(admin_exe, dest_admin)
            print(f"[OK] Admin Panel copied to Desktop")
        else:
            print(f"[ERROR] Admin EXE not found: {admin_exe}")
            return False
        
        return True
    except Exception as e:
        print(f"[ERROR] Failed to copy to desktop: {e}")
        return False

def verify_builds():
    """Verify both EXEs exist in dist and desktop."""
    print("\n" + "="*60)
    print("Verifying Builds...")
    print("="*60)
    
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    dist_dir = "dist"
    
    user_exe_dist = os.path.join(dist_dir, "Edulocker Secure Folder And Intrusion Alerts.exe")
    admin_exe_dist = os.path.join(dist_dir, "EduLocker Admin Panel.exe")
    user_exe_desktop = os.path.join(desktop, "Edulocker Secure Folder And Intrusion Alerts.exe")
    admin_exe_desktop = os.path.join(desktop, "EduLocker Admin Panel.exe")
    
    results = {
        "User App (dist)": os.path.exists(user_exe_dist),
        "Admin Panel (dist)": os.path.exists(admin_exe_dist),
        "User App (Desktop)": os.path.exists(user_exe_desktop),
        "Admin Panel (Desktop)": os.path.exists(admin_exe_desktop),
    }
    
    all_ok = True
    for name, exists in results.items():
        status = "[OK]" if exists else "[MISSING]"
        print(f"{status} {name}")
        if not exists:
            all_ok = False
    
    return all_ok

if __name__ == "__main__":
    print("\n" + "="*60)
    print("EDULOCKER - FULL BUILD PROCESS")
    print("="*60)
    
    # Clean previous builds
    print("\n[1/5] Cleaning previous builds...")
    if os.path.exists("build"):
        shutil.rmtree("build", ignore_errors=True)
    if os.path.exists("dist"):
        shutil.rmtree("dist", ignore_errors=True)
    print("[OK] Clean complete")
    
    # Build User App
    print("\n[2/5] Building User Application...")
    user_success = build_user_app()
    if not user_success:
        print("\n[ERROR] User Application build failed - aborting")
        sys.exit(1)
    
    # Build Admin Panel
    print("\n[3/5] Building Admin Panel...")
    admin_success = build_admin_panel()
    if not admin_success:
        print("\n[ERROR] Admin Panel build failed - aborting")
        sys.exit(1)
    
    # Copy to Desktop
    print("\n[4/5] Copying to Desktop...")
    copy_success = copy_to_desktop()
    if not copy_success:
        print("\n[WARNING] Failed to copy to desktop")
    
    # Verify
    print("\n[5/5] Verifying builds...")
    verify_success = verify_builds()
    
    if verify_success:
        print("\n" + "="*60)
        print("BUILD COMPLETE - All EXEs ready!")
        print("="*60)
        print("\nUser Application:")
        print("  - dist/Edulocker Secure Folder And Intrusion Alerts.exe")
        print("  - Desktop/Edulocker Secure Folder And Intrusion Alerts.exe")
        print("\nAdmin Panel:")
        print("  - dist/EduLocker Admin Panel.exe")
        print("  - Desktop/EduLocker Admin Panel.exe")
        print("\n")
    else:
        print("\n[WARNING] Some files are missing - check errors above")
        sys.exit(1)
