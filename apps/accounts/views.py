from django.contrib import messages

from django.contrib.auth.decorators import login_required

from django.contrib.auth.views import (
    LoginView,
    PasswordChangeView,
)

from django.db import IntegrityError, transaction

from django.shortcuts import (
    get_object_or_404,
    redirect,
    render,
)

from django.urls import reverse_lazy

from django.views.decorators.http import require_http_methods

from .forms import (
    WorkLoginForm,
    ManagedUserCreateForm,
    ManagedUserEditForm,
    ProfileForm,
)

from .permissions import manageable_users

class WorkLoginView(LoginView):

    template_name = "accounts/login.html"

    authentication_form = WorkLoginForm

    redirect_authenticated_user = True

    def form_valid(self, form):

        response = super().form_valid(form)

        if form.cleaned_data["remember_me"]:

            self.request.session.set_expiry(
                60 * 60 * 24 * 14
            )

        else:

            self.request.session.set_expiry(0)

        return response

class WorkPasswordChangeView(PasswordChangeView):

    template_name = "accounts/form.html"

    success_url = reverse_lazy("accounts:profile")

    extra_context = {
        "title": "Change password",
        "description": (
            "Choose a strong password unique to this workspace."
        ),
    }

    def form_valid(self, form):

        response = super().form_valid(form)

        messages.success(
            self.request,
            "Password changed successfully.",
        )

        return response

@login_required
@require_http_methods(["GET", "POST"])
def profile(request):

    form = ProfileForm(
        request.POST if request.method == "POST" else None,
        instance=request.user,
    )

    if request.method == "POST" and form.is_valid():

        form.save()

        messages.success(
            request,
            "Your profile has been updated.",
        )

        return redirect("accounts:profile")

    return render(
        request,
        "accounts/profile.html",
        {
            "form": form,
        },
    )

@login_required
def user_list(request):

    users = manageable_users(
        request.user
    ).order_by("email")

    return render(
        request,
        "accounts/users.html",
        {
            "users": users,
        },
    )

@login_required
@require_http_methods(["GET", "POST"])
def user_create(request):

    manageable_users(request.user)

    form = ManagedUserCreateForm(
        request.POST if request.method == "POST" else None,
        actor=request.user,
    )

    if request.method == "POST" and form.is_valid():

        try:

            with transaction.atomic():

                user = form.save(commit=False)

                user.is_staff = False
                user.is_superuser = False

                user.save()

        except IntegrityError:

            form.add_error(
                "email",
                "Account could not be created. Check for a duplicate email.",
            )

        else:

            messages.success(
                request,
                "User account created successfully.",
            )

            return redirect("accounts:users")

    return render(
        request,
        "accounts/form.html",
        {
            "form": form,
            "title": "Add user",
            "description": (
                "Create an authorised workspace account."
            ),
        },
    )

@login_required
@require_http_methods(["GET", "POST"])
def user_edit(request, pk):

    if request.method == "POST":

        with transaction.atomic():

            user = get_object_or_404(
                manageable_users(
                    request.user
                ).select_for_update(),
                pk=pk,
            )

            form = ManagedUserEditForm(
                request.POST,
                instance=user,
                actor=request.user,
            )

            if form.is_valid():

                form.save()

                messages.success(
                    request,
                    "User account updated successfully.",
                )

                return redirect("accounts:users")

    else:

        user = get_object_or_404(
            manageable_users(request.user),
            pk=pk,
        )

        form = ManagedUserEditForm(
            instance=user,
            actor=request.user,
        )

    return render(
        request,
        "accounts/form.html",
        {
            "form": form,
            "title": "Edit user",
            "description": user.email,
        },
    )