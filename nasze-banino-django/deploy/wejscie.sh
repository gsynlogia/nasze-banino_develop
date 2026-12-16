#!/bin/sh
# Start kontenera portalu. Kolejność ma znaczenie i nie jest przypadkowa:
# migracje muszą przejść przed pierwszym żądaniem, a pliki statyczne przed
# uruchomieniem serwera — inaczej pierwszy gość dostałby stronę bez stylów.
#
# Skrypt jest odporny na powtórne uruchomienie: migracje i seeder są idempotentne.
set -e

echo "[wejscie] migracje bazy"
python manage.py migrate --noinput

# Bufor siedzi w bazie, bo pod kilkoma robotnikami gunicorna pamięć procesu nie
# jest wspólna. Tabela bufora nie powstaje z migracji — trzeba ją założyć osobno.
# Bez tego kroku każda strona kończy się błędem „no such table: portal_cache".
echo "[wejscie] tabela bufora"
python manage.py createcachetable

echo "[wejscie] pliki statyczne"
python manage.py collectstatic --noinput --clear >/dev/null

if [ "${SEED_PORTAL:-0}" = "1" ]; then
    echo "[wejscie] dane startowe"
    python manage.py seed_portal --admin-password "${ADMIN_PASSWORD:-}"
fi

echo "[wejscie] gunicorn na 0.0.0.0:8000"
exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-3}" \
    --timeout 60 \
    --access-logfile - \
    --error-logfile -
