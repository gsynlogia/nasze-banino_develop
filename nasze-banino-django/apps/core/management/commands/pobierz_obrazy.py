"""Przenosi obrazy spod adresów zewnętrznych na nasz serwer.

Rozkaz Szymona z 2026-08-04: „wszystkie obrazy, które są w ogóle w całym Django,
obojętnie czy to są linki zewnętrzne, czy coś innego, powinny być utrzymywane po stronie
Django, aby nie doprowadzić do sytuacji 404".

🔴 Dlaczego to jest problem, a nie kaprys. Obraz pod cudzym adresem znika bez ostrzeżenia:
wystarczy, że dostawca zmieni nazwę pliku, wprowadzi blokadę odsyłaczy albo zamknie
usługę — i portal pokazuje pustą ramkę w miejscu zdjęcia. Nikt tego nie zauważy, dopóki
ktoś nie wejdzie na starszy artykuł. Kopia u nas jest jedynym sposobem, żeby zdjęcie
przetrwało tak długo jak tekst.

Komenda znajduje pary pól sama: dla każdego pola plikowego szuka pola adresu o tej samej
nazwie z końcówką `_url` (`image` → `image_url`, `cover` → `cover_url`). Dzięki temu nowy
model z obrazem jest objęty bez dopisywania tu czegokolwiek.

Idempotentna: obiekt, który ma już plik, jest pomijany. Wolno ją uruchamiać wielokrotnie.

    manage.py pobierz_obrazy            # pobiera i zapisuje
    manage.py pobierz_obrazy --sprawdz  # tylko mówi, co by zrobiła
"""

from __future__ import annotations

import io
import ipaddress
import socket
import urllib.error
import urllib.request
from argparse import ArgumentParser
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand
from django.db import models
from PIL import Image

#: Ile czekamy na jeden obraz. Krócej niż domyślne, bo obrazów bywa kilkaset i jeden
#: milczący serwer nie może zatrzymać całości.
LIMIT_CZASU = 30

#: Górna granica wielkości pliku. Powyżej tego to nie jest zdjęcie do portalu, a my nie
#: chcemy zapełnić dysku jednym plikiem podanym w polu adresu.
MAKS_BAJTOW = 12 * 1024 * 1024

#: Schematy, które wolno pobierać. `file://` i `data:` są tu wykluczone świadomie:
#: adres w bazie bywa wpisywany z panelu, a `file:///etc/passwd` czytałby dysk serwera.
DOZWOLONE_SCHEMATY = frozenset({"http", "https"})

#: Nagłówek przedstawiający nas serwerowi. Część serwisów odrzuca zapytania bez niego.
NAGLOWKI = {"User-Agent": "NaszeBanino/1.0 (kopia lokalna obrazu)"}


def sprawdz_adres(adres: str) -> None:
    """Przepuszcza tylko publiczny adres http/https. Inaczej podnosi `ValueError`.

    🔴 Test penetracyjny stoi tu z powodu, nie na zapas. Pole adresu obrazu wypełnia się
    z panelu, a komenda chodzi **na serwerze** — czyli z wnętrza sieci, do której z zewnątrz
    nie ma wejścia. Bez tej kontroli `http://127.0.0.1:81/` albo adres usługi metadanych
    chmury dałby się pobrać i zapisać jako „zdjęcie". Sprawdzone: zwykłe sprawdzenie
    schematu tego nie łapało, bo `urllib` sam idzie za przekierowaniem, a przekierowania
    nikt nie oglądał.
    """
    czesci = urlsplit(adres)
    if czesci.scheme not in DOZWOLONE_SCHEMATY:
        raise ValueError(f"schemat {czesci.scheme or 'brak'} nie jest dozwolony")
    if not czesci.hostname:
        raise ValueError("adres bez nazwy serwera")
    try:
        # `getaddrinfo`, nie sama nazwa: nazwa może wskazywać na adres prywatny
        # („rebinding"), a my chcemy ocenić to, gdzie naprawdę pójdzie połączenie.
        wyniki = socket.getaddrinfo(czesci.hostname, czesci.port or None)
    except socket.gaierror as blad:
        raise ValueError(f"nie udało się rozwiązać nazwy ({blad})") from blad
    for rodzina, _, _, _, gniazdo in wyniki:
        if rodzina not in (socket.AF_INET, socket.AF_INET6):
            continue
        adres_ip = ipaddress.ip_address(gniazdo[0])
        if not adres_ip.is_global:
            raise ValueError(f"adres {adres_ip} jest lokalny albo prywatny")


