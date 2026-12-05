"""Agent inbox: send digests and read requests over Gmail (app password)."""
import email
import imaplib
import re
import smtplib
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import parseaddr
from . import config


def send(subject, html, to=None, reply_to_msgid=None, attachments=None):
    """attachments: list of (filename, bytes, mime e.g. 'application/pdf')."""
    to = to or config.DIGEST_TO
    if config.OFFLINE_MAIL:
        path = config.OUT / "digest.html"
        path.write_text(html)
        for name, data, _ in attachments or []:
            (config.OUT / name).write_bytes(data)
        print(f"[mail offline] would send '{subject}' to {to} -> saved {path}"
              + (f" + {', '.join(a[0] for a in attachments)}" if attachments else ""))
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
    for name, data, mime in attachments or []:
        main, _, sub = mime.partition("/")
        msg.add_attachment(data, maintype=main, subtype=sub, filename=name)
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


def _images(m, limit=4):
    """Pictures John put in the email (attached or pasted inline), as PNG bytes, max 1024px."""
    import io
    from PIL import Image
    out = []
    for part in m.walk():
        if not part.get_content_type().startswith("image/"):
            continue
        try:
            im = Image.open(io.BytesIO(part.get_payload(decode=True)))
            im = im.convert("RGBA") if im.mode in ("RGBA", "LA", "P") else im.convert("RGB")
            if min(im.size) < 64:
                continue  # signatures / tracking pixels
            im.thumbnail((1024, 1024))
            buf = io.BytesIO()
            im.save(buf, "PNG")
            out.append(buf.getvalue())
        except Exception as e:
            print(f"[mail] skipped an image: {e}")
        if len(out) >= limit:
            break
    return out


def _strip_quoted(text):
    lines = []
    for line in text.splitlines():
        if line.startswith(">") or (line.startswith("On ") and line.rstrip().endswith("wrote:")):
            break
        lines.append(line)
    return "\n".join(lines).strip()


HANDLED = config.DATA / "studio" / "mail_handled.txt"
LOOKBACK_DAYS = 3


def _handled():
    return set(HANDLED.read_text().split()) if HANDLED.exists() else set()


def mark_handled(message_id):
    """Remember an email was acted on, so opening it in Gmail (or re-reading it) never matters."""
    if not message_id:
        return
    HANDLED.parent.mkdir(parents=True, exist_ok=True)
    ids = list(dict.fromkeys((HANDLED.read_text().split() if HANDLED.exists() else []) + [message_id.strip()]))
    HANDLED.write_text("\n".join(ids[-500:]) + "\n")


def _replied_to(im, since):
    """Message-IDs the Studio already answered (its replies carry In-Reply-To)."""
    out = set()
    if im.select('"[Gmail]/Sent Mail"', readonly=True)[0] != "OK":
        return out
    _, ids = im.search(None, "SINCE", since)
    for i in ids[0].split():
        _, data = im.fetch(i, "(BODY.PEEK[HEADER.FIELDS (IN-REPLY-TO)])")
        v = email.message_from_bytes(data[0][1]).get("In-Reply-To")
        if v:
            out.add(v.strip())
    return out


def fetch_new(allowed_senders, reread_matching=None):
    """Recent emails from the owners that the Studio hasn't handled yet, read or unread.
    Never marks anything read, and never looks at mail from anyone else.
    reread_matching: re-read already-handled emails whose text contains this (one-off redo)."""
    if config.OFFLINE_MAIL:
        return []
    from datetime import date, timedelta
    since = (date.today() - timedelta(days=LOOKBACK_DAYS)).strftime("%d-%b-%Y")
    done = _handled()
    out = []
    with imaplib.IMAP4_SSL("imap.gmail.com") as im:
        im.login(config.GMAIL_USER, config.GMAIL_APP_PASSWORD)
        done |= _replied_to(im, since)
        im.select("INBOX", readonly=True)
        for addr in sorted({a.lower() for a in allowed_senders}):
            _, ids = im.search(None, "SINCE", since, "FROM", f'"{addr}"')
            for i in ids[0].split():
                _, data = im.fetch(i, "(BODY.PEEK[])")
                m = email.message_from_bytes(data[0][1])
                if parseaddr(m["From"])[1].lower() != addr:
                    continue  # never act on mail from strangers
                mid = (m["Message-ID"] or "").strip()
                full = _body(m)
                if reread_matching:
                    if reread_matching.lower() not in _strip_quoted(full).lower():
                        continue
                elif not mid or mid in done:
                    continue
                done.add(mid)
                quoted = full[len(_strip_quoted(full)):]
                # pitch numbers shown in the email he is replying to ("#9 · Title")
                nos = list(dict.fromkeys(int(n) for n in re.findall(r"#(\d+)\s*[·•]", quoted)))
                out.append({"from": addr, "subject": str(make_header(decode_header(m["Subject"] or ""))),
                            "body": _strip_quoted(full)[:4000], "message_id": mid, "replying_to_pitches": nos,
                            "images": _images(m)})
    return out