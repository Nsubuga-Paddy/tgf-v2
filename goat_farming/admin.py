from django.contrib import admin
from django.db.models import DecimalField, ExpressionWrapper, F, Sum
from django.utils import timezone
from django.utils.html import format_html
from django.urls import reverse
from django.utils.safestring import mark_safe
from decimal import Decimal

from .models import (
    Farm, ManagementFeeTier, InvestmentPackage,
    UserFarmAccount, PackagePurchase, Payment, CGFActionRequest
)
from core.admin_base import ExportableAdminMixin


class CommercialGoatSummaryAdminMixin:
    change_list_template = "admin/goat_farming/change_list.html"

    def changelist_view(self, request, extra_context=None):
        payments_received = Payment.objects.aggregate(total=Sum("amount"))["total"] or Decimal("0")
        balance_expression = ExpressionWrapper(
            F("total_amount") - F("amount_paid"),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        )
        outstanding_balances = PackagePurchase.objects.filter(
            status__in=("pending", "partial"),
            total_amount__gt=F("amount_paid"),
        ).aggregate(total=Sum(balance_expression))["total"] or Decimal("0")
        from goat_farming.services import purchase_cycle_goats, unsettled_matured_purchases

        matured_purchases = unsettled_matured_purchases(None)
        matured_goats = sum(purchase_cycle_goats(purchase) for purchase in matured_purchases)
        active_herds = UserFarmAccount.objects.filter(is_active=True, current_goats__gt=0)
        pending_requests = CGFActionRequest.objects.filter(status="pending")
        pending_goats = pending_requests.aggregate(total=Sum("goats_count"))["total"] or 0
        context = {
            "commercial_goat_admin_summary": {
                "payments_received": f"UGX {payments_received:,.0f}",
                "outstanding_balances": f"UGX {outstanding_balances:,.0f}",
                "matured_cycles": len(matured_purchases),
                "matured_goats": matured_goats,
                "current_goats": UserFarmAccount.objects.filter(is_active=True).aggregate(
                    total=Sum("current_goats")
                )["total"] or 0,
                "members_with_goats": active_herds.values("user_id").distinct().count(),
                "pending_requests": pending_requests.count(),
                "pending_goats": pending_goats,
                "as_of": timezone.localdate(),
            }
        }
        context.update(extra_context or {})
        return super().changelist_view(request, extra_context=context)


@admin.register(Farm)
class FarmAdmin(ExportableAdminMixin, CommercialGoatSummaryAdminMixin, admin.ModelAdmin):
    list_display = ['name', 'location', 'capacity_display', 'current_goats_display', 'available_capacity_display', 'is_active']
    list_filter = ['is_active']
    search_fields = ['name', 'location']
    
    def capacity_display(self, obj):
        percentage = obj.capacity_percentage
        color = 'red' if percentage > 80 else 'orange' if percentage > 60 else 'green'
        return format_html(
            '<div style="color: {};">{}/{} ({}%)</div>',
            color, obj.current_goats, obj.total_capacity, round(percentage, 1)
        )
    capacity_display.short_description = 'Capacity Usage'
    
    def current_goats_display(self, obj):
        return obj.current_goats
    current_goats_display.short_description = 'Current Goats'
    
    def available_capacity_display(self, obj):
        return obj.available_capacity
    available_capacity_display.short_description = 'Available Space'

@admin.register(ManagementFeeTier)
class ManagementFeeTierAdmin(ExportableAdminMixin, CommercialGoatSummaryAdminMixin, admin.ModelAdmin):
    list_display = ['goat_range', 'annual_fee_display']
    ordering = ['min_goats']
    
    def goat_range(self, obj):
        return f"{obj.min_goats} - {obj.max_goats} goats"
    
    def annual_fee_display(self, obj):
        return f"UGX {float(obj.annual_fee):,.0f}"
    annual_fee_display.short_description = 'Annual Fee'

@admin.register(InvestmentPackage)
class InvestmentPackageAdmin(ExportableAdminMixin, CommercialGoatSummaryAdminMixin, admin.ModelAdmin):
    list_display = [
        'name',
        'goat_count',
        'kids_per_goat',
        'cycle_duration_months',
        'goat_cost_display',
        'management_fee_display',
        'total_cost_display',
        'is_active',
    ]
    list_filter = ['is_active', 'management_fee_tier']
    search_fields = ['name']
    fieldsets = (
        (None, {
            'fields': (
                'name',
                'goat_count',
                'goat_unit_price',
                'kids_per_goat',
                'cycle_duration_months',
                'management_fee_tier',
                'is_active',
            ),
            'description': (
                'Uncheck Active to stop new member purchases. Existing members who already '
                'bought this package keep their goats, cycle duration, and cash-out terms.'
            ),
        }),
    )
    
    def goat_cost_display(self, obj):
        return f"UGX {float(obj.goat_cost):,.0f}"
    goat_cost_display.short_description = 'Goat Cost'
    
    def management_fee_display(self, obj):
        return f"UGX {float(obj.management_fee):,.0f}"
    management_fee_display.short_description = 'Management Fee'
    
    def total_cost_display(self, obj):
        return f"UGX {float(obj.total_cost):,.0f}"
    total_cost_display.short_description = 'Total Cost'

