"""Validação e regravação das imagens enviadas (ADR-0025 §3, spec 11).

- Só PNG, JPEG e WebP, reconhecidos pelo conteúdo (o cabeçalho não basta). SVG é recusado.
- Medidas conferidas ANTES de decodificar os pixels (proteção contra "bomba de descompressão").
- A imagem é gravada de novo: sai sem metadados (EXIF com localização, XMP, perfil ICC).
- "Pegar cores do meu logo": cores dominantes por redução de cores, sem IA.
"""

import hashlib
import io
import warnings
from dataclasses import dataclass, field

from PIL import Image, ImageOps, UnidentifiedImageError

from sysordem_api.brand.colors import WHITE, contrast, mix, to_hex
from sysordem_api.brand.schemas import AssetKind, Palette

MAX_BYTES = 2 * 1024 * 1024
MAX_SIDE = 4096
LOGO_MIN_SIDE = 64
ICON_MIN_SIDE = 512
ACCEPTED = {"image/png", "image/jpeg", "image/webp"}
_FORMATS = {
    "PNG": ("image/png", "png"),
    "JPEG": ("image/jpeg", "jpg"),
    "WEBP": ("image/webp", "webp"),
}


class ImageRejected(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ProcessedImage:
    content: bytes
    content_type: str
    extension: str
    width: int
    height: int
    sha256: str
    palettes: list[Palette] = field(default_factory=list)


def _check_size(kind: AssetKind, width: int, height: int) -> None:
    if max(width, height) > MAX_SIDE:
        raise ImageRejected(
            422, "dimensoes_invalidas", f"A imagem pode ter no máximo {MAX_SIDE} px de lado."
        )
    if kind == "icon_square":
        if width != height or width < ICON_MIN_SIDE:
            raise ImageRejected(
                422,
                "dimensoes_invalidas",
                f"O ícone precisa ser quadrado, com pelo menos {ICON_MIN_SIDE}x{ICON_MIN_SIDE} px.",
            )
    elif max(width, height) < LOGO_MIN_SIDE:
        raise ImageRejected(
            422, "dimensoes_invalidas", f"O logo precisa ter pelo menos {LOGO_MIN_SIDE} px."
        )


def process(data: bytes, declared_type: str | None, kind: AssetKind) -> ProcessedImage:
    if len(data) > MAX_BYTES:
        raise ImageRejected(413, "arquivo_grande", "A imagem pode ter no máximo 2 MB.")
    if (declared_type or "").split(";")[0].strip().lower() not in ACCEPTED:
        raise ImageRejected(415, "formato_nao_aceito", "Envie PNG, JPG ou WebP.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            opened = Image.open(io.BytesIO(data), formats=list(_FORMATS))
            fmt = opened.format or ""
            if fmt not in _FORMATS:
                raise ImageRejected(415, "formato_nao_aceito", "Envie PNG, JPG ou WebP.")
            # Só o cabeçalho foi lido: confere as medidas antes de decodificar os pixels.
            _check_size(kind, *opened.size)
            opened.load()
            img = ImageOps.exif_transpose(opened)  # mantém a foto em pé antes de tirar o EXIF
    except ImageRejected:
        raise
    except UnidentifiedImageError:
        raise ImageRejected(415, "formato_nao_aceito", "Envie PNG, JPG ou WebP.") from None
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageRejected(
            422, "dimensoes_invalidas", f"A imagem pode ter no máximo {MAX_SIDE} px de lado."
        ) from None
    except (OSError, ValueError, SyntaxError, Warning):
        raise ImageRejected(422, "imagem_invalida", "Não foi possível abrir a imagem.") from None

    content_type, ext = _FORMATS[fmt]
    has_alpha = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
    clean = img.convert("RGBA" if has_alpha and fmt != "JPEG" else "RGB")
    out = io.BytesIO()
    if fmt == "PNG":
        clean.save(out, "PNG", optimize=True)
    elif fmt == "JPEG":
        clean.save(out, "JPEG", quality=90, optimize=True)
    else:
        clean.save(out, "WEBP", quality=90, method=4)
    content = out.getvalue()
    palettes = suggest_palettes(clean) if kind in ("logo_light", "logo_dark") else []
    return ProcessedImage(
        content=content,
        content_type=content_type,
        extension=ext,
        width=clean.width,
        height=clean.height,
        sha256=hashlib.sha256(content).hexdigest(),
        palettes=palettes,
    )


def _saturation(rgb: tuple[int, int, int]) -> float:
    hi, lo = max(rgb), min(rgb)
    return 0.0 if hi == 0 else (hi - lo) / hi


def dominant_colors(img: Image.Image, limit: int = 3) -> list[str]:
    """Cores mais presentes, ignorando transparência, quase-branco, quase-preto e cinzas."""
    small = img.convert("RGBA")
    small.thumbnail((96, 96))
    flat = Image.new("RGBA", small.size, (255, 255, 255, 255))
    flat.alpha_composite(small)
    quant = flat.convert("RGB").quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    palette: list[int] = list(quant.getpalette() or [])
    counts = sorted(quant.getcolors() or [], reverse=True)
    found: list[str] = []
    for _, index in counts:
        i = int(index)  # type: ignore[call-overload]  # modo "P": o índice da paleta
        r, g, b = palette[i * 3 : i * 3 + 3]
        rgb = (r, g, b)
        if _saturation(rgb) < 0.25 or max(rgb) < 40 or min(rgb) > 225:
            continue
        color = to_hex(rgb)
        if all(contrast(color, other) > 1.25 for other in found):
            found.append(color)
        if len(found) == limit:
            break
    return found


def suggest_palettes(img: Image.Image) -> list[Palette]:
    colors = dominant_colors(img)
    if not colors:
        return []  # logo sem cor (preto, branco ou cinza): nada a sugerir
    main = colors[0]
    other = colors[1] if len(colors) > 1 else mix(main, "#000000", 0.35)
    return [
        Palette(
            name="Cores do logo", color_primary=main, color_secondary=other, color_background=WHITE
        ),
        Palette(
            name="Invertida", color_primary=other, color_secondary=main, color_background=WHITE
        ),
        Palette(
            name="Fundo suave",
            color_primary=main,
            color_secondary=other,
            color_background=mix(main, WHITE, 0.94),
        ),
    ]
