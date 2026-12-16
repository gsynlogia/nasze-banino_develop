"""Grafika do artykułu — generowana w fal.ai.

Rozkaz Szymona z 2026-08-04: „co do grafik będziesz je generował z fal i one mają być
tematyczne, czyli masz też dostęp do fal, w .env robisz dostępy i generujesz grafikę
tematyczną z tym związaną".

Opis grafiki podaje asystent razem z artykułem (`opis_grafiki`), a nie ten moduł: to on
wie, o czym jest tekst. Tutaj zostaje sama zamiana opisu na plik i wgranie go do
portalu, żeby zdjęcie żyło na naszym serwerze, a nie pod adresem u dostawcy, który za
kilka miesięcy przestanie odpowiadać.

Model domyślny to `flux/schnell` — najtańszy z rodziny FLUX i wystarczający do
ilustracji prasowej. Zmienia się go zmienną `ASYSTENT_FAL_MODEL`, bez zmian w kodzie.
"""

from __future__ import annotations

import io
import json
import logging
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageDraw, ImageFont

from apps.core.images import PODPIS_AI_W_OBRAZIE

from .konfiguracja import Konfiguracja

dziennik = logging.getLogger(__name__)

LIMIT_CZASU = 180

#: Wysokość paska z oznaczeniem, jako część wysokości obrazu. Pasek skaluje się razem
#: z grafiką, więc na miniaturze i na dużym zdjęciu napis zajmuje tyle samo miejsca.
UDZIAL_PASKA = 0.062

#: Najmniejszy sensowny pasek w pikselach — na małym obrazie udział procentowy dałby
#: napis nie do przeczytania, a nieczytelne oznaczenie nie jest oznaczeniem.
MIN_WYSOKOSC_PASKA = 22

#: Dopisek do każdego opisu. Trzyma grafiki w jednej stylistyce i trzyma je z dala od
#: rzeczy, których w ilustracji prasowej być nie może: twarzy konkretnych osób,
#: napisów (model i tak pisze je z błędami) oraz znaków firmowych.
STYL = (
    "documentary press photograph, natural daylight, realistic, no text, no watermark, "
    "no logos, no brand marks, plain unbranded clothing, no recognizable faces, "
    "editorial photography"
)


class BladGrafiki(RuntimeError):
    """Grafiki nie udało się wygenerować. Artykuł powstaje dalej, tylko bez zdjęcia."""


