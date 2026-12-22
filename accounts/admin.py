from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import Http404
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from .models import (
    UserProfile,
    Project,
    AccountNumberCounter,
    WithdrawalRequest,
    GWCContribution,
    ProjectAccessRequest,
    StatementEmailPreference,
    MemberEmailNotification,
    StaffAnnouncement,
    MemberNotification,
)
from core.admin_base import ExportableAdminMixin


class AuthenticationAuthorizationSummaryAdminMixin:
    change_list_template = "admin/accounts/auth_summary_change_list.html"

    def changelist_view(self, request, extra_context=None):
        privileged = User.objects.filter(
            Q(is_staff=True) | Q(is_superuser=True) | Q(profile__is_admin=True)
        ).distinct().count()
        context = {
            "auth_admin_summary": {
                "active_accounts": User.objects.filter(is_active=True).count(),
                "unverified_profiles": UserProfile.objects.filter(is_verified=False).count(),
                "disabled_accounts": User.objects.filter(is_active=False).count(),
                "never_signed_in": User.objects.filter(
                    is_active=True, last_login__isnull=True
                ).count(),
                "pending_project_requests": ProjectAccessRequest.objects.filter(
                    status=ProjectAccessRequest.STATUS_PENDING
                ).count(),
                "privileged_accounts": privileged,
                "project_access_grants": UserProfile.projects.through.objects.count(),
                "as_of": timezone.localdate(),
            }
        }
        context.update(extra_context or {})
        return super().changelist_view(request, extra_context=context)


class ProjectAccessListFilter(admin.SimpleListFilter):
    """Filter users by project access (for User admin)."""
    title = _('Project access')
    parameter_name = 'project'

    def lookups(self, request, model_admin):
        projects = Project.objects.all().order_by('name')
        lookups = [(p.id, p.name) for p in projects]
        lookups.insert(0, ('_none_', _('No project access')))
        return lookups

    def queryset(self, request, queryset):
        value = self.value()
        if value == '_none_':
            return queryset.annotate(project_count=Count('profile__projects')).filter(project_count=0)
        if value:
            return queryset.filter(profile__projects__id=value).distinct()
        return queryset


class UserProfileProjectAccessListFilter(admin.SimpleListFilter):
    """Filter user profiles by project access."""
    title = _('Project access')
    parameter_name = 'project'

    def lookups(self, request, model_admin):
        projects = Project.objects.all().order_by('name')
        lookups = [(p.id, p.name) for p in projects]
        lookups.insert(0, ('_none_', _('No project access')))
        return lookups

    def queryset(self, request, queryset):
        value = self.value()
        if value == '_none_':
            return queryset.annotate(project_count=Count('projects')).filter(project_count=0)
        if value:
            return queryset.filter(projects__id=value).distinct()
        return queryset


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = 'Profile'
    fields = (
        'photo', 'whatsapp_number', 'national_id', 'tin_number', 'birthdate', 
        'address', 'bio', 'account_number', 'bank_name', 'bank_account_number', 
        'bank_account_name', 'is_verified', 'is_admin', 'is_mcs_staff', 'projects'
    )
    readonly_fields = ('account_number', 'created_at', 'updated_at')
    filter_horizontal = ('projects',)
    
    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        # Ensure the projects field uses the proper ManyToMany widget
        if 'projects' in form.base_fields:
            form.base_fields['projects'].widget.can_add_related = True
            form.base_fields['projects'].widget.can_change_related = True
            form.base_fields['projects'].widget.can_delete_related = False
        return form


def format_user_autocomplete_label(user) -> str:
    """Display name for admin autocomplete and FK dropdowns."""
    name = user.get_full_name().strip()
    username = user.get_username()
    acct = ""
    if hasattr(user, "profile") and user.profile and user.profile.account_number:
        acct = f" · {user.profile.account_number}"
    if name:
        return f"{name} ({username}){acct}"
    return f"{username}{acct}"


def format_userprofile_autocomplete_label(profile) -> str:
    """Display name for UserProfile FK autocomplete (member picker)."""
    return format_user_autocomplete_label(profile.user)


class UserAdmin(AuthenticationAuthorizationSummaryAdminMixin, BaseUserAdmin):
    inlines = (UserProfileInline,)
    list_display = (
        'username',
        'email',
        'first_name',
        'last_name',
        'is_staff',
        'get_account_number',
        'get_verification_status',
        'get_pending_project_requests',
    )
    list_filter = ('is_staff', 'is_superuser', 'is_active', 'profile__is_verified', 'profile__is_admin', ProjectAccessListFilter)
    search_fields = ('username', 'first_name', 'last_name', 'email', 'profile__account_number', 'profile__whatsapp_number')
    ordering = ('last_name', 'first_name', 'username')

    def get_autocomplete_label(self, obj):
        return format_user_autocomplete_label(obj)
    
    def get_account_number(self, obj):
        if hasattr(obj, 'profile'):
            return obj.profile.account_number
        return 'No Profile'
    get_account_number.short_description = 'Account Number'
    
    def get_verification_status(self, obj):
        if hasattr(obj, 'profile'):
            if obj.profile.is_verified:
                return '✅ Verified'
            return '⏳ Pending'
        return '❌ No Profile'
    get_verification_status.short_description = 'Status'

    def get_pending_project_requests(self, obj):
        if not hasattr(obj, "profile"):
            return "—"
        pending = obj.profile.project_access_requests.filter(
            status=ProjectAccessRequest.STATUS_PENDING,
        ).count()
        return pending if pending else "—"

    get_pending_project_requests.short_description = "Pending group requests"


