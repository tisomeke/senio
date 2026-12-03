from django.db.models import Count, Q
from django.shortcuts import render
from django.urls import reverse

from materials.models import Material

from .models import University


def navigation(request):
    fields = []
    selected = {}

    def choose(key, label, options):
        options = list(options)
        value = next((item for item in options if str(item.pk) == request.GET.get(key)), None)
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
    }


def home(request):
    return render(request, "home.html", navigation(request))


def catalog(request):
    context = navigation(request)
    program = context["program"]
    entries = list(program.curriculum_entries.select_related("discipline").annotate(
        published_count=Count("materials", filter=Q(materials__status=Material.Status.PUBLISHED)),
    ).order_by("semester", "discipline__name")) if program else []
    tree = {}
    for entry in entries:
        course = (entry.semester + 1) // 2
        group = tree.setdefault(course, {"total": 0, "subjects": {}})
        subject = group["subjects"].setdefault(entry.discipline_id, {
            "discipline": entry.discipline, "count": 0,
        })
        subject["count"] += entry.published_count
        group["total"] += entry.published_count

    course = next((n for n in tree if str(n) == request.GET.get("course")), None)
    if course:
        entries = [e for e in entries if (e.semester + 1) // 2 == course]
    disciplines = {e.discipline_id: e.discipline for e in entries}
    discipline = next((pk for pk in disciplines if str(pk) == request.GET.get("discipline")), None)
    if discipline:
        entries = [e for e in entries if e.discipline_id == discipline]
    semesters = sorted({e.semester for e in entries})
    semester = next((n for n in semesters if str(n) == request.GET.get("semester")), None)
    if semester:
        entries = [e for e in entries if e.semester == semester]
    materials = Material.objects.filter(
        curriculum_entry_id__in=[e.pk for e in entries], status=Material.Status.PUBLISHED,
    ).select_related("material_type", "curriculum_entry__discipline")
    return render(request, "catalog/index.html", {
        **context, "tree": tree, "course": course, "disciplines": disciplines.values(),
        "discipline": discipline, "semesters": semesters, "semester": semester,
        "materials": materials,
    })
