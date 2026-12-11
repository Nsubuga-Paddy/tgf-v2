from django.contrib import admin
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.admin.widgets import AutocompleteSelect
from django import forms
from django.urls import path, reverse

from accounts.admin import format_user_autocomplete_label

from .models import RetirementAccount, RetirementLedgerEntry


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


class RetirementLedgerEntryInline(admin.TabularInline):
    model = RetirementLedgerEntry
    extra = 0
    readonly_fields = (
        "entry_type",
        "amount",
        "entry_date",
        "balance_after",
        "reference",
        "notes",
        "main_account_transaction",
        "created_at",
    )
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(RetirementAccount)
class RetirementAccountAdmin(admin.ModelAdmin):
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


@admin.register(RetirementLedgerEntry)
class RetirementLedgerEntryAdmin(admin.ModelAdmin):
    list_display = (
        "account",
        "entry_type",
        "amount",
        "entry_date",
        "balance_after",
        "reference",
        "created_at",
    )
    list_filter = ("entry_type", "entry_date")
    search_fields = (
        "reference",
        "notes",
        "account__user__username",
        "account__user__profile__account_number",
    )
    readonly_fields = ("created_at",)
