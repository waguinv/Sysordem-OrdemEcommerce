"""Envio de e-mail (FND-004, ADR-0028).

SMTP genérico: serve qualquer provedor transacional; trocar de provedor é só configuração.
Os logs registram só o tipo do erro, nunca destinatário, assunto ou corpo (que leva o token).
"""

import asyncio
import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Annotated, Protocol

from fastapi import Depends, Request

from sysordem_api.config import Settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    text: str


class Mailer(Protocol):
    async def send(self, mail: Mail) -> None: ...


class MailError(Exception):
    """Falha ao enviar. A mensagem nunca traz dados do e-mail."""


class SmtpMailer:
    def __init__(self, cfg: Settings) -> None:
        if not cfg.smtp_host:
            raise ValueError("SMTP sem host")
        self._host = cfg.smtp_host
        self._port = cfg.smtp_port
        self._security = cfg.smtp_security
        self._user = cfg.smtp_user
        self._password = cfg.smtp_password
        self._timeout = cfg.smtp_timeout_s
        self._from = cfg.email_from

    def _message(self, mail: Mail) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = self._from
        msg["To"] = mail.to
        msg["Subject"] = mail.subject
        msg.set_content(mail.text)
        return msg

    def _send_sync(self, mail: Mail) -> None:
        context = ssl.create_default_context()
        smtp: smtplib.SMTP
        if self._security == "ssl":
            smtp = smtplib.SMTP_SSL(self._host, self._port, timeout=self._timeout, context=context)
        else:
            smtp = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
        with smtp:
            if self._security == "starttls":
                smtp.starttls(context=context)
            if self._user and self._password:
                smtp.login(self._user, self._password.get_secret_value())
            smtp.send_message(self._message(mail))

    async def send(self, mail: Mail) -> None:
        try:
            await asyncio.to_thread(self._send_sync, mail)
        except (OSError, smtplib.SMTPException) as e:
            log.error("envio de e-mail falhou (%s)", type(e).__name__)
            raise MailError(type(e).__name__) from None


def build(cfg: Settings) -> Mailer | None:
    """`None` sem SMTP configurado: o sistema funciona e não envia nada."""
    return SmtpMailer(cfg) if cfg.smtp_host else None


def get_mailer(request: Request) -> Mailer | None:
    mailer: Mailer | None = getattr(request.app.state, "mailer", None)
    return mailer


MailerDep = Annotated[Mailer | None, Depends(get_mailer)]


async def try_send(mailer: Mailer | None, mail: Mail) -> bool:
    """Envia sem deixar a falha derrubar a requisição. `False` se não saiu."""
    if mailer is None:
        return False
    try:
        await mailer.send(mail)
    except MailError:
        return False
    return True
