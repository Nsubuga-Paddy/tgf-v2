from django.contrib import admin, messages
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.admin.widgets import AutocompleteSelect
from django.core.exceptions import ValidationError
from django import forms
from django.db.models import Sum
from django.urls import path, reverse
from django.utils import timezone
from accounts.admin import format_userprofile_autocomplete_label

from .models import (
    FixedSavingsContribution,
    FixedSavingsContributionDateCorrection,
    FixedSavingsLot,
    FixedSavingsRedemption,
)
from .services import correct_contribution_date, record_confirmed_deposit, record_redemption


class FixedSavingsMemberAutocompleteJsonView(AutocompleteJsonView):
    def serialize_result(self, obj, to_field_name):
        return {
            "id": str(getattr(obj, to_field_name)),
            "text": format_userprofile_autocomplete_label(obj),
        }


class FixedSavingsMemberAutocompleteSelect(AutocompleteSelect):
    def get_url(self):
        return reverse(
            f"{self.admin_site.name}:fixed_savings_fixedsavingscontribution_member_autocomplete"
        )


class FixedSavingsMemberChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return format_userprofile_autocomplete_label(obj)


class FixedSavingsRedemptionAdminForm(forms.ModelForm):
    class Meta:
        model = FixedSavingsRedemption
        fields = ("lot", "reference", "notes")

    def clean_lot(self):
        lot = self.cleaned_data["lot"]
        if lot.status == "redeemed":
            raise ValidationError("This lot has already been redeemed.")
        if not lot.is_matured:
            raise ValidationError("Only matured lots can be redeemed.")
        return lot


class FixedSavingsContributionDateCorrectionForm(forms.Form):
    corrected_date = forms.DateField(label="Correct date", widget=forms.DateInput(attrs={"type": "date"}))
    reason = forms.CharField(
        label="Reason for correction",
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Required. This explanation is saved in the permanent audit history.",
    )

    def clean_corrected_date(self):
        value = self.cleaned_data["corrected_date"]
        if value > timezone.localdate():
            raise ValidationError("A contribution date cannot be in the future.")
        return value


class FixedSavingsContributionDateCorrectionInline(admin.TabularInline):
    model = FixedSavingsContributionDateCorrection
    extra = 0
    can_delete = False
    fields = ("previous_date", "corrected_date", "reason", "corrected_at", "corrected_by")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


class FixedSavingsSummaryAdminMixin:
    def changelist_view(self, request, extra_context=None):
        today = timezone.localdate()
        lots = list(FixedSavingsLot.objects.select_related("redemption"))
        live_lots = [lot for lot in lots if lot.status != "redeemed"]
        matured_lots = [lot for lot in live_lots if lot.is_matured]
        unfixed = FixedSavingsContribution.objects.filter(lot__isnull=True).aggregate(
            total=Sum("amount")
        )["total"] or 0
        total_redemptions = FixedSavingsRedemption.objects.aggregate(
            total=Sum("payout_amount")
        )["total"] or 0
        context = {
            "fixed_savings_admin_summary": {
                "unfixed": f"UGX {unfixed:,.0f}",
                "fixed": f"UGX {sum((lot.principal for lot in live_lots), 0):,.0f}",
                "expected_interest": f"UGX {sum((lot.expected_interest for lot in live_lots), 0):,.0f}",
                "ready": f"UGX {sum((lot.expected_payout for lot in matured_lots), 0):,.0f}",
                "redemptions": f"UGX {total_redemptions:,.0f}",
                "members": FixedSavingsContribution.objects.values("user_profile_id").distinct().count(),
                "as_of": today,
            }
        }
        context.update(extra_context or {})
        return super().changelist_view(request, extra_context=context)


