"""Sends the password reset email through any SMTP service (Brevo's free plan works).

Settings come from environment variables, never from the code:
    SMTP_HOST      for example smtp-relay.brevo.com
    SMTP_PORT      587 (default) or 465
    SMTP_USER      the SMTP login your email service shows you
    SMTP_PASSWORD  the SMTP key your email service shows you (a secret)
    SMTP_FROM      a sender address that the service has verified
"""
import os
import smtplib
import ssl
from email.message import EmailMessage


class Mailer:
    def __init__(self, host, port, user, password, sender):
        self.host, self.port, self.user, self.password, self.sender = host, int(port), user, password, sender

    @classmethod
    def from_env(cls):
        """None if the email settings are not all given, so the reset feature stays off."""
        names = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")
        values = [os.getenv(name, "").strip() for name in names]
        if not all(values):
            return None
        host, user, password, sender = values
        return cls(host, os.getenv("SMTP_PORT", "587").strip() or "587", user, password, sender)

    def send(self, to, subject, text):
        message = EmailMessage()  # refuses line breaks in headers, so nobody can add extra headers
        message["From"], message["To"], message["Subject"] = self.sender, to, subject
        message.set_content(text)
        context = ssl.create_default_context()
        if self.port == 465:
            server = smtplib.SMTP_SSL(self.host, self.port, timeout=20, context=context)
        else:
            server = smtplib.SMTP(self.host, self.port, timeout=20)
            server.starttls(context=context)
        with server:
            server.login(self.user, self.password)
            server.send_message(message)