class ProjectAccessRequestAdminForm(forms.ModelForm):
    class Meta:
        model = ProjectAccessRequest
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        status = cleaned.get("status")
        admin_notes = (cleaned.get("admin_notes") or "").strip()
        if status == ProjectAccessRequest.STATUS_REJECTED and not admin_notes:
            raise ValidationError(
                {"admin_notes": "Provide a reason when rejecting a request."}
            )
        return cleaned


@admin.register(ProjectAccessRequest)
class ProjectAccessRequestAdmin(AuthenticationAuthorizationSummaryAdminMixin, admin.ModelAdmin):
    form = ProjectAccessRequestAdminForm
    list_display = (
        "user_profile",
        "project",
        "status",
        "member_notes_preview",
        "created_at",
        "processed_at",
    )
    list_filter = ("status", "project", "created_at")
    list_editable = ("status",)
    search_fields = (
        "user_profile__user__username",
        "user_profile__user__first_name",
        "user_profile__user__last_name",
        "user_profile__account_number",
        "project__name",
        "member_notes",
        "admin_notes",
    )
    readonly_fields = ("created_at", "updated_at", "processed_at", "processed_by")
    autocomplete_fields = ("user_profile",)
    date_hierarchy = "created_at"
    fieldsets = (
        (
            "Request",
            {
                "fields": (
                    "user_profile",
                    "project",
                    "member_notes",
                    "status",
                ),
            },
        ),
        (
            "Admin decision",
            {
                "fields": ("admin_notes", "processed_at", "processed_by"),
                "description": (
                    "Approving grants project access on the member profile. "
                    "Rejecting requires a reason in Admin notes (shown to the member)."
                ),
            },
        ),
        (
            "Timestamps",
            {
                "fields": ("created_at", "updated_at"),
                "classes": ("collapse",),
            },
        ),
    )

    def member_notes_preview(self, obj):
        if not obj.member_notes:
            return "—"
        text = obj.member_notes.strip()
        return text[:60] + "…" if len(text) > 60 else text

    member_notes_preview.short_description = "Member notes"

    def save_model(self, request, obj, form, change):
        old_status = None
        if change and obj.pk:
            try:
                old_status = ProjectAccessRequest.objects.get(pk=obj.pk).status
            except ProjectAccessRequest.DoesNotExist:
                pass

        if (
            obj.status == ProjectAccessRequest.STATUS_REJECTED
            and old_status != ProjectAccessRequest.STATUS_REJECTED
            and not (obj.admin_notes or "").strip()
        ):
            self.message_user(
                request,
                "Provide a reason in Admin notes when rejecting a project access request.",
                messages.ERROR,
            )
            obj.status = old_status or ProjectAccessRequest.STATUS_PENDING
            super().save_model(request, obj, form, change)
            return

        if obj.status == ProjectAccessRequest.STATUS_APPROVED and old_status != ProjectAccessRequest.STATUS_APPROVED:
            obj.user_profile.projects.add(obj.project)
            obj.processed_at = timezone.now()
            obj.processed_by = request.user

        if obj.status == ProjectAccessRequest.STATUS_REJECTED and old_status != ProjectAccessRequest.STATUS_REJECTED:
            obj.processed_at = timezone.now()
            obj.processed_by = request.user

        super().save_model(request, obj, form, change)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "user_profile__user",
            "project",
        )


