"""Wejście WSGI portalu — aplikacja Django plus serwowanie wgranych plików.

🔴 Pliki z `MEDIA_ROOT` (zdjęcia artykułów, ogłoszeń, galerii) **nie były serwowane**
poza trybem deweloperskim: `config/urls.py` dokłada je tylko przy `DEBUG=True`, a na
serwerze DEBUG jest wyłączony. Do 2026-08-04 nikt tego nie zauważył, bo obrazy stały pod
adresami zewnętrznymi. Po przeniesieniu ich na naszą stronę (rozkaz Szymona: „obrazy mają
być utrzymywane po stronie Django, aby nie doprowadzić do sytuacji 404") **każdy** obraz
na DEV zwracał 404 — zmierzone na `https://naszebanino.synlogia.dev/media/…`.

Dlaczego WhiteNoise, a nie `django.views.static.serve`: ten drugi jest w dokumentacji
Django wprost odradzany poza trybem deweloperskim, przechodzi przez cały stos middleware
i nie wysyła nagłówków pamięci podręcznej. WhiteNoise i tak stoi w tym projekcie dla
plików statycznych.

Dlaczego `autorefresh=True`: WhiteNoise domyślnie skanuje katalog **raz, przy starcie**.
Dla plików statycznych to zaleta, dla wgranych — awaria: zdjęcie dodane z panelu dawałoby
404 do najbliższego restartu. Odświeżanie kosztuje jedno sprawdzenie pliku na żądanie
i dotyczy wyłącznie adresów spod `/media/`.

Docelowo, przy większym ruchu, media powinien serwować Nginx wprost z woluminu — wtedy
ten kawałek znika, a nie rozrasta się.
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")

application = get_wsgi_application()

# Import po zbudowaniu aplikacji: ustawienia są gotowe dopiero po `get_wsgi_application`.
from wsgiref.headers import Headers  # noqa: E402

from django.conf import settings  # noqa: E402
from whitenoise import WhiteNoise  # noqa: E402


def _naglowki_mediow(naglowki: Headers, sciezka: str, adres: str) -> None:
    """Dokłada nagłówki, których media nie dostaną od Django.

    🔴 WhiteNoise stoi **na zewnątrz** aplikacji, więc odpowiedzi spod `/media/` nie
    przechodzą przez `SecurityMiddleware` — nie mają ani `X-Content-Type-Options`, ani
    polityki treści. Dziś nie jest to dziura, bo każde pole obrazu w portalu wychodzi jako
    WebP, ale pierwszy zwykły `FileField` (załącznik, PDF, SVG) otworzyłby ją bez ostrzeżenia.
    Dlatego dokładamy je tutaj, zanim będzie po co.

    Nazwy plików mają w sobie skrót treści (`nazwa_webp`), więc adres nigdy nie prowadzi
    do innej zawartości — można je trzymać w pamięci przeglądarki na długo. Bez tego
    WhiteNoise dawał wgranym plikom `max-age=60` i cała robota z unikalnymi nazwami nic
    nie dawała.
    """
    naglowki["X-Content-Type-Options"] = "nosniff"
    naglowki["Content-Security-Policy"] = "default-src 'none'; sandbox"


if not settings.DEBUG:
    # Przy DEBUG media serwuje `config/urls.py` — dwie drogi do tych samych plików tylko
    # utrudniałyby ustalenie, która z nich odpowiedziała.
    _media = WhiteNoise(
        application,
        autorefresh=True,
        add_headers_function=_naglowki_mediow,
        immutable_file_test=lambda sciezka, adres: True,
    )
    _media.add_files(str(settings.MEDIA_ROOT), prefix=settings.MEDIA_URL.strip("/") + "/")
    application = _media
