from django.contrib import admin, messages
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.admin.widgets import AutocompleteSelect
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q, Sum
from django.urls import path, reverse
from django.utils import timezone

from accounts.admin import format_user_autocomplete_label

from .models import (
    RetirementAccount,
    RetirementContributionLedgerEntry,
    RetirementInterestLedgerEntry,
    RetirementLedgerEntry,
)
from .services import record_admin_contribution


class RetirementSavingsSummaryAdminMixin:
    change_list_template = "admin/retirement_savings/change_list.html"

    def changelist_view(self, request, extra_context=None):
        ledger = RetirementLedgerEntry.objects.all()
        member_contributions = ledger.filter(
            entry_type=RetirementLedgerEntry.EntryType.CONTRIBUTION,
            entry_source=RetirementLedgerEntry.EntrySource.MAIN_ACCOUNT,
        ).aggregate(total=Sum("amount"))["total"] or 0
        admin_contributions = ledger.filter(
            entry_type=RetirementLedgerEntry.EntryType.CONTRIBUTION,
            entry_source=RetirementLedgerEntry.EntrySource.ADMIN,
        ).aggregate(total=Sum("amount"))["total"] or 0
        interest_credited = ledger.filter(
            entry_type=RetirementLedgerEntry.EntryType.INTEREST,
        ).aggregate(total=Sum("amount"))["total"] or 0
        current_balance = RetirementAccount.objects.aggregate(
            total=Sum("cash_balance")
        )["total"] or 0
        active_members = RetirementAccount.objects.filter(
            status=RetirementAccount.Status.ACTIVE,
        ).filter(Q(total_contributed__gt=0) | Q(cash_balance__gt=0)).count()

        context = {
            "retirement_savings_admin_summary": {
                "balance": f"UGX {current_balance:,.0f}",
                "member_contributions": f"UGX {member_contributions:,.0f}",
                "admin_contributions": f"UGX {admin_contributions:,.0f}",
                "total_contributions": f"UGX {member_contributions + admin_contributions:,.0f}",
                "interest_credited": f"UGX {interest_credited:,.0f}",
                "active_members": active_members,
                "as_of": timezone.localdate(),
            }
        }
        context.update(extra_context or {})
        return super().changelist_view(request, extra_context=context)


class MemberAutocompleteJsonView(AutocompleteJsonView):
    """Use the member's full name and username in search suggestions."""

    def serialize_result(self, obj, to_field_name):
        label_getter = getattr(self.model_admin, "get_autocomplete_label", None)
        label = label_getter(obj) if callable(label_getter) else str(obj)
        return {"id": str(getattr(obj, to_field_name)), "text": label}


class MemberAutocompleteSelect(AutocompleteSelect):
    def get_url(self):
        return reverse(
            f"{self.admin_site.name}:retirement_savings_retirementaccount_member_autocomplete"
        )


class MemberChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return format_user_autocomplete_label(obj)


class RetirementAccountChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return format_user_autocomplete_label(obj.user)


class RetirementLedgerEntryInline(admin.TabularInline):
    model = RetirementLedgerEntry
    extra = 0
    readonly_fields = (
        "entry_type",
        "entry_source",
        "amount",
        "entry_date",
        "balance_after",
        "reference",
        "notes",
        "main_account_transaction",
        "created_by",
        "created_at",
    )
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(RetirementAccount)
class RetirementAccountAdmin(RetirementSavingsSummaryAdminMixin, admin.ModelAdmin):
    list_display = (
        "user",
        "status",
        "cash_balance",
        "total_contributed",
        "total_interest_earned",
        "monthly_pledge",
        "annual_rate",
        "opened_on",
        "last_interest_date",
    )
    list_filter = ("status",)
    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
        "user__email",
        "user__profile__account_number",
    )
    autocomplete_fields = ("user",)
    readonly_fields = ("created_at", "updated_at")
    inlines = [RetirementLedgerEntryInline]

    def get_autocomplete_label(self, obj):
        return format_user_autocomplete_label(obj.user)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user":
            kwargs["widget"] = MemberAutocompleteSelect(
                db_field,
                self.admin_site,
                using=kwargs.get("using"),
            )
            kwargs["form_class"] = MemberChoiceField
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_urls(self):
        custom_urls = [
            path(
                "member-autocomplete/",
                self.admin_site.admin_view(
                    MemberAutocompleteJsonView.as_view(admin_site=self.admin_site)
                ),
                name="retirement_savings_retirementaccount_member_autocomplete",
            ),
        ]
        return custom_urls + super().get_urls()


class RetirementContributionAdminForm(forms.ModelForm):
    entry_date = forms.DateField(initial=timezone.localdate)

    class Meta:
        model = RetirementContributionLedgerEntry
        fields = ("account", "amount", "entry_date", "reference", "notes")


class BaseRetirementLedgerAdmin(RetirementSavingsSummaryAdminMixin, admin.ModelAdmin):
    list_display = (
        "member",
        "entry_source",
        "amount",
        "entry_date",
        "reference",
        "created_by",
        "balance_after",
        "created_at",
    )
    list_filter = ("entry_date",)
    search_fields = (
        "reference",
        "notes",
        "account__user__username",
        "account__user__first_name",
        "account__user__last_name",
        "account__user__profile__account_number",
    )
    readonly_fields = tuple(field.name for field in RetirementLedgerEntry._meta.fields)
    ordering = ("-entry_date", "-created_at", "-pk")

    @admin.display(description="Member", ordering="account__user__username")
    def member(self, obj):
        return format_user_autocomplete_label(obj.account.user)

    def has_change_permission(self, request, obj=None):
        return obj is None and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RetirementInterestLedgerEntry)
class RetirementInterestLedgerEntryAdmin(BaseRetirementLedgerAdmin):
    list_display = (
        "member",
        "amount",
        "entry_date",
        "reference",
        "balance_after",
        "created_at",
    )
    list_filter = ("entry_date",)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            entry_type=RetirementLedgerEntry.EntryType.INTEREST
        )

    def has_add_permission(self, request):
        return False


@admin.register(RetirementContributionLedgerEntry)
class RetirementContributionLedgerEntryAdmin(BaseRetirementLedgerAdmin):
    form = RetirementContributionAdminForm
    autocomplete_fields = ("account",)
    list_filter = ("entry_source", "entry_date")
    fields = ("account", "amount", "entry_date", "reference", "notes")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "account":
            kwargs["form_class"] = RetirementAccountChoiceField
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            entry_type=RetirementLedgerEntry.EntryType.CONTRIBUTION
        )

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return tuple(field.name for field in RetirementLedgerEntry._meta.fields)
        return ()

    def save_model(self, request, obj, form, change):
        if change:
            raise ValidationError("Recorded retirement contributions are immutable.")
        try:
            entry = record_admin_contribution(
                obj.account,
                obj.amount,
                actor=request.user,
                reference=obj.reference,
                notes=obj.notes,
                contribution_date=obj.entry_date,
            )
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        obj.pk = entry.pk
        obj._state.adding = False
        self.message_user(
            request,
            "Admin contribution recorded and account balance updated.",
            level=messages.SUCCESS,
        )
