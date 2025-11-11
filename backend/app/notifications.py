import smtplib
from email.mime.text import MIMEText
from .config import settings

def send_email(to_email: str, subject: str, body: str):
    if not settings.SMTP_SERVER or not to_email:
        return
    msg = MIMEText(body)
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_FROM
    msg["To"] = to_email
    with smtplib.SMTP(settings.SMTP_SERVER, settings.SMTP_PORT) as server:
        if settings.SMTP_USE_TLS:
            server.starttls()
        if settings.SMTP_USERNAME:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        server.send_message(msg)
