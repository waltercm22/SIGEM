from base64 import b64encode
import json
import os
from pathlib import Path
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from flask import current_app, render_template


API_URL = "https://api.mailjet.com/v3.1/send"
SUBJECT = "SIGEM | Código de verificación de acceso"


class MailError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fictional(email):
    return email.lower().endswith("@example.test") or email.lower().endswith(".test")


def send_otp(user, code):
    config = current_app.config
    seconds = config["OTP_EXPIRATION_SECONDS"]
    message = {
        "To": [{"Email": user.email}], "Subject": SUBJECT,
        "TextPart": (f"Hola, {user.nombres}. Código de verificación: {code}. "
                     f"Caduca en {seconds} segundos. No lo compartas."),
        "HTMLPart": render_template("otp_email.html", name=user.nombres, code=code, seconds=seconds),
    }
    try:
        if config["MAIL_MODE"] == "demo" and fictional(user.email):
            if not user.email.lower().endswith("@example.test"):
                raise MailError("Usa una cuenta ficticia @example.test en el modo demo.")
            root = Path(config["MAIL_DEMO_INBOX"])
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Nombre estable por cuenta ficticia; el buzón vive en el perfil del operador.
            target = root / f"cuenta-{user.id}.txt"
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(f"{user.email}\n{message['TextPart']}\n")
            return
        if config["MAIL_MODE"] != "real" or config["MAIL_PROVIDER"] != "mailjet" or fictional(user.email):
            raise MailError("El correo de esta cuenta no está habilitado para el modo actual.")
        key, secret = config["MAILJET_API_KEY"], config["MAILJET_SECRET_KEY"]
        if not key or not secret or not config["MAILJET_FROM_EMAIL"] or config["MAILJET_API_URL"] != API_URL:
            raise MailError("El servicio de correo no está configurado.")
        message["From"] = {"Email": config["MAILJET_FROM_EMAIL"], "Name": config["MAILJET_FROM_NAME"]}
        authorization = b64encode(f"{key}:{secret}".encode()).decode()
        request = Request(API_URL, data=json.dumps({"Messages": [message]}).encode(),
                          headers={"Authorization": f"Basic {authorization}", "Content-Type": "application/json"},
                          method="POST")
        with build_opener(NoRedirect).open(request, timeout=config["MAIL_TIMEOUT_SECONDS"]) as response:
            if not 200 <= response.status < 300:
                raise MailError("Mailjet no aceptó el envío.")
            messages = json.loads(response.read(65537))["Messages"]
            if len(messages) != 1 or any(item["Status"] != "success" for item in messages):
                raise MailError("Mailjet no aceptó el mensaje de verificación.")
    except (URLError, OSError, ValueError, KeyError, TypeError) as exc:
        raise MailError("No se pudo entregar el código. Intenta más tarde.") from exc

