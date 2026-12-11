"""Email drafts that open in Outlook (never sent automatically)."""
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path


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
