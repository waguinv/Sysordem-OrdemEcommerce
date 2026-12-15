"""Rotas da verificação em duas etapas (FND-003, ADR-0039).

- `POST /auth/mfa/verify` conclui o login de quem tem a verificação ligada (o login respondeu 202).
- `/me/mfa/*` são da própria pessoa logada: ver, ativar, gerar códigos de recuperação e desativar.

Nenhuma rota registra código, segredo ou código de recuperação em log.
"""

from fastapi import APIRouter, Depends, Response, status

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, RedisDep, SessionDep, SettingsDep
from sysordem_api.auth.schemas import (
    MfaCodeRequest,
    MfaSetupOut,
    MfaStatusOut,
    MfaVerifyRequest,
    RecoveryCodesOut,
    SessionOut,
)
from sysordem_api.errors import AppError, error_responses

router = APIRouter(tags=["auth"])

_CSRF = [Depends(require_csrf_header)]
_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")

ERRORS: dict[str, tuple[int, str]] = {
    "codigo_invalido_login": (401, "Código inválido. Confira o aplicativo e tente de novo."),
    "codigo_invalido": (422, "Código inválido. Confira o aplicativo e tente de novo."),
    "desafio_expirado": (401, "O tempo para digitar o código acabou. Entre de novo com a senha."),
    "mfa_indisponivel": (
        409,
        "A verificação em duas etapas ainda não está disponível. Fale com o suporte SysOrdem.",
    ),
    "mfa_ja_ativa": (409, "A verificação em duas etapas já está ligada."),
    "mfa_nao_ativa": (409, "A verificação em duas etapas não está ligada."),
    "sem_ativacao_pendente": (409, "Comece a ativação de novo para gerar um novo QR Code."),
    "tentativas_demais": (429, "Muitas tentativas. Aguarde alguns minutos e tente de novo."),
}


@router.post(
    "/auth/mfa/verify",
    response_model=SessionOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 422, 429, 503),
    summary="Segunda etapa do login",
    description=(
        "Depois do 202 do login. Recebe o desafio e o código do aplicativo (ou um de recuperação), "
        "cria a sessão e devolve o cookie. 401 `codigo_invalido` (o desafio aceita 5 erros) ou "
        "`desafio_expirado` (5 minutos, ou erros demais: volte para a senha)."
    ),
)
async def verificar(
    body: MfaVerifyRequest,
    response: Response,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
) -> SessionOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/me/mfa",
    response_model=MfaStatusOut,
    responses=error_responses(401),
    summary="Situação da verificação em duas etapas",
    description=(
        "Da própria pessoa: se está ligada, se é obrigatória para o papel dela e os últimos "
        "eventos."
    ),
)
async def situacao(current: SessionDep, db: DbDep, settings: SettingsDep) -> MfaStatusOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/me/mfa/setup",
    response_model=MfaSetupOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409),
    summary="Começar a ativação",
    description=(
        "Gera um segredo pendente (substitui um anterior ainda não confirmado) e devolve o texto "
        "e o endereço otpauth:// para o QR Code. Nada muda até confirmar com um código. 409 se "
        "já está ligada ou se o servidor não tem a chave de cifra."
    ),
)
async def comecar(current: SessionDep, db: DbDep, settings: SettingsDep) -> MfaSetupOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/me/mfa/confirm",
    response_model=RecoveryCodesOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422, 429),
    summary="Confirmar a ativação",
    description=(
        "Recebe o primeiro código do aplicativo: liga a verificação, marca esta sessão como "
        "verificada, encerra as outras sessões e devolve os 10 códigos de recuperação (só agora)."
    ),
)
async def confirmar(
    body: MfaCodeRequest, current: SessionDep, db: DbDep, redis: RedisDep, settings: SettingsDep
) -> RecoveryCodesOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/me/mfa/recovery-codes",
    response_model=RecoveryCodesOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422, 429),
    summary="Gerar novos códigos de recuperação",
    description="Pede um código válido. Os 10 códigos anteriores deixam de valer.",
)
async def novos_codigos(
    body: MfaCodeRequest, current: SessionDep, db: DbDep, redis: RedisDep, settings: SettingsDep
) -> RecoveryCodesOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/me/mfa/disable",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422, 429),
    summary="Desligar a verificação em duas etapas",
    description=(
        "Pede um código válido. Apaga o segredo e os códigos de recuperação e encerra as outras "
        "sessões. Dono e administrador perdem acesso às ações sensíveis até ligar de novo."
    ),
)
async def desligar(
    body: MfaCodeRequest, current: SessionDep, db: DbDep, redis: RedisDep, settings: SettingsDep
) -> None:
    raise _NAO_IMPLEMENTADO
