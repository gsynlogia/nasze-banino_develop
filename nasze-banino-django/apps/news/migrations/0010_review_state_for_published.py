"""Artykuły już opublikowane mają decyzję „zaakceptowany", nie „oczekuje".

Bez tego wszystkie istniejące teksty wyglądałyby jak czekające na przeczytanie, a kolejka
w panelu pokazywałaby setki pozycji, których nikt nie zamawiał. Domyślną wartością pola
jest „oczekuje" i to jest poprawne **dla nowych** wpisów — starych trzeba dotknąć raz.

Idempotentna i odwracalna: w drugą stronę zdejmuje decyzję z tych samych rekordów.
"""

from django.db import migrations


def mark_published_as_accepted(apps, schema_editor):
    Article = apps.get_model("news", "Article")
    Article.objects.filter(is_published=True).update(review_state="zaakceptowany")


def clear_decisions(apps, schema_editor):
    Article = apps.get_model("news", "Article")
    Article.objects.filter(review_state="zaakceptowany").update(review_state="oczekuje")


class Migration(migrations.Migration):
    dependencies = [("news", "0009_article_review_note_article_review_state_and_more")]

    operations = [migrations.RunPython(mark_published_as_accepted, clear_decisions)]
