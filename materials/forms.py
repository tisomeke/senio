"""Form for uploading a new study material (US-04)."""

from django import forms

from catalog.models import (
    MAX_SEMESTER,
    MIN_SEMESTER,
    CurriculumEntry,
    Discipline,
    EducationalProgram,
    MaterialType,
)
from catalog.templatetags.catalog_labels import catalog_label

from .models import Material, Report
from .validation import (
    ALLOWED_EXTENSIONS,
    MAX_FILE_SIZE_LABEL,
    FileValidationError,
    validate_uploaded_file,
)

SEMESTER_CHOICES = [("", "Выберите семестр")] + [
    (number, str(number))
    for number in range(MIN_SEMESTER, MAX_SEMESTER + 1)
]

NO_CURRICULUM_ENTRY_MESSAGE = (
    "Дисциплина не входит в учебный план выбранной программы и семестра."
)


class CatalogChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        label = catalog_label(obj.name)
        if isinstance(obj, EducationalProgram) and obj.code:
            return f"{obj.code} {label}"
        return label


class MaterialUploadForm(forms.Form):
    """Collect the data needed to send a material to moderation."""

    title = forms.CharField(
        label="Название",
        max_length=255,
    )
    description = forms.CharField(
        label="Описание",
        required=False,
        help_text="Необязательно",
        widget=forms.Textarea(attrs={"rows": 4}),
    )
    material_type = CatalogChoiceField(
        label="Тип материала",
        queryset=MaterialType.objects.all(),
        empty_label="Выберите тип",
    )
    program = CatalogChoiceField(
        label="Программа",
        queryset=EducationalProgram.objects.all(),
        empty_label="Выберите программу",
    )
    semester = forms.TypedChoiceField(
        label="Семестр",
        choices=SEMESTER_CHOICES,
        coerce=int,
    )
    academic_year = forms.RegexField(
        label="Учебный год",
        regex=r"\A20[0-9]{2}/[0-9]{2}\Z",
        max_length=7,
        help_text="Формат: 2025/26",
        widget=forms.TextInput(attrs={"placeholder": "2025/26"}),
        error_messages={
            "required": "Укажите учебный год.",
            "invalid": "Введите учебный год в формате 2025/26.",
            "max_length": "Введите учебный год в формате 2025/26.",
        },
    )
    discipline = CatalogChoiceField(
        label="Дисциплина",
        queryset=Discipline.objects.all(),
        empty_label="Выберите дисциплину",
        error_messages={"invalid_choice": "Выберите дисциплину из учебного плана программы."},
    )
    file = forms.FileField(
        label="Файл",
        help_text=(
            f"Форматы: DOC, DOCX, PDF, TXT, PPT, PPTX, JPG, JPEG. Максимум {MAX_FILE_SIZE_LABEL}."
        ),
        widget=forms.ClearableFileInput(attrs={"accept": ",".join(ALLOWED_EXTENSIONS)}),
    )
    rights_confirmed = forms.BooleanField(
        label="Подтверждаю, что являюсь автором материала "
        "и/или имею право на его распространение",
        required=True,
        initial=False,
        error_messages={
            "required": "Подтвердите право на распространение материала.",
        },
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.curriculum_entry = None
        self.file_sha256 = None
        self._limit_disciplines_to_selection()

    def _limit_disciplines_to_selection(self):
        """Narrow disciplines to the selected program."""
        if not self.is_bound:
            return
        try:
            program_id = int(self.data.get("program", ""))
        except (ValueError, TypeError):
            program_id = None
        self.fields["discipline"].queryset = Discipline.objects.filter(
            curriculum_entries__program_id=program_id,
        ).distinct()

    def clean(self):
        cleaned_data = super().clean()
        program = cleaned_data.get("program")
        semester = cleaned_data.get("semester")
        discipline = cleaned_data.get("discipline")
        if not (program and semester and discipline):
            return cleaned_data
        entry = CurriculumEntry.objects.filter(
            program=program,
            semester=semester,
            discipline=discipline,
        ).first()
        if entry is None:
            self.add_error("discipline", NO_CURRICULUM_ENTRY_MESSAGE)
        else:
            self.curriculum_entry = entry
        return cleaned_data

    def clean_academic_year(self):
        year = self.cleaned_data["academic_year"]
        if (int(year[:4]) + 1) % 100 != int(year[-2:]):
            raise forms.ValidationError("Второй год должен следовать за первым, например 2025/26.")
        return year

    def clean_file(self):
        """Run the technical file checks from #79."""
        upload = self.cleaned_data["file"]
        try:
            self.file_sha256 = validate_uploaded_file(upload)
        except FileValidationError as error:
            raise forms.ValidationError(error.message) from error
        return upload

    def save(self, *, uploaded_by=None):
        """Store the file and create a pending material."""
        upload = self.cleaned_data["file"]
        return Material.objects.create(
            title=self.cleaned_data["title"],
            academic_year=self.cleaned_data["academic_year"],
            description=self.cleaned_data["description"],
            material_type=self.cleaned_data["material_type"],
            curriculum_entry=self.curriculum_entry,
            file=upload,
            original_name=upload.name,
            mime_type=upload.content_type or "",
            size=upload.size,
            sha256=self.file_sha256 or "",
            rights_confirmed=self.cleaned_data["rights_confirmed"],
            uploaded_by=uploaded_by,
        )


REPORT_REASON_PLACEHOLDER = ("", "Выбери причину")


class ReportForm(forms.Form):
    """Collect a complaint about a published material (US-08)."""

    reason = forms.ChoiceField(
        label="Причина",
        choices=[
            REPORT_REASON_PLACEHOLDER,
            (Report.Reason.INCORRECT_CONTENT, "Ошибка или повреждение файла"),
            (Report.Reason.WRONG_DISCIPLINE, "Материал не относится к дисциплине"),
            (Report.Reason.RIGHTS_VIOLATION, "Нарушение авторских прав"),
            (Report.Reason.OTHER, "Другое"),
        ],
        error_messages={
            "required": "Выберите причину жалобы.",
            "invalid_choice": "Выберите причину из списка.",
        },
    )
    comment = forms.CharField(
        label="Пояснение",
        help_text="Необязательно",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
