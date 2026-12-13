"""E-mail por SMTP, links e textos de convite/senha (FND-004). Sem banco nem rede."""

import asyncio
import smtplib
from datetime import UTC, datetime
from typing import Any, ClassVar

import pytest

from sysordem_api import mailer
from sysordem_api.access.service import invite_mail, link, new_token, reset_mail
from sysordem_api.auth.service import hash_token
from sysordem_api.config import Settings
from sysordem_api.mailer import Mail, MailError, SmtpMailer, try_send

URLS = {"database_url": "postgresql://u:p@h/db", "redis_url": "redis://h:6379/0"}


def make_settings(**kw: object) -> Settings:
    return Settings(**(URLS | kw))  # type: ignore[arg-type]


class _SmtpFalso:
    enviados: ClassVar[list[Any]] = []
    chamadas: ClassVar[list[str]] = []
    falhar: ClassVar[bool] = False

    def __init__(self, host: str, port: int, timeout: float, **kw: Any) -> None:
        self.chamadas.append(f"conectar {host}:{port} ssl={'context' in kw}")

    def __enter__(self) -> "_SmtpFalso":
        return self

    def __exit__(self, *a: object) -> None:
        pass

    def starttls(self, context: Any) -> None:
        self.chamadas.append("starttls")

    def login(self, user: str, password: str) -> None:
        self.chamadas.append(f"login {user}")

    def send_message(self, msg: Any) -> None:
        if self.falhar:
            raise smtplib.SMTPServerDisconnected("caiu")
        self.enviados.append(msg)


@pytest.fixture
def smtp(monkeypatch: pytest.MonkeyPatch) -> type[_SmtpFalso]:
    _SmtpFalso.enviados, _SmtpFalso.chamadas, _SmtpFalso.falhar = [], [], False
    monkeypatch.setattr(smtplib, "SMTP", _SmtpFalso)
    monkeypatch.setattr(smtplib, "SMTP_SSL", _SmtpFalso)
    return _SmtpFalso


MAIL = Mail(to="maria@exemplo.com", subject="Assunto", text="Corpo com acento: ção")


def test_smtp_com_starttls_e_login(smtp: type[_SmtpFalso]) -> None:
    cfg = make_settings(
        smtp_host="smtp.exemplo.com", smtp_user="u", smtp_password="p", email_from="Loja <a@b.c>"
    )
    m = mailer.build(cfg)
    assert isinstance(m, SmtpMailer)
    asyncio.run(m.send(MAIL))
    assert smtp.chamadas == ["conectar smtp.exemplo.com:587 ssl=False", "starttls", "login u"]
    msg = smtp.enviados[0]
    assert (msg["To"], msg["From"], msg["Subject"]) == (
        "maria@exemplo.com",
        "Loja <a@b.c>",
        "Assunto",
    )
    assert "ção" in msg.get_content()


def test_smtp_ssl_sem_login(smtp: type[_SmtpFalso]) -> None:
    m = SmtpMailer(make_settings(smtp_host="h", smtp_port=465, smtp_security="ssl"))
    asyncio.run(m.send(MAIL))
    assert smtp.chamadas == ["conectar h:465 ssl=True"]


def test_falha_vira_mail_error_sem_dados(
    smtp: type[_SmtpFalso], caplog: pytest.LogCaptureFixture
) -> None:
    smtp.falhar = True
    m = SmtpMailer(make_settings(smtp_host="h"))
    with pytest.raises(MailError):
        asyncio.run(m.send(MAIL))
    assert asyncio.run(try_send(m, MAIL)) is False
    assert "maria" not in caplog.text and "Corpo" not in caplog.text
    assert "SMTPServerDisconnected" in caplog.text


def test_sem_smtp_nada_e_enviado() -> None:
    assert mailer.build(make_settings()) is None
    assert asyncio.run(try_send(None, MAIL)) is False


def test_token_e_link() -> None:
    token, h = new_token()
    assert len(token) >= 40 and h == hash_token(token) and len(h) == 32
    assert new_token()[0] != token
    cfg = make_settings(app_base_url="https://app.exemplo.com/")
    assert link(cfg, "convite", "abc") == "https://app.exemplo.com/convite#token=abc"


def test_textos_dos_emails() -> None:
    ate = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)  # 19/12 em Brasília
    m = invite_mail("x@y.z", "Ana Dona", "Ateliê A", "administrador", "https://l", ate)
    assert m.subject == "Convite para a equipe da Ateliê A no Ordem+"
    assert "Ana Dona convidou você" in m.text and "como administrador(a)" in m.text
    assert "vale até 19/12/2026" in m.text and "https://l" in m.text
    r = reset_mail("x@y.z", "https://n")
    assert "1 hora" in r.text and "https://n" in r.text and r.subject == "Trocar a senha do Ordem+"
