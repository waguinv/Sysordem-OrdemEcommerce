"""Gera o contrato OpenAPI versionado em packages/api-contract/openapi.json.

Uso (em apps/api):  uv run python -m sysordem_api.openapi_export
"""

import json
import sys
from pathlib import Path
from typing import Any

CONTRACT_PATH = Path(__file__).resolve().parents[4] / "packages" / "api-contract" / "openapi.json"


def render() -> str:
    from sysordem_api.main import create_app

    schema: dict[str, Any] = create_app(checks={}).openapi()
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> None:
    CONTRACT_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONTRACT_PATH.write_text(render(), encoding="utf-8", newline="\n")
    sys.stdout.write(f"contrato gravado em {CONTRACT_PATH}\n")


if __name__ == "__main__":
    main()
