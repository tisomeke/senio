"""Material pages and delivery of published files through signed URLs."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET
from storages.backends.s3 import S3Storage

from .files import content_disposition, download_filename, preview_content_type
from .forms import MaterialUploadForm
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
def material_download(request, pk):
    material = _get_published_material(pk)
    return _redirect(_signed_file_url(material, as_attachment=True))


@login_required
def material_upload(request):
    """Upload form for a new material (US-04)."""
    if request.method == "POST":
        form = MaterialUploadForm(request.POST, request.FILES)
        if form.is_valid():
            form.save(uploaded_by=request.user)
            messages.success(
                request,
                "Материал отправлен на модерацию.",
            )
            return redirect("materials:material-upload")
    else:
        form = MaterialUploadForm()
    return render(request, "materials/upload.html", {"form": form})


@login_required
def my_materials(request):
    """List materials uploaded by the current user."""
    materials = Material.objects.filter(
        uploaded_by=request.user,
    ).select_related(
        "material_type",
        "curriculum_entry__discipline",
    )
    return render(
        request,
        "materials/my_materials.html",
        {"materials": materials},
    )


@require_GET
def material_detail(request, pk):
    """Public page for a published material."""
    material = _get_published_material(pk)
    return render(
        request,
        "materials/material_detail.html",
        {"material": material},
    )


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
