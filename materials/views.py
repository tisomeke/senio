"""Delivery of published material files through signed storage URLs."""

from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET
from storages.backends.s3 import S3Storage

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
def material_download(request, pk):
    material = _get_published_material(pk)
    return _redirect(_signed_file_url(material, as_attachment=True))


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