@admin.register(FixedSavingsContribution)
class FixedSavingsContributionAdmin(FixedSavingsSummaryAdminMixin, admin.ModelAdmin):
    change_list_template = "admin/fixed_savings/fixedsavingscontribution/change_list.html"
    fieldsets = ((
        "Confirmed member deposit",
        {
            "fields": (
                "user_profile",
                "amount",
                "transaction_date",
                "effective_transaction_date_display",
                "source",
                "receipt_number",
                "notes",
                "main_account_transaction",
                "request_key",
                "lot",
                "recorded_at",
                "recorded_by",
            ),
            "description": (
                "Record a deposit only after MCS has confirmed receipt. If the member's "
                "unfixed balance reaches UGX 1.2M, the full balance is fixed as one lot."
            ),
        },
    ),)
    list_display = (
        "effective_transaction_date_display",
        "member_name",
        "member_username",
        "member_account",
        "amount",
        "source",
        "receipt_number",
        "lot",
        "recorded_by",
    )
    list_filter = ("source", "transaction_date")
    search_fields = (
        "user_profile__user__first_name",
        "user_profile__user__last_name",
        "user_profile__user__username",
        "user_profile__account_number",
        "receipt_number",
    )
    readonly_fields = (
        "source",
        "main_account_transaction",
        "request_key",
        "lot",
        "recorded_at",
        "recorded_by",
        "effective_transaction_date_display",
    )
    inlines = (FixedSavingsContributionDateCorrectionInline,)
    date_hierarchy = "transaction_date"
    ordering = ("-transaction_date", "-pk")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user_profile":
            kwargs["widget"] = FixedSavingsMemberAutocompleteSelect(
                db_field,
                self.admin_site,
                using=kwargs.get("using"),
            )
            kwargs["form_class"] = FixedSavingsMemberChoiceField
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_urls(self):
        custom_urls = [
            path(
                "member-autocomplete/",
                self.admin_site.admin_view(
                    FixedSavingsMemberAutocompleteJsonView.as_view(
                        admin_site=self.admin_site
                    )
                ),
                name="fixed_savings_fixedsavingscontribution_member_autocomplete",
            ),
            path(
                "<path:object_id>/correct-date/",
                self.admin_site.admin_view(self.correct_date_view),
                name="fixed_savings_fixedsavingscontribution_correct_date",
            ),
        ]
        return custom_urls + super().get_urls()

    def correct_date_view(self, request, object_id):
        from django.http import Http404, HttpResponseRedirect
        from django.shortcuts import render

        contribution = self.get_object(request, object_id)
        if contribution is None:
            raise Http404
        if not self.has_change_permission(request, contribution):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        if contribution.source == FixedSavingsContribution.Source.MAIN_ACCOUNT:
            self.message_user(
                request,
                "Main Account contribution dates follow the immutable ledger posting date.",
                level=messages.ERROR,
            )
            return HttpResponseRedirect(
                reverse(f"{self.admin_site.name}:fixed_savings_fixedsavingscontribution_change", args=(contribution.pk,))
            )

        form = FixedSavingsContributionDateCorrectionForm(
            request.POST or None,
            initial={"corrected_date": contribution.effective_transaction_date},
        )
        if request.method == "POST" and form.is_valid():
            try:
                correction = correct_contribution_date(
                    contribution=contribution,
                    corrected_date=form.cleaned_data["corrected_date"],
                    reason=form.cleaned_data["reason"],
                    actor=request.user,
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                self.message_user(
                    request,
                    f"Contribution date corrected from {correction.previous_date} to {correction.corrected_date}.",
                    level=messages.SUCCESS,
                )
                return HttpResponseRedirect(
                    reverse(f"{self.admin_site.name}:fixed_savings_fixedsavingscontribution_change", args=(contribution.pk,))
                )

        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Correct contribution date",
            "contribution": contribution,
            "form": form,
            "lot": contribution.lot,
        }
        return render(request, "admin/fixed_savings/contribution_date_correction.html", context)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "user_profile__user", "recorded_by", "lot"
        )

    @admin.display(description="Full name", ordering="user_profile__user__last_name")
    def member_name(self, obj):
        return obj.user_profile.user.get_full_name() or "—"

    @admin.display(description="Username", ordering="user_profile__user__username")
    def member_username(self, obj):
        return obj.user_profile.user.get_username()

    @admin.display(description="Account", ordering="user_profile__account_number")
    def member_account(self, obj):
        return obj.user_profile.account_number or "—"

    @admin.display(description="Contribution date")
    def effective_transaction_date_display(self, obj):
        return obj.effective_transaction_date

    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = extra_context or {}
        contribution = self.get_object(request, object_id)
        if contribution and contribution.source != FixedSavingsContribution.Source.MAIN_ACCOUNT:
            if contribution.lot and contribution.lot.status == "redeemed":
                extra_context["date_correction_unavailable_message"] = (
                    "This contribution belongs to a redeemed lot. Contact a supervisor "
                    "if a date correction is required."
                )
            else:
                extra_context["correct_date_url"] = reverse(
                    f"{self.admin_site.name}:fixed_savings_fixedsavingscontribution_correct_date",
                    args=(contribution.pk,),
                )
        elif contribution:
            extra_context["date_correction_unavailable_message"] = (
                "Main Account contribution dates follow the immutable ledger posting date."
            )
        return super().change_view(request, object_id, form_url, extra_context)

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return tuple(field.name for field in FixedSavingsContribution._meta.fields) + (
                "effective_transaction_date_display",
            )
        return self.readonly_fields

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if change:
            raise ValidationError("Recorded Fixed Savings deposits are immutable.")
        contribution, lot = record_confirmed_deposit(
            user_profile=obj.user_profile,
            amount=obj.amount,
            transaction_date=obj.transaction_date,
            receipt_number=obj.receipt_number,
            notes=obj.notes,
            actor=request.user,
        )
        obj.pk = contribution.pk
        obj._state.adding = False
        if lot:
            self.message_user(
                request,
                f"Deposit recorded and UGX {lot.principal:,.2f} fixed as a new lot.",
                level=messages.SUCCESS,
            )
        else:
            self.message_user(
                request,
                "Deposit recorded in the member's unfixed balance.",
                level=messages.SUCCESS,
            )


