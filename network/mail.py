"""Agent inbox: send digests and read requests over Gmail (app password)."""
import email
import imaplib
import smtplib
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import parseaddr
from . import config


def send(subject, html, to=None, reply_to_msgid=None):
    to = to or config.DIGEST_TO
    if config.OFFLINE_MAIL:
        path = config.OUT / "digest.html"
        path.write_text(html)
        print(f"[mail offline] would send '{subject}' to {to} -> saved {path}")
        return
    msg = EmailMessage()
    msg["From"] = f"Charlin's Studio <{config.GMAIL_USER}>"
    msg["To"] = to
    msg["Subject"] = subject
    if reply_to_msgid:
        msg["In-Reply-To"] = reply_to_msgid
        msg["References"] = reply_to_msgid
    msg.set_content("This email needs an HTML-capable mail app.")
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(config.GMAIL_USER, config.GMAIL_APP_PASSWORD)
        s.send_message(msg)
    user, _, domain = to.partition("@")
    print(f"[mail] sent '{subject}' to {user[:3]}…({len(user)} chars)@{domain}")


def _body(m):
    if m.is_multipart():
        for part in m.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                return part.get_payload(decode=True).decode(errors="ignore")
        return ""
    return m.get_payload(decode=True).decode(errors="ignore")


def _strip_quoted(text):
    lines = []
    for line in text.splitlines():
        if line.startswith(">") or (line.startswith("On ") and line.rstrip().endswith("wrote:")):
            break
        lines.append(line)
    return "\n".join(lines).strip()


def fetch_new(allowed_senders):
    """Unread emails from the owners; marks them read. Returns list of dicts."""
    if config.OFFLINE_MAIL:
        return []
    allowed = {a.lower() for a in allowed_senders}
    out = []
    with imaplib.IMAP4_SSL("imap.gmail.com") as im:
        im.login(config.GMAIL_USER, config.GMAIL_APP_PASSWORD)
        im.select("INBOX")
        _, ids = im.search(None, "UNSEEN")
        for i in ids[0].split():
            _, data = im.fetch(i, "(RFC822)")
            m = email.message_from_bytes(data[0][1])
            sender = parseaddr(m["From"])[1].lower()
            if sender not in allowed:
                continue  # never act on mail from strangers
            out.append({"from": sender, "subject": str(make_header(decode_header(m["Subject"] or ""))),
                        "body": _strip_quoted(_body(m))[:4000], "message_id": m["Message-ID"]})
    return out
