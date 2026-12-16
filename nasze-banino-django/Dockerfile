# Obraz portalu Nasze Banino na środowisko DEV (naszebanino.synlogia.dev).
#
# Dwa etapy: pierwszy buduje front (Tailwind + TypeScript), drugi składa aplikację.
# Dzięki temu w obrazie końcowym nie ma ani Node.js, ani `node_modules` — same
# gotowe pliki `portal.css` i `portal.js`.

FROM node:24-alpine AS front
WORKDIR /front
# Najpierw same manifesty — warstwa z zależnościami przeżywa zmianę kodu.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Tailwind czyta klasy wprost z szablonów (dyrektywy `@source` w portal.css),
# więc bez nich w obrazie zbudowany arkusz byłby prawie pusty.
COPY templates/ /templates/
COPY apps/ /apps/
RUN npm run build


FROM python:3.14-slim AS aplikacja

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.prod

WORKDIR /app

# Pillow potrzebuje bibliotek obrazu; reszta to standardowe zależności budowania.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libjpeg62-turbo zlib1g curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY manage.py ./
COPY config/ ./config/
COPY apps/ ./apps/
COPY templates/ ./templates/
# Testy zostają w obrazie świadomie — pozwalają sprawdzić wdrożenie na miejscu,
# tym samym zestawem, którym sprawdzamy je lokalnie.
COPY tests/ ./tests/
# Wygenerowany kontrakt typów. Bez niego test zgodności front↔backend nie ma czego
# porównać, a z nim sprawdza rzecz istotną: że typy w wysłanym bundlu odpowiadają
# kontraktom Pythona, które faktycznie stoją na serwerze.
COPY frontend/src/types/ ./frontend/src/types/
# Arkusz dostępności z tego samego powodu: trzy testy czytają go wprost i sprawdzają,
# czy każdy rozmiar tekstu użyty w szablonach ma przeliczenie, a każda podmiana koloru
# wartość zapasową. Bez tego pliku zestaw uruchomiony w kontenerze zgłaszał
# `FileNotFoundError` — czyli testy, które mają potwierdzać wdrożenie, same się
# nie wykonywały.
COPY frontend/src/dostepnosc.css ./frontend/src/dostepnosc.css
COPY static/ ./static/
# Zbudowany front z pierwszego etapu (`npm run build` zapisuje do ../static/dist).
COPY --from=front /static/dist/ ./static/dist/

# Katalogi na dane trzymane poza obrazem — podmontowane z hosta.
RUN mkdir -p /dane /app/media /app/staticfiles

COPY deploy/wejscie.sh /wejscie.sh
RUN chmod +x /wejscie.sh

EXPOSE 8000
ENTRYPOINT ["/wejscie.sh"]
