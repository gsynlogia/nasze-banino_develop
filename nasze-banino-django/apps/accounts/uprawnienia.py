"""Dekoratory uprawnień panelu — jedno miejsce, w którym rozstrzyga się „kto może".

Rozkaz Szymona z 2026-08-04: „masz przygotować te ACL tak, aby były obsługiwane
za pomocą dekoratorów w Pythonie". Django ma `permission_required`, ale ono zna
uprawnienia do modeli, a nie **poziomy** kont panelu — a tu chodzi o to, że super
administrator może więcej niż administrator, choć obaj mają dostęp do tych samych
ekranów.

Dekoratory obowiązują na widokach i na własnych ekranach panelu. Sam `ModelAdmin` pyta
o to samo przez `has_delete_permission` i `has_add_permission`, które wołają te same
funkcje sprawdzające — logika jest jedna, wywoływana z dwóch stron.

Odmowa daje **403, nie przekierowanie**. Konto, które jest zalogowane i nie ma
uprawnień, nie ma po co wracać na stronę logowania; przekierowanie w takim miejscu
tylko zaciera powód odmowy.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse

from apps.accounts.models import RolaPanelu, poziom

Widok = TypeVar("Widok", bound=Callable[..., HttpResponse])


def czy_ma_poziom(uzytkownik: Any, rola: str) -> bool:
    """Czy konto ma poziom co najmniej taki, jak podany.

    „Co najmniej" liczy się w górę skali: super administrator spełnia wymóg poziomu
    administratora, ale nie odwrotnie.
    """
    if uzytkownik is None or not getattr(uzytkownik, "is_authenticated", False):
        return False
    if not getattr(uzytkownik, "is_portal_staff", False):
        return False
    return uzytkownik.poziom_panelu <= poziom(rola)


def wymaga_poziomu(rola: str) -> Callable[[Widok], Widok]:
    """Wpuszcza tylko konta panelu o poziomie co najmniej `rola`."""

    def dekorator(widok: Widok) -> Widok:
        @wraps(widok)
        def opakowany(request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
            if not czy_ma_poziom(request.user, rola):
                raise PermissionDenied("Brak uprawnień do tej części panelu.")
            return widok(request, *args, **kwargs)

        return opakowany  # type: ignore[return-value]

    return dekorator


#: Skróty na dwa poziomy, których używamy dziś. Czytelniejsze w miejscu wywołania
#: niż `wymaga_poziomu(RolaPanelu.ADMIN)` i trudniej pomylić literówką.
wymaga_super_administratora = wymaga_poziomu(RolaPanelu.SUPER_ADMIN)
wymaga_administratora = wymaga_poziomu(RolaPanelu.ADMIN)
