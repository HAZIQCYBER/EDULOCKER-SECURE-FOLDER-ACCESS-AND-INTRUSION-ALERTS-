import smtplib
from email.message import EmailMessage
import os
from utils import log_email_event

# Configure your email settings here
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
SENDER_EMAIL = "kl2311015296@student.uptm.edu.my"  # Ganti dengan email pengirim
SENDER_PASSWORD = "izwy jjxu thhu jwhc"  # Ganti dengan password atau app password Gmail

def send_alert_email(subject, body, receiver_email, attachment_path=None):
    try:
        msg = EmailMessage()
        msg["From"] = SENDER_EMAIL
        msg["To"] = receiver_email
        msg["Subject"] = subject
        msg.set_content(body)

        # Jika ada attachment, attachkan ke email
        if attachment_path and os.path.exists(attachment_path):
            with open(attachment_path, "rb") as f:
                file_data = f.read()
                file_name = os.path.basename(attachment_path)
            msg.add_attachment(file_data, maintype="application", subtype="pdf", filename=file_name)

        # Setup SMTP connection
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            server.send_message(msg)
        
        print(f"Alert email sent to {receiver_email}")
        try:
            log_email_event(receiver_email, subject, "Sent successfully")
        except Exception:
            pass
        return True
    except Exception as e:
        print(f"Failed to send alert email: {e}")
        try:
            log_email_event(receiver_email, subject, f"Failed - {e}")
        except Exception:
            pass
        return False