class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    readonly_fields = ['created_at', 'receipt_prefix', 'receipt_number']
    fields = ['receipt_prefix', 'receipt_suffix', 'receipt_number', 'amount', 'payment_method', 'payment_date', 'created_at']

@admin.register(PackagePurchase)
class PackagePurchaseAdmin(ExportableAdminMixin, CommercialGoatSummaryAdminMixin, admin.ModelAdmin):
    list_display = [
        'user', 'farm', 'package', 'total_amount_display',
        'amount_paid_display', 'balance_due_display', 'payment_status',
        'goats_status', 'purchase_date', 'matures_on_display', 'maturity_status_display',
    ]
    list_editable = ['purchase_date']
    list_filter = ['status', 'farm', 'package']
    autocomplete_fields = ('user', 'farm', 'package')
    search_fields = ['user__user__username', 'user__user__first_name', 'user__user__last_name']
    inlines = [PaymentInline]
    actions = ['allocate_goats_action']

    def _fmt_currency(self, value):
        """Return a formatted UGX string for a numeric value (Decimal/float/int)."""
        try:
            # Convert to float then format with thousands separator, no decimals
            formatted = f"{float(value):,.0f}"
        except Exception:
            # Fallback: show raw value as string
            formatted = str(value)
        return f"UGX {formatted}"

    def total_amount_display(self, obj):
        return self._fmt_currency(obj.total_amount)
    total_amount_display.short_description = 'Total Amount'
    total_amount_display.admin_order_field = 'total_amount'

    def amount_paid_display(self, obj):
        return self._fmt_currency(obj.amount_paid)
    amount_paid_display.short_description = 'Amount Paid'
    amount_paid_display.admin_order_field = 'amount_paid'

    def balance_due_display(self, obj):
        balance = obj.balance_due
        # Format as string first to avoid format_html applying numeric format on non-numeric
        formatted_balance = f"{float(balance):,.0f}" if balance is not None else "0"
        color = 'green' if balance == 0 else 'orange' if obj.amount_paid > 0 else 'red'
        return format_html(
            '<span style="color: {};">UGX {}</span>',
            color, formatted_balance
        )
    balance_due_display.short_description = 'Balance Due'
    balance_due_display.admin_order_field = 'total_amount'  # or a more appropriate field

    def payment_status(self, obj):
        colors = {
            'pending': 'red',
            'partial': 'orange',
            'paid': 'green',
            'allocated': 'blue'
        }
        # get_status_display() returns a safe string sometimes; we only insert it as text
        return format_html(
            '<span style="color: {};">{}</span>',
            colors.get(obj.status, 'black'),
            obj.get_status_display()
        )
    payment_status.short_description = 'Payment Status'
    payment_status.admin_order_field = 'status'

    def goats_status(self, obj):
        if obj.goats_allocated > 0:
            # both values are integers, format to string first
            s = f"{obj.goats_allocated}/{obj.package.goat_count} goats allocated"
            return format_html('<span style="color: green;">{}</span>', s)
        elif obj.is_fully_paid:
            return format_html('<span style="color: orange;">Ready for allocation</span>')
        else:
            return format_html('<span style="color: red;">Awaiting payment</span>')
    goats_status.short_description = 'Goat Status'

    def matures_on_display(self, obj):
        from goat_farming.services import maturity_datetime

        matures = maturity_datetime(obj)
        if not matures:
            return '—'
        return matures.strftime('%d %b %Y')
    matures_on_display.short_description = 'Matures on'

    def maturity_status_display(self, obj):
        from goat_farming.services import (
            CGF_ELIGIBLE_STATUSES,
            cycle_progress_pct,
            days_until_maturity,
            is_purchase_matured,
        )

        if obj.settled_at:
            return format_html('<span style="color: #64748b;">Settled</span>')
        if obj.status not in CGF_ELIGIBLE_STATUSES:
            return format_html('<span style="color: #94a3b8;">Not in cycle</span>')
        if is_purchase_matured(obj):
            return format_html('<span style="color: green; font-weight: 600;">Matured</span>')
        days = days_until_maturity(obj)
        pct = cycle_progress_pct(obj)
        label = f'{pct}%'
        if days is not None:
            label = f'{pct}% · {days} days left'
        return format_html('<span style="color: #b45309;">{}</span>', label)
    maturity_status_display.short_description = 'Maturity'

    def allocate_goats_action(self, request, queryset):
        count = 0
        for purchase in queryset:
            if purchase.is_fully_paid and purchase.goats_allocated == 0:
                if purchase.allocate_goats_to_accounts():
                    count += 1

        self.message_user(request, f'Successfully allocated goats for {count} purchases.')
    allocate_goats_action.short_description = 'Allocate goats to accounts'

