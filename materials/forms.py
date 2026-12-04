"""Form for uploading a new study material (US-04)."""

from django import forms

from catalog.models import (
    MAX_SEMESTER,
    MIN_SEMESTER,
    Discipline,
    EducationalProgram,
    MaterialType,
)

SEMESTER_CHOICES = [("", "Выберите семестр")] + [
    (number, str(number))
    for number in range(MIN_SEMESTER, MAX_SEMESTER + 1)
]


class MaterialUploadForm(forms.Form):
    """Collect the data needed to send a material to moderation."""

    title = forms.CharField(
        label="Название",
        max_length=255,
    )
    description = forms.CharField(
        label="Описание",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
    )
    material_type = forms.ModelChoiceField(
        label="Тип материала",
        queryset=MaterialType.objects.all(),
        empty_label="Выберите тип",
    )
    program = forms.ModelChoiceField(
        label="Программа",
        queryset=EducationalProgram.objects.all(),
        empty_label="Выберите программу",
    )
    semester = forms.TypedChoiceField(
        label="Семестр",
        choices=SEMESTER_CHOICES,
        coerce=int,
    )
    discipline = forms.ModelChoiceField(
        label="Дисциплина",
        queryset=Discipline.objects.all(),
        empty_label="Выберите дисциплину",
    )
    file = forms.FileField(
        label="Файл",
    )
