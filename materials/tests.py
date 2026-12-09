import hashlib
import io
import json
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib import error
from urllib.parse import unquote

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import ProtectedError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from storages.backends.s3 import S3Storage

from catalog.models import (
    MAX_SEMESTER,
    MIN_SEMESTER,
    CurriculumEntry,
    Discipline,
    EducationalProgram,
    Institute,
    MaterialType,
    University,
)

from .admin import ReportAdmin
from .extraction import (
    EMPTY_TEXT_MESSAGE,
    MAX_PAGES,
    READ_ERROR_MESSAGE,
    TEXT_PREVIEW_LIMIT,
    TRUNCATED_MARKER,
    UNSUPPORTED_FORMAT_MESSAGE,
    extract_text,
)
from .files import download_filename, preview_content_type
from .forms import MaterialUploadForm, ReportForm
from .generation import (
    FALLBACK_NOTICE,
    GenerationError,
    OpenAICompatibleProvider,
    ProviderError,
    build_context,
    build_fallback_questions,
    generate_questions,
    parse_questions,
)
from .models import Material, Report
from .validation import (
    MAX_FILE_SIZE,
    FileValidationError,
    file_sha256,
    validate_file_format,
    validate_file_size,
    validate_uploaded_file,
)

TEST_STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.InMemoryStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}


class CatalogFixtureMixin:
    @classmethod
    def create_catalog(cls):
        cls.university = University.objects.create(
            name="SFEDU",
            slug="sfedu",
        )
        cls.institute = Institute.objects.create(
            university=cls.university,
            name="ICTIS",
            slug="ictis",
        )
        cls.program = EducationalProgram.objects.create(
            institute=cls.institute,
            name="Applied Informatics",
            code="09.03.03",
            slug="applied-informatics",
        )
        cls.discipline = Discipline.objects.create(
            name="Databases",
            slug="databases",
        )
        cls.entry = CurriculumEntry.objects.create(
            program=cls.program,
            discipline=cls.discipline,
            semester=3,
        )
        cls.material_type = MaterialType.objects.create(
            name="Lecture",
            slug="lecture",
        )


@override_settings(STORAGES=TEST_STORAGES)
class MaterialModelTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()
        cls.user = get_user_model().objects.create_user(
            username="student",
            password="student-password",
        )
        cls.material = Material.objects.create(
            title="Databases lecture",
            description="Normalization",
            material_type=cls.material_type,
            curriculum_entry=cls.entry,
            file=SimpleUploadedFile(
                "lecture.pdf",
                b"%PDF-1.4 test",
                content_type="application/pdf",
            ),
            uploaded_by=cls.user,
            rights_confirmed=True,
        )

    def test_default_status_is_pending(self):
        self.assertEqual(self.material.status, Material.Status.PENDING)

    def test_material_is_linked_to_curriculum_entry(self):
        self.assertEqual(
            self.material.curriculum_entry.discipline,
            self.discipline,
        )

    def test_material_type_is_protected(self):
        with self.assertRaises(ProtectedError):
            self.material_type.delete()

    def test_curriculum_entry_is_protected(self):
        with self.assertRaises(ProtectedError):
            self.entry.delete()

    def test_deleting_user_keeps_material(self):
        self.user.delete()
        self.material.refresh_from_db()

        self.assertIsNone(self.material.uploaded_by)

    def test_deleting_material_cascades_reports(self):
        report = Report.objects.create(
            material=self.material,
            user=self.user,
            reason=Report.Reason.OTHER,
            comment="Test report",
        )

        self.material.delete()

        self.assertFalse(Report.objects.filter(pk=report.pk).exists())

    def test_rejected_material_requires_reason(self):
        self.material.status = Material.Status.REJECTED

        with self.assertRaises(ValidationError) as raised:
            self.material.full_clean()

        self.assertIn("rejection_reason", raised.exception.message_dict)

    def test_rejected_material_accepts_reason(self):
        self.material.status = Material.Status.REJECTED
        self.material.rejection_reason = "Дубликат"

        self.material.full_clean()

    def test_publish_moves_pending_to_published(self):
        self.material.publish()

        self.material.refresh_from_db()
        self.assertEqual(self.material.status, Material.Status.PUBLISHED)
        self.assertIsNotNone(self.material.published_at)

    def test_publish_clears_rejection_reason(self):
        self.material.rejection_reason = "Старая причина"

        self.material.publish()

        self.material.refresh_from_db()
        self.assertEqual(self.material.rejection_reason, "")

    def test_publish_rejects_non_pending_material(self):
        self.material.reject("Дубликат")

        with self.assertRaises(ValidationError):
            self.material.publish()

    def test_published_status_cannot_be_saved_directly(self):
        self.material.status = Material.Status.PUBLISHED

        with self.assertRaises(ValidationError):
            self.material.save()

    def test_material_cannot_be_created_as_published(self):
        with self.assertRaises(ValidationError):
            Material.objects.create(
                title="Sneaky lecture",
                material_type=self.material_type,
                curriculum_entry=self.entry,
                file=SimpleUploadedFile(
                    "sneaky.pdf",
                    b"%PDF-1.4 sneaky",
                ),
                rights_confirmed=True,
                status=Material.Status.PUBLISHED,
            )

    def test_reject_requires_reason(self):
        with self.assertRaises(ValidationError):
            self.material.reject("   ")

    def test_reject_sets_status_and_reason(self):
        self.material.reject("Дубликат")

        self.material.refresh_from_db()
        self.assertEqual(self.material.status, Material.Status.REJECTED)
        self.assertEqual(self.material.rejection_reason, "Дубликат")
        self.assertIsNone(self.material.published_at)

    def test_reject_strips_reason(self):
        self.material.reject("  Дубликат  ")

        self.material.refresh_from_db()
        self.assertEqual(self.material.rejection_reason, "Дубликат")

    def test_reject_rejects_published_material(self):
        self.material.publish()

        with self.assertRaises(ValidationError):
            self.material.reject("Причина")

    def test_published_material_can_be_edited(self):
        self.material.publish()

        self.material.title = "Databases lecture 2"
        self.material.save()

        self.material.refresh_from_db()
        self.assertEqual(self.material.title, "Databases lecture 2")

    def test_str_methods(self):
        report = Report.objects.create(
            material=self.material,
            user=self.user,
            reason=Report.Reason.OTHER,
        )

        self.assertIn("Databases lecture", str(self.material))
        self.assertIn("Pending", str(self.material))
        self.assertIn("Databases lecture", str(report))
        self.assertIn("Open", str(report))


