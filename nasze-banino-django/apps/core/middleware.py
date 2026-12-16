"""Middleware wystawiające stan funkcjonalności na obiekcie żądania."""

from __future__ import annotations

from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from .services import feature_map


class FeatureFlagMiddleware:
    """Dokłada do żądania mapę włączonych funkcjonalności.

    Dzięki temu widoki i szablony pytają o flagi bez ponownego odpytywania bazy,
    a dekoratory kontroli dostępu mają jedno źródło prawdy w obrębie żądania.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request.features = feature_map()
        return self.get_response(request)


class SecurityHeadersMiddleware:
    """Dokłada politykę bezpieczeństwa treści (CSP).

    Django ustawia `X-Frame-Options`, `nosniff` i `Referrer-Policy`, ale nie CSP.
    Autoescaping szablonów już blokuje wstrzyknięcie skryptu — CSP jest drugą
    warstwą na wypadek, gdyby pierwsza zawiodła.

    Polityka dopuszcza style i czcionki Google (szablon ich używa) oraz obrazy
    z zewnętrznych adresów (zdjęcia przeniesione z szablonu). Skrypty pochodzą
    z własnego serwera i — jako jedyny wyjątek — z `challenges.cloudflare.com`,
    bo tam mieszka captcha Turnstile.

    Jedno ustępstwo jest opisane osobno przy `UNSAFE_EVAL` niżej: bez niego Alpine
    nie działa i portal jest nieklikalny. Warto przeczytać ten komentarz przed
    jakąkolwiek zmianą tej polityki.
    """

    #: Cloudflare Turnstile działa jako skrypt z domeny `challenges.cloudflare.com`
    #: i rysuje wyzwanie w ramce z tej samej domeny. Bez tych dwóch wyjątków captcha
    #: nie ma jak się uruchomić — jest to jedyny obcy skrypt dopuszczony w portalu.
    TURNSTILE_ORIGIN = "https://challenges.cloudflare.com"

    #: 🔴 `unsafe-eval` jest tu z konieczności i po bolesnej lekcji.
    #:
    #: Alpine.js w wydaniu standardowym oblicza wyrażenia z atrybutów (`x-show="otwarte"`,
    #: `@click="tryb = 'gosc'"`, `:class="… ? … : …"`) budując z nich funkcje przez
    #: `new Function()`. Bez `unsafe-eval` **każde** takie wyrażenie kończy się
    #: `EvalError`, a to znaczy: całkowicie martwe menu mobilne, zakładki, suwak ceny,
    #: kreator ogłoszenia i okno zgody na ciasteczka, które nie chce się zamknąć
    #: i zasłania stronę. Dokładnie to działo się na środowisku DEV 2026-08-01 —
    #: HTML wyglądał poprawnie, a portal był nieklikalny.
    #:
    #: Co to kosztuje: `unsafe-eval` pozwala **naszym własnym** skryptom zamieniać
    #: łańcuch znaków na kod. NIE pozwala dołożyć skryptu z obcego adresu ani wstawić
    #: `<script>` do strony — tego dalej pilnuje `script-src 'self'` bez `unsafe-inline`,
    #: a przed wstrzyknięciem treści broni autoescaping szablonów Django.
    #:
    #: Alternatywa, świadomie odrzucona: wydanie `@alpinejs/csp` obywa się bez `eval`,
    #: ale dopuszcza wyłącznie odwołania do właściwości i metod komponentu. W portalu
    #: jest 161 wyrażeń Alpine, z czego 111 złożonych (warunki, przypisania, ternary),
    #: więc przejście na nie oznacza przepisanie dwunastu szablonów i ryzyko rozjazdu
    #: z wyglądem 1:1, który jest sprawdzany skryptami z `tools/`. Do rozważenia
    #: osobno, na spokojnie — nie przy naprawie zepsutego portalu.
    UNSAFE_EVAL = "'unsafe-eval'"

    POLICY = "; ".join(
        (
            "default-src 'self'",
            f"script-src 'self' {UNSAFE_EVAL} {TURNSTILE_ORIGIN}",
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
            "font-src 'self' https://fonts.gstatic.com",
            "img-src 'self' data: https:",
            "connect-src 'self'",
            f"frame-src {TURNSTILE_ORIGIN}",
            "frame-ancestors 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "object-src 'none'",
        )
    )

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", self.POLICY)
        return response
