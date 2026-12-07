from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.sessions.models import Session
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone

from cviky.forms import DeleteAccountForm, ProfileForm


@login_required
def profile(request):
    if request.method == "POST":
        form = ProfileForm(request.POST)
        if form.is_valid():
            request.user.neglect_days = form.cleaned_data["neglect_days"]
            request.user.save(update_fields=["neglect_days"])
            messages.success(request, "Uloženo")
            return redirect("profile")
    else:
        form = ProfileForm(initial={"neglect_days": request.user.neglect_days})
    return render(request, "cviky/profile.html", {"form": form})


def _delete_sessions(user):
    for session in Session.objects.filter(expire_date__gt=timezone.now()):
        if session.get_decoded().get("_auth_user_id") == str(user.pk):
            session.delete()


@login_required
def delete_account(request):
    if request.method == "POST":
        form = DeleteAccountForm(request.POST)
        if form.is_valid():
            user = request.user
            with transaction.atomic():
                _delete_sessions(user)
                logout(request)
                user.delete()
            messages.success(request, "Účet i všechna data jsou smazané.")
            return redirect("home")
    else:
        form = DeleteAccountForm()
    return render(request, "cviky/account_delete.html", {"form": form})
