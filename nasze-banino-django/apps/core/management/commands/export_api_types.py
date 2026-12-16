"""Generuje interfejsy TypeScript z kontraktów opisanych w Pythonie.

Uruchamiane w budowie frontu. Rozjazd między backendem a frontem przestaje być
możliwy: pola po obu stronach pochodzą z tego samego miejsca.
"""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser

from apps.core.api_contracts import CONTRACTS, ApiPayload

OUTPUT_PATH = Path(settings.BASE_DIR) / "frontend" / "src" / "types" / "api.ts"

PRIMITIVES: dict[Any, str] = {
    str: "string",
    int: "number",
    float: "number",
    bool: "boolean",
    type(None): "null",
}


def typescript_type(annotation: Any) -> str:
    """Tłumaczy adnotację Pythona na typ TypeScriptu. Nieznany typ to błąd."""
    if annotation in PRIMITIVES:
        return PRIMITIVES[annotation]
    origin = get_origin(annotation)
    if origin is Union or str(origin) == "types.UnionType":
        parts = [typescript_type(arg) for arg in get_args(annotation)]
        return " | ".join(dict.fromkeys(parts))
    if origin is list:
        (inner,) = get_args(annotation)
        return f"readonly {typescript_type(inner)}[]"
    # Kontrakt zagnieżdżony w kontrakcie — np. lista wydarzeń w odpowiedzi
    # kalendarza. Wskazujemy jego nazwę interfejsu; `asdict` w `to_dict`
    # rozwija zagnieżdżone dataklasy do słowników, więc kształt się zgadza.
    if isinstance(annotation, type) and issubclass(annotation, ApiPayload):
        if not annotation.typescript_name:
            raise TypeError(f"Kontrakt {annotation!r} nie ma nazwy interfejsu.")
        return annotation.typescript_name
    raise TypeError(f"Brak odwzorowania na TypeScript dla: {annotation!r}")


def render_interface(contract: type[ApiPayload]) -> str:
    """Buduje deklarację jednego interfejsu.

    Adnotacje są rozwiązywane przez `get_type_hints`, bo moduł kontraktów używa
    odroczonych adnotacji i `field.type` jest w nim zwykłym napisem.
    """
    doc = (contract.__doc__ or "").strip().splitlines()[0]
    hints = get_type_hints(contract)
    lines = [f"/** {doc} */", f"export interface {contract.typescript_name} {{"]
    for field in fields(contract):
        lines.append(f"  readonly {field.name}: {typescript_type(hints[field.name])};")
    lines.append("}")
    return "\n".join(lines)


def render_module() -> str:
    """Buduje całą treść pliku z interfejsami."""
    header = (
        "// PLIK GENEROWANY — nie edytować ręcznie.\n"
        "// Źródło: apps/core/api_contracts.py\n"
        "// Odtworzenie: python manage.py export_api_types\n"
    )
    body = "\n\n".join(render_interface(contract) for contract in CONTRACTS)
    return f"{header}\n{body}\n"


class Command(BaseCommand):
    """Zapisuje `frontend/src/types/api.ts` na podstawie kontraktów z Pythona."""

    help = "Generuje interfejsy TypeScript z kontraktów API."

    def add_arguments(self, parser: CommandParser) -> None:
        """`--output` pozwala zapisać wynik gdzie indziej.

        Potrzebne testom: bez tego sprawdzenie komendy nadpisywałoby plik
        w drzewie roboczym projektu i drugi test porównywałby plik z samym sobą.
        """
        parser.add_argument(
            "--output",
            default=str(OUTPUT_PATH),
            help="Ścieżka pliku wynikowego. Domyślnie frontend/src/types/api.ts.",
        )

    def handle(self, *args: object, **options: object) -> None:
        cel = Path(str(options["output"]))
        cel.parent.mkdir(parents=True, exist_ok=True)
        cel.write_text(render_module(), encoding="utf-8")
        names = ", ".join(contract.typescript_name for contract in CONTRACTS)
        self.stdout.write(self.style.SUCCESS(f"Zapisano {cel} ({names})"))
