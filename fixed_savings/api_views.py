from decimal import Decimal
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from main_account.services import available_balance

from .models import (
    ANNUAL_INTEREST_RATE,
    MINIMUM_FIX_AMOUNT,
    FixedSavingsContribution,
    FixedSavingsLot,
)
from .services import contribute_from_main_account, contribution_total


def _amount(value):
    return float(value or Decimal("0.00"))


class FixedSavingsAPIView(APIView):
    """Return the authenticated member's Fixed Savings portfolio and history."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile = request.user.profile
        contribution_candidates = list(
            FixedSavingsContribution.objects.filter(
                Q(user_profile=profile)
                | Q(corrections__corrected_user_profile=profile)
            )
            .distinct()
            .select_related("lot", "user_profile")
            .prefetch_related("corrections")
        )
        contributions = [
            contribution for contribution in contribution_candidates
            if contribution.effective_user_profile_id == profile.pk
        ]
        lots = list(
            FixedSavingsLot.objects.filter(user_profile=profile)
            .select_related("redemption")
            .prefetch_related("contributions")
        )
        unfixed = contribution_total(
            [contribution for contribution in contributions if contribution.lot_id is None]
        )
        total_fixed = sum(
            (lot.principal for lot in lots if lot.status != "redeemed"), Decimal("0.00")
        )
        expected_interest = sum(
            (lot.expected_interest for lot in lots if lot.status != "redeemed"), Decimal("0.00")
        )
        matured_lots = [lot for lot in lots if lot.status == "matured"]
        ready_to_redeem = sum(
            (lot.expected_payout for lot in matured_lots), Decimal("0.00")
        )

        lot_rows = [
            {
                "id": lot.pk,
                "principal": _amount(lot.principal),
                "fixedOn": lot.start_date.isoformat(),
                "maturityDate": lot.maturity_date.isoformat(),
                "interestRate": _amount(lot.interest_rate),
                "interest": _amount(lot.expected_interest),
                "payout": _amount(lot.expected_payout),
                "status": lot.status,
                "redemptionReference": (
                    lot.redemption.reference if lot.status == "redeemed" else ""
                ),
            }
            for lot in lots
        ]

        activity = []
        recent_contributions = sorted(
            contributions,
            key=lambda item: (item.effective_transaction_date, item.pk),
            reverse=True,
        )
        for contribution in recent_contributions[:20]:
            activity.append(
                {
                    "id": f"deposit-{contribution.pk}",
                    "date": contribution.effective_transaction_date.isoformat(),
                    "title": (
                        "Contribution from Main Account"
                        if contribution.source == FixedSavingsContribution.Source.MAIN_ACCOUNT
                        else "External deposit recorded"
                    ),
                    "detail": (
                        f"Receipt {contribution.effective_receipt_number}"
                        if contribution.effective_receipt_number
                        else "Recorded by MCS"
                    ),
                    "source": contribution.source,
                    "amount": _amount(contribution.effective_amount),
                    "kind": "deposit",
                }
            )
        for lot in lots:
            if lot.contributions.count() > 1 or lot.principal >= MINIMUM_FIX_AMOUNT:
                activity.append(
                    {
                        "id": f"lot-{lot.pk}",
                        "date": lot.start_date.isoformat(),
                        "title": "Fixed savings lot created",
                        "detail": f"Lot #{lot.pk} · {lot.interest_rate}% annual interest",
                        "amount": _amount(lot.principal),
                        "kind": "lot",
                    }
                )
            if lot.status == "redeemed":
                redemption = lot.redemption
                activity.append(
                    {
                        "id": f"redemption-{redemption.pk}",
                        "date": timezone.localtime(redemption.redeemed_at).date().isoformat(),
                        "title": "Fixed savings lot redeemed",
                        "detail": redemption.reference or f"Lot #{lot.pk}",
                        "amount": _amount(redemption.payout_amount),
                        "kind": "redemption",
                    }
                )
        activity.sort(key=lambda item: (item["date"], item["id"]), reverse=True)

        return Response(
            {
                "account": {"accountNumber": profile.account_number or "—"},
                "summary": {
                    "unfixedBalance": _amount(unfixed),
                    "totalFixed": _amount(total_fixed),
                    "expectedInterest": _amount(expected_interest),
                    "readyToRedeem": _amount(ready_to_redeem),
                    "maturedLots": len(matured_lots),
                },
                "mainAccountAvailable": _amount(available_balance(profile)),
                "terms": {
                    "minimumToFix": _amount(MINIMUM_FIX_AMOUNT),
                    "annualInterestRate": _amount(ANNUAL_INTEREST_RATE),
                    "termMonths": 12,
                },
                "lots": lot_rows,
                "activity": activity[:20],
                "asOf": timezone.localdate().isoformat(),
            }
        )


class FixedSavingsContributeFromMainAPIView(APIView):
    """Move a member's available Main Account funds into Fixed Savings."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        data = request.data or {}
        if not hasattr(data, "get"):
            return Response(
                {"detail": "A JSON object with amount and requestKey is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            amount = Decimal(str(data.get("amount") or "0").replace(",", ""))
            request_key = UUID(str(data.get("requestKey") or ""))
            contribution, lot = contribute_from_main_account(
                user_profile=request.user.profile,
                amount=amount,
                request_key=request_key,
                actor=request.user,
            )
        except (ValueError, ArithmeticError, DjangoValidationError, TypeError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        if lot:
            message = (
                f"UGX {contribution.amount:,.0f} moved from Main Account. "
                f"Your full unfixed balance of UGX {lot.principal:,.0f} is now fixed."
            )
        else:
            message = f"UGX {contribution.amount:,.0f} moved from Main Account into Fixed Savings."
        return Response(
            {
                "ok": True,
                "message": message,
                "receipt": contribution.receipt_number,
                "amount": _amount(contribution.amount),
                "lotCreated": bool(lot),
                "lotId": lot.pk if lot else None,
            },
            status=status.HTTP_201_CREATED,
        )
