# locked_at.py   AUTO LOCK 
import os, json
from datetime import datetime
from utils import app_data_path, log_event

LOCKED_DATA = app_data_path("locked_data.json")

def cleanup_old_locked_files():
    if not os.path.exists(LOCKED_DATA):
        return

    with open(LOCKED_DATA, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            return

    updated_data = {}
    deleted_count = 0

    for user_id, file_list in data.items():
        new_list = []

        for info in file_list:
            path = info.get("locked_file")
            date_str = info.get("locked_at")

            if not path or not date_str:
                continue
            if not os.path.exists(path):
                log_event("system", f"Auto-cleanup: File not found, removed from record: {path}")
                continue
            try:
                locked_date = datetime.strptime(date_str, "%Y-%m-%d")
                days_old = (datetime.now() - locked_date).days

                if days_old >= 213:  # lebih 7 bulan
                    if os.path.exists(path):
                        os.remove(path)
                        deleted_count += 1
                        log_event("system", f"Auto-cleanup: Deleted old file ({days_old} days old): {path}")
                else:
                    new_list.append(info)

            except Exception as e:
                log_event("system", f"Auto-cleanup error: {e}")

        if new_list:
            updated_data[user_id] = new_list

    with open(LOCKED_DATA, "w", encoding="utf-8") as f:
        json.dump(updated_data, f, indent=4)
    
    if deleted_count > 0:
        log_event("system", f"Auto-cleanup completed: {deleted_count} old files deleted")

if __name__ == "__main__":
    cleanup_old_locked_files()
