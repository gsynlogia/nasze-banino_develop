"""Zatwierdzanie ogłoszeń w panelu (rozkaz Szymona z 2026-08-02).

Kolejność operacji jest istotna i dlatego migracja jest pisana ręcznie:

1. dokładamy pola zatwierdzania,
2. **przepisujemy** dotychczasowe powody odrzucenia do `moderation_reason`
   i oznaczamy istniejące ogłoszenia jako zaakceptowane,
3. dopiero wtedy usuwamy stare pole `rejection_reason`.

Gdyby usunięcie było pierwsze (tak wygenerował je Django), dotychczasowe powody
odrzucenia przepadłyby bez śladu. Domyślną wartością nowego pola jest „nowe", więc bez
kroku drugiego wszystkie już opublikowane ogłoszenia zniknęłyby z portalu — one były
wystawione za wiedzą redakcji, więc ich stan to „zaakceptowane".
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def przepisz_stan(apps, schema_editor):
    Listing = apps.get_model("listings", "Listing")
    Listing.objects.filter(status="rejected").update(moderation_status="odrzucone")
    Listing.objects.exclude(status="rejected").update(moderation_status="zaakceptowane")
    for ogloszenie in Listing.objects.exclude(rejection_reason="").only(
        "pk", "rejection_reason"
    ):
        Listing.objects.filter(pk=ogloszenie.pk).update(
            moderation_reason=ogloszenie.rejection_reason
        )


def wroc_do_starego_pola(apps, schema_editor):
    Listing = apps.get_model("listings", "Listing")
    for ogloszenie in Listing.objects.exclude(moderation_reason="").only(
        "pk", "moderation_reason"
    ):
        Listing.objects.filter(pk=ogloszenie.pk).update(
            rejection_reason=ogloszenie.moderation_reason
        )


class Migration(migrations.Migration):
    dependencies = [
        ("listings", "0005_punkt_na_mapie"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="listing",
            name="moderation_decided_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="data decyzji"),
        ),
        migrations.AddField(
            model_name="listing",
            name="moderation_decided_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
                verbose_name="decyzję podjął",
            ),
        ),
        migrations.AddField(
            model_name="listing",
            name="moderation_reason",
            field=models.TextField(
                blank=True,
                help_text=(
                    "Zapisujemy, żeby wiadomo było, czemu odrzucone. Przy ogłoszeniu "
                    "treść widzi też jego autor w swoim panelu — warto pisać tak, żeby "
                    "wiedział, co poprawić."
                ),
                verbose_name="powód odrzucenia",
            ),
        ),
        migrations.AddField(
            model_name="listing",
            name="moderation_status",
            field=models.CharField(
                choices=[
                    ("nowe", "Nowe — czeka na decyzję"),
                    ("zaakceptowane", "Zaakceptowane"),
                    ("odrzucone", "Odrzucone"),
                ],
                db_index=True,
                default="nowe",
                max_length=16,
                verbose_name="stan zatwierdzenia",
            ),
        ),
        migrations.RunPython(przepisz_stan, wroc_do_starego_pola),
        migrations.RemoveField(model_name="listing", name="rejection_reason"),
    ]
