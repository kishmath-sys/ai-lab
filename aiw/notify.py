"""Gmail notice when a run finishes, and email drafts that open in Outlook (never sent automatically)."""
import smtplib
import ssl
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path

from . import settings as S


def send_notice(subject, body):
    cfg = S.load().get("gmail", {})
    address, password = cfg.get("address", "").strip(), cfg.get("app_password", "").replace(" ", "")
    if not address or not password:
        return False, "Gmail notice is on, but Gmail isn't set up yet (Settings, Gmail notice)."
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = address
    msg["To"] = cfg.get("send_to", "").strip() or address
    msg.set_content(body)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as s:
            s.login(address, password)
            s.send_message(msg)
        return True, "Gmail notice sent."
    except (smtplib.SMTPException, OSError) as exc:
        return False, f"The Gmail notice could not be sent: {exc}"


def draft_to_eml(md_path):
    """Turn a drafts/email-*.md file into an .eml that Outlook opens as an unsent draft."""
    md_path = Path(md_path)
    text = md_path.read_text(encoding="utf-8", errors="replace").strip()
    subject, body = "", text
    lines = text.splitlines()
    if lines and lines[0].lower().startswith("subject:"):
        subject = lines[0].split(":", 1)[1].strip()
        body = "\n".join(lines[1:]).strip()
    msg = EmailMessage(policy=SMTP)
    msg["Subject"] = subject
    msg["X-Unsent"] = "1"
    msg.set_content(body)
    dest = md_path.with_suffix(".eml")
    dest.write_bytes(bytes(msg))
    return dest
