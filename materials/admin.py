from django import forms
from django.contrib import admin, messages
from django.shortcuts import render
from django.urls import path
from django.utils.html import format_html

from .extraction import extract_text
from .models import Material, Report


class RejectMaterialForm(forms.Form):
    """Reason is mandatory, so moderation cannot reject silently."""

    reason = forms.CharField(
        label="Причина отклонения",
        strip=False,
        widget=forms.Textarea(attrs={"rows": 4}),
    )

    def clean_reason(self):
        reason = self.cleaned_data["reason"].strip()
        if not reason:
            raise forms.ValidationError("Укажите причину отклонения.")
        return reason


class ReportInline(admin.TabularInline):
    model = Report
    extra = 0
    fields = ("reason", "status", "user", "created_at")
    readonly_fields = ("reason", "status", "user", "created_at")
    can_delete = False
    show_change_link = True


class MaterialAdminForm(forms.ModelForm):
    class Meta:
        model = Material
        fields = "__all__"
        labels = {"academic_year": "Year"}
        help_texts = {"academic_year": "For example, 2025/26."}


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    form = MaterialAdminForm
    list_display = (
        "title",
        "material_type",
        "curriculum_entry",
        "status",
        "uploaded_by",
        "created_at",
    )
    list_filter = (
        "status",
        "material_type",
        "curriculum_entry__program",
        "curriculum_entry__semester",
    )
    search_fields = (
        "title",
        "description",
        "original_name",
        "curriculum_entry__discipline__name",
        "curriculum_entry__program__name",
    )
    list_select_related = (
        "material_type",
        "curriculum_entry",
        "uploaded_by",
    )
    autocomplete_fields = ("material_type", "curriculum_entry")
    readonly_fields = (
        "status",
        "rejection_reason",
        "extracted_text",
        "uploaded_by",
        "rights_confirmed",
        "original_name",
        "mime_type",
        "size",
        "sha256",
        "published_at",
        "created_at",
        "updated_at",
    )
    actions = ("approve_materials", "reject_materials")
    date_hierarchy = "created_at"
    inlines = (ReportInline,)
    fieldsets = (
        (
            None,
            {
                "fields": (
                    "title",
                    "description",
                    "material_type",
                    "curriculum_entry",
                )
            },
        ),
        (
            "File",
            {
                "fields": (
                    "file",
                    "original_name",
                    "mime_type",
                    "size",
                    "sha256",
                )
            },
        ),
        (
            "Moderation",
            {
                "fields": (
                    "status",
                    "rejection_reason",
                    "extracted_text",
                    "published_at",
                )
            },
        ),
        (
            "Meta",
            {
                "fields": (
                    "academic_year",
                    "uploaded_by",
                    "rights_confirmed",
                    "created_at",
                    "updated_at",
                )
            },
        ),
    )
    MODERATION_QUEUE_TITLE = "Очередь модерации"
    change_list_template = "admin/materials/material/change_list.html"

    @admin.display(description="Извлечённый текст")
    def extracted_text(self, obj):
        if obj is None or not obj.file:
            return "Файл ещё не загружен."
        return format_html(
            '<pre style="white-space: pre-wrap; max-height: 30em;'
            ' overflow: auto; margin: 0;">{}</pre>',
            extract_text(obj),
        )

    @admin.action(description="Одобрить и опубликовать")
    def approve_materials(self, request, queryset):
        pending = queryset.filter(status=Material.Status.PENDING)
        updated = 0
        for material in pending:
            material.publish()
            updated += 1
        skipped = queryset.exclude(status=Material.Status.PENDING).count()
        self.message_user(
            request,
            f"Опубликовано материалов: {updated}.",
            messages.SUCCESS,
        )
        if skipped:
            self.message_user(
                request,
                f"Пропущено (не в статусе pending): {skipped}.",
                messages.WARNING,
            )
        return None

    @admin.action(description="Отклонить с причиной")
    def reject_materials(self, request, queryset):
        pending = queryset.filter(status=Material.Status.PENDING)
        if not pending.exists():
            self.message_user(
                request,
                "Нет материалов в статусе pending.",
                messages.WARNING,
            )
            return None

        if request.POST.get("post"):
            form = RejectMaterialForm(request.POST)
            if form.is_valid():
                reason = form.cleaned_data["reason"]
                updated = 0
                for material in pending:
                    material.reject(reason)
                    updated += 1
                self.message_user(
                    request,
                    f"Отклонено материалов: {updated}.",
                    messages.SUCCESS,
                )
                return None
        else:
            form = RejectMaterialForm()

        return render(
            request,
            "admin/materials/material/reject_action.html",
            {
                "title": "Отклонение материалов",
                "form": form,
                "queryset": pending,
                "action_checkbox_name": admin.helpers.ACTION_CHECKBOX_NAME,
                "media": self.media + form.media,
            },
        )

    def get_urls(self):
        urls = [
            path(
                "moderation/",
                self.admin_site.admin_view(self.moderation_queue_view),
                name="materials_material_moderation",
            ),
        ]
        return urls + super().get_urls()

    def moderation_queue_view(self, request):
        request.moderation_queue = True
        return self.changelist_view(request)

    def _is_moderation_queue(self, request):
        return getattr(request, "moderation_queue", False)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if self._is_moderation_queue(request):
            queryset = queryset.filter(status=Material.Status.PENDING)
        return queryset

    def get_list_display(self, request):
        if self._is_moderation_queue(request):
            return (
                "title",
                "material_type",
                "curriculum_entry",
                "uploaded_by",
                "created_at",
            )
        return super().get_list_display(request)

    def changelist_view(self, request, extra_context=None):
        if self._is_moderation_queue(request):
            extra_context = {
                **(extra_context or {}),
                "title": self.MODERATION_QUEUE_TITLE,
            }
        return super().changelist_view(request, extra_context=extra_context)


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("material", "reason", "status", "user", "created_at")
    list_filter = ("status", "reason")
    search_fields = ("material__title", "comment")
    list_select_related = ("material", "user")
    autocomplete_fields = ("material", "user", "resolved_by")
    readonly_fields = ("created_at", "resolved_at")
    date_hierarchy = "created_at"
