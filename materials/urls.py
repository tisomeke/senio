"""Public routes for material files."""

from django.urls import path

from . import views

app_name = "materials"

urlpatterns = [
    path("materials/<int:pk>/", views.material_detail, name="material-detail"),
    path(
        "materials/upload/",
        views.material_upload,
        name="material-upload",
    ),
    path(
        "materials/my/",
        views.my_materials,
        name="my-materials",
    ),
    path(
        "materials/<int:pk>/",
        views.material_detail,
        name="material-detail",
    ),
    path(
        "materials/<int:pk>/file/",
        views.material_download,
        name="material-download",
    ),
    path(
        "materials/<int:pk>/preview/",
        views.material_preview,
        name="material-preview",
    ),
    path(
        "materials/<int:pk>/report/",
        views.report_material,
        name="material-report",
    ),
]
