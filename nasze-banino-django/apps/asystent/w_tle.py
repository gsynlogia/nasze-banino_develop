"""Uruchamianie asystenta **w tle**, poza obsługą żądania.

🔴 Nie jest to ozdoba. Research plus pisanie plus grafiki dla dwóch artykułów trwa
kilkadziesiąt sekund do dwóch minut, a serwer aplikacji ma na odpowiedź limit
trzydziestu sekund. Na DEV skończyło się to zabiciem procesu roboczego gunicorna
i błędem 500 na ekranie (zmierzone 2026-08-04, w logu `handle_abort` i „Worker exiting").

Podnoszenie limitu byłoby złym wyjściem: jedno zamówienie trzymałoby proces roboczy
przez dwie minuty, a portal ma ich kilka na cały ruch. Dlatego zamówienie wraca
natychmiast, a praca idzie osobnym wątkiem i dopisuje wynik do dziennika.

Dlaczego wątek, a nie kolejka zadań: asystent jest narzędziem redakcji uruchamianym
kilka razy dziennie z panelu. Kolejka (Celery, RQ) to osobny proces, osobny nadzór
i osobna rzecz do utrzymania — nieproporcjonalna do jednego przycisku. Gdy zamówień
będzie więcej niż kilka na godzinę, wymiana tego modułu na kolejkę nie ruszy niczego
poza nim: reszta kodu widzi tylko `zlec_w_tle`.

Połączenie z bazą: wątek dostaje własne. Zamykamy je na końcu, bo Django zamyka
połączenia po żądaniu, a nasz wątek żyje dłużej i jego połączenie zostałoby otwarte.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from django.db import connection
from django.utils import timezone

from .konfiguracja import odczytaj
from .models import StanZadania, ZadanieAsystenta
from .usluga import wykonaj, zapisz_zamowienie

dziennik = logging.getLogger(__name__)


def _pracuj(zadanie_id: int, dzial: str, ile: int, autor: str) -> None:
    """Cała praca asystenta w osobnym wątku. Wyjątków nie wypuszcza."""
    try:
        zadanie = ZadanieAsystenta.objects.get(pk=zadanie_id)
        wykonaj(
            dzial=dzial,
            ile=ile,
            autor=autor,
            konfiguracja=odczytaj(),
            zadanie=zadanie,
        )
    except Exception as blad:  # noqa: BLE001 — wątek nie ma komu podać wyjątku
        # Zamówienie musi zostać zamknięte także wtedy, gdy poszło nie tak. Wpis
        # w stanie „w toku" na zawsze byłby gorszy od jasnego „błąd" z komunikatem.
        dziennik.exception("Asystent nie dokończył zamówienia %s", zadanie_id)
        # 🔴 `zakonczone_at` musi tu być wpisane wprost: `update()` nie przechodzi przez
        # `save()`, więc model sam go nie ustawi. Bez tego zamówienie zostaje w toku
        # z punktu widzenia blokady i drugie nigdy nie wystartuje.
        ZadanieAsystenta.objects.filter(pk=zadanie_id).update(
            stan=StanZadania.BLAD,
            komunikat=str(blad)[:2000],
            zakonczone_at=timezone.now(),
        )
    finally:
        connection.close()


def zlec_w_tle(*, dzial: str, ile: int, autor: str, zlecil: Any) -> ZadanieAsystenta:
    """Zapisuje zamówienie i uruchamia pracę w tle. Wraca natychmiast."""
    zadanie = zapisz_zamowienie(dzial=dzial, ile=ile, autor=autor, zlecil=zlecil)
    watek = threading.Thread(
        target=_pracuj,
        args=(zadanie.pk, dzial, ile, autor),
        name=f"asystent-{zadanie.pk}",
        # Wątek nieblokujący zamknięcia procesu: przy restarcie kontenera zamówienie
        # zostanie w stanie „w toku" i widać, że trzeba je powtórzyć. Lepsze niż
        # trzymanie wdrożenia przez dwie minuty.
        daemon=True,
    )
    watek.start()
    return zadanie
