from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import UserCreationForm


class SignUpForm(UserCreationForm):
    email = forms.EmailField(label="Электронная почта", max_length=254)

    class Meta(UserCreationForm.Meta):
        fields = ("username", "email")

    def clean_email(self):
        email = self.cleaned_data["email"]
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Этот адрес уже используется.")
        return email


class EmailLoginForm(forms.Form):
    email = forms.EmailField(
        label="Электронная почта",
        widget=forms.EmailInput(attrs={"autocomplete": "username", "autofocus": True}),
    )
    password = forms.CharField(
        label="Пароль", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, request=None, **kwargs):
        super().__init__(**kwargs)
        self.request = request
        self.user = None

    def clean(self):
        data = super().clean()
        if "email" in data and "password" in data:
            users = get_user_model().objects
            try:
                username = users.values_list("username", flat=True).get(email__iexact=data["email"])
            except (users.model.DoesNotExist, users.model.MultipleObjectsReturned):
                # Match the password-hashing cost of an unsuccessful authentication.
                users.model().set_password(data["password"])
            else:
                self.user = authenticate(self.request, username=username, password=data["password"])
            if self.user is None:
                raise forms.ValidationError("Проверь электронную почту и пароль.")
        return data

    def get_user(self):
        return self.user
