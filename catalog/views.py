from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import render
from django.urls import reverse

from materials.models import Material

from .models import MaterialType, University
from .templatetags.catalog_labels import RUSSIAN_LABELS, file_format


def navigation(request, *, selection=None):
    params = request.GET if selection is None else selection
    fields = []
    selected = {}

    def choose(key, label, options):
        options = list(options)
        value = next((item for item in options if str(item.pk) == str(params.get(key))), None)
        if value is None and options:
            value = options[0]
        fields.append({"key": key, "label": label, "options": options, "value": value})
        if value:
            selected[key] = value.pk
        return value

    university = choose("university", "Университет", University.objects.all())
    institute = choose("institute", "Институт", university.institutes.all() if university else [])
    program = choose("program", "Направление", institute.programs.all() if institute else [])
    return {
        "navigation": fields,
        "program": program,
        "selection": selected,
        "catalog_url": reverse("catalog:index", query=selected),
        "home_url": reverse("home", query=selected),
        "profile_url": reverse("accounts:profile", query=selected),
        "upload_url": reverse("materials:material-upload", query=selected),
    }


def home(request):
    return render(request, "home.html", navigation(request))


def catalog(request):
    context = navigation(request)
    program = context["program"]
    published = Material.objects.filter(status=Material.Status.PUBLISHED, curriculum_entry__program=program)
    type_order = ("lecture", "practical-class", "test", "exam", "presentation", "file")
    material_types = list(MaterialType.objects.filter(
        Q(slug__in=type_order) | Q(pk__in=published.values("material_type_id")),
    ))
    material_types.sort(key=lambda t: type_order.index(t.slug) if t.slug in type_order else len(type_order))
    material_type = next((t for t in material_types if t.slug == request.GET.get("material_type")), None)
    filenames = published.order_by().values_list("file", flat=True)
    formats = sorted({file_format(name) for name in filenames.iterator()} - {""})
    selected_format = request.GET.get("format", "").upper()
    years = list(published.exclude(academic_year="").order_by("-academic_year").values_list("academic_year", flat=True).distinct())
    academic_year = request.GET.get("academic_year", "")
    tree_params = context["selection"].copy()
    if academic_year in years:
        published = published.filter(academic_year=academic_year)
        tree_params["academic_year"] = academic_year
    if selected_format in formats:
        published = published.filter(file__iendswith=f".{selected_format}")
        tree_params["format"] = selected_format
    query = request.GET.get("q", "").strip()
    if query:
        translated_names = [name for name, label in RUSSIAN_LABELS.items() if query.casefold() in label.casefold()]
        published = published.filter(
            Q(title__icontains=query) | Q(description__icontains=query)
            | Q(original_name__icontains=query)
            | Q(curriculum_entry__discipline__name__icontains=query)
            | Q(curriculum_entry__discipline__name__in=translated_names)
        )
        tree_params["q"] = query
    if material_type:
        published = published.filter(material_type=material_type)
        tree_params["material_type"] = material_type.slug
    entries = list(program.curriculum_entries.select_related("discipline").annotate(
        published_count=Count("materials", filter=Q(materials__in=published)),
    ).order_by("semester", "discipline__name")) if program else []
    courses = sorted({(e.semester + 1) // 2 for e in entries})
    course = next((n for n in courses if str(n) == request.GET.get("course")), None)
    semesters = sorted({e.semester for e in entries if not course or (e.semester + 1) // 2 == course})
    semester = next((n for n in semesters if str(n) == request.GET.get("semester")), None)
    if semester:
        entries = [e for e in entries if e.semester == semester]
    tree = {}
    for entry in entries:
        entry_course = (entry.semester + 1) // 2
        group = tree.setdefault(entry_course, {"total": 0, "subjects": {}})
        subject = group["subjects"].setdefault(entry.discipline_id, {
            "discipline": entry.discipline, "count": 0,
        })
        subject["count"] += entry.published_count
        group["total"] += entry.published_count

    if course:
        entries = [e for e in entries if (e.semester + 1) // 2 == course]
    disciplines = {e.discipline_id: e.discipline for e in entries}
    discipline = next((pk for pk in disciplines if str(pk) == request.GET.get("discipline")), None)
    if discipline:
        entries = [e for e in entries if e.discipline_id == discipline]
    materials = published.filter(
        curriculum_entry_id__in=[e.pk for e in entries],
    ).select_related("material_type", "curriculum_entry__discipline").order_by("-created_at", "-pk")
    page = Paginator(materials, 5).get_page(request.GET.get("page"))
    return render(request, "catalog/index.html", {
        **context, "tree": tree, "courses": courses, "course": course, "disciplines": disciplines.values(),
        "discipline": discipline, "semesters": semesters, "semester": semester,
        "materials": page.object_list, "page": page, "selected_discipline": disciplines.get(discipline),
        "material_types": material_types, "selected_type": material_type,
        "formats": formats, "selected_format": selected_format,
        "academic_years": years, "academic_year": academic_year,
        "query": query,
        "tree_url": reverse("catalog:index", query=tree_params),
    })
