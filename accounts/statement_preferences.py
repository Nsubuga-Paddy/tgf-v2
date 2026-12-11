"""Monthly investment statement email preferences (opt-in per project)."""
from __future__ import annotations

from typing import Any

from accounts.models import Project, StatementEmailPreference, UserProfile

# Projects that can appear in the monthly encrypted PDF (must match Project.name).
STATEMENT_ELIGIBLE_PROJECT_NAMES = (
    "Retirement Savings Scheme",
    "Generational Wealth Creation",
    "Commercial Goat Farming",
    "52 Weeks Saving Challenge",
    "Real Estate Projects",
)

PASSWORD_HINT = "PDF password is your date of birth as DDMMYYYY (e.g. 15031990)."


def get_or_create_preference(profile: UserProfile) -> StatementEmailPreference:
    pref, _ = StatementEmailPreference.objects.get_or_create(user_profile=profile)
    return pref


def available_statement_projects(profile: UserProfile):
    """Granted projects that support monthly statements, in catalog order."""
    return profile.projects.filter(name__in=STATEMENT_ELIGIBLE_PROJECT_NAMES).order_by(
        "sort_order", "name"
    )


def build_statement_email_preferences(profile: UserProfile) -> dict[str, Any]:
    pref = get_or_create_preference(profile)
    selected_ids = set(pref.projects.values_list("pk", flat=True))
    available = []
    for project in available_statement_projects(profile):
        available.append(
            {
                "id": project.pk,
                "name": project.name,
                "selected": project.pk in selected_ids,
            }
        )

    user = profile.user
    has_email = bool((user.email or "").strip())
    has_birthdate = profile.birthdate is not None

    return {
        "enabled": bool(pref.enabled),
        "includeMainAccount": bool(pref.include_main_account),
        "availableProjects": available,
        "selectedProjectIds": [p["id"] for p in available if p["selected"]],
        "hasEmail": has_email,
        "hasBirthdate": has_birthdate,
        "passwordHint": PASSWORD_HINT,
        "canReceiveEmails": has_email and has_birthdate,
        "warnings": _warnings(has_email=has_email, has_birthdate=has_birthdate),
    }


def _warnings(*, has_email: bool, has_birthdate: bool) -> list[str]:
    notes = []
    if not has_email:
        notes.append("Add an email address in Personal Information to receive statements.")
    if not has_birthdate:
        notes.append(
            "Add your date of birth in Personal Information — it is used as the PDF password."
        )
    return notes


def update_statement_email_preferences(
    profile: UserProfile,
    *,
    enabled: bool,
    project_ids: list[int],
    include_main_account: bool,
) -> dict[str, Any]:
    pref = get_or_create_preference(profile)
    allowed = available_statement_projects(profile)
    allowed_ids = set(allowed.values_list("pk", flat=True))

    clean_ids = []
    for raw in project_ids or []:
        try:
            pk = int(raw)
        except (TypeError, ValueError):
            continue
        if pk in allowed_ids:
            clean_ids.append(pk)

    # Selecting projects without enabling is treated as enabling.
    want_enabled = bool(enabled) or bool(clean_ids) or bool(include_main_account)

    pref.enabled = want_enabled and (bool(clean_ids) or bool(include_main_account))
    pref.include_main_account = bool(include_main_account) and pref.enabled
    pref.save(update_fields=["enabled", "include_main_account", "updated_at"])
    pref.projects.set(Project.objects.filter(pk__in=clean_ids) if pref.enabled else [])

    return build_statement_email_preferences(profile)
