"""Cores da marca: contraste WCAG 2.2, correção automática e tokens (ADR-0025, spec 20 §5).

Funções puras (sem banco). Contraste pela fórmula do WCAG: (L1 + 0,05) / (L2 + 0,05), com a
luminância relativa de cada cor.
"""

from sysordem_api.brand.schemas import Adjustment, BrandSettings, BrandTokens, TokenName

WHITE = "#ffffff"
BLACK = "#000000"
TEXT_MIN = 4.5  # texto e links (AA)
NON_TEXT_MIN = 3.0  # anel de foco e bordas (AA, 1.4.11)

# Tema padrão e cores de status: tokens do protótipo da loja (`prototipo/loja.html`).
DEFAULT_PRIMARY = "#7c5cff"
DEFAULT_SECONDARY = "#6a4ce2"
DEFAULT_BACKGROUND = WHITE
INK = "#17151f"
# Fixas: nunca mudam com a marca (spec 20 §5).
STATUS = {
    "success": "#0a7d1c",
    "warning": "#fbb315",
    "error": "#c0292a",
    "sold_out": "#6f6c76",
}
RADIUS_PX = {"reto": 0, "suave": 8, "arredondado": 16}


def _rgb(color: str) -> tuple[int, int, int]:
    h = color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def to_hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def luminance(color: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in _rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(a: str, b: str, t: float) -> str:
    """`t` = 0 devolve `a`; 1 devolve `b`."""
    ra, rb = _rgb(a), _rgb(b)
    return to_hex(
        (ra[0] + (rb[0] - ra[0]) * t, ra[1] + (rb[1] - ra[1]) * t, ra[2] + (rb[2] - ra[2]) * t)
    )


def text_on(color: str) -> str:
    """Branco ou preto, o que tiver mais contraste. Um dos dois sempre passa de 4,5:1."""
    return WHITE if contrast(WHITE, color) >= contrast(BLACK, color) else BLACK


def ensure_contrast(color: str, background: str, minimum: float) -> str:
    """A própria cor se já tiver contraste; senão, o tom mais próximo dela que tenha.

    Escurece ou clareia (na direção que mais se afasta do fundo) o mínimo necessário."""
    if contrast(color, background) >= minimum:
        return color
    target = text_on(background)
    lo, hi = 0.0, 1.0
    for _ in range(30):
        mid = (lo + hi) / 2
        if contrast(mix(color, target, mid), background) >= minimum:
            hi = mid
        else:
            lo = mid
    result = mix(color, target, hi)
    # O arredondamento para #rrggbb pode cair um fio abaixo: avança mais um passo.
    step = hi
    while contrast(result, background) < minimum and step < 1:
        step = min(1.0, step + 0.01)
        result = mix(color, target, step)
    return result


def _adjust(
    token: TokenName, color: str, background: str, minimum: float, out: list[Adjustment]
) -> str:
    used = ensure_contrast(color, background, minimum)
    if used != color:
        out.append(
            Adjustment(
                token=token,
                chosen=color,
                used=used,
                against=background,
                ratio_chosen=round(contrast(color, background), 2),
                ratio_used=round(contrast(used, background), 2),
                minimum=minimum,
            )
        )
    return used


def _worst(color: str, *backgrounds: str) -> str:
    """O fundo em que a cor tem menos contraste: é contra ele que o mínimo precisa valer."""
    return min(backgrounds, key=lambda b: contrast(color, b))


def asset_url(asset_id: object | None) -> str | None:
    return None if asset_id is None else f"/api/v1/brand/assets/{asset_id}"


def build_tokens(s: BrandSettings, version: int | None) -> tuple[BrandTokens, list[Adjustment]]:
    """Tokens prontos e a lista de cores corrigidas por falta de contraste."""
    adjustments: list[Adjustment] = []
    bg = s.color_background
    primary = s.color_primary
    on_primary = text_on(primary)
    # Hover se afasta da cor do texto do botão: o contraste do botão só aumenta.
    hover = mix(primary, BLACK if on_primary == WHITE else WHITE, 0.15)
    base_text = INK if text_on(bg) == BLACK else "#f7f6fb"
    text = _adjust("text", base_text, bg, TEXT_MIN, adjustments)
    # Links, foco e texto secundário também ficam sobre cartões e campos (`surface`),
    # um pouco mais escuros (ou claros) que o fundo: o mínimo vale para os dois.
    surface = mix(bg, text, 0.04)
    muted = mix(text, bg, 0.35)
    tokens = BrandTokens(
        version=version,
        display_name=s.display_name,
        slogan=s.slogan,
        primary=primary,
        on_primary=on_primary,
        primary_hover=hover,
        primary_soft=mix(primary, bg, 0.9),
        secondary=s.color_secondary,
        on_secondary=text_on(s.color_secondary),
        background=bg,
        surface=surface,
        text=text,
        text_muted=ensure_contrast(muted, _worst(muted, bg, surface), TEXT_MIN),
        link=_adjust("link", primary, _worst(primary, bg, surface), TEXT_MIN, adjustments),
        focus=_adjust("focus", primary, _worst(primary, bg, surface), NON_TEXT_MIN, adjustments),
        font_family=s.font_family,
        radius=s.radius,
        radius_px=RADIUS_PX[s.radius],
        logo_light_url=asset_url(s.logo_light_id),
        logo_dark_url=asset_url(s.logo_dark_id),
        logo_mono_url=asset_url(s.logo_mono_id),
        icon_square_url=asset_url(s.icon_square_id),
        **STATUS,
    )
    return tokens, adjustments


def default_settings(display_name: str) -> BrandSettings:
    return BrandSettings(
        display_name=display_name[:60],
        color_primary=DEFAULT_PRIMARY,
        color_secondary=DEFAULT_SECONDARY,
        color_background=DEFAULT_BACKGROUND,
    )
