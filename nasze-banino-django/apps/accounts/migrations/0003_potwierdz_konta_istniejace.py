"""Konta założone przed wprowadzeniem potwierdzania adresu uznajemy za potwierdzone.

Bez tego kroku konta, które istniały wcześniej (administrator i klient z seedera),
straciłyby prawo do publikowania z dnia na dzień — mimo że nikt ich adresu nie
kwestionował. Potwierdzenie dotyczy od teraz **nowych** rejestracji.
"""

from __future__ import annotations

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def potwierdz_istniejace(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Ustawia `email_confirmed` na kontach, które już były w bazie."""
    User = apps.get_model("accounts", "User")
    User.objects.filter(email_confirmed=False).update(email_confirmed=True)


def cofnij(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Wycofanie nie odbiera potwierdzeń.

    Odebranie ich hurtem zablokowałoby konta, które w międzyczasie potwierdziły
    adres naprawdę — a tej informacji nie da się odtworzyć.
    """


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_emailconfirmation_user_email_confirmed_user_is_guest_and_more"),
    ]

    operations = [migrations.RunPython(potwierdz_istniejace, cofnij)]
