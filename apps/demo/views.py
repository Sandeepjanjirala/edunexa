import time

from django import forms
from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .middleware import rate_limited, within_limit
from .services import DEMO_LOGINS, demo_account, public_marker

ROLE_DETAILS = {
    "superadmin": (
        "grid",
        "See the whole school group.",
        "Branch overview · School setup · Reports",
    ),
    "admin": ("users", "Coordinate your branch's school day.", "Students · Staff accounts · Fees"),
    "principal": (
        "bar-chart",
        "Keep learning and teaching in focus.",
        "Academic reports · Results · Attendance",
    ),
    "teacher": (
        "clipboard",
        "Explore your classroom workspace.",
        "Class registers · Marks · Timetable",
    ),
    "accountant": (
        "credit-card",
        "Follow the branch's fee collections.",
        "Invoices · Sample receipts · Collections",
    ),
    "student": (
        "user-check",
        "See school from a learner's perspective.",
        "Own attendance · Published results · Fees",
    ),
    "parent": (
        "users",
        "Stay connected to your children's progress.",
        "Children's records · Results · Fee statements",
    ),
}


def landing(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "public/landing.html", {"title": "A clearer school day"})


@never_cache
def select_role(request):
    if not settings.PUBLIC_DEMO_ENABLED and settings.PUBLIC_DEMO_URL:
        return redirect(settings.PUBLIC_DEMO_URL + "/demo/")
    roles = [
        {
            "slug": slug,
            "label": label,
            "icon": ROLE_DETAILS[slug][0],
            "description": ROLE_DETAILS[slug][1],
            "features": ROLE_DETAILS[slug][2],
        }
        for slug, (label, _) in DEMO_LOGINS.items()
    ]
    return render(request, "demo/select.html", {"title": "Explore the live demo", "roles": roles})


@require_POST
@never_cache
def demo_login(request, role):
    """One-click sign-in as a seeded demo account. A 404 anywhere but the demo."""
    account = demo_account(role)
    if account is None:
        raise Http404
    if not within_limit(request, "login", 12):
        return rate_limited()
    logout(request)
    login(request, account, backend="django.contrib.auth.backends.ModelBackend")
    marker = public_marker()
    request.session["demo_generation"] = str(marker.generation)
    request.session["demo_expires"] = time.time() + settings.DEMO_SESSION_SECONDS
    request.session.set_expiry(settings.DEMO_SESSION_SECONDS)
    return redirect("dashboard")


@require_POST
def demo_exit(request):
    logout(request)
    return redirect("home")


class AttendancePreviewForm(forms.Form):
    present = forms.IntegerField(min_value=0, max_value=60, initial=24, label="Students present")
    absent = forms.IntegerField(min_value=0, max_value=60, initial=2, label="Students absent")

    def clean(self):
        values = super().clean()
        if "present" in values and "absent" in values and not sum(values.values()):
            raise forms.ValidationError("Add at least one student to preview a register.")
        return values


@login_required
@never_cache
def simulate(request):
    if not settings.PUBLIC_DEMO_ENABLED:
        raise Http404
    form = AttendancePreviewForm(request.POST or None)
    result = None
    if request.method == "POST" and form.is_valid():
        values = form.cleaned_data
        result = {**values, "rate": round(100 * values["present"] / sum(values.values()), 1)}
    return render(
        request,
        "demo/simulate.html",
        {"title": "Try an attendance preview", "form": form, "result": result},
    )
