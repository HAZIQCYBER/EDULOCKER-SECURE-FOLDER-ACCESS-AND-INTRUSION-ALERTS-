import smtplib
from email.message import EmailMessage

# Configure your email settings here (sama macam email_alert.py)
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
SENDER_EMAIL = "kl2311015296@student.uptm.edu.my"  # Ganti dengan email pengirim
SENDER_PASSWORD = "xfzj thfs qqwd jopl"  # Ganti dengan password atau app password Gmail

def send_reset_email(receiver_email, token):
    subject = "EduLocker Password Reset Token"
    body = (
        f"Hello,\n\n"
        f"You have requested to reset your EduLocker password.\n"
        f"Your reset token is:\n\n{token}\n\n"
        "Please use this token to reset your password in the EduLocker application.\n\n"
        "If you did not request this, please ignore this email.\n\n"
        "Thank you,\nEduLocker Team"
    )

    try:
        msg = EmailMessage()
        msg["From"] = SENDER_EMAIL
        msg["To"] = receiver_email
        msg["Subject"] = subject
        msg.set_content(body)

        # Setup SMTP connection
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            server.send_message(msg)
        
        print(f"Reset token email sent to {receiver_email}")
        return True
    except Exception as e:
        print(f"Failed to send reset email: {e}")
        return False
