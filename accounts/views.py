"""Registration view built on the standard user model."""

from urllib.parse import quote

from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import render
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView

from catalog.views import navigation


def profile(request):
    return render(request, "registration/profile.html", navigation(request))


class SignUpView(CreateView):
    """Create a user and send them to the login page."""

    form_class = UserCreationForm
    template_name = "registration/signup.html"
    success_url = reverse_lazy("accounts:login")

    def get_success_url(self):
        next_url = self.request.POST.get("next")
        if next_url:
            return f"{reverse('accounts:login')}?next={quote(next_url)}"
        return super().get_success_url()