@admin.register(UserProfile)
class UserProfileAdmin(
    ExportableAdminMixin,
    AuthenticationAuthorizationSummaryAdminMixin,
    admin.ModelAdmin,
):
    list_display = (
        'user',
        'get_full_name',
        'get_email',
        'whatsapp_number',
        'account_number',
        'get_bank_info',
        'get_projects',
        'is_verified',
        'is_admin',
        'is_mcs_staff',
        'get_pending_project_requests_count',
        'created_at',
    )
    list_filter = ('is_verified', 'is_admin', 'is_mcs_staff', UserProfileProjectAccessListFilter, 'created_at', 'bank_name')
    search_fields = ('user__username', 'user__first_name', 'user__last_name', 'user__email', 'account_number', 'whatsapp_number', 'bank_name', 'bank_account_number', 'bank_account_name')
    autocomplete_fields = ('user',)
    filter_horizontal = ('projects',)

    def get_autocomplete_label(self, obj):
        return format_userprofile_autocomplete_label(obj)
    fieldsets = (
        ('User Information', {
            'fields': ('user', 'photo', 'account_number', 'savings_overview_link')
        }),
        ('Personal Details', {
            'fields': ('whatsapp_number', 'national_id', 'tin_number', 'birthdate', 'address', 'bio')
        }),
        ('Bank Account Information', {
            'fields': ('bank_name', 'bank_account_number', 'bank_account_name'),
            'description': 'Bank account details used for withdrawals and payments. Admin will use these to send money to users.'
        }),
        ('Status & Permissions', {
            'fields': ('is_verified', 'is_admin', 'is_mcs_staff', 'projects'),
            'description': 'Mark MCS staff so loan eligibility can apply the 1% staff interest rate.',
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )

    readonly_fields = ('account_number', 'created_at', 'updated_at', 'savings_overview_link')

    def get_urls(self):
        custom_urls = [
            path(
                '<path:object_id>/savings-overview/',
                self.admin_site.admin_view(self.member_savings_overview_view),
                name='accounts_userprofile_savings_overview',
            ),
        ]
        return custom_urls + super().get_urls()

    @admin.display(description='Member savings')
    def savings_overview_link(self, obj):
        if not obj or not obj.pk:
            return 'Save the member profile before opening the overview.'
        url = reverse(
            'admin:accounts_userprofile_savings_overview', args=(obj.pk,)
        )
        return format_html('<a class="button" href="{}">Open GWC &amp; 52WSC overview</a>', url)

    def member_savings_overview_view(self, request, object_id):
        profile = self.get_object(request, object_id)
        if profile is None:
            raise Http404('Member profile not found.')
        if not self.has_view_or_change_permission(request, profile):
            raise Http404

        from gwc.models import GWCFixedDeposit, GWCInterestRedemption
        from savings_52_weeks.models import Investment, SavingsCycle, SavingsTransaction

        sensitive_models = (
            GWCFixedDeposit,
            GWCInterestRedemption,
            SavingsCycle,
            SavingsTransaction,
            Investment,
        )
        for model in sensitive_models:
            model_admin = self.admin_site._registry.get(model)
            if not model_admin or not model_admin.has_view_or_change_permission(request):
                raise Http404

        from .admin_member_savings import build_member_savings_overview

        context = {
            **self.admin_site.each_context(request),
            **build_member_savings_overview(profile),
            'title': 'Member savings overview',
            'opts': self.model._meta,
            'original': profile,
            'profile': profile,
            'has_view_permission': True,
            'back_url': reverse('admin:accounts_userprofile_change', args=(profile.pk,)),
        }
        return TemplateResponse(
            request,
            'admin/accounts/member_savings_overview.html',
            context,
        )
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user').prefetch_related('projects')
    
    def get_full_name(self, obj):
        """Member's full name from the linked User record."""
        return obj.user.get_full_name() or '—'
    get_full_name.short_description = 'Full Name'
    get_full_name.admin_order_field = 'user__last_name'

    def get_email(self, obj):
        return obj.user.email or '—'
    get_email.short_description = 'Email'
    get_email.admin_order_field = 'user__email'

    def get_projects(self, obj):
        """Display projects as a comma-separated list"""
        projects = obj.projects.all()
        if projects:
            return ', '.join([project.name for project in projects])
        return 'No projects'
    get_projects.short_description = 'Groups / Projects'

    def get_pending_project_requests_count(self, obj):
        pending = obj.project_access_requests.filter(
            status=ProjectAccessRequest.STATUS_PENDING,
        ).count()
        return pending if pending else "—"

    get_pending_project_requests_count.short_description = "Pending group requests"
    
    def get_bank_info(self, obj):
        """Display bank account information (bank, number, account name)"""
        if obj.bank_name and obj.bank_account_number:
            parts = f"{obj.bank_name} - {obj.bank_account_number}"
            if obj.bank_account_name:
                parts += f" ({obj.bank_account_name})"
            return parts
        return 'Not provided'
    get_bank_info.short_description = 'Bank Account'
    
    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        # Ensure the projects field uses the proper ManyToMany widget
        if 'projects' in form.base_fields:
            form.base_fields['projects'].widget.can_add_related = True
            form.base_fields['projects'].widget.can_change_related = True
            form.base_fields['projects'].widget.can_delete_related = False
        return form
    
    def credit_main_account_action(self, request, queryset):
        """Intermediate admin action: credit ONE selected member's main account."""
        from decimal import Decimal, InvalidOperation

        from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
        from django.shortcuts import redirect
        from django.template.response import TemplateResponse

        from main_account.services import credit_member, posted_balance

        if queryset.count() != 1:
            self.message_user(
                request,
                "Select exactly one member to credit their main account.",
                level=messages.ERROR,
            )
            return None

        profile = queryset.select_related("user").first()

        if "apply" in request.POST:
            raw_amount = (request.POST.get("amount") or "").strip()
            source_label = (request.POST.get("source_label") or "").strip()
            description = (request.POST.get("description") or "").strip()
            try:
                amount = Decimal(raw_amount)
            except (InvalidOperation, ValueError):
                self.message_user(request, "Enter a valid credit amount.", level=messages.ERROR)
                return None
            try:
                tx = credit_member(
                    profile,
                    amount,
                    source_label=source_label or "Admin credit",
                    description=description,
                    created_by=request.user,
                )
            except ValueError as exc:
                self.message_user(request, str(exc), level=messages.ERROR)
                return None
            self.message_user(
                request,
                f"Credited UGX {tx.amount:,.0f} to {profile}. "
                f"New main account balance: UGX {tx.balance_after:,.0f}.",
                level=messages.SUCCESS,
            )
            return redirect(request.get_full_path())

        context = {
            **self.admin_site.each_context(request),
            "title": "Credit main account",
            "profile": profile,
            "queryset": queryset,
            "current_balance": posted_balance(profile),
            "action_checkbox_name": ACTION_CHECKBOX_NAME,
            "opts": self.model._meta,
        }
        return TemplateResponse(
            request,
            "admin/accounts/credit_main_account.html",
            context,
        )

    credit_main_account_action.short_description = "Credit selected member's main account…"

    def get_actions(self, request):
        """Add custom export actions for 52WSC users"""
        actions = super().get_actions(request)
        
        # Wrap instance methods to match Django's expected signature (modeladmin, request, queryset)
        def export_52wsc_csv_wrapper(modeladmin, request, queryset):
            return self.export_52wsc_users_csv(request, queryset)
        export_52wsc_csv_wrapper.short_description = "Export 52WSC users report (CSV)"
        
        def export_52wsc_excel_wrapper(modeladmin, request, queryset):
            return self.export_52wsc_users_excel(request, queryset)
        export_52wsc_excel_wrapper.short_description = "Export 52WSC users report (Excel)"
        
        def export_52wsc_pdf_wrapper(modeladmin, request, queryset):
            return self.export_52wsc_users_pdf(request, queryset)
        export_52wsc_pdf_wrapper.short_description = "Export 52WSC users report (PDF)"
        
        actions['export_52wsc_users_csv'] = (
            export_52wsc_csv_wrapper,
            'export_52wsc_users_csv',
            export_52wsc_csv_wrapper.short_description
        )
        actions['export_52wsc_users_excel'] = (
            export_52wsc_excel_wrapper,
            'export_52wsc_users_excel',
            export_52wsc_excel_wrapper.short_description
        )
        actions['export_52wsc_users_pdf'] = (
            export_52wsc_pdf_wrapper,
            'export_52wsc_users_pdf',
            export_52wsc_pdf_wrapper.short_description
        )

        def credit_main_account_wrapper(modeladmin, request, queryset):
            return self.credit_main_account_action(request, queryset)

        credit_main_account_wrapper.short_description = (
            self.credit_main_account_action.short_description
        )
        actions["credit_main_account_action"] = (
            credit_main_account_wrapper,
            "credit_main_account_action",
            credit_main_account_wrapper.short_description,
        )
        
        return actions
    
    def _get_52wsc_users_data(self):
        """Helper method to get 52WSC users data"""
        # Get all users with the 52 Weeks Saving Challenge project
        try:
            project = Project.objects.get(name='52 Weeks Saving Challenge')
            profiles = UserProfile.objects.filter(projects=project).select_related('user').order_by('user__last_name', 'user__first_name')
        except Project.DoesNotExist:
            profiles = UserProfile.objects.none()
        
        headers = [
            'Full Name',
            'Amount Saved',
            'Interest Earned',
            'Total Savings and Interest',
            'Account Number',
            'Phone Number'
        ]
        
        data = []
        for profile in profiles:
            user = profile.user
            full_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or user.get_username()
            amount_saved = profile.get_amount_saved()
            interest_earned = profile.get_total_interest_earned()
            total_savings = profile.get_total_savings()
            
            row = [
                full_name,
                f"{amount_saved:,.2f}",
                f"{interest_earned:,.2f}",
                f"{total_savings:,.2f}",
                profile.account_number or '',
                str(profile.whatsapp_number) if profile.whatsapp_number else ''
            ]
            data.append(row)
        
        return headers, data
    
    def export_52wsc_users_csv(self, request, queryset):
        """
        Export all 52WSC users as CSV with their savings and interest data.
        Note: queryset parameter is ignored - this exports ALL 52WSC users.
        """
        import csv
        from django.http import HttpResponse
        from datetime import datetime
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"52wsc_users_report_{timestamp}.csv"
        
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response.write('\ufeff')  # UTF-8 BOM for Excel compatibility
        
        writer = csv.writer(response)
        headers, data = self._get_52wsc_users_data()
        
        writer.writerow(headers)
        for row in data:
            writer.writerow(row)
        
        return response
    
    export_52wsc_users_csv.short_description = "Export 52WSC users report (CSV)"
    
    def export_52wsc_users_excel(self, request, queryset):
        """
        Export all 52WSC users as Excel with their savings and interest data.
        Note: queryset parameter is ignored - this exports ALL 52WSC users.
        """
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, Alignment, PatternFill
            from openpyxl.utils import get_column_letter
        except ImportError:
            # Fallback to CSV if openpyxl not installed
            return self.export_52wsc_users_csv(request, queryset)
        
        from django.http import HttpResponse
        from datetime import datetime
        from io import BytesIO
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"52wsc_users_report_{timestamp}.xlsx"
        
        # Create workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "52WSC Users Report"
        
        headers, data = self._get_52wsc_users_data()
        
        # Write header row with styling
        for col_num, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_num, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        
        # Write data rows
        for row_num, row_data in enumerate(data, 2):
            for col_num, value in enumerate(row_data, 1):
                cell = ws.cell(row=row_num, column=col_num, value=value)
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        
        # Auto-adjust column widths
        for col_num in range(1, len(headers) + 1):
            column_letter = get_column_letter(col_num)
            max_length = len(headers[col_num - 1])
            for row in range(2, ws.max_row + 1):
                cell_value = ws[f'{column_letter}{row}'].value
                if cell_value:
                    max_length = max(max_length, len(str(cell_value)))
            ws.column_dimensions[column_letter].width = min(max_length + 2, 50)
        
        # Save to BytesIO
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        
        response = HttpResponse(
            output.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        
        return response
    
    export_52wsc_users_excel.short_description = "Export 52WSC users report (Excel)"
    
    def export_52wsc_users_pdf(self, request, queryset):
        """
        Export all 52WSC users as PDF with their savings and interest data.
        Note: queryset parameter is ignored - this exports ALL 52WSC users.
        """
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape as rl_landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.lib.units import inch
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        except ImportError:
            # Fallback to CSV if reportlab not installed
            return self.export_52wsc_users_csv(request, queryset)
        
        from django.http import HttpResponse
        from datetime import datetime
        from io import BytesIO
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"52wsc_users_report_{timestamp}.pdf"
        
        # Create PDF
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=rl_landscape(A4))
        elements = []
        
        # Add title
        styles = getSampleStyleSheet()
        title_style = styles['Heading1']
        elements.append(Paragraph("52 Weeks Saving Challenge - Users Report", title_style))
        elements.append(Spacer(1, 0.25 * inch))
        
        headers, data = self._get_52wsc_users_data()
        
        # Prepare table data
        table_data = [headers]
        # Limit to 100 rows for PDF performance
        for row in data[:100]:
            # Truncate long values for PDF display
            truncated_row = []
            for value in row:
                if isinstance(value, str) and len(value) > 40:
                    truncated_row.append(value[:37] + '...')
                else:
                    truncated_row.append(value)
            table_data.append(truncated_row)
        
        # Create table
        table = Table(table_data)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4472C4')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 8),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
            ('TOPPADDING', (0, 0), (-1, 0), 8),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 1), (-1, -1), 7),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.lightgrey]),
        ]))
        
        elements.append(table)
        
        # Add footer with metadata
        elements.append(Spacer(1, 0.25 * inch))
        total_count = len(data)
        displayed_count = min(total_count, 100)
        footer_text = f"Generated on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Total Records: {total_count}"
        if displayed_count < total_count:
            footer_text += f" | Displayed: {displayed_count} (PDF limited to 100 rows)"
        elements.append(Paragraph(footer_text, styles['Normal']))
        
        # Build PDF
        doc.build(elements)
        
        buffer.seek(0)
        response = HttpResponse(buffer.read(), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        
        return response
    
    export_52wsc_users_pdf.short_description = "Export 52WSC users report (PDF)"


@admin.register(Project)
class ProjectAdmin(
    ExportableAdminMixin,
    AuthenticationAuthorizationSummaryAdminMixin,
    admin.ModelAdmin,
):
    list_display = ('name', 'description', 'get_member_count')
    search_fields = ('name', 'description')
    
    def get_member_count(self, obj):
        return obj.members.count()
    get_member_count.short_description = 'Members'
    
    fieldsets = (
        ('Project Information', {
            'fields': ('name', 'description')
        }),
    )


@admin.register(AccountNumberCounter)
class AccountNumberCounterAdmin(admin.ModelAdmin):
    list_display = ('id', 'created_at')
    readonly_fields = ('created_at',)
    
    def has_add_permission(self, request):
        # Only allow one counter instance
        return not AccountNumberCounter.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        # Prevent deletion of the counter
        return False


# Re-register UserAdmin
admin.site.unregister(User)
admin.site.register(User, UserAdmin)


@admin.register(WithdrawalRequest)
class WithdrawalRequestAdmin(ExportableAdminMixin, admin.ModelAdmin):
    """
    Legacy direct 52WSC withdrawals. New flow: matured 52WSC → Main Account
    (no approval) → Main Account withdrawal (bank payout approval).
    """

    list_display = (
        'user_profile',
        'amount_display',
        'reason_preview',
        'status',
        'created_at',
        'get_bank_info',
        'link_to_profile',
    )
    list_filter = ('status', 'created_at')
    autocomplete_fields = ('user_profile',)
    search_fields = (
        'user_profile__user__username',
        'user_profile__user__first_name',
        'user_profile__user__last_name',
        'user_profile__account_number',
    )
    readonly_fields = (
        'user_profile',
        'amount',
        'reason',
        'status',
        'created_at',
        'updated_at',
        'get_bank_info',
        'admin_notes',
        'processed_at',
    )
    date_hierarchy = 'created_at'
    fieldsets = (
        ('Legacy request (read-only)', {
            'fields': ('user_profile', 'amount', 'reason', 'status'),
            'description': (
                'Historical 52WSC direct withdrawal requests. '
                'Matured 52WSC transfers to Main Account do not need approval. '
                'Bank payouts are processed under Main Account → Main account withdrawals. '
                'Project refunds that need approval live under Real Estate.'
            ),
        }),
        ('Bank Account (from user profile)', {
            'fields': ('get_bank_info',),
        }),
        ('Admin notes', {
            'fields': ('admin_notes', 'processed_at'),
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',),
        }),
    )

    def has_add_permission(self, request):
        return False

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context['title'] = (
            'Legacy 52WSC withdrawal requests (historical). '
            'Use Main Account for bank payouts; project→main transfers are instant.'
        )
        return super().changelist_view(request, extra_context=extra_context)
    
    def amount_display(self, obj):
        return f"UGX {obj.amount:,.0f}"
    amount_display.short_description = 'Amount'

    def reason_preview(self, obj):
        if obj.reason:
            return obj.reason[:50] + '...' if len(obj.reason) > 50 else obj.reason
        return '—'
    reason_preview.short_description = 'Reason'

    def link_to_profile(self, obj):
        from django.utils.html import format_html
        from django.urls import reverse
        url = reverse('admin:accounts_userprofile_change', args=[obj.user_profile.id])
        return format_html('<a href="{}">View Profile</a>', url)
    link_to_profile.short_description = 'User'

    def get_bank_info(self, obj):
        """Display bank account information from user profile"""
        profile = obj.user_profile
        if profile.bank_name and profile.bank_account_number:
            account_name = profile.bank_account_name or 'N/A'
            return f"{profile.bank_name} | {profile.bank_account_number} | {account_name}"
        return 'Not provided'
    get_bank_info.short_description = 'Bank Account'

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user_profile__user')
    
    def get_actions(self, request):
        """Add custom export actions along with mixin actions"""
        actions = super().get_actions(request)
        
        # Add custom export actions - wrap instance methods to match Django's expected signature (modeladmin, request, queryset)
        def export_csv_wrapper(modeladmin, request, queryset):
            return self.export_withdrawal_requests_csv(request, queryset)
        export_csv_wrapper.short_description = "Export withdrawal requests with full details (CSV)"
        
        def export_excel_wrapper(modeladmin, request, queryset):
            return self.export_withdrawal_requests_excel(request, queryset)
        export_excel_wrapper.short_description = "Export withdrawal requests with full details (Excel)"
        
        def export_pdf_wrapper(modeladmin, request, queryset):
            return self.export_withdrawal_requests_pdf(request, queryset)
        export_pdf_wrapper.short_description = "Export withdrawal requests with full details (PDF)"
        
        actions['export_withdrawal_requests_csv'] = (
            export_csv_wrapper,
            'export_withdrawal_requests_csv',
            export_csv_wrapper.short_description
        )
        actions['export_withdrawal_requests_excel'] = (
            export_excel_wrapper,
            'export_withdrawal_requests_excel',
            export_excel_wrapper.short_description
        )
        actions['export_withdrawal_requests_pdf'] = (
            export_pdf_wrapper,
            'export_withdrawal_requests_pdf',
            export_pdf_wrapper.short_description
        )
        
        return actions
    
    def _get_withdrawal_data(self, queryset):
        """Helper method to get withdrawal data in a consistent format"""
        headers = [
            'Username',
            'First Name',
            'Last Name',
            'Phone Number',
            'Amount Saved',
            'Interest Earned',
            'Total Savings and Interest',
            'Amount Requested to Withdraw',
            'Bank Name',
            'Bank Account Number',
            'Bank Account Name',
            'Status',
            'Request Date',
            'Reason'
        ]
        
        data = []
        for withdrawal in queryset:
            profile = withdrawal.user_profile
            user = profile.user
            
            # Get financial information
            amount_saved = profile.get_amount_saved()
            interest_earned = profile.get_total_interest_earned()
            total_savings = profile.get_total_savings()
            
            row = [
                user.username or '',
                user.first_name or '',
                user.last_name or '',
                str(profile.whatsapp_number) if profile.whatsapp_number else '',
                f"{amount_saved:,.2f}",
                f"{interest_earned:,.2f}",
                f"{total_savings:,.2f}",
                f"{withdrawal.amount:,.2f}",
                profile.bank_name or '',
                profile.bank_account_number or '',
                profile.bank_account_name or '',
                withdrawal.get_status_display(),
                withdrawal.created_at.strftime('%Y-%m-%d %H:%M:%S') if withdrawal.created_at else '',
                withdrawal.reason or ''
            ]
            data.append(row)
        
        return headers, data
    
    def export_withdrawal_requests_csv(self, request, queryset):
        """
        Export withdrawal requests as CSV with all user and financial details.
        """
        import csv
        from django.http import HttpResponse
        from datetime import datetime
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"withdrawal_requests_{timestamp}.csv"
        
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response.write('\ufeff')  # UTF-8 BOM for Excel compatibility
        
        writer = csv.writer(response)
        headers, data = self._get_withdrawal_data(queryset)
        
        writer.writerow(headers)
        for row in data:
            writer.writerow(row)
        
        return response
    
    export_withdrawal_requests_csv.short_description = "Export withdrawal requests with full details (CSV)"
    
    def export_withdrawal_requests_excel(self, request, queryset):
        """
        Export withdrawal requests as Excel with all user and financial details.
        """
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, Alignment, PatternFill
            from openpyxl.utils import get_column_letter
        except ImportError:
            # Fallback to CSV if openpyxl not installed
            return self.export_withdrawal_requests_csv(request, queryset)
        
        from django.http import HttpResponse
        from datetime import datetime
        from io import BytesIO
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"withdrawal_requests_{timestamp}.xlsx"
        
        # Create workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Withdrawal Requests"
        
        headers, data = self._get_withdrawal_data(queryset)
        
        # Write header row with styling
        for col_num, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_num, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        
        # Write data rows
        for row_num, row_data in enumerate(data, 2):
            for col_num, value in enumerate(row_data, 1):
                cell = ws.cell(row=row_num, column=col_num, value=value)
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        
        # Auto-adjust column widths
        for col_num in range(1, len(headers) + 1):
            column_letter = get_column_letter(col_num)
            max_length = len(headers[col_num - 1])
            for row in range(2, ws.max_row + 1):
                cell_value = ws[f'{column_letter}{row}'].value
                if cell_value:
                    max_length = max(max_length, len(str(cell_value)))
            ws.column_dimensions[column_letter].width = min(max_length + 2, 50)
        
        # Save to BytesIO
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        
        response = HttpResponse(
            output.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        
        return response
    
    export_withdrawal_requests_excel.short_description = "Export withdrawal requests with full details (Excel)"
    
    def export_withdrawal_requests_pdf(self, request, queryset):
        """
        Export withdrawal requests as PDF with all user and financial details.
        """
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape as rl_landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.lib.units import inch
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        except ImportError:
            # Fallback to CSV if reportlab not installed
            return self.export_withdrawal_requests_csv(request, queryset)
        
        from django.http import HttpResponse
        from datetime import datetime
        from io import BytesIO
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"withdrawal_requests_{timestamp}.pdf"
        
        # Create PDF
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=rl_landscape(A4))
        elements = []
        
        # Add title
        styles = getSampleStyleSheet()
        title_style = styles['Heading1']
        elements.append(Paragraph("Withdrawal Requests Report", title_style))
        elements.append(Spacer(1, 0.25 * inch))
        
        headers, data = self._get_withdrawal_data(queryset)
        
        # Prepare table data
        table_data = [headers]
        # Limit to 100 rows for PDF performance
        for row in data[:100]:
            # Truncate long values for PDF display
            truncated_row = []
            for value in row:
                if isinstance(value, str) and len(value) > 40:
                    truncated_row.append(value[:37] + '...')
                else:
                    truncated_row.append(value)
            table_data.append(truncated_row)
        
        # Create table
        table = Table(table_data)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4472C4')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 8),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
            ('TOPPADDING', (0, 0), (-1, 0), 8),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 1), (-1, -1), 7),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.lightgrey]),
        ]))
        
        elements.append(table)
        
        # Add footer with metadata
        elements.append(Spacer(1, 0.25 * inch))
        total_count = queryset.count()
        displayed_count = min(total_count, 100)
        footer_text = f"Generated on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Total Records: {total_count}"
        if displayed_count < total_count:
            footer_text += f" | Displayed: {displayed_count} (PDF limited to 100 rows)"
        elements.append(Paragraph(footer_text, styles['Normal']))
        
        # Build PDF
        doc.build(elements)
        
        buffer.seek(0)
        response = HttpResponse(buffer.read(), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        
        return response
    
    export_withdrawal_requests_pdf.short_description = "Export withdrawal requests with full details (PDF)"


@admin.register(GWCContribution)
class GWCContributionAdmin(ExportableAdminMixin, admin.ModelAdmin):
    list_display = ('user_profile', 'amount_display', 'group_type', 'status', 'created_at', 'link_to_profile')
    list_filter = ('status', 'group_type', 'created_at')
    list_editable = ('status',)
    autocomplete_fields = ('user_profile',)
    search_fields = ('user_profile__user__username', 'user_profile__user__first_name', 'user_profile__user__last_name', 'user_profile__account_number')
    readonly_fields = ('created_at', 'updated_at')
    date_hierarchy = 'created_at'
    fieldsets = (
        ('Contribution Details', {
            'fields': ('user_profile', 'amount', 'group_type', 'status'),
            'description': 'Review the GWC contribution request. Update status to approve, reject, or mark as processed.'
        }),
        ('Admin Action', {
            'fields': ('admin_notes', 'processed_at'),
            'description': 'Add notes and set processed date when the contribution has been applied.'
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )

    def amount_display(self, obj):
        return f"UGX {obj.amount:,.0f}"
    amount_display.short_description = 'Amount'

    def link_to_profile(self, obj):
        from django.utils.html import format_html
        from django.urls import reverse
        url = reverse('admin:accounts_userprofile_change', args=[obj.user_profile.id])
        return format_html('<a href="{}">View Profile</a>', url)
    link_to_profile.short_description = 'User'
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user_profile__user')


@admin.register(StatementEmailPreference)
class StatementEmailPreferenceAdmin(admin.ModelAdmin):
    list_display = (
        "user_profile",
        "enabled",
        "include_main_account",
        "project_count",
        "updated_at",
    )
    list_filter = ("enabled", "include_main_account", "updated_at")
    search_fields = (
        "user_profile__user__username",
        "user_profile__user__email",
        "user_profile__account_number",
    )
    autocomplete_fields = ("user_profile",)
    filter_horizontal = ("projects",)
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="Projects")
    def project_count(self, obj):
        return obj.projects.count()


@admin.register(MemberEmailNotification)
class MemberEmailNotificationAdmin(admin.ModelAdmin):
    list_display = ("user", "event_type", "event_key", "subject", "sent_at")
    list_filter = ("event_type", "sent_at")
    search_fields = (
        "user__username",
        "user__email",
        "user__first_name",
        "user__last_name",
        "event_key",
        "subject",
    )
    readonly_fields = ("user", "event_type", "event_key", "subject", "meta", "sent_at")
    date_hierarchy = "sent_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(StaffAnnouncement)
class StaffAnnouncementAdmin(admin.ModelAdmin):
    change_form_template = "admin/accounts/staffannouncement/change_form.html"
    list_display = (
        "title",
        "audience",
        "project",
        "send_email",
        "status",
        "recipient_count",
        "email_sent_count",
        "published_at",
        "created_by",
    )
    list_filter = ("status", "audience", "send_email", "created_at")
    search_fields = ("title", "body")
    autocomplete_fields = ("project", "selected_members", "created_by")
    readonly_fields = (
        "status",
        "created_by",
        "created_at",
        "updated_at",
        "published_at",
        "recipient_count",
        "email_sent_count",
        "email_failed_count",
    )
    filter_horizontal = ("selected_members",)
    actions = ("action_publish_announcements",)
    fieldsets = (
        (
            "Compose",
            {
                "fields": ("title", "body"),
                "description": (
                    "Write the notice members will see in Notifications (bell) "
                    "and optionally by email."
                ),
            },
        ),
        (
            "Audience",
            {
                "fields": ("audience", "project", "selected_members", "send_email"),
                "description": (
                    "All members = everyone with a profile. "
                    "Project = members of that MCS project. "
                    "Selected = pick specific members."
                ),
            },
        ),
        (
            "Publishing",
            {
                "fields": (
                    "status",
                    "published_at",
                    "recipient_count",
                    "email_sent_count",
                    "email_failed_count",
                    "created_by",
                    "created_at",
                    "updated_at",
                ),
            },
        ),
    )

    def save_model(self, request, obj, form, change):
        if not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        extra_context = extra_context or {}
        obj = self.get_object(request, object_id) if object_id else None
        extra_context["show_save_and_publish"] = (
            obj is None or obj.status != StaffAnnouncement.Status.PUBLISHED
        )
        return super().changeform_view(request, object_id, form_url, extra_context)

    def _publish_announcement(self, request, announcement) -> bool:
        from django.core.exceptions import ValidationError

        from accounts.announcement_services import publish_staff_announcement

        if announcement.status == StaffAnnouncement.Status.PUBLISHED:
            self.message_user(
                request,
                f"“{announcement.title}” is already published.",
                messages.WARNING,
            )
            return False
        try:
            result = publish_staff_announcement(announcement, actor=request.user)
        except ValidationError as exc:
            detail = "; ".join(
                f"{k}: {', '.join(v) if isinstance(v, (list, tuple)) else v}"
                for k, v in exc.message_dict.items()
            ) if hasattr(exc, "message_dict") else str(exc)
            self.message_user(
                request,
                f"Could not publish “{announcement.title}”: {detail}",
                messages.ERROR,
            )
            return False
        self.message_user(
            request,
            (
                f"Published “{announcement.title}”: "
                f"{result['recipients']} inbox · "
                f"{result['email_sent']} emailed · "
                f"{result['email_failed']} email failures"
            ),
            messages.SUCCESS,
        )
        return True

    def response_add(self, request, obj, post_url_continue=None):
        if "_save_and_publish" in request.POST:
            self._publish_announcement(request, obj)
        return super().response_add(request, obj, post_url_continue)

    def response_change(self, request, obj):
        if "_save_and_publish" in request.POST:
            self._publish_announcement(request, obj)
        return super().response_change(request, obj)

    @admin.action(description="Publish selected announcements (inbox + optional email)")
    def action_publish_announcements(self, request, queryset):
        published = 0
        for announcement in queryset.order_by("pk"):
            if self._publish_announcement(request, announcement):
                published += 1
        if published == 0 and queryset.exists():
            self.message_user(request, "No drafts were published.", messages.WARNING)


@admin.register(MemberNotification)
class MemberNotificationAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "title",
        "source",
        "is_read",
        "email_sent",
        "created_at",
    )
    list_filter = ("source", "is_read", "email_sent", "created_at")
    search_fields = (
        "user__username",
        "user__email",
        "user__first_name",
        "user__last_name",
        "title",
        "body",
    )
    readonly_fields = (
        "user",
        "announcement",
        "source",
        "title",
        "body",
        "is_read",
        "read_at",
        "email_sent",
        "created_at",
    )
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

