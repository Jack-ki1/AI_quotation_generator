"""
notify.py
---------
Step 6 of the pipeline: "Email/WhatsApp customer" - deliver the generated
PDF back to the customer. Ships as a working-but-stubbed implementation
(logs + saves to notifications.log) so the app runs with zero setup; swap
in real sending once you have SMTP or WhatsApp Cloud API credentials.
"""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

logger = logging.getLogger("quotation_generator.notify")
LOG_PATH = Path(__file__).resolve().parent.parent / "notifications.log"


def send_quotation(customer_contact: str, channel: str, pdf_path: Path, quote_number: str) -> None:
    line = (
        f"[{dt.datetime.now(dt.UTC).isoformat()}] SEND QUOTATION {quote_number} "
        f"to {customer_contact} via {channel} -> {pdf_path}\n"
    )
    logger.info(line.strip())
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line)

    if channel == "email":
        _send_email_stub(customer_contact, pdf_path, quote_number)
    elif channel == "whatsapp":
        _send_whatsapp_stub(customer_contact, pdf_path, quote_number)


def _send_email_stub(to_email: str, pdf_path: Path, quote_number: str) -> None:
    logger.info("[email-stub] would email %s to %s", pdf_path.name, to_email)
    # --- Real example (uncomment, configure SMTP_* in .env) --------------
    # import smtplib, os
    # from email.mime.multipart import MIMEMultipart
    # from email.mime.text import MIMEText
    # from email.mime.application import MIMEApplication
    # msg = MIMEMultipart()
    # msg["Subject"] = f"Your quotation {quote_number} - {config.BUSINESS_NAME}"
    # msg["From"] = os.getenv("SMTP_FROM")
    # msg["To"] = to_email
    # msg.attach(MIMEText("Please find your quotation attached.", "plain"))
    # with open(pdf_path, "rb") as f:
    #     part = MIMEApplication(f.read(), _subtype="pdf")
    #     part.add_header("Content-Disposition", "attachment", filename=pdf_path.name)
    #     msg.attach(part)
    # with smtplib.SMTP(os.getenv("SMTP_HOST"), int(os.getenv("SMTP_PORT", 587))) as s:
    #     s.starttls()
    #     s.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD"))
    #     s.send_message(msg)


def _send_whatsapp_stub(to_number: str, pdf_path: Path, quote_number: str) -> None:
    logger.info("[whatsapp-stub] would send %s to %s", pdf_path.name, to_number)
    # --- Real example -------------------------------------------------
    # WhatsApp Cloud API requires the PDF to be uploaded first (POST /media),
    # then referenced by media id in a "document" message. See:
    # https://developers.facebook.com/docs/whatsapp/cloud-api/reference/media
    # import requests, os
    # token = os.getenv("WHATSAPP_ACCESS_TOKEN")
    # phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
    # with open(pdf_path, "rb") as f:
    #     media_resp = requests.post(
    #         f"https://graph.facebook.com/v20.0/{phone_id}/media",
    #         headers={"Authorization": f"Bearer {token}"},
    #         files={"file": (pdf_path.name, f, "application/pdf")},
    #         data={"messaging_product": "whatsapp"},
    #     ).json()
    # requests.post(
    #     f"https://graph.facebook.com/v20.0/{phone_id}/messages",
    #     headers={"Authorization": f"Bearer {token}"},
    #     json={
    #         "messaging_product": "whatsapp", "to": to_number, "type": "document",
    #         "document": {"id": media_resp["id"], "filename": f"{quote_number}.pdf"},
    #     },
    # )
