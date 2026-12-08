"""Registration view built on the standard user model."""

from urllib.parse import quote

from django.contrib.auth.views import LoginView
from django.http import QueryDict
from django.shortcuts import render
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView

from catalog.views import navigation

from .forms import EmailLoginForm, SignUpForm


def profile(request):
    context = navigation(request)
    if request.user.is_authenticated:
        context["submissions"] = request.user.uploaded_materials.select_related(
            "curriculum_entry__discipline",
        )
    return render(request, "registration/profile.html", context)


class AuthNavigationMixin:
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        target = self.request.POST.get("next") or self.request.GET.get("next", "")
        selection = QueryDict(target.partition("?")[2].partition("#")[0]).copy()
        selection.update(self.request.GET)
        context.update(navigation(self.request, selection=selection))
        context["selector_action"] = reverse("catalog:index")
        return context


class SignInView(AuthNavigationMixin, LoginView):
    authentication_form = EmailLoginForm


class SignUpView(AuthNavigationMixin, CreateView):
    """Create a user and send them to the login page."""

    form_class = SignUpForm
    template_name = "registration/signup.html"
    success_url = reverse_lazy("accounts:login")

    def get_success_url(self):
        next_url = self.request.POST.get("next")
        if next_url:
            return f"{reverse('accounts:login')}?next={quote(next_url)}"
        return super().get_success_url()
