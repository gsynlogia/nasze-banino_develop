"""Zgoda na pliki cookie — odczyt i zapis.

Zgoda siedzi w **ciasteczku**, nie w pamięci przeglądarki, z jednego powodu: to
serwer decyduje, czy wolno mu dołożyć do strony skrypt analityczny. Gdyby zgoda
leżała tylko w `localStorage`, serwer wysyłałby skrypt zawsze, a front usuwałby go
po fakcie — czyli zgoda byłaby pozorna.

Wersja zgody jest zapisywana razem z wyborem. Dołożenie nowej kategorii ciasteczek
podnosi wersję, więc pytamy ponownie zamiast domyślać się, że stara zgoda obejmuje
coś, czego wtedy nie było.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from django.http import HttpRequest, HttpResponse

#: Nazwa ciasteczka z zapisanym wyborem.
COOKIE_NAME = "zgoda_cookies"

#: Wersja zgody. Podnieś po dodaniu lub zmianie znaczenia kategorii.
CONSENT_VERSION = 1

#: Rok — tyle trzyma się zgoda, zgodnie z powszechną praktyką.
COOKIE_MAX_AGE = 365 * 24 * 60 * 60


@dataclass(frozen=True, slots=True)
class ConsentState:
    """Zapisany wybór użytkownika."""

    decided: bool
    accepted: frozenset[str]
    version: int = CONSENT_VERSION

    @property
    def needs_asking(self) -> bool:
        """Czy trzeba pokazać pasek zgody."""
        return not self.decided or self.version != CONSENT_VERSION


#: Brak decyzji — stan wyjściowy każdego nowego gościa.
UNDECIDED = ConsentState(decided=False, accepted=frozenset())


def read_consent(request: HttpRequest) -> ConsentState:
    """Odczytuje zgodę z ciasteczka.

    Zepsute ciasteczko traktujemy jak brak decyzji.

    Uwaga na to, czego ta funkcja **nie** robi: nie zna listy kategorii, więc nie
    odsiewa nazw, których portal nie używa — dopisany ręcznie klucz wejdzie do
    zbioru i po prostu nikt o niego nie zapyta. Odsiewaniem zajmuje się zapis
    (`CookieConsentView._accepted_from`), który bierze klucze z bazy.
    """
    raw = request.COOKIES.get(COOKIE_NAME, "")
    if not raw:
        return UNDECIDED
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return UNDECIDED
    if not isinstance(data, dict):
        return UNDECIDED
    accepted = data.get("zgody")
    version = data.get("wersja")
    if not isinstance(accepted, list) or not isinstance(version, int):
        return UNDECIDED
    return ConsentState(
        decided=True,
        accepted=frozenset(str(key) for key in accepted),
        version=version,
    )


def store_consent(response: HttpResponse, accepted: set[str], *, secure: bool) -> None:
    """Zapisuje wybór w ciasteczku.

    `httponly=True`, bo o zgodę pyta i zgodę czyta **serwer** — on renderuje pasek
    i on decydowałby o dołożeniu skryptu opcjonalnego. Żaden kod w przeglądarce nie
    ma dziś powodu tego czytać, a otwieranie dostępu „na przyszłość" tylko
    powiększyłoby powierzchnię ataku.

    `SameSite=Lax` powstrzymuje wysyłanie ciasteczka przy żądaniach z obcych stron.
    """
    payload = json.dumps(
        {"wersja": CONSENT_VERSION, "zgody": sorted(accepted)}, ensure_ascii=False
    )
    response.set_cookie(
        COOKIE_NAME,
        payload,
        max_age=COOKIE_MAX_AGE,
        secure=secure,
        httponly=True,
        samesite="Lax",
    )
