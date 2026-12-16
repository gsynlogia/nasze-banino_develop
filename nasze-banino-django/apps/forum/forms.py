"""Formularze forum. Walidacja po stronie serwera, nie tylko w przeglądarce."""

from __future__ import annotations

from django import forms

from apps.core.forms import StyledFormMixin

from .models import Reply, Thread


class ThreadForm(StyledFormMixin, forms.ModelForm):
    """Nowy wątek. Autor i podpis ustawiane w widoku, nigdy z danych z formularza."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.style_fields()

    class Meta:
        model = Thread
        fields = ("category", "title", "content")
        labels = {"category": "Kategoria", "title": "Tytuł wątku", "content": "Treść"}

    def clean_title(self) -> str:
        title = self.cleaned_data["title"].strip()
        if len(title) < 8:
            raise forms.ValidationError("Tytuł musi mieć co najmniej 8 znaków.")
        return title

    def clean_content(self) -> str:
        content = self.cleaned_data["content"].strip()
        if len(content) < 20:
            raise forms.ValidationError("Treść musi mieć co najmniej 20 znaków.")
        return content


class ReplyForm(StyledFormMixin, forms.ModelForm):
    """Odpowiedź w wątku."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.style_fields()

    class Meta:
        model = Reply
        fields = ("content",)
        labels = {"content": "Twoja odpowiedź"}

    def clean_content(self) -> str:
        content = self.cleaned_data["content"].strip()
        if not content:
            raise forms.ValidationError("Odpowiedź nie może być pusta.")
        return content