@admin.register(FixedSavingsLot)
class FixedSavingsLotAdmin(FixedSavingsSummaryAdminMixin, admin.ModelAdmin):
    change_list_template = "admin/fixed_savings/fixedsavingslot/change_list.html"
    list_display = (
        "id",
        "member_name",
        "member_username",
        "member_account",
        "principal",
        "interest_rate",
        "start_date",
        "maturity_date_display",
        "status_display",
        "expected_payout",
    )
    list_filter = ("start_date", "interest_rate")
    search_fields = (
        "user_profile__user__first_name",
        "user_profile__user__last_name",
        "user_profile__user__username",
        "user_profile__account_number",
    )
    readonly_fields = tuple(field.name for field in FixedSavingsLot._meta.fields)
    date_hierarchy = "start_date"
    ordering = ("-start_date", "-pk")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "user_profile__user", "created_by", "redemption"
        )

    @admin.display(description="Full name", ordering="user_profile__user__last_name")
    def member_name(self, obj):
        return obj.user_profile.user.get_full_name() or "—"

    @admin.display(description="Username", ordering="user_profile__user__username")
    def member_username(self, obj):
        return obj.user_profile.user.get_username()

    @admin.display(description="Account", ordering="user_profile__account_number")
    def member_account(self, obj):
        return obj.user_profile.account_number or "—"

    @admin.display(description="Matures", ordering="start_date")
    def maturity_date_display(self, obj):
        return obj.maturity_date

    @admin.display(description="Status")
    def status_display(self, obj):
        return obj.status.title()

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in FixedSavingsLot._meta.fields)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(FixedSavingsRedemption)
class FixedSavingsRedemptionAdmin(FixedSavingsSummaryAdminMixin, admin.ModelAdmin):
    change_list_template = "admin/fixed_savings/fixedsavingsredemption/change_list.html"
    fieldsets = ((
        "Completed member payout",
        {
            "fields": ("lot", "reference", "notes", "payout_amount", "redeemed_at", "recorded_by"),
            "description": "Record a redemption only after the matured lot's payout has been processed.",
        },
    ),)
    form = FixedSavingsRedemptionAdminForm
    list_display = (
        "redeemed_at",
        "member_name",
        "member_username",
        "lot",
        "payout_amount",
        "reference",
        "recorded_by",
    )
    list_filter = ("redeemed_at",)
    search_fields = (
        "lot__user_profile__user__first_name",
        "lot__user_profile__user__last_name",
        "lot__user_profile__user__username",
        "lot__user_profile__account_number",
        "reference",
    )
    autocomplete_fields = ("lot",)
    readonly_fields = ("payout_amount", "redeemed_at", "recorded_by")
    date_hierarchy = "redeemed_at"
    ordering = ("-redeemed_at", "-pk")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "lot__user_profile__user", "lot__user_profile", "recorded_by"
        )

    @admin.display(description="Full name", ordering="lot__user_profile__user__last_name")
    def member_name(self, obj):
        profile = obj.lot.user_profile
        return profile.user.get_full_name() or "—"

    @admin.display(description="Username", ordering="lot__user_profile__user__username")
    def member_username(self, obj):
        return obj.lot.user_profile.user.get_username()

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return tuple(field.name for field in FixedSavingsRedemption._meta.fields)
        return self.readonly_fields

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if change:
            raise ValidationError("Recorded redemptions are immutable.")
        redemption = record_redemption(
            lot=obj.lot,
            actor=request.user,
            reference=obj.reference,
            notes=obj.notes,
        )
        obj.pk = redemption.pk
        obj._state.adding = False
