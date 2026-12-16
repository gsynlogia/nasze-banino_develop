"""Nadaje istniejącym superużytkownikom poziom super administratora.

Pole `rola_panelu` weszło z wartością domyślną „administrator", więc konto, które
zakładało portal (`admin.banino`), zostałoby zwykłym administratorem — a to ono ma
zakładać i usuwać wszystkie pozostałe. Rozkaz Szymona z 2026-08-04: admin.banino
jest super administratorem i jedynym kontem, którego nie można usunąć.

Kryterium jest jednoznaczne i nie zgaduje po nazwie: konto administracyjne z prawem
superużytkownika Django to konto, które w tym portalu zakłada wszystko inne.

Wstecz obniżamy poziom do administratora — pole ma wtedy wartość domyślną i nic nie
przestaje działać.
"""

from __future__ import annotations

from django.db import migrations


def nadaj(apps, schema_editor) -> None:
    User = apps.get_model("accounts", "User")
    User.objects.filter(account_type="staff", is_superuser=True).update(
        rola_panelu="super_admin"
    )


def odbierz(apps, schema_editor) -> None:
    User = apps.get_model("accounts", "User")
    User.objects.filter(rola_panelu="super_admin").update(rola_panelu="admin")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0005_rola_panelu")]

    operations = [migrations.RunPython(nadaj, odbierz)]