def _wyslij(adres: str, dane: dict[str, Any], klucz: str) -> dict[str, Any]:
    zadanie = urllib.request.Request(
        adres,
        data=json.dumps(dane).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Key {klucz}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(zadanie, timeout=LIMIT_CZASU) as odpowiedz:
            return json.loads(odpowiedz.read().decode("utf-8"))
    except urllib.error.HTTPError as blad:
        tresc = blad.read().decode("utf-8", errors="replace")[:300]
        raise BladGrafiki(f"fal.ai odpowiedział błędem {blad.code}: {tresc}") from blad
    except urllib.error.URLError as blad:
        raise BladGrafiki(f"Nie udało się połączyć z fal.ai: {blad.reason}") from blad


def _pobierz(adres: str) -> bytes:
    try:
        with urllib.request.urlopen(adres, timeout=LIMIT_CZASU) as odpowiedz:
            return bytes(odpowiedz.read())
    except (urllib.error.HTTPError, urllib.error.URLError) as blad:
        raise BladGrafiki(f"Nie udało się pobrać wygenerowanej grafiki: {blad}") from blad


def oznacz_jako_ai(surowe: bytes, *, podpis: str = PODPIS_AI_W_OBRAZIE) -> bytes:
    """Wypala w dolnym pasku obrazu informację, że powstał maszynowo.

    🔴 Dlaczego w pikselach, a nie tylko podpisem w HTML. Obowiązek z art. 50 ust. 4
    rozporządzenia (UE) 2024/1689 dotyczy ujawnienia treści wygenerowanej maszynowo.
    Podpis w szablonie spełnia go na naszej stronie — ale obraz z portalu wędruje dalej:
    do wyniku wyszukiwania grafiki, do zapowiedzi w komunikatorze, do cudzego wpisu po
    przeciągnięciu myszą. Oznaczenie w pliku jedzie z nim wszędzie, a podpis w HTML
    zostaje na stronie. Robimy oba, bo są tanie i odpowiadają na różne sytuacje.

    Napis stawiamy **na obrazie**, nie pod nim: dorysowany pasek zmieniałby kadr, a
    grafiki wchodzą w kafelki o ustalonych proporcjach.

    Gdy plik nie jest obrazem, zwracamy go bez zmian — o tym, że coś nie jest obrazem,
    ma powiedzieć warstwa zapisu, a nie ta funkcja.
    """
    try:
        obraz = Image.open(io.BytesIO(surowe))
        obraz.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        return surowe

    obraz = obraz.convert("RGB")
    szerokosc, wysokosc = obraz.size
    pasek = max(MIN_WYSOKOSC_PASKA, int(wysokosc * UDZIAL_PASKA))
    margines = max(4, pasek // 4)

    rysownik = ImageDraw.Draw(obraz)
    # 🔴 Pasek jest **kryty**, nie półprzezroczysty. Pierwsza wersja przepuszczała 35%
    # obrazu i wyglądała lepiej, ale miała dwie wady: napis tracił kontrast na jasnym
    # zdjęciu, a powtórne oznaczenie tego samego pliku prześwitywało przez nowe (widziane
    # 2026-08-04 — na obrazie stały dwa napisy jeden na drugim). Oznaczenie wymagane
    # przepisem musi być czytelne w każdym przypadku, więc wygląd ustępuje jednoznaczności.
    rysownik.rectangle(
        [(0, wysokosc - pasek), (szerokosc, wysokosc)], fill=(17, 17, 17)
    )
    # Czcionka wbudowana w Pillow — bez pliku z systemu. Zaszyta ścieżka do kroju
    # działałaby na macOS i padała w kontenerze; tu wygląd ustępuje pewności.
    kroj = ImageFont.load_default(size=max(11, int(pasek * 0.55)))
    rysownik.text(
        (margines, wysokosc - pasek + pasek // 2),
        podpis,
        font=kroj,
        fill=(255, 255, 255),
        anchor="lm",
    )

    bufor = io.BytesIO()
    obraz.save(bufor, format="JPEG", quality=90)
    return bufor.getvalue()


def wygeneruj(
    *,
    opis: str,
    konfiguracja: Konfiguracja,
    nazwa_pliku: str,
    wyslij: Any = _wyslij,
    pobierz: Any = _pobierz,
) -> SimpleUploadedFile:
    """Zwraca plik grafiki gotowy do przypisania do pola zdjęcia artykułu.

    Plik wychodzi jako `SimpleUploadedFile`, a nie `ContentFile`, i to nie jest szczegół:
    `WebPImageField` zamienia na WebP tylko to, co przyszło jako wgrany plik. Przy
    `ContentFile` grafika asystenta zostawała jedynym obrazem w portalu, który nie
    przechodził przez tę konwersję.
    """
    if not konfiguracja.gotowy_do_grafiki:
        raise BladGrafiki("Brak ASYSTENT_FAL_KLUCZ w pliku .env — grafiki nie będzie.")
    if not opis.strip():
        raise BladGrafiki("Asystent nie podał opisu grafiki.")

    odpowiedz = wyslij(
        f"https://fal.run/{konfiguracja.model_obrazu}",
        {
            "prompt": f"{opis.strip()}. {STYL}",
            "image_size": "landscape_16_9",
            "num_images": 1,
        },
        konfiguracja.klucz_fal,
    )
    obrazy = odpowiedz.get("images") or []
    if not obrazy or not obrazy[0].get("url"):
        raise BladGrafiki("fal.ai nie zwrócił grafiki.")
    oznaczone = oznacz_jako_ai(pobierz(obrazy[0]["url"]))
    return SimpleUploadedFile(nazwa_pliku, oznaczone, content_type="image/jpeg")


#: Adres salda w fal.ai. Sprawdzone na żywo 2026-08-05: zwraca samą liczbę w dolarach.
BALANCE_URL = "https://rest.alpha.fal.ai/billing/user_balance"


def read_balance(konfiguracja: Konfiguracja, *, otworz: Any = urllib.request.urlopen) -> Decimal | None:
    """Ile pieniędzy zostało na koncie fal.ai. `None`, gdy nie udało się sprawdzić.

    🔴 Po co: koszt jednego przebiegu liczymy jako **różnicę salda** przed i po pracy,
    a nie z tabeli cen. Tabela cen w kodzie starzeje się w ciszy — dostawca zmienia stawkę,
    a panel dalej pokazuje starą liczbę i nikt tego nie zauważy. Różnica salda jest tym,
    co naprawdę zostało pobrane.

    `None` zamiast wyjątku, bo brak salda nie może przewrócić zamówienia artykułu.
    """
    if not konfiguracja.gotowy_do_grafiki:
        return None
    zadanie = urllib.request.Request(
        BALANCE_URL, headers={"Authorization": f"Key {konfiguracja.klucz_fal}"}
    )
    try:
        with otworz(zadanie, timeout=LIMIT_CZASU) as odpowiedz:
            surowe = odpowiedz.read().decode("utf-8").strip()
        return Decimal(surowe)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, InvalidOperation, ValueError):
        # Awaria sprawdzenia salda jest nieszkodliwa: panel napisze wtedy „nie sprawdzono".
        dziennik.warning("Nie udało się odczytać salda fal.ai", exc_info=True)
        return None


def bez_paska_oznaczenia(surowe: bytes) -> bytes:
    """Zwraca obraz **bez** dolnego paska z oznaczeniem AI — do oceny przez model.

    🔴 Kolejność ma tu znaczenie i pierwsza wersja miała ją odwrotnie. Ocena szła na
    obrazie, w którym już wypaliliśmy napis „Ilustracja wygenerowana przez AI" — i model
    słusznie zgłaszał go jako „ślad generowania". Zmierzone na DEV 2026-08-05: pierwszy
    prawdziwy przebieg odrzucił własną grafikę z tego właśnie powodu, czyli **każda**
    grafika byłaby do wymiany i ocena straciłaby sens.

    Wycinamy pasek zamiast prosić model, żeby go zignorował: wysokość paska znamy dokładnie
    (`UDZIAL_PASKA`), a poleganie na tym, że model posłucha, byłoby zgadywaniem.

    Gdy plik nie jest obrazem, zwracamy go bez zmian — ocena i tak wtedy nic nie wniesie.
    """
    try:
        obraz = Image.open(io.BytesIO(surowe))
        obraz.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        return surowe

    obraz = obraz.convert("RGB")
    szerokosc, wysokosc = obraz.size
    pasek = max(MIN_WYSOKOSC_PASKA, int(wysokosc * UDZIAL_PASKA))
    if pasek >= wysokosc:
        return surowe
    bufor = io.BytesIO()
    obraz.crop((0, 0, szerokosc, wysokosc - pasek)).save(bufor, format="JPEG", quality=90)
    return bufor.getvalue()