@admin.register(UserFarmAccount)
class UserFarmAccountAdmin(ExportableAdminMixin, CommercialGoatSummaryAdminMixin, admin.ModelAdmin):
    list_display = [
        'user_display', 'farm', 'current_goats', 'expected_kids', 'is_active',
        'created_at', 'nearest_matures_on_display',
    ]
    list_filter = ['farm', 'is_active', 'created_at']
    autocomplete_fields = ('user', 'farm')
    search_fields = ['user__user__username', 'user__user__first_name', 'user__user__last_name', 'user__account_number']
    ordering = ['farm', 'user']
    list_editable = ['current_goats', 'expected_kids', 'is_active', 'created_at']
    
    def user_display(self, obj):
        """Display user name and their system account number"""
        account_num = obj.user.account_number or "No Account#"
        return format_html(
            '<strong>{}</strong><br><small style="color: #666;">Account: {}</small>',
            obj.user.display_name, account_num
        )
    user_display.short_description = 'User & Account'
    user_display.admin_order_field = 'user'

    def nearest_matures_on_display(self, obj):
        """Nearest unsettled package maturity for this member/farm (purchase_date + 425)."""
        from goat_farming.services import (
            eligible_cycle_queryset,
            is_purchase_matured,
            maturity_datetime,
        )

        purchases = list(
            eligible_cycle_queryset(obj.user, farm_id=obj.farm_id, unsettled_only=True)
        )
        if not purchases:
            return '—'
        active = [p for p in purchases if not is_purchase_matured(p)]
        target = (
            min(active, key=lambda p: (p.purchase_date, p.pk))
            if active
            else min(purchases, key=lambda p: (p.purchase_date, p.pk))
        )
        matures = maturity_datetime(target)
        if not matures:
            return '—'
        label = matures.strftime('%d %b %Y')
        if is_purchase_matured(target):
            return format_html('<span style="color: green;">{} (matured)</span>', label)
        return label
    nearest_matures_on_display.short_description = 'Nearest matures on'

@admin.register(Payment)
class PaymentAdmin(ExportableAdminMixin, CommercialGoatSummaryAdminMixin, admin.ModelAdmin):
    list_display = ['receipt_number', 'purchase_info', 'amount_display', 'payment_method', 'payment_date']
    list_filter = ['payment_method', 'payment_date']
    search_fields = ['receipt_number', 'purchase__user__user__username']
    readonly_fields = ['created_at', 'receipt_prefix', 'receipt_number']
    fieldsets = (
        ('Payment Information', {
            'fields': ('purchase', 'amount', 'payment_method', 'payment_date')
        }),
        ('Receipt Details', {
            'fields': ('receipt_prefix', 'receipt_suffix', 'receipt_number'),
            'description': 'The prefix is auto-generated (RCPT-YYYYMMDD). Enter only the suffix from your receipt book (e.g., DCF001)'
        }),
        ('Additional Information', {
            'fields': ('notes', 'created_at'),
            'classes': ('collapse',)
        })
    )
    
    def purchase_info(self, obj):
        return f"{obj.purchase.user.display_name} - {obj.purchase.package.name}"
    purchase_info.short_description = 'Purchase'
    
    def amount_display(self, obj):
        return f"UGX {float(obj.amount):,.0f}"
    amount_display.short_description = 'Amount'
    
    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if 'receipt_suffix' in form.base_fields:
            # Add example suffix as placeholder
            form.base_fields['receipt_suffix'].widget.attrs.update({
                'placeholder': 'DCF001, DCF002, etc.',
                'style': 'font-family: monospace; font-size: 14px;'
            })
        return form


