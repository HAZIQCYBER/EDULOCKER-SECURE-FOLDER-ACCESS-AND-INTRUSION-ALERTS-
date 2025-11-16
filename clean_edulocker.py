import os, shutil

print("🧹 Cleaning all EduLocker data...")

# Potential storage locations
paths = [
    os.path.join(os.environ["APPDATA"], "EduLocker"),
    os.path.join(os.environ["USERPROFILE"], "Desktop"),
    os.path.join(os.getcwd(), "dist"),
    os.path.join(os.getcwd(), "build"),
]

targets = [
    "users.db",
    "edulocker_backup.db",
    "intrusion_logs.json",
    "reset_tokens.json",
    "locked_accounts.json",
    "unauthorized_logins.json",
    "counters.json",
    "locked_data.json",
    "email_config.json"
]

for base in paths:
    if os.path.exists(base):
        for root, dirs, files in os.walk(base):
            for f in files:
                if f in targets or f.endswith(".db") or f.endswith(".json"):
                    try:
                        os.remove(os.path.join(root, f))
                        print(f"🗑️ Deleted: {os.path.join(root, f)}")
                    except PermissionError:
                        pass
        try:
            if "logs" in os.listdir(base):
                shutil.rmtree(os.path.join(base, "logs"), ignore_errors=True)
                print(f"🗑️ Deleted logs folder in {base}")
        except Exception:
            pass

print("\n✅ EduLocker cleaned successfully. Run the EXE again to recreate new database.")


