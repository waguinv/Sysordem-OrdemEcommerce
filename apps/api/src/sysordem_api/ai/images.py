"""Preparo da foto do produto antes de ir para a IA (ADR-0041 §2).

- Só PNG, JPEG e WebP, reconhecidos pelo conteúdo (o cabeçalho não basta), até 5 MB.
- Medidas conferidas ANTES de decodificar os pixels (proteção contra "bomba de descompressão").
- A foto é gravada de novo em JPEG, sem metadados (EXIF com localização, XMP, perfil ICC),
  reduzida para no máximo 1568 px de lado. Nada dela é guardado: só vai na chamada à IA.
"""

import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from sysordem_api.ai.schemas import ACCEPTED_TYPES, MAX_PHOTO_BYTES

MAX_SIDE_IN = 12_000
MAX_PIXELS_IN = 60_000_000
MIN_SIDE_IN = 64
SIDE_OUT = 1568
_FORMATS = {"PNG", "JPEG", "WEBP"}
_TIPOS = "Envie uma foto em JPG, PNG ou WebP."


class PhotoRejected(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class PreparedPhoto:
    jpeg: bytes
    width: int
    height: int


def _check_size(width: int, height: int) -> None:
    if max(width, height) > MAX_SIDE_IN or width * height > MAX_PIXELS_IN:
        raise PhotoRejected(422, "imagem_invalida", "A foto é grande demais. Tire outra foto.")
    if min(width, height) < MIN_SIDE_IN:
        raise PhotoRejected(422, "imagem_invalida", "A foto é pequena demais para reconhecer.")


def prepare(data: bytes, declared_type: str | None) -> PreparedPhoto:
    if len(data) > MAX_PHOTO_BYTES:
        raise PhotoRejected(413, "arquivo_grande", "A foto pode ter no máximo 5 MB.")
    if (declared_type or "").split(";")[0].strip().lower() not in ACCEPTED_TYPES:
        raise PhotoRejected(415, "formato_nao_aceito", _TIPOS)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            opened = Image.open(io.BytesIO(data), formats=list(_FORMATS))
            if (opened.format or "") not in _FORMATS:
                raise PhotoRejected(415, "formato_nao_aceito", _TIPOS)
            # Só o cabeçalho foi lido: confere as medidas antes de decodificar os pixels.
            _check_size(*opened.size)
            if opened.format == "JPEG":
                opened.draft("RGB", (SIDE_OUT, SIDE_OUT))  # decodifica já reduzida (mais leve)
            opened.load()
            img = ImageOps.exif_transpose(opened)  # mantém a foto em pé antes de tirar o EXIF
    except PhotoRejected:
        raise
    except UnidentifiedImageError:
        raise PhotoRejected(415, "formato_nao_aceito", _TIPOS) from None
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise PhotoRejected(
            422, "imagem_invalida", "A foto é grande demais. Tire outra foto."
        ) from None
    except (OSError, ValueError, SyntaxError, Warning):
        raise PhotoRejected(422, "imagem_invalida", "Não foi possível abrir a foto.") from None

    if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
        rgba = img.convert("RGBA")
        flat = Image.new("RGB", rgba.size, (255, 255, 255))
        flat.paste(rgba, mask=rgba.getchannel("A"))
        img = flat
    else:
        img = img.convert("RGB")
    img.thumbnail((SIDE_OUT, SIDE_OUT), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85, optimize=True)  # sem exif=: sai sem metadados
    return PreparedPhoto(jpeg=out.getvalue(), width=img.width, height=img.height)
