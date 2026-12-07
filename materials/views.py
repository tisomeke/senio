"""Material pages and delivery of published files through signed URLs."""

from django.http import FileResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_GET
from storages.backends.s3 import S3Storage

from catalog.views import navigation

from .extraction import extract_text, is_text_format
from .files import content_disposition, download_filename, preview_content_type
from .models import Material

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


@require_GET
def material_detail(request, pk):
    material = _get_published_material(pk)
    entry = material.curriculum_entry
    selection = {
        "university": entry.program.institute.university_id,
        "institute": entry.program.institute_id,
        "program": entry.program_id,
    }
    return render(request, "materials/detail.html", {
        **navigation(request, selection=selection),
        "selector_action": reverse("catalog:index"),
        "discipline_url": reverse("catalog:index", query={
            **selection, "discipline": entry.discipline_id, "semester": entry.semester,
        }),
        "material": material,
        "entry": entry,
        "can_preview": bool(preview_content_type(material)),
        "text_preview": extract_text(material) if is_text_format(material) else None,
        "filename": download_filename(material),
    })


@require_GET
def material_download(request, pk):
    material = _get_published_material(pk)
    if not isinstance(material.file.storage, S3Storage):
        response = FileResponse(material.file.open("rb"), as_attachment=True, filename=download_filename(material))
        response["Cache-Control"] = "private, no-store"
        return response
    return _redirect(_signed_file_url(material, as_attachment=True))


@require_GET
def material_upload(request):
    """Access gate for the future upload form (US-04)."""
    context = navigation(request)
    context["selector_action"] = reverse("catalog:index")
    template = "materials/upload_placeholder.html" if request.user.is_authenticated else "materials/upload_guest.html"
    return render(request, template, context)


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