@admin.register(CGFActionRequest)
class CGFActionRequestAdmin(ExportableAdminMixin, CommercialGoatSummaryAdminMixin, admin.ModelAdmin):
    list_display = [
        'user_full_name',
        'phone_display',
        'account_details_display',
        'farm_display',
        'total_goats_display',
        'request_type_display',
        'goats_count',
        'goats_remaining_display',
        'cash_value_display',
        'get_bank_info',
        'notes_preview',
        'status',
        'created_at',
    ]
    list_filter = ['request_type', 'status', 'farm', 'created_at']
    list_editable = ['status']
    autocomplete_fields = ('user_profile', 'farm')
    search_fields = [
        'user_profile__user__username',
        'user_profile__user__first_name',
        'user_profile__user__last_name',
        'user_profile__account_number',
        'user_profile__whatsapp_number',
        'notes',
    ]
    readonly_fields = [
        'created_at',
        'updated_at',
        'user_full_name',
        'phone_display',
        'account_details_display',
        'farm_display',
        'total_goats_display',
        'goats_remaining_display',
        'cash_value_display',
    ]
    date_hierarchy = 'created_at'
    fieldsets = (
        ('Request Details', {
            'fields': (
                'user_profile',
                'farm',
                'request_type',
                'goats_count',
                'notes',
                'status',
            ),
            'description': 'Review the CGF action request (Sell & Cash Out, Take Goats, or Transfer). Update status to approve, reject, or mark as processed.',
        }),
        ('User & account info (read-only)', {
            'fields': (
                'user_full_name',
                'phone_display',
                'account_details_display',
                'farm_display',
                'total_goats_display',
                'goats_remaining_display',
                'cash_value_display',
            ),
            'description': 'User contact and account details; total goats and remaining (for cash out). All information is downloadable via Export actions on the list.',
        }),
        ('Admin Action', {
            'fields': ('admin_notes', 'processed_at'),
            'description': 'Add notes (e.g. pickup date, transfer details, payment ref) and set processed date when complete.',
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',),
        }),
    )

    def request_type_display(self, obj):
        return obj.get_request_type_display()
    request_type_display.short_description = 'Action Type'
    request_type_display.admin_order_field = 'request_type'

    def farm_display(self, obj):
        if obj.farm_id:
            return obj.farm.name
        accounts = UserFarmAccount.objects.filter(user=obj.user_profile).select_related('farm')
        if not accounts.exists():
            return '—'
        names = [a.farm.name for a in accounts]
        return ', '.join(names) if len(names) <= 2 else f"{names[0]} (+{len(names)-1} more)"
    farm_display.short_description = 'Farm'

    def total_goats_display(self, obj):
        qs = UserFarmAccount.objects.filter(user=obj.user_profile)
        if obj.farm_id:
            qs = qs.filter(farm=obj.farm)
        total = qs.aggregate(total=Sum('current_goats'))['total'] or 0
        return total
    total_goats_display.short_description = 'Total goats'

    def goats_remaining_display(self, obj):
        if obj.request_type != 'sell_cash_out':
            return '—'
        total = self.total_goats_display(obj)
        count = obj.goats_count or 0
        remaining = max(0, total - count)
        return format_html(
            '<span style="color: {};">{} (remaining after cash out)</span>',
            'green' if remaining >= 0 else 'red',
            remaining,
        )
    goats_remaining_display.short_description = 'Goats remaining'

    def cash_value_display(self, obj):
        if obj.request_type in ('sell_cash_out', 'transfer_to_main') and (
            obj.amount is not None or obj.goats_count
        ):
            return f'UGX {obj.cash_value:,.0f}'
        return '—'
    cash_value_display.short_description = 'Cash / Transfer Value'

    def notes_preview(self, obj):
        if obj.notes:
            return obj.notes[:40] + '...' if len(obj.notes) > 40 else obj.notes
        return '—'
    notes_preview.short_description = 'User Notes'

    def user_full_name(self, obj):
        profile = obj.user_profile
        user = profile.user
        name = f"{user.first_name or ''} {user.last_name or ''}".strip()
        return name or user.get_username()
    user_full_name.short_description = 'Full Name'
    user_full_name.admin_order_field = 'user_profile__user__last_name'

    def phone_display(self, obj):
        profile = obj.user_profile
        number = getattr(profile, 'whatsapp_number', None)
        if number:
            return str(number)
        return '—'
    phone_display.short_description = 'Phone (WhatsApp)'

    def account_details_display(self, obj):
        profile = obj.user_profile
        acct = profile.account_number or '—'
        parts = [f"Account: {acct}"]
        if profile.bank_name and profile.bank_account_number:
            parts.append(f"Bank: {profile.bank_name} | {profile.bank_account_number}")
            if profile.bank_account_name:
                parts.append(f"Name: {profile.bank_account_name}")
        return ' | '.join(parts)
    account_details_display.short_description = 'Account details'

    def get_bank_info(self, obj):
        profile = obj.user_profile
        if profile.bank_name and profile.bank_account_number:
            account_name = profile.bank_account_name or 'N/A'
            return f"{profile.bank_name} | {profile.bank_account_number} | {account_name}"
        return 'Not provided'
    get_bank_info.short_description = 'Bank Details'

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user_profile__user', 'farm')
