from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse

from .models import (
    CurriculumEntry,
    Discipline,
    EducationalProgram,
    Institute,
    MaterialType,
    University,
)


class PublicCatalogTests(TestCase):
    def test_material_type_menu_matches_prototype_and_keeps_used_custom_types(self):
        from django.core.management import call_command

        call_command("seed_catalog", verbosity=0)
        entry = CurriculumEntry.objects.first()
        coursework = MaterialType.objects.get(slug="coursework")
        entry.materials.create(title="Project", material_type=coursework).publish()
        params = {"university": entry.program.institute.university_id, "institute": entry.program.institute_id,
                  "program": entry.program_id}
        url = reverse("catalog:index")
        response = self.client.get(url, {**params, "material_type": "presentation"})
        self.assertEqual([kind.slug for kind in response.context["material_types"]], [
            "lecture", "practical-class", "test", "exam", "presentation", "file", "coursework",
        ])
        self.assertContains(response, '<option value="presentation" selected>Презентация</option>', html=True)
        self.assertEqual(response.context["page"].paginator.count, 0)
        response = self.client.get(url, {**params, "material_type": "coursework"})
        self.assertEqual([item.title for item in response.context["materials"]], ["Project"])

    def test_file_format_filters_published_materials_in_program(self):
        university = University.objects.create(name="University", slug="university")
        institute = university.institutes.create(name="Institute", slug="institute")
        program = institute.programs.create(name="Math", code="01", slug="math")
        other = institute.programs.create(name="Physics", code="02", slug="physics")
        subject = Discipline.objects.create(name="Logic", slug="logic")
        entry = program.curriculum_entries.create(discipline=subject, semester=1)
        other_entry = other.curriculum_entries.create(discipline=subject, semester=1)
        lecture = MaterialType.objects.create(name="Lecture", slug="lecture")
        for owner, filename, year in [
            (entry, "notes.PDF", "2024/25"), (entry, "older-notes.pdf", "2023/24"),
            (entry, "notes.txt", "2024/25"), (other_entry, "notes.png", "2020/21"),
        ]:
            owner.materials.create(title=filename, file=filename, material_type=lecture, academic_year=year).publish()
        entry.materials.create(title="Pending", file="notes.doc", material_type=lecture)

        response = self.client.get(reverse("catalog:index"), {
            "program": program.pk, "format": "pdf", "q": "notes", "academic_year": "2024/25",
        })
        self.assertEqual(response.context["academic_years"], ["2024/25", "2023/24"])
        self.assertContains(response, '<option value="2024/25" selected>2024/25</option>', html=True)
        self.assertEqual(response.context["formats"], ["PDF", "TXT"])
        self.assertEqual([item.title for item in response.context["materials"]], ["notes.PDF"])
        self.assertEqual(response.context["tree"][1]["total"], 1)
        self.assertIn("format=PDF", response.context["tree_url"])
        self.assertContains(response, '<option value="PDF" selected>PDF</option>', html=True)

    def test_selected_semester_limits_discipline_choices_and_tree_links(self):
        university = University.objects.create(name="University", slug="university")
        institute = university.institutes.create(name="Institute", slug="institute")
        program = institute.programs.create(name="Math", code="01", slug="math")
        first = Discipline.objects.create(name="Algebra", slug="algebra")
        shared = Discipline.objects.create(name="Logic", slug="logic")
        program.curriculum_entries.create(discipline=first, semester=1)
        for semester in (1, 2, 3):
            program.curriculum_entries.create(discipline=shared, semester=semester)

        params = {"program": program.pk, "course": 1, "semester": 2}
        url = reverse("catalog:index")
        response = self.client.get(url, {**params, "discipline": first.pk})
        self.assertEqual(response.context["semester"], 2)
        self.assertIsNone(response.context["discipline"])
        self.assertEqual(list(response.context["disciplines"]), [shared])
        self.assertEqual(list(response.context["tree"][1]["subjects"]), [shared.pk])
        self.assertEqual(response.context["courses"], [1, 2])
        self.assertEqual(response.context["semesters"], [1, 2])
        self.assertContains(response, f"&amp;discipline={shared.pk}&amp;semester=2")
        selected = self.client.get(url, {**params, "discipline": shared.pk})
        self.assertEqual(selected.context["discipline"], shared.pk)
        self.assertEqual(selected.context["semester"], 2)
        self.assertContains(selected, "Материалов пока нет")

    def test_pagination_preserves_filtered_results_and_total(self):
        university = University.objects.create(name="University", slug="university")
        institute = university.institutes.create(name="Institute", slug="institute")
        program = institute.programs.create(name="Math", code="01", slug="math")
        discipline = Discipline.objects.create(name="Logic", slug="logic")
        entry = program.curriculum_entries.create(discipline=discipline, semester=1)
        lecture = MaterialType.objects.create(name="Lecture", slug="lecture")
        matches = []
        for number in range(6):
            item = entry.materials.create(material_type=lecture, title=f"Notes {number}")
            item.publish()
            matches.append(item)
        entry.materials.create(material_type=lecture, title="Notes pending")
        entry.materials.create(material_type=lecture, title="Other").publish()
        params = {"program": program.pk, "q": "Notes", "material_type": "lecture"}
        url = reverse("catalog:index")
        first = self.client.get(url, params)
        self.assertEqual(list(first.context["materials"]), matches[:0:-1])
        self.assertEqual(first.context["page"].paginator.count, 6)
        self.assertContains(first, 'rel="next"')
        self.assertContains(first, "q=Notes&amp;material_type=lecture&amp;page=2")
        last = self.client.get(url, {**params, "page": 2})
        self.assertEqual(list(last.context["materials"]), matches[:1])
        self.assertContains(last, 'rel="prev"')
        self.assertNotContains(last, 'rel="next"')
        empty = self.client.get(url, {**params, "q": "absent", "page": 2})
        self.assertContains(empty, "Материалы не найдены")
        self.assertNotContains(empty, "catalog-pages")

    def test_guest_search_with_filters_and_translated_discipline(self):
        university = University.objects.create(name="University", slug="university")
        institute = university.institutes.create(name="Institute", slug="institute")
        program = institute.programs.create(name="Math", code="01", slug="math")
        algebra = Discipline.objects.create(name="Linear Algebra", slug="algebra")
        entry = program.curriculum_entries.create(discipline=algebra, semester=1)
        lecture = MaterialType.objects.create(name="Lecture", slug="lecture")
        exam = MaterialType.objects.create(name="Exam", slug="exam")
        data = {"title": "Сложение векторов", "description": "Упражнения", "file": "notes.pdf"}
        data["original_name"] = "vector-notes.pdf"
        visible = entry.materials.create(material_type=lecture, **data)
        visible.publish()
        entry.materials.create(material_type=lecture, **data)
        entry.materials.create(material_type=exam, **data).publish()
        for query in ("векторов", "Упражнения", " ЛИНЕЙНАЯ ", "TOR-notes", "unmatched"):
            with self.subTest(query=query):
                response = self.client.get(reverse("catalog:index"), {
                    "q": query, "material_type": "lecture", "program": program.pk,
                })
                expected = [] if query == "unmatched" else [visible]
                self.assertEqual(list(response.context["materials"]), expected)
                self.assertEqual(response.context["tree"][1]["total"], len(expected))
                if not expected:
                    self.assertContains(response, "Материалы не найдены")

    def test_guest_sees_only_published_materials_for_selected_discipline(self):
        university = University.objects.create(name="University", slug="university")
        institute = university.institutes.create(name="Institute", slug="institute")
        program = institute.programs.create(name="Informatics", code="01", slug="informatics")
        logic = Discipline.objects.create(name="Logic", slug="logic")
        algebra = Discipline.objects.create(name="Algebra", slug="algebra")
        logic_entry = program.curriculum_entries.create(discipline=logic, semester=1)
        algebra_entry = program.curriculum_entries.create(discipline=algebra, semester=1)
        lecture = MaterialType.objects.create(name="Lecture", slug="lecture")

        def create_material(entry, title):
            return entry.materials.create(title=title, material_type=lecture, file="materials/example.pdf")

        published = create_material(logic_entry, "Logic notes")
        published.publish()
        pending = create_material(logic_entry, "Pending draft")
        rejected = create_material(logic_entry, "Rejected draft")
        rejected.reject("Duplicate")
        other = create_material(algebra_entry, "Algebra notes")
        other.publish()

        response = self.client.get(reverse("catalog:index"), {"program": program.pk, "discipline": logic.pk})
        self.assertEqual(list(response.context["materials"]), [published])
        self.assertEqual(response.context["tree"][1]["total"], 2)
        self.assertEqual(response.context["tree"][1]["subjects"][logic.pk]["count"], 1)
        self.assertContains(response, published.title)
        for hidden in (pending, rejected, other):
            self.assertNotContains(response, hidden.title)

        exam = MaterialType.objects.create(name="Exam", slug="exam")
        questions = logic_entry.materials.create(
            title="Logic exam", material_type=exam, file="materials/exam.pdf",
        )
        questions.publish()
        params = {"program": program.pk, "course": 1, "discipline": logic.pk, "semester": 1}
        url = reverse("catalog:index")
        filtered = self.client.get(url, {**params, "material_type": exam.slug})
        self.assertEqual(list(filtered.context["materials"]), [questions])
        self.assertEqual(filtered.context["tree"][1]["total"], 1)
        self.assertEqual(filtered.context["tree"][1]["subjects"][algebra.pk]["count"], 0)
        self.assertContains(filtered, '<option value="exam" selected>Экзаменационные материалы</option>', html=True)
        self.assertIn("material_type=exam", filtered.context["tree_url"])
        self.assertCountEqual(self.client.get(url, params).context["materials"], [questions, published])
        self.assertCountEqual(
            self.client.get(filtered.context["catalog_url"]).context["materials"], [questions, published, other],
        )

    def test_program_label_is_translated_only_for_display(self):
        university = University.objects.create(name="Southern Federal University", slug="sfedu")
        institute = university.institutes.create(name="Faculty", slug="faculty")
        program = institute.programs.create(name="Applied Informatics", code="09.03.03", slug="ai")
        response = self.client.get(reverse("catalog:index"))
        self.assertContains(response, "Прикладная информатика")
        self.assertNotContains(response, "Applied Informatics")
        program.refresh_from_db()
        self.assertEqual(program.name, "Applied Informatics")

    def test_guest_sees_universities(self):
        university = University.objects.create(name="Test University", slug="test")
        sfedu = University.objects.create(name="Южный федеральный университет", slug="sfedu")
        response = self.client.get(reverse("catalog:index"), {"university": sfedu.pk})
        self.assertContains(response, f'<option value="{sfedu.pk}" selected>ЮФУ</option>', html=True)
        self.assertTemplateUsed(response, "catalog/index.html")
        self.assertContains(response, university.name)

    def test_guest_sees_empty_catalog(self):
        response = self.client.get(reverse("catalog:index"))
        self.assertContains(response, "В каталоге пока нет университетов.")

    def test_selected_program_survives_navigation_and_empty_semesters(self):
        university = University.objects.create(name="University", slug="university")
        institute = university.institutes.create(name="Institute", slug="institute")
        institute.programs.create(name="First", code="01", slug="first")
        program = institute.programs.create(name="Second", code="02", slug="second")
        discipline = Discipline.objects.create(name="Logic", slug="logic")
        for semester in [2, 3]:
            program.curriculum_entries.create(discipline=discipline, semester=semester)
        home = self.client.get(reverse("home"), {"program": program.pk})
        catalog = self.client.get(home.context["catalog_url"])
        self.assertEqual(catalog.context["program"], program)
        self.assertEqual(list(catalog.context["tree"]), [1, 2])
        filtered = self.client.get(reverse("catalog:index"), {
            "program": program.pk, "course": 2, "discipline": discipline.pk,
        })
        self.assertEqual(filtered.context["semesters"], [3])
        self.assertContains(filtered, "Материалов пока нет")
        other = university.institutes.create(name="Other", slug="other")
        changed = self.client.get(reverse("catalog:index"), {
            "institute": other.pk, "program": program.pk,
        })
        self.assertIsNone(changed.context["program"])


class CatalogModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.university = University.objects.create(name="SFEDU", slug="sfedu")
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
            name="Databases", slug="databases"
        )
        cls.entry = CurriculumEntry.objects.create(
            program=cls.program,
            discipline=cls.discipline,
            semester=3,
        )

    def test_program_to_semester_to_discipline_path(self):
        entries = self.program.curriculum_entries.filter(semester=3)

        self.assertEqual(
            [entry.discipline for entry in entries],
            [self.discipline],
        )

    def test_discipline_to_program_and_semester_path(self):
        entries = self.discipline.curriculum_entries.all()

        self.assertEqual(
            [(entry.program, entry.semester) for entry in entries],
            [(self.program, 3)],
        )

    def test_university_slug_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                University.objects.create(name="Other", slug="sfedu")

    def test_institute_slug_is_unique_within_university(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Institute.objects.create(
                    university=self.university,
                    name="Duplicate",
                    slug="ictis",
                )

    def test_institute_slug_may_repeat_in_another_university(self):
        other_university = University.objects.create(
            name="Other University", slug="other-university"
        )

        institute = Institute.objects.create(
            university=other_university,
            name="ICTIS",
            slug="ictis",
        )

        self.assertEqual(institute.slug, "ictis")

    def test_program_slug_is_unique_within_institute(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EducationalProgram.objects.create(
                    institute=self.institute,
                    name="Duplicate",
                    code="01.01.01",
                    slug="applied-informatics",
                )

    def test_program_code_is_unique_within_institute(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EducationalProgram.objects.create(
                    institute=self.institute,
                    name="Duplicate",
                    code="09.03.03",
                    slug="duplicate-program",
                )

    def test_discipline_slug_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Discipline.objects.create(name="Duplicate", slug="databases")

    def test_duplicate_curriculum_entry_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CurriculumEntry.objects.create(
                    program=self.program,
                    discipline=self.discipline,
                    semester=3,
                )

    def test_same_discipline_is_allowed_in_another_semester(self):
        entry = CurriculumEntry.objects.create(
            program=self.program,
            discipline=self.discipline,
            semester=4,
        )

        self.assertEqual(
            self.discipline.curriculum_entries.count(),
            2,
        )
        self.assertEqual(entry.semester, 4)

    def test_semester_validator_rejects_out_of_range_value(self):
        entry = CurriculumEntry(
            program=self.program,
            discipline=self.discipline,
            semester=0,
        )

        with self.assertRaises(ValidationError) as error:
            entry.full_clean()

        self.assertIn("semester", error.exception.message_dict)

    def test_semester_check_constraint_rejects_out_of_range_value(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CurriculumEntry.objects.create(
                    program=self.program,
                    discipline=self.discipline,
                    semester=0,
                )

    def test_discipline_with_curriculum_entries_is_protected(self):
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                self.discipline.delete()

    def test_deleting_university_cascades_to_curriculum_entries(self):
        self.university.delete()

        self.assertFalse(Institute.objects.exists())
        self.assertFalse(EducationalProgram.objects.exists())
        self.assertFalse(CurriculumEntry.objects.exists())
        self.assertTrue(Discipline.objects.exists())

    def test_material_type_slug_is_unique(self):
        MaterialType.objects.create(name="Lecture", slug="lecture")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MaterialType.objects.create(name="Lecture 2", slug="lecture")

    def test_str_methods(self):
        self.assertEqual(str(self.university), "SFEDU")
        self.assertEqual(str(self.institute), "ICTIS")
        self.assertEqual(str(self.program), "09.03.03 Applied Informatics")
        self.assertEqual(str(self.discipline), "Databases")
        self.assertEqual(
            str(self.entry),
            "09.03.03 Applied Informatics - Databases (3)",
        )


class CatalogAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="admin-password",
        )
        cls.university = University.objects.create(name="SFEDU", slug="sfedu")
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
            name="Databases", slug="databases"
        )
        CurriculumEntry.objects.create(
            program=cls.program,
            discipline=cls.discipline,
            semester=3,
        )
        MaterialType.objects.create(name="Lecture", slug="lecture")

    def setUp(self):
        self.client.force_login(self.admin_user)

    def test_changelists_are_available(self):
        models = (
            University,
            Institute,
            EducationalProgram,
            Discipline,
            CurriculumEntry,
            MaterialType,
        )

        for model in models:
            with self.subTest(model=model.__name__):
                url = reverse(
                    f"admin:catalog_{model._meta.model_name}_changelist"
                )
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_add_pages_are_available(self):
        models = (
            University,
            Institute,
            EducationalProgram,
            Discipline,
            CurriculumEntry,
            MaterialType,
        )

        for model in models:
            with self.subTest(model=model.__name__):
                url = reverse(f"admin:catalog_{model._meta.model_name}_add")
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_curriculum_entry_can_be_created_in_admin(self):
        other_discipline = Discipline.objects.create(
            name="Operating Systems", slug="operating-systems"
        )

        response = self.client.post(
            reverse("admin:catalog_curriculumentry_add"),
            {
                "program": self.program.pk,
                "discipline": other_discipline.pk,
                "semester": 4,
            },
        )

        self.assertRedirects(
            response,
            reverse("admin:catalog_curriculumentry_changelist"),
        )
        self.assertTrue(
            CurriculumEntry.objects.filter(
                program=self.program,
                discipline=other_discipline,
                semester=4,
            ).exists()
        )

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()

        response = self.client.get(
            reverse("admin:catalog_university_changelist")
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])