class BezPrzekierowanNaLokalne(urllib.request.HTTPRedirectHandler):
    """Sprawdza **każdy** przeskok przekierowania, nie tylko pierwszy adres."""

    def redirect_request(  # noqa: PLR0913 — sygnatura narzucona przez urllib
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> urllib.request.Request | None:
        sprawdz_adres(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)  # type: ignore[arg-type]


@dataclass
class Para:
    """Pole z plikiem i towarzyszące mu pole z adresem zewnętrznym."""

    plik: str
    adres: str


def pary_obrazow(model: type[models.Model]) -> list[Para]:
    """Znajduje w modelu pary „pole pliku + pole adresu"."""
    nazwy = {pole.name for pole in model._meta.get_fields() if hasattr(pole, "attname")}
    return [
        Para(plik=pole.name, adres=f"{pole.name}_url")
        for pole in model._meta.get_fields()
        if isinstance(pole, models.FileField) and f"{pole.name}_url" in nazwy
    ]


def _sciagnij(adres: str) -> bytes:
    """Samo zapytanie sieciowe. Wydzielone, żeby testy nie musiały ruszać sieci."""
    zadanie = urllib.request.Request(adres, headers=NAGLOWKI)
    otwieracz = urllib.request.build_opener(BezPrzekierowanNaLokalne)
    with otwieracz.open(zadanie, timeout=LIMIT_CZASU) as odpowiedz:
        # Czytamy o bajt więcej niż wolno: gdy wyjdzie nadmiar, wiemy, że plik był
        # za duży, zamiast po cichu zapisać obcięty obraz.
        return bytes(odpowiedz.read(MAKS_BAJTOW + 1))


def pobierz(adres: str) -> bytes:
    """Ściąga obraz. Zwraca bajty albo podnosi `ValueError` z powodem po polsku."""
    sprawdz_adres(adres)
    try:
        dane = _sciagnij(adres)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as blad:
        raise ValueError(str(blad)) from blad
    if len(dane) > MAKS_BAJTOW:
        raise ValueError(f"plik większy niż {MAKS_BAJTOW // 1024 // 1024} MB")
    if not dane:
        raise ValueError("serwer zwrócił pustą odpowiedź")
    try:
        Image.open(io.BytesIO(dane)).verify()
    except Exception as blad:  # noqa: BLE001 — Pillow rzuca kilkoma różnymi wyjątkami
        raise ValueError(f"to nie jest obraz ({blad})") from blad
    return bytes(dane)


class Command(BaseCommand):
    help = "Pobiera obrazy z adresów zewnętrznych i zapisuje je w mediach portalu."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--sprawdz",
            action="store_true",
            help="Nic nie zapisuje — tylko wypisuje, co zostałoby pobrane.",
        )

    def handle(self, *args: object, **opcje: Any) -> None:
        tylko_sprawdz = bool(opcje["sprawdz"])
        pobrane = pominiete = bledy = 0

        for model in apps.get_models():
            for para in pary_obrazow(model):
                # Bierzemy tylko te obiekty, które mają adres i nie mają jeszcze pliku.
                # Obiekt z plikiem jest już bezpieczny — portal i tak woli plik.
                # `_base_manager`, nie `objects`: menedżer domyślny w części modeli
                # odsiewa treść nieopublikowaną, a obraz trzeba uratować także w szkicu.
                do_pobrania = (
                    model._base_manager.exclude(**{para.adres: ""})
                    .filter(**{para.plik: ""})
                    .order_by("pk")
                )
                for obiekt in do_pobrania.iterator():
                    adres = getattr(obiekt, para.adres)
                    etykieta = f"{model._meta.label}#{obiekt.pk} {para.plik}"
                    if tylko_sprawdz:
                        self.stdout.write(f"  pobrałabym: {etykieta} ← {adres}")
                        pominiete += 1
                        continue
                    try:
                        dane = pobierz(adres)
                    except ValueError as blad:
                        # Nieudane pobranie nie przerywa całości: jeden martwy adres nie
                        # może zablokować ratowania pozostałych obrazów.
                        self.stderr.write(f"  nie udało się: {etykieta} ← {adres} ({blad})")
                        bledy += 1
                        continue
                    self._zapisz(obiekt, para, dane, adres)
                    pobrane += 1
                    self.stdout.write(f"  pobrane: {etykieta}")

        podsumowanie = (
            f"Do pobrania: {pominiete}." if tylko_sprawdz
            else f"Pobrane: {pobrane}. Nieudane: {bledy}."
        )
        self.stdout.write(self.style.SUCCESS(podsumowanie))

    def _zapisz(self, obiekt: models.Model, para: Para, dane: bytes, adres: str) -> None:
        """Zapisuje plik w mediach i zostawia w obiekcie ślad, skąd pochodzi."""
        nazwa = urlsplit(adres).path.rsplit("/", 1)[-1] or "obraz.jpg"
        # `SimpleUploadedFile`, nie `ContentFile`: `WebPImageField` konwertuje na WebP
        # tylko to, co przyszło jako wgrany plik. Inaczej kopie zostałyby JPEG-ami
        # i byłyby jedynymi obrazami w portalu poza tą regułą.
        plik = SimpleUploadedFile(nazwa, dane, content_type="image/jpeg")
        # 🔴 Przypisanie do pola, a **nie** `pole.save(nazwa, plik)`. `FieldFile.save`
        # wrzuca bajty prosto do magazynu i omija `pre_save` pola, czyli całą konwersję
        # na WebP — kopie zostawały wtedy JPEG-ami z nazwą bez rozszerzenia (zmierzone
        # lokalnie 2026-08-04). Przypisanie przechodzi normalną drogą zapisu.
        setattr(obiekt, para.plik, plik)
        pola = [para.plik]
        # Adres źródła zapisujemy tam, gdzie model ma na to miejsce — to jest ta sama
        # informacja, którą portal pokazuje pod zdjęciem jako „Źródło".
        if hasattr(obiekt, "obraz_zrodlo") and not obiekt.obraz_zrodlo:
            obiekt.obraz_zrodlo = adres
            pola.append("obraz_zrodlo")
        obiekt.save(update_fields=pola)
