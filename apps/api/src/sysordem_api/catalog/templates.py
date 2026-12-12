"""Modelos de segmento (ADR-0012, ADR-0018 §4).

Ficam no código: aplicar um modelo COPIA atributos, valores e categorias para a empresa.
Segmento novo (Calçados, Alimentos...) entra aqui, sem migração.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TemplateValue:
    value: str
    swatch: str | None = None


@dataclass(frozen=True)
class TemplateAttribute:
    name: str
    values: tuple[TemplateValue, ...]


@dataclass(frozen=True)
class SegmentTemplate:
    code: str
    name: str
    description: str
    attributes: tuple[TemplateAttribute, ...]
    categories: tuple[str, ...]


def _vals(*values: str) -> tuple[TemplateValue, ...]:
    return tuple(TemplateValue(v) for v in values)


VESTUARIO = SegmentTemplate(
    code="vestuario",
    name="Vestuário",
    description="Roupas com grade de tamanho (PP a XGG), numeração (34 a 48) e cores.",
    attributes=(
        TemplateAttribute("Tamanho", _vals("PP", "P", "M", "G", "GG", "XG", "XGG")),
        TemplateAttribute("Numeração", _vals(*(str(n) for n in range(34, 50, 2)))),
        TemplateAttribute(
            "Cor",
            (
                TemplateValue("Preto", "#000000"),
                TemplateValue("Branco", "#FFFFFF"),
                TemplateValue("Cinza", "#808080"),
                TemplateValue("Azul", "#1F4E9E"),
                TemplateValue("Azul-marinho", "#1B2A4A"),
                TemplateValue("Vermelho", "#C62828"),
                TemplateValue("Rosa", "#E91E63"),
                TemplateValue("Verde", "#2E7D32"),
                TemplateValue("Amarelo", "#F9A825"),
                TemplateValue("Bege", "#D7C4A3"),
                TemplateValue("Marrom", "#6D4C41"),
            ),
        ),
    ),
    categories=(
        "Camisetas",
        "Blusas",
        "Camisas",
        "Calças",
        "Bermudas e shorts",
        "Vestidos",
        "Saias",
        "Agasalhos",
        "Moda íntima",
        "Acessórios",
    ),
)

TEMPLATES: dict[str, SegmentTemplate] = {t.code: t for t in (VESTUARIO,)}