@override_settings(STORAGES=TEST_STORAGES)
class MaterialAdminTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()
        cls.admin_user = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="admin-password",
        )
        cls.pending = Material.objects.create(
            title="Databases lecture",
            material_type=cls.material_type,
            curriculum_entry=cls.entry,
            file=SimpleUploadedFile(
                "lecture.pdf",
                b"%PDF-1.4 test",
                content_type="application/pdf",
            ),
            uploaded_by=cls.admin_user,
            rights_confirmed=True,
        )
        cls.published = Material.objects.create(
            title="Published lecture",
            material_type=cls.material_type,
            curriculum_entry=cls.entry,
            file=SimpleUploadedFile(
                "published.pdf",
                b"%PDF-1.4 published",
                content_type="application/pdf",
            ),
            uploaded_by=cls.admin_user,
            rights_confirmed=True,
        )
        cls.published.publish()

    def setUp(self):
        self.client.force_login(self.admin_user)

    def test_changelists_are_available(self):
        url_names = (
            "admin:materials_material_changelist",
            "admin:materials_report_changelist",
        )

        for url_name in url_names:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)

    def test_add_pages_are_available(self):
        url_names = (
            "admin:materials_material_add",
            "admin:materials_report_add",
        )

        for url_name in url_names:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)

    def test_moderation_queue_lists_only_pending(self):
        response = self.client.get(
            reverse("admin:materials_material_moderation")
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Databases lecture")
        self.assertNotContains(response, "Published lecture")

    def test_moderation_queue_requires_staff(self):
        self.client.logout()

        response = self.client.get(
            reverse("admin:materials_material_moderation")
        )

        self.assertEqual(response.status_code, 302)

    def run_action(
        self,
        action,
        *pks,
        follow=False,
        url_name="admin:materials_material_changelist",
        **extra,
    ):
        data = {
            "action": action,
            "_selected_action": [pk for pk in pks],
            **extra,
        }
        return self.client.post(
            reverse(url_name),
            data,
            follow=follow,
        )

    def create_pending(self, title):
        return Material.objects.create(
            title=title,
            material_type=self.material_type,
            curriculum_entry=self.entry,
            file=SimpleUploadedFile(
                f"{title}.pdf",
                b"%PDF-1.4 test",
                content_type="application/pdf",
            ),
            uploaded_by=self.admin_user,
            rights_confirmed=True,
        )

    def test_approve_action_publishes_pending(self):
        response = self.run_action("approve_materials", self.pending.pk)

        self.assertEqual(response.status_code, 302)
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Material.Status.PUBLISHED)
        self.assertIsNotNone(self.pending.published_at)

    def test_approve_action_skips_not_pending(self):
        published_at = self.published.published_at

        self.run_action("approve_materials", self.published.pk)

        self.published.refresh_from_db()
        self.assertEqual(self.published.status, Material.Status.PUBLISHED)
        self.assertEqual(self.published.published_at, published_at)

    def test_reject_action_shows_reason_form(self):
        response = self.run_action("reject_materials", self.pending.pk)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Причина отклонения")
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Material.Status.PENDING)

    def test_reject_action_requires_reason(self):
        response = self.run_action(
            "reject_materials",
            self.pending.pk,
            post="yes",
            reason="   ",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Укажите причину отклонения")
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Material.Status.PENDING)

    def test_reject_action_saves_reason(self):
        response = self.run_action(
            "reject_materials",
            self.pending.pk,
            post="yes",
            reason="Файл не относится к дисциплине",
        )

        self.assertEqual(response.status_code, 302)
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Material.Status.REJECTED)
        self.assertEqual(
            self.pending.rejection_reason,
            "Файл не относится к дисциплине",
        )

    def test_status_is_readonly_in_change_form(self):
        response = self.client.get(
            reverse(
                "admin:materials_material_change",
                args=[self.pending.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="status"')

    def test_actions_require_staff(self):
        self.client.logout()

        response = self.run_action("approve_materials", self.pending.pk)

        self.assertEqual(response.status_code, 302)

    def test_approve_action_publishes_several_materials(self):
        second = self.create_pending("Second lecture")

        self.run_action(
            "approve_materials",
            self.pending.pk,
            second.pk,
        )

        for material in (self.pending, second):
            material.refresh_from_db()
            self.assertEqual(material.status, Material.Status.PUBLISHED)
            self.assertIsNotNone(material.published_at)

    def test_approve_action_reports_count(self):
        response = self.run_action(
            "approve_materials",
            self.pending.pk,
            follow=True,
        )

        self.assertContains(response, "Опубликовано материалов: 1.")

    def test_approve_action_ignores_rejected_material(self):
        rejected = self.create_pending("Rejected lecture")
        rejected.reject("Дубликат")

        self.run_action("approve_materials", rejected.pk)

        rejected.refresh_from_db()
        self.assertEqual(rejected.status, Material.Status.REJECTED)
        self.assertEqual(rejected.rejection_reason, "Дубликат")

    def test_reject_action_skips_not_pending(self):
        published_at = self.published.published_at

        self.run_action(
            "reject_materials",
            self.published.pk,
            post="yes",
            reason="Причина",
        )

        self.published.refresh_from_db()
        self.assertEqual(self.published.status, Material.Status.PUBLISHED)
        self.assertEqual(self.published.published_at, published_at)
        self.assertEqual(self.published.rejection_reason, "")

    def test_reject_action_reports_missing_pending(self):
        response = self.run_action(
            "reject_materials",
            self.published.pk,
            follow=True,
        )

        self.assertContains(response, "Нет материалов в статусе pending.")

    def test_reject_form_keeps_selection(self):
        response = self.run_action("reject_materials", self.pending.pk)

        self.assertContains(response, "Databases lecture")
        self.assertContains(
            response,
            f'name="_selected_action" value="{self.pending.pk}"',
        )

    def test_actions_work_from_moderation_queue(self):
        response = self.run_action(
            "approve_materials",
            self.pending.pk,
            url_name="admin:materials_material_moderation",
        )

        self.assertEqual(response.status_code, 302)
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Material.Status.PUBLISHED)

    def test_change_form_shows_extracted_text(self):
        material = Material.objects.create(
            title="Notes",
            material_type=self.material_type,
            curriculum_entry=self.entry,
            file=SimpleUploadedFile(
                "notes.txt",
                "Текст для проверки".encode(),
            ),
            rights_confirmed=True,
        )

        response = self.client.get(
            reverse(
                "admin:materials_material_change",
                args=[material.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Извлечённый текст")
        self.assertContains(response, "Текст для проверки")

    def test_change_form_reports_unavailable_text(self):
        material = Material.objects.create(
            title="Legacy lecture",
            material_type=self.material_type,
            curriculum_entry=self.entry,
            file=SimpleUploadedFile(
                "lecture.doc",
                b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 legacy",
            ),
            uploaded_by=self.admin_user,
            rights_confirmed=True,
        )

        response = self.client.get(
            reverse(
                "admin:materials_material_change",
                args=[material.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, UNSUPPORTED_FORMAT_MESSAGE)


@override_settings(STORAGES=TEST_STORAGES)
class MaterialFileAccessTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()
        cls.published = cls.create_material(
            title="Published lecture",
            filename="lecture.pdf",
            original_name="Lecture 1.pdf",
            status=Material.Status.PUBLISHED,
        )
        cls.pending = cls.create_material(
            title="Pending lecture",
            filename="pending.pdf",
            status=Material.Status.PENDING,
        )
        cls.rejected = cls.create_material(
            title="Rejected lecture",
            filename="rejected.pdf",
            status=Material.Status.REJECTED,
        )
        cls.office = cls.create_material(
            title="Office notes",
            filename="notes.docx",
            original_name="notes.docx",
            status=Material.Status.PUBLISHED,
        )

    @classmethod
    def create_material(cls, *, title, filename, status, original_name=""):
        material = Material.objects.create(
            title=title,
            material_type=cls.material_type,
            curriculum_entry=cls.entry,
            file=SimpleUploadedFile(
                filename,
                b"test file",
                content_type="application/octet-stream",
            ),
            original_name=original_name,
            rights_confirmed=True,
        )
        if status == Material.Status.PUBLISHED:
            material.publish()
        elif status == Material.Status.REJECTED:
            material.reject("Причина отклонения")
        return material

    def test_guest_sees_uploader_or_fallback(self):
        url = reverse("materials:material-detail", args=[self.published.pk])
        self.assertContains(self.client.get(url), "<div><dt>Добавил</dt><dd>Не указан</dd></div>", html=True)
        self.published.uploaded_by = get_user_model().objects.create_user(username="student")
        self.published.save(update_fields=["uploaded_by"])
        self.assertContains(self.client.get(url), "<div><dt>Добавил</dt><dd>student</dd></div>", html=True)

    def test_detail_embeds_supported_files_and_offers_download(self):
        for material in (self.published, self.office):
            with self.subTest(material=material.title):
                response = self.client.get(reverse("materials:material-detail", args=[material.pk]))
                self.assertContains(response, download_filename(material))
                self.assertContains(response, "О материале")
                self.assertEqual(response.context["program"], material.curriculum_entry.program)
                self.assertContains(response, response.context["selector_action"])
                self.assertContains(response, reverse("materials:material-download", args=[material.pk]))
                preview = reverse("materials:material-preview", args=[material.pk])
                if material == self.published:
                    self.assertContains(response, f'src="{preview}"')
                else:
                    self.assertNotContains(response, preview)

    def test_txt_detail_displays_escaped_text_inside_page(self):
        material = self.create_material(title="Sets", filename="sets.txt", status=Material.Status.PUBLISHED)
        material.file.save("sets.txt", SimpleUploadedFile("sets.txt", "Множества <A>".encode()))
        response = self.client.get(reverse("materials:material-detail", args=[material.pk]))
        self.assertContains(response, '<pre class="material-text-preview">Множества &lt;A&gt;</pre>')
        self.assertNotContains(response, "<iframe")

    def test_download_redirects_to_signed_url(self):
        storage = Mock(spec=S3Storage)
        storage.url.return_value = "http://localhost:9000/bucket/key?sig=1"
        self.published.title = "\u0412\u0435\u043a\u0442\u043e\u0440 A"
        self.published.save(update_fields=["title"])
        with patch.object(Material._meta.get_field("file"), "storage", storage):
            response = self.client.get(
                reverse(
                    "materials:material-download",
                    args=[self.published.pk],
                )
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            "http://localhost:9000/bucket/key?sig=1",
        )
        self.assertEqual(response["Cache-Control"], "private, no-store")
        disposition = storage.url.call_args.kwargs["parameters"]["ResponseContentDisposition"]
        self.assertEqual(unquote(disposition), f"attachment; filename*=utf-8''{self.published.title}.pdf")

    def test_preview_requests_inline_pdf(self):
        with patch(
            "materials.views._signed_file_url",
            return_value="http://localhost:9000/preview?sig=1",
        ) as signed_url:
            response = self.client.get(
                reverse(
                    "materials:material-preview",
                    args=[self.published.pk],
                )
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(signed_url.call_args.kwargs["as_attachment"])
        self.assertEqual(
            signed_url.call_args.kwargs["content_type"],
            "application/pdf",
        )

    def test_preview_falls_back_to_download_for_office_files(self):
        for route in ("materials:material-preview", "materials:material-download"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route, args=[self.office.pk]))
                self.assertEqual(response["Content-Disposition"], 'attachment; filename="Office notes.docx"')
                self.assertEqual(b"".join(response.streaming_content), b"test file")

    def test_unpublished_materials_are_not_available(self):
        for material in (self.pending, self.rejected):
            for url_name in (
                "materials:material-detail",
                "materials:material-download",
                "materials:material-preview",
            ):
                with self.subTest(
                    status=material.status,
                    url_name=url_name,
                ):
                    response = self.client.get(
                        reverse(url_name, args=[material.pk])
                    )
                    self.assertEqual(response.status_code, 404)

    def test_missing_material_returns_404(self):
        response = self.client.get(
            reverse("materials:material-download", args=[999999])
        )

        self.assertEqual(response.status_code, 404)


class ReportFormTests(SimpleTestCase):
    def test_form_exposes_reason_and_comment(self):
        form = ReportForm()

        self.assertEqual(list(form.fields), ["reason", "comment"])
        self.assertTrue(form.fields["reason"].required)
        self.assertFalse(form.fields["comment"].required)

    def test_reason_choices_match_model(self):
        form = ReportForm()
        values = [value for value, _ in form.fields["reason"].choices]

        self.assertEqual(
            values,
            ["", Report.Reason.INCORRECT_CONTENT, Report.Reason.WRONG_DISCIPLINE,
             Report.Reason.RIGHTS_VIOLATION, Report.Reason.OTHER],
        )

    def test_valid_report_is_accepted(self):
        form = ReportForm({
            "reason": Report.Reason.INCORRECT_CONTENT,
            "comment": "Опечатка",
        })

        self.assertTrue(form.is_valid())

    def test_comment_is_optional(self):
        form = ReportForm({"reason": Report.Reason.OTHER})

        self.assertTrue(form.is_valid())

    def test_empty_reason_is_rejected(self):
        form = ReportForm({"reason": "", "comment": "Текст"})

        self.assertFalse(form.is_valid())
        self.assertIn("reason", form.errors)

    def test_unknown_reason_is_rejected(self):
        form = ReportForm({"reason": "unknown"})

        self.assertFalse(form.is_valid())
        self.assertIn("reason", form.errors)


@override_settings(STORAGES=TEST_STORAGES)
class MaterialReportTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()
        cls.user = get_user_model().objects.create_user(
            username="student",
            password="student-password",
        )
        cls.published = cls.create_material("lecture.pdf")
        cls.published.publish()
        cls.pending = cls.create_material("pending.pdf")

    @classmethod
    def create_material(cls, filename):
        return Material.objects.create(
            title="Material",
            material_type=cls.material_type,
            curriculum_entry=cls.entry,
            file=SimpleUploadedFile(filename, b"test file"),
            rights_confirmed=True,
        )

    def report_url(self, material):
        return reverse("materials:material-report", args=[material.pk])

    def test_authenticated_user_creates_report(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.report_url(self.published),
            {
                "reason": Report.Reason.INCORRECT_CONTENT,
                "comment": "Опечатка",
            },
        )

        self.assertEqual(response.status_code, 302)
        report = Report.objects.get()
        self.assertEqual(report.material, self.published)
        self.assertEqual(report.user, self.user)
        self.assertEqual(report.reason, Report.Reason.INCORRECT_CONTENT)
        self.assertEqual(report.comment, "Опечатка")
        self.assertEqual(report.status, Report.Status.OPEN)
        confirmation = reverse("materials:material-report-sent", args=[self.published.pk, report.pk])
        self.assertRedirects(response, confirmation)
        sent = self.client.get(confirmation)
        self.assertContains(sent, "Спасибо за сообщение")
        self.assertContains(sent, "Вернуться в каталог")
        self.assertNotContains(sent, 'href="/admin/')
        self.assertEqual(Report.objects.count(), 1)

        other = get_user_model().objects.create_user(username="other-reporter")
        self.client.force_login(other)
        self.assertEqual(self.client.get(confirmation).status_code, 404)

    def test_authenticated_user_opens_report_form(self):
        self.client.force_login(self.user)
        response = self.client.get(self.report_url(self.published))

        self.assertContains(response, "Пожаловаться на материал")
        self.assertContains(response, "Ошибка или повреждение файла")
        self.assertContains(response, 'name="comment"')
        self.assertFalse(Report.objects.exists())

    def test_report_without_reason_is_not_saved(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.report_url(self.published),
            {"reason": "", "comment": "Текст"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Report.objects.exists())
        self.assertContains(
            response,
            "Выберите причину жалобы.",
            status_code=400,
        )

    def test_guest_is_redirected_to_login(self):
        response = self.client.post(
            self.report_url(self.published),
            {"reason": Report.Reason.OTHER},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])
        self.assertFalse(Report.objects.exists())

    def test_report_for_unpublished_material_returns_404(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.report_url(self.pending),
            {"reason": Report.Reason.OTHER},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Report.objects.exists())

    def test_detail_hides_report_form_from_authenticated_user(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse(
                "materials:material-detail",
                args=[self.published.pk],
            )
        )

        self.assertNotContains(response, "Сообщить о проблеме")
        self.assertNotContains(response, 'name="reason"')
        self.assertContains(response, f'href="{self.report_url(self.published)}">Пожаловаться')

    def test_detail_hides_report_login_prompt_from_guest(self):
        response = self.client.get(
            reverse(
                "materials:material-detail",
                args=[self.published.pk],
            )
        )

        self.assertNotContains(response, "чтобы сообщить о проблеме с материалом")
        self.assertNotContains(response, 'name="reason"')


class ReportAdminConfigTests(SimpleTestCase):
    def test_admin_lists_report_columns(self):
        for field in ("material", "reason", "status", "user", "created_at"):
            with self.subTest(field=field):
                self.assertIn(field, ReportAdmin.list_display)

    def test_admin_filters_by_status_and_reason(self):
        self.assertIn("status", ReportAdmin.list_filter)
        self.assertIn("reason", ReportAdmin.list_filter)


@override_settings(STORAGES=TEST_STORAGES)
class ReportAdminTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()
        cls.admin_user = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="admin-password",
        )
        cls.material = Material.objects.create(
            title="Reported lecture",
            material_type=cls.material_type,
            curriculum_entry=cls.entry,
            file=SimpleUploadedFile("lecture.pdf", b"test file"),
            rights_confirmed=True,
        )
        cls.material.publish()
        Report.objects.create(
            material=cls.material,
            user=cls.admin_user,
            reason=Report.Reason.INCORRECT_CONTENT,
            comment="Опечатка",
        )

    def setUp(self):
        self.client.force_login(self.admin_user)

    def test_report_is_visible_in_changelist(self):
        response = self.client.get(
            reverse("admin:materials_report_changelist")
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reported lecture")

    def test_changelist_filters_by_status_and_reason(self):
        matching = self.client.get(
            reverse("admin:materials_report_changelist"),
            {
                "status": Report.Status.OPEN,
                "reason": Report.Reason.INCORRECT_CONTENT,
            },
        )
        self.assertContains(matching, "Reported lecture")

        empty = self.client.get(
            reverse("admin:materials_report_changelist"),
            {"status": Report.Status.RESOLVED},
        )
        self.assertNotContains(empty, "Reported lecture")


class MaterialFileRulesTests(SimpleTestCase):
    def test_preview_content_type_allowlist(self):
        cases = {
            "materials/a.pdf": "application/pdf",
            "materials/a.PDF": "application/pdf",
            "materials/a.txt": "text/plain; charset=utf-8",
            "materials/a.jpg": "image/jpeg",
            "materials/a.jpeg": "image/jpeg",
            "materials/a.png": "image/png",
            "materials/a.docx": None,
            "materials/a.ppt": None,
            "materials/a.pptx": None,
            "materials/a.svg": None,
        }

        for name, expected in cases.items():
            with self.subTest(name=name):
                material = SimpleNamespace(
                    file=SimpleNamespace(name=name),
                    original_name="",
                )
                self.assertEqual(
                    preview_content_type(material),
                    expected,
                )

    def test_download_filename_keeps_existing_extension(self):
        material = SimpleNamespace(
            file=SimpleNamespace(name="materials/abc.pdf"),
            title="Lecture 1.PDF",
        )

        self.assertEqual(download_filename(material), "Lecture 1.PDF")

    def test_download_filename_strips_paths_and_control_characters(self):
        material = SimpleNamespace(
            file=SimpleNamespace(name="materials/abc.pdf"),
            title="Set/Union\r\n",
        )

        self.assertEqual(download_filename(material), "Set_Union.pdf")

    def test_download_filename_uses_fallback_for_blank_title(self):
        material = SimpleNamespace(
            file=SimpleNamespace(name="materials/abc.pdf"),
            title=" ",
        )

        self.assertEqual(download_filename(material), "material.pdf")


class FileValidationSizeTests(SimpleTestCase):
    def test_file_at_limit_is_allowed(self):
        validate_file_size(MAX_FILE_SIZE)

    def test_file_below_limit_is_allowed(self):
        validate_file_size(1)

    def test_file_above_limit_is_rejected_with_reason(self):
        with self.assertRaises(FileValidationError) as raised:
            validate_file_size(MAX_FILE_SIZE + 1)

        self.assertEqual(
            raised.exception.code,
            FileValidationError.TOO_LARGE,
        )
        self.assertIn("20 МиБ", raised.exception.message)
        self.assertIn(str(MAX_FILE_SIZE + 1), raised.exception.message)


def make_office_archive(*entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in entries:
            archive.writestr(name, b"content")
    return buffer.getvalue()


def make_upload(name, content):
    return SimpleUploadedFile(name, content)


OLE2_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


class FileValidationFormatTests(SimpleTestCase):
    def assert_allowed(self, name, content):
        validate_file_format(make_upload(name, content))

    def assert_rejected(self, name, content, message_part, code):
        with self.assertRaises(FileValidationError) as raised:
            validate_file_format(make_upload(name, content))

        self.assertEqual(raised.exception.code, code)
        self.assertIn(message_part, raised.exception.message)

    def test_allowed_formats_pass(self):
        cases = {
            "lecture.pdf": b"%PDF-1.4\n%%EOF",
            "notes.txt": "Конспект лекции".encode(),
            "photo.jpg": b"\xff\xd8\xff\xe0" + b"0" * 16,
            "photo.jpeg": b"\xff\xd8\xff\xe0" + b"0" * 16,
            "old.doc": OLE2_SIGNATURE + b"WordDocument" + b"\x00" * 16,
            "old.ppt": OLE2_SIGNATURE + b"PowerPoint Document" + b"\x00" * 16,
            "report.docx": make_office_archive(
                "[Content_Types].xml",
                "word/document.xml",
            ),
            "slides.pptx": make_office_archive(
                "[Content_Types].xml",
                "ppt/presentation.xml",
            ),
        }

        for name, content in cases.items():
            with self.subTest(name=name):
                self.assert_allowed(name, content)

    def test_extension_is_case_insensitive(self):
        self.assert_allowed("LECTURE.PDF", b"%PDF-1.4\n%%EOF")

    def test_unsupported_extension_is_rejected(self):
        self.assert_rejected(
            "archive.exe",
            b"MZ" + b"\x00" * 16,
            "Недопустимый формат файла",
            FileValidationError.UNSUPPORTED_EXTENSION,
        )

    def test_text_content_with_pdf_extension_is_rejected(self):
        self.assert_rejected(
            "fake.pdf",
            "обычный текст".encode(),
            "не соответствует расширению .pdf",
            FileValidationError.EXTENSION_MISMATCH,
        )

    def test_pdf_content_with_txt_extension_is_rejected(self):
        self.assert_rejected(
            "fake.txt",
            b"%PDF-1.4\n%%EOF",
            "не соответствует расширению .txt",
            FileValidationError.EXTENSION_MISMATCH,
        )

    def test_plain_zip_with_docx_extension_is_rejected(self):
        self.assert_rejected(
            "fake.docx",
            make_office_archive("readme.txt"),
            "Не удалось определить формат файла",
            FileValidationError.UNKNOWN_FORMAT,
        )

    def test_binary_content_with_pdf_extension_is_rejected(self):
        self.assert_rejected(
            "fake.pdf",
            b"\x00\x01\x02\x03",
            "Не удалось определить формат файла",
            FileValidationError.UNKNOWN_FORMAT,
        )

    def test_empty_file_is_rejected(self):
        with self.assertRaises(FileValidationError) as raised:
            validate_uploaded_file(make_upload("empty.txt", b""))

        self.assertEqual(raised.exception.code, FileValidationError.EMPTY)
        self.assertIn("Файл пуст", raised.exception.message)


@override_settings(STORAGES=TEST_STORAGES)
class FileValidationDuplicateTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()
        cls.content = b"%PDF-1.4 duplicate lecture"
        Material.objects.create(
            title="Existing lecture",
            material_type=cls.material_type,
            curriculum_entry=cls.entry,
            file=SimpleUploadedFile("existing.pdf", cls.content),
            sha256=hashlib.sha256(cls.content).hexdigest(),
            rights_confirmed=True,
        )

    def test_file_sha256_matches_content(self):
        upload = make_upload("lecture.pdf", self.content)

        self.assertEqual(
            file_sha256(upload),
            hashlib.sha256(self.content).hexdigest(),
        )
        self.assertEqual(upload.read(), self.content)

    def test_exact_duplicate_is_rejected_with_reason(self):
        upload = make_upload("renamed.pdf", self.content)

        with self.assertRaises(FileValidationError) as raised:
            validate_uploaded_file(upload)

        self.assertEqual(raised.exception.code, FileValidationError.DUPLICATE)
        self.assertIn("таким же содержимым уже загружен", raised.exception.message)

    def test_different_content_is_allowed(self):
        content = b"%PDF-1.4 another lecture"
        upload = make_upload("another.pdf", content)

        digest = validate_uploaded_file(upload)

        self.assertEqual(digest, hashlib.sha256(content).hexdigest())


@override_settings(STORAGES=TEST_STORAGES)
class FileValidationEndToEndTests(TestCase):
    """The full check runs without a real S3 storage."""

    def test_allowed_formats_pass_full_validation(self):
        cases = {
            "lecture.pdf": b"%PDF-1.4\n%%EOF",
            "notes.txt": "Конспект лекции".encode(),
            "photo.jpg": b"\xff\xd8\xff\xe0" + b"0" * 16,
            "photo.jpeg": b"\xff\xd8\xff\xe0" + b"0" * 16,
            "old.doc": OLE2_SIGNATURE + b"WordDocument" + b"\x00" * 16,
            "old.ppt": OLE2_SIGNATURE + b"PowerPoint Document" + b"\x00" * 16,
            "report.docx": make_office_archive("word/document.xml"),
            "slides.pptx": make_office_archive("ppt/presentation.xml"),
        }

        for name, content in cases.items():
            with self.subTest(name=name):
                digest = validate_uploaded_file(make_upload(name, content))
                self.assertEqual(
                    digest,
                    hashlib.sha256(content).hexdigest(),
                )

    def test_oversized_upload_is_rejected(self):
        upload = SimpleNamespace(size=MAX_FILE_SIZE + 1, name="big.pdf")

        with self.assertRaises(FileValidationError) as raised:
            validate_uploaded_file(upload)

        self.assertEqual(raised.exception.code, FileValidationError.TOO_LARGE)

    def test_office_archive_with_wrong_extension_is_rejected(self):
        upload = make_upload(
            "slides.pptx",
            make_office_archive("word/document.xml"),
        )

        with self.assertRaises(FileValidationError) as raised:
            validate_uploaded_file(upload)

        self.assertEqual(
            raised.exception.code,
            FileValidationError.EXTENSION_MISMATCH,
        )
        self.assertIn("DOCX", raised.exception.message)

    def test_ole2_without_known_stream_is_rejected(self):
        upload = make_upload(
            "fake.doc",
            OLE2_SIGNATURE + b"\x00" * 16,
        )

        with self.assertRaises(FileValidationError) as raised:
            validate_uploaded_file(upload)

        self.assertEqual(
            raised.exception.code,
            FileValidationError.UNKNOWN_FORMAT,
        )

    def test_text_with_control_characters_is_rejected(self):
        upload = make_upload("notes.txt", b"text\x01")

        with self.assertRaises(FileValidationError) as raised:
            validate_uploaded_file(upload)

        self.assertEqual(
            raised.exception.code,
            FileValidationError.UNKNOWN_FORMAT,
        )

    def test_utf8_bom_text_is_allowed(self):
        content = "\ufeffТекст лекции".encode()

        digest = validate_uploaded_file(make_upload("notes.txt", content))

        self.assertEqual(digest, hashlib.sha256(content).hexdigest())


def build_pdf_bytes(page_texts):
    """Build a minimal valid PDF with one text line per page."""
    page_count = len(page_texts)
    catalog_id = 1
    pages_id = 2
    first_page_id = 3
    page_ids = [first_page_id + index for index in range(page_count)]
    first_content_id = first_page_id + page_count
    content_ids = [
        first_content_id + index for index in range(page_count)
    ]
    font_id = first_content_id + page_count

    objects = {
        catalog_id: f"<< /Type /Catalog /Pages {pages_id} 0 R >>",
        pages_id: (
            "<< /Type /Pages /Kids ["
            + " ".join(f"{page_id} 0 R" for page_id in page_ids)
            + f"] /Count {page_count} >>"
        ),
        font_id: (
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
            "/Encoding /WinAnsiEncoding >>"
        ),
    }
    for page_id, content_id in zip(page_ids, content_ids):
        objects[page_id] = (
            "<< /Type /Page "
            f"/Parent {pages_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        )
    for content_id, text in zip(content_ids, page_texts):
        escaped = (
            text.replace("\\", "\\\\")
            .replace("(", "\\(")
            .replace(")", "\\)")
        )
        stream = f"BT /F1 24 Tf 72 700 Td ({escaped}) Tj ET"
        objects[content_id] = (
            f"<< /Length {len(stream)} >>\n"
            f"stream\n{stream}\nendstream"
        )

    output = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for object_id in sorted(objects):
        offsets[object_id] = len(output)
        output += (
            f"{object_id} 0 obj\n{objects[object_id]}\nendobj\n"
        ).encode("latin-1")

    xref_offset = len(output)
    size = max(objects) + 1
    output += f"xref\n0 {size}\n".encode("ascii")
    output += b"0000000000 65535 f \n"
    for object_id in range(1, size):
        output += (
            f"{offsets[object_id]:010d} 00000 n \n"
        ).encode("ascii")
    output += (
        f"trailer\n<< /Size {size} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")
    return bytes(output)


def build_docx_bytes(paragraphs):
    """Build a minimal DOCX archive with one text run per paragraph."""
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body>'
        + "".join(
            f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
            for text in paragraphs
        )
        + "</w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


def build_pptx_bytes(slides):
    """Build a minimal PPTX archive with one text run per slide."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for index, texts in enumerate(slides, start=1):
            paragraphs = "".join(
                f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>"
                for text in texts
            )
            slide = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:a="http://schemas.openxmlformats.org/'
                'drawingml/2006/main" xmlns:p="http://schemas.'
                'openxmlformats.org/presentationml/2006/main">'
                f"<p:cSld><p:spTree>{paragraphs}</p:spTree></p:cSld>"
                "</p:sld>"
            )
            archive.writestr(f"ppt/slides/slide{index}.xml", slide)
    return buffer.getvalue()


@override_settings(STORAGES=TEST_STORAGES)
class TextExtractionTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()

    def create_material(self, *, filename, content):
        return Material.objects.create(
            title="Material",
            material_type=self.material_type,
            curriculum_entry=self.entry,
            file=SimpleUploadedFile(filename, content),
            rights_confirmed=True,
        )

    def test_text_file_returns_content(self):
        material = self.create_material(
            filename="notes.txt",
            content="Конспект лекции".encode(),
        )

        self.assertEqual(extract_text(material), "Конспект лекции")

    def test_text_with_bom_is_decoded(self):
        material = self.create_material(
            filename="notes.txt",
            content="\ufeffТекст".encode(),
        )

        self.assertEqual(extract_text(material), "Текст")

    def test_legacy_format_reports_unavailable(self):
        material = self.create_material(
            filename="lecture.doc",
            content=b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 legacy",
        )

        self.assertEqual(
            extract_text(material),
            UNSUPPORTED_FORMAT_MESSAGE,
        )

    def test_empty_text_file_reports_no_text(self):
        material = self.create_material(
            filename="empty.txt",
            content=b"  \n",
        )

        self.assertEqual(extract_text(material), EMPTY_TEXT_MESSAGE)

    def test_long_text_is_truncated(self):
        material = self.create_material(
            filename="long.txt",
            content=("а" * (TEXT_PREVIEW_LIMIT + 10)).encode(),
        )

        text = extract_text(material)

        self.assertLess(len(text), TEXT_PREVIEW_LIMIT + 100)
        self.assertTrue(text.endswith(TRUNCATED_MARKER))

    def test_pdf_file_returns_text(self):
        material = self.create_material(
            filename="lecture.pdf",
            content=build_pdf_bytes(["Databases lecture"]),
        )

        self.assertIn("Databases lecture", extract_text(material))

    def test_docx_file_returns_text(self):
        material = self.create_material(
            filename="lecture.docx",
            content=build_docx_bytes(["Лекция", "Вторая строка"]),
        )

        self.assertEqual(
            extract_text(material),
            "Лекция\nВторая строка",
        )

    def test_pptx_file_returns_text(self):
        material = self.create_material(
            filename="slides.pptx",
            content=build_pptx_bytes(
                [["Первый слайд"], ["Второй слайд"]]
            ),
        )

        self.assertEqual(
            extract_text(material),
            "Первый слайд\nВторой слайд",
        )

    def test_pdf_stops_at_page_limit(self):
        material = self.create_material(
            filename="big.pdf",
            content=build_pdf_bytes(
                [f"Page {number}" for number in range(MAX_PAGES + 5)]
            ),
        )

        text = extract_text(material)

        self.assertIn("Page 1", text)
        self.assertTrue(text.endswith(TRUNCATED_MARKER))

    def test_pptx_stops_at_slide_limit(self):
        material = self.create_material(
            filename="big.pptx",
            content=build_pptx_bytes(
                [[f"Slide {number}"] for number in range(MAX_PAGES + 5)]
            ),
        )

        text = extract_text(material)

        self.assertIn("Slide 1", text)
        self.assertTrue(text.endswith(TRUNCATED_MARKER))

    def test_broken_pdf_reports_read_error(self):
        material = self.create_material(
            filename="broken.pdf",
            content=b"%PDF-1.4 not really a pdf",
        )

        self.assertEqual(extract_text(material), READ_ERROR_MESSAGE)

    def test_broken_docx_reports_read_error(self):
        material = self.create_material(
            filename="broken.docx",
            content=b"PK\x03\x04 broken archive",
        )

        self.assertEqual(extract_text(material), READ_ERROR_MESSAGE)

    def test_broken_pptx_reports_read_error(self):
        material = self.create_material(
            filename="broken.pptx",
            content=b"not a zip at all",
        )

        self.assertEqual(extract_text(material), READ_ERROR_MESSAGE)

    def test_legacy_ppt_reports_unavailable(self):
        material = self.create_material(
            filename="slides.ppt",
            content=b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 legacy",
        )

        self.assertEqual(
            extract_text(material),
            UNSUPPORTED_FORMAT_MESSAGE,
        )

    def test_image_reports_unavailable(self):
        material = self.create_material(
            filename="scan.jpg",
            content=b"\xff\xd8\xff\xe0 scan",
        )

        self.assertEqual(
            extract_text(material),
            UNSUPPORTED_FORMAT_MESSAGE,
        )


class MaterialUploadFormTests(SimpleTestCase):
    def test_form_exposes_expected_fields(self):
        form = MaterialUploadForm()

        self.assertEqual(
            list(form.fields),
            [
                "title",
                "description",
                "material_type",
                "program",
                "semester",
                "academic_year",
                "discipline",
                "file",
                "rights_confirmed",
            ],
        )

    def test_only_description_is_optional(self):
        form = MaterialUploadForm()

        self.assertFalse(form.fields["description"].required)
        for name in (
            "title",
            "material_type",
            "program",
            "semester",
            "academic_year",
            "discipline",
            "file",
            "rights_confirmed",
        ):
            with self.subTest(field=name):
                self.assertTrue(form.fields[name].required)

    def test_semester_choices_cover_valid_range(self):
        form = MaterialUploadForm()
        values = {
            value
            for value, _ in form.fields["semester"].choices
            if value != ""
        }

        self.assertEqual(
            values,
            set(range(MIN_SEMESTER, MAX_SEMESTER + 1)),
        )

    def test_rights_confirmation_is_required_and_unchecked(self):
        field = MaterialUploadForm().fields["rights_confirmed"]

        self.assertTrue(field.required)
        self.assertFalse(field.initial)


class MaterialUploadFormLinkageTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()

    def build_form(self, *, program, semester, discipline):
        data = {
            "title": "Databases lecture",
            "description": "",
            "material_type": self.material_type.pk,
            "program": program.pk,
            "semester": str(semester),
            "academic_year": "2025/26",
            "discipline": discipline.pk,
            "rights_confirmed": "on",
        }
        files = {
            "file": SimpleUploadedFile("lecture.pdf", b"%PDF-1.4 test"),
        }
        return MaterialUploadForm(data, files)

    def test_matching_selection_resolves_curriculum_entry(self):
        form = self.build_form(
            program=self.program,
            semester=self.entry.semester,
            discipline=self.discipline,
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.curriculum_entry, self.entry)

    def test_missing_rights_confirmation_is_rejected(self):
        data = {
            "title": "Databases lecture",
            "description": "",
            "material_type": self.material_type.pk,
            "program": self.program.pk,
            "semester": str(self.entry.semester),
            "academic_year": "2025/26",
            "discipline": self.discipline.pk,
        }
        form = MaterialUploadForm(
            data,
            {"file": SimpleUploadedFile("lecture.pdf", b"%PDF-1.4 test")},
        )

        self.assertFalse(form.is_valid())
        self.assertIn("rights_confirmed", form.errors)

    def test_discipline_outside_program_semester_is_rejected(self):
        other = Discipline.objects.create(name="Physics", slug="physics")

        form = self.build_form(
            program=self.program,
            semester=self.entry.semester,
            discipline=other,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("discipline", form.errors)
        self.assertIsNone(form.curriculum_entry)

    def test_discipline_choices_are_limited_to_selection(self):
        other = Discipline.objects.create(name="Physics", slug="physics")

        form = MaterialUploadForm(
            {
                "program": self.program.pk,
            }
        )
        choices = form.fields["discipline"].queryset

        self.assertIn(self.discipline, choices)
        self.assertNotIn(other, choices)


@override_settings(STORAGES=TEST_STORAGES)
class MaterialUploadFormFileValidationTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()

    def build_form(self, upload):
        data = {
            "title": "Databases lecture",
            "description": "",
            "material_type": self.material_type.pk,
            "program": self.program.pk,
            "semester": str(self.entry.semester),
            "academic_year": "2025/26",
            "discipline": self.discipline.pk,
            "rights_confirmed": "on",
        }
        return MaterialUploadForm(data, {"file": upload})

    def test_valid_file_passes_and_stores_digest(self):
        content = b"%PDF-1.4 lecture"

        form = self.build_form(SimpleUploadedFile("lecture.pdf", content))

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(
            form.file_sha256,
            hashlib.sha256(content).hexdigest(),
        )

    def test_unsupported_format_is_rejected(self):
        form = self.build_form(
            SimpleUploadedFile("archive.exe", b"MZ" + b"\x00" * 16)
        )

        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)
        self.assertIsNone(form.file_sha256)

    def test_duplicate_file_is_rejected(self):
        content = b"%PDF-1.4 duplicate"
        Material.objects.create(
            title="Existing lecture",
            material_type=self.material_type,
            curriculum_entry=self.entry,
            file=SimpleUploadedFile("existing.pdf", content),
            sha256=hashlib.sha256(content).hexdigest(),
            rights_confirmed=True,
        )

        form = self.build_form(SimpleUploadedFile("renamed.pdf", content))

        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)


@override_settings(STORAGES=TEST_STORAGES)
class MaterialUploadFormSaveTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()
        cls.user = get_user_model().objects.create_user(
            username="student",
            password="student-password",
        )

    def build_form(self, upload):
        data = {
            "title": "Databases lecture",
            "description": "Normalization",
            "material_type": self.material_type.pk,
            "program": self.program.pk,
            "semester": str(self.entry.semester),
            "academic_year": "2025/26",
            "discipline": self.discipline.pk,
            "rights_confirmed": "on",
        }
        form = MaterialUploadForm(data, {"file": upload})
        self.assertTrue(form.is_valid(), form.errors)
        return form

    def test_save_creates_pending_material(self):
        content = b"%PDF-1.4 lecture"
        upload = SimpleUploadedFile(
            "Lecture 1.pdf",
            content,
            content_type="application/pdf",
        )

        material = self.build_form(upload).save(uploaded_by=self.user)

        self.assertEqual(material.status, Material.Status.PENDING)
        self.assertEqual(material.title, "Databases lecture")
        self.assertEqual(material.description, "Normalization")
        self.assertEqual(material.academic_year, "2025/26")
        self.assertEqual(material.material_type, self.material_type)
        self.assertEqual(material.curriculum_entry, self.entry)
        self.assertEqual(material.uploaded_by, self.user)
        self.assertEqual(material.original_name, "Lecture 1.pdf")
        self.assertEqual(material.mime_type, "application/pdf")
        self.assertEqual(material.size, len(content))
        self.assertEqual(
            material.sha256,
            hashlib.sha256(content).hexdigest(),
        )
        self.assertTrue(material.rights_confirmed)
        self.assertTrue(material.file.name.startswith("materials/"))


@override_settings(STORAGES=TEST_STORAGES)
class MaterialUploadViewPostTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()
        cls.user = get_user_model().objects.create_user(
            username="student",
            password="student-password",
        )

    def setUp(self):
        self.client.force_login(self.user)

    def upload_data(self):
        return {
            "title": "Databases lecture",
            "description": "",
            "material_type": self.material_type.pk,
            "program": self.program.pk,
            "semester": str(self.entry.semester),
            "academic_year": "2025/26",
            "discipline": self.discipline.pk,
            "rights_confirmed": "on",
        }

    def test_upload_choices_use_russian_catalog_labels(self):
        response = self.client.get(reverse("materials:material-upload"))

        self.assertContains(response, f"{self.program.code} Прикладная информатика</option>")
        self.assertContains(response, "Базы данных</option>")
        self.assertContains(response, "Лекция</option>")

    def post_upload(self, upload, follow=False):
        return self.client.post(
            reverse("materials:material-upload"),
            {**self.upload_data(), "file": upload},
            follow=follow,
        )

    def test_valid_submission_creates_pending_material(self):
        response = self.post_upload(
            SimpleUploadedFile(
                "lecture.pdf",
                b"%PDF-1.4 test",
                content_type="application/pdf",
            )
        )

        self.assertEqual(response.status_code, 302)
        material = Material.objects.get()
        self.assertEqual(material.status, Material.Status.PENDING)
        self.assertEqual(material.uploaded_by, self.user)

    def test_invalid_submission_does_not_create_material(self):
        response = self.post_upload(
            SimpleUploadedFile("archive.exe", b"MZ" + b"\x00" * 16)
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Material.objects.exists())

    def test_academic_year_is_required_and_must_be_consecutive(self):
        for year, message in (
            ("", "Укажите учебный год."),
            ("2025-26", "Введите учебный год в формате 2025/26."),
            ("2025/27", "Второй год должен следовать за первым"),
        ):
            with self.subTest(year=year):
                response = self.client.post(
                    reverse("materials:material-upload"),
                    {
                        **self.upload_data(),
                        "academic_year": year,
                        "file": SimpleUploadedFile("lecture.pdf", b"%PDF-1.4 test"),
                    },
                )
                self.assertContains(response, message)
                self.assertFalse(Material.objects.exists())

    def test_valid_submission_shows_success_message(self):
        response = self.post_upload(
            SimpleUploadedFile("lecture.pdf", b"%PDF-1.4 test"),
            follow=True,
        )

        self.assertRedirects(
            response,
            reverse("accounts:profile", query={
                "university": self.program.institute.university_id,
                "institute": self.program.institute_id,
                "program": self.program.pk,
            }),
        )
        self.assertContains(response, "Материал отправлен на модерацию.")
        self.assertContains(response, "Профиль студента")
        self.assertContains(response, "Databases lecture")
        self.assertContains(response, "2025/26")
        self.assertContains(response, "Базы данных")
        self.assertContains(response, "На модерации")
        self.assertNotContains(response, 'href="/materials/my/"')
        self.assertEqual(self.client.get("/materials/my/").status_code, 404)
        self.assertNotContains(response, 'enctype="multipart/form-data"')

        other_user = get_user_model().objects.create_user(username="other-student")
        self.client.force_login(other_user)
        self.assertNotContains(self.client.get(reverse("accounts:profile")), "Databases lecture")

    def test_missing_rights_confirmation_shows_field_error(self):
        data = self.upload_data()
        data.pop("rights_confirmed")

        response = self.client.post(
            reverse("materials:material-upload"),
            {**data, "file": SimpleUploadedFile("lecture.pdf", b"%PDF-1.4 test")},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Подтвердите право на распространение материала.",
        )

    def test_invalid_file_shows_field_error(self):
        response = self.post_upload(
            SimpleUploadedFile("archive.exe", b"MZ" + b"\x00" * 16)
        )

        self.assertContains(response, "Недопустимый формат файла")


class MaterialUploadViewTests(TestCase):
    def test_authenticated_user_sees_upload_form(self):
        user = get_user_model().objects.create_user(
            username="student",
            password="student-password",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("materials:material-upload"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'id="id_file_helptext"')
        self.assertContains(response, "20 МиБ")
        self.assertContains(response, "Отправить на модерацию")


GENERATION_TEXT_ONE = (
    "Нормализация базы данных уменьшает избыточность информации. "
    "Первая нормальная форма требует атомарных значений атрибутов. "
    "Вторая нормальная форма устраняет частичные зависимости ключей. "
    "Третья нормальная форма удаляет транзитивные зависимости атрибутов. "
    "Индексы ускоряют поиск строк в больших таблицах базы данных. "
    "Транзакции обеспечивают целостность данных при параллельном доступе."
)

GENERATION_TEXT_TWO = (
    "Информационная безопасность защищает данные от посторонних. "
    "Шифрование преобразует открытый текст в недоступную последовательность. "
    "Криптографический ключ управляет процессами шифрования и дешифрования. "
    "Аутентификация подтверждает подлинность пользователя системы. "
    "Хеширование вычисляет уникальный отпечаток входных данных."
)


class StubProvider:
    """Provider double that returns a preset answer or raises an error."""

    def __init__(self, answer):
        self.answer = answer
        self.prompts = []

    def complete(self, prompt):
        self.prompts.append(prompt)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class FakeHTTPResponse:
    """Context manager double for urllib responses."""

    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def provider_payload(material_ids):
    """Build a valid provider JSON answer for the given material ids."""
    return json.dumps(
        {
            "questions": [
                {
                    "text": f"Проверочный вопрос номер {index}?",
                    "options": [
                        "Вариант А",
                        "Вариант Б",
                        "Вариант В",
                        "Вариант Г",
                    ],
                    "correct": index % 4,
                    "explanation": "Краткое объяснение ответа.",
                    "material_id": material_ids[index % len(material_ids)],
                }
                for index in range(5)
            ]
        },
        ensure_ascii=False,
    )


@override_settings(STORAGES=TEST_STORAGES)
class QuestionGenerationTests(CatalogFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_catalog()
        cls.user = get_user_model().objects.create_user(
            username="student",
            password="student-password",
        )
        cls.material = cls.create_published(
            "Databases lecture",
            GENERATION_TEXT_ONE,
        )
        cls.second_material = cls.create_published(
            "Security lecture",
            GENERATION_TEXT_TWO,
        )

    @classmethod
    def create_published(cls, title, text):
        material = Material.objects.create(
            title=title,
            material_type=cls.material_type,
            curriculum_entry=cls.entry,
            file=SimpleUploadedFile(
                f"{title}.txt",
                text.encode("utf-8"),
                content_type="text/plain",
            ),
            uploaded_by=cls.user,
            rights_confirmed=True,
        )
        material.publish()
        return material

    def material_ids(self):
        return [self.material.pk, self.second_material.pk]

    def test_build_context_includes_published_material_text(self):
        sources = build_context(self.discipline)

        self.assertEqual(
            {source.material_id for source in sources},
            {self.material.pk, self.second_material.pk},
        )
        self.assertTrue(all(source.text.strip() for source in sources))

    def test_build_context_skips_pending_material(self):
        pending = Material.objects.create(
            title="Pending lecture",
            material_type=self.material_type,
            curriculum_entry=self.entry,
            file=SimpleUploadedFile(
                "pending.txt",
                GENERATION_TEXT_TWO.encode("utf-8"),
                content_type="text/plain",
            ),
            uploaded_by=self.user,
            rights_confirmed=True,
        )

        sources = build_context(self.discipline)

        self.assertNotIn(
            pending.pk,
            {source.material_id for source in sources},
        )

    def test_build_context_skips_other_discipline(self):
        other_discipline = Discipline.objects.create(
            name="Physics",
            slug="physics",
        )
        other_entry = CurriculumEntry.objects.create(
            program=self.program,
            discipline=other_discipline,
            semester=4,
        )
        foreign = Material.objects.create(
            title="Physics lecture",
            material_type=self.material_type,
            curriculum_entry=other_entry,
            file=SimpleUploadedFile(
                "physics.txt",
                GENERATION_TEXT_ONE.encode("utf-8"),
                content_type="text/plain",
            ),
            uploaded_by=self.user,
            rights_confirmed=True,
        )
        foreign.publish()

        sources = build_context(self.discipline)

        self.assertNotIn(
            foreign.pk,
            {source.material_id for source in sources},
        )

    def test_build_context_skips_material_without_text(self):
        broken = Material.objects.create(
            title="Broken pdf",
            material_type=self.material_type,
            curriculum_entry=self.entry,
            file=SimpleUploadedFile(
                "broken.pdf",
                b"%PDF-1.4 broken",
                content_type="application/pdf",
            ),
            uploaded_by=self.user,
            rights_confirmed=True,
        )
        broken.publish()

        sources = build_context(self.discipline)

        self.assertNotIn(
            broken.pk,
            {source.material_id for source in sources},
        )

    def test_build_context_respects_limit(self):
        sources = build_context(self.discipline, limit=40)

        self.assertLessEqual(
            sum(len(source.text) for source in sources),
            40,
        )

    def test_generate_questions_uses_provider(self):
        provider = StubProvider(provider_payload(self.material_ids()))

        result = generate_questions(self.discipline, provider=provider)

        self.assertEqual(result.source, "provider")
        self.assertFalse(result.is_fallback)
        self.assertEqual(len(result.questions), 5)
        self.assertEqual(
            {question.material_id for question in result.questions},
            {self.material.pk, self.second_material.pk},
        )
        self.assertEqual(len(provider.prompts), 1)

    def test_generate_questions_falls_back_on_provider_error(self):
        provider = StubProvider(ProviderError("таймаут"))

        result = generate_questions(self.discipline, provider=provider)

        self.assertTrue(result.is_fallback)
        self.assertEqual(result.source, "fallback")
        self.assertEqual(result.notice, FALLBACK_NOTICE)
        self.assertEqual(len(result.questions), 5)

    def test_generate_questions_falls_back_on_invalid_payload(self):
        provider = StubProvider(json.dumps({"questions": [{"text": "мало"}]}))

        result = generate_questions(self.discipline, provider=provider)

        self.assertTrue(result.is_fallback)
        self.assertEqual(len(result.questions), 5)

    def test_generate_questions_without_context_raises(self):
        empty_discipline = Discipline.objects.create(
            name="Empty",
            slug="empty",
        )

        with self.assertRaises(GenerationError):
            generate_questions(
                empty_discipline,
                provider=StubProvider("{}"),
            )

    def test_generate_questions_when_fallback_impossible_raises(self):
        sparse_discipline = Discipline.objects.create(
            name="Sparse",
            slug="sparse",
        )
        sparse_entry = CurriculumEntry.objects.create(
            program=self.program,
            discipline=sparse_discipline,
            semester=5,
        )
        short = Material.objects.create(
            title="Short note",
            material_type=self.material_type,
            curriculum_entry=sparse_entry,
            file=SimpleUploadedFile(
                "short.txt",
                "Коротко.".encode("utf-8"),
                content_type="text/plain",
            ),
            uploaded_by=self.user,
            rights_confirmed=True,
        )
        short.publish()

        with self.assertRaises(GenerationError):
            generate_questions(
                sparse_discipline,
                provider=StubProvider(ProviderError("таймаут")),
            )

    def test_fallback_questions_are_well_formed(self):
        sources = build_context(self.discipline)

        questions = build_fallback_questions(sources)

        self.assertEqual(len(questions), 5)
        for question in questions:
            self.assertEqual(len(question.options), 4)
            self.assertEqual(len(set(question.options)), 4)
            self.assertTrue(0 <= question.correct < 4)
            self.assertIn(
                question.material_id,
                {self.material.pk, self.second_material.pk},
            )
            self.assertIn("____", question.text)

    def test_parse_questions_rejects_invalid_payloads(self):
        valid_ids = set(self.material_ids())
        invalid_payloads = [
            "не json",
            json.dumps({"questions": []}),
            json.dumps({"questions": [{}] * 5}),
        ]

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(ProviderError):
                    parse_questions(payload, valid_ids)

    def test_provider_complete_returns_message(self):
        body = json.dumps(
            {"choices": [{"message": {"content": "ответ"}}]}
        ).encode("utf-8")
        provider = OpenAICompatibleProvider(
            base_url="https://example.test/v1",
            api_key="secret",
            model="test-model",
            timeout=5,
        )

        with patch(
            "materials.generation.request.urlopen",
            return_value=FakeHTTPResponse(body),
        ) as urlopen:
            content = provider.complete("привет")

        self.assertEqual(content, "ответ")
        _, kwargs = urlopen.call_args
        self.assertEqual(kwargs["timeout"], 5)

    def test_provider_complete_wraps_transport_error(self):
        provider = OpenAICompatibleProvider(
            base_url="https://example.test/v1",
            api_key="secret",
            model="test-model",
            timeout=5,
        )

        with patch(
            "materials.generation.request.urlopen",
            side_effect=error.URLError("down"),
        ):
            with self.assertRaises(ProviderError):
                provider.complete("привет")

    def test_provider_not_configured_raises(self):
        provider = OpenAICompatibleProvider(
            base_url="",
            api_key="",
            model="",
            timeout=5,
        )

        with self.assertRaises(ProviderError):
            provider.complete("привет")
