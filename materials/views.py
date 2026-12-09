"""Material pages and delivery of published files through signed URLs."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods
from storages.backends.s3 import S3Storage

from catalog.models import CurriculumEntry
from catalog.templatetags.catalog_labels import catalog_label
from catalog.views import navigation

from .extraction import extract_text, is_text_format
from .files import content_disposition, download_filename, preview_content_type
from .forms import MaterialUploadForm, ReportForm
from .models import Material, Report

SIGNED_URL_EXPIRE_SECONDS = 300


def _get_published_material(pk):
    return get_object_or_404(
        Material,
        pk=pk,
        status=Material.Status.PUBLISHED,
    )


def _signed_file_url(material, *, as_attachment, content_type=None):
    """Return a signed URL or a plain storage URL without S3 configured."""
    storage = material.file.storage
    if not isinstance(storage, S3Storage):
        return material.file.url

    filename = download_filename(material)
    parameters = {
        "ResponseContentDisposition": content_disposition(
            as_attachment,
            filename,
        ),
    }
    if content_type:
        parameters["ResponseContentType"] = content_type
    return storage.url(
        material.file.name,
        parameters=parameters,
        expire=SIGNED_URL_EXPIRE_SECONDS,
    )


def _redirect(url):
    response = HttpResponseRedirect(url)
    response["Cache-Control"] = "private, no-store"
    return response


def _material_navigation(request, material):
    entry = material.curriculum_entry
    selection = {
        "university": entry.program.institute.university_id,
        "institute": entry.program.institute_id,
        "program": entry.program_id,
    }
    return {
        **navigation(request, selection=selection),
        "selector_action": reverse("catalog:index"),
        "discipline_url": reverse("catalog:index", query={
            **selection, "discipline": entry.discipline_id, "semester": entry.semester,
        }),
    }


def _material_detail_context(request, material):
    return {
        **_material_navigation(request, material),
        "material": material,
        "entry": material.curriculum_entry,
        "can_preview": bool(preview_content_type(material)),
        "text_preview": extract_text(material) if is_text_format(material) else None,
        "filename": download_filename(material),
    }


@require_GET
def material_detail(request, pk):
    material = _get_published_material(pk)
    return render(
        request,
        "materials/detail.html",
        _material_detail_context(request, material),
    )


@login_required
@require_http_methods(["GET", "POST"])
def report_material(request, pk):
    """Save a complaint about a published material for a moderator."""
    material = _get_published_material(pk)
    form = ReportForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        report = Report.objects.create(
            material=material,
            user=request.user,
            reason=form.cleaned_data["reason"],
            comment=form.cleaned_data["comment"].strip(),
        )
        return redirect("materials:material-report-sent", pk=material.pk, report_pk=report.pk)
    return render(
        request,
        "materials/report.html",
        {**_material_navigation(request, material), "material": material, "form": form},
        status=400 if form.is_bound else 200,
    )


@login_required
@require_GET
def report_sent(request, pk, report_pk):
    report = get_object_or_404(
        Report.objects.select_related("material"), pk=report_pk, material_id=pk, user=request.user,
    )
    return render(request, "materials/report_sent.html", _material_navigation(request, report.material))


@require_GET
def material_download(request, pk):
    material = _get_published_material(pk)
    if not isinstance(material.file.storage, S3Storage):
        response = FileResponse(material.file.open("rb"), as_attachment=True, filename=download_filename(material))
        response["Cache-Control"] = "private, no-store"
        return response
    return _redirect(_signed_file_url(material, as_attachment=True))


def material_upload(request):
    context = navigation(request)
    context["selector_action"] = reverse("catalog:index")

    if not request.user.is_authenticated:
        return render(request, "materials/upload_guest.html", context)

    if request.method == "POST":
        form = MaterialUploadForm(request.POST, request.FILES)
        if form.is_valid():
            form.save(uploaded_by=request.user)
            messages.success(request, "Материал отправлен на модерацию.")
            return redirect(context["profile_url"])
    else:
        form = MaterialUploadForm()

    context["form"] = form
    context["upload_curriculum"] = [
        (program_id, discipline_id, semester, catalog_label(name))
        for program_id, discipline_id, semester, name in CurriculumEntry.objects
        .order_by("discipline__name")
        .values_list("program_id", "discipline_id", "semester", "discipline__name")
    ]
    return render(request, "materials/upload.html", context)


@require_GET
def material_preview(request, pk):
    material = _get_published_material(pk)
    content_type = preview_content_type(material)
    if content_type is None:
        return material_download(request, pk)
    return _redirect(
        _signed_file_url(
            material,
            as_attachment=False,
            content_type=content_type,
        )
    )
