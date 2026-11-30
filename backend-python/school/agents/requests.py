"""What the Super Admin may send about agents (docs/agents.md, AG1)."""

from __future__ import annotations

import decimal

from rest_framework import serializers

from ..enums import AgentStatus
from ..models import User
from ..requests import EmailField, MoneyField
from ..validation import (
    LaravelCharField,
    LaravelDateField,
    LaravelIntegerField,
    MobileField,
    PasswordField,
    already_taken,
    at_most,
    must_be_between,
    normalise,
    required,
    selected_is_invalid,
)

RATE_MAX = decimal.Decimal("100")
HOLD_DAYS_MAX = 365
PAYOUT_MINIMUM_MAX = decimal.Decimal("1000000")


class AgentForm(serializers.Serializer):
    """Trims and empties the way every other form does (validation.normalise)."""

    def __init__(self, *args, **kwargs) -> None:
        if "data" in kwargs:
            kwargs["data"] = normalise(kwargs["data"])

        super().__init__(*args, **kwargs)


def rate_between_0_and_100(value):
    """A commission percentage: more than 0, at most 100, two decimals."""
    if value is None:
        return value

    if value <= 0 or value > RATE_MAX:
        raise serializers.ValidationError(must_be_between("default_commission_rate", "0.01", "100"))

    return value


class AgentFields(AgentForm):
    """The fields of an agent, shared by adding and editing one."""

    first_name = LaravelCharField("first_name", max_length=100)
    last_name = LaravelCharField("last_name", max_length=100)
    email = EmailField("email", lowercase=True, max_length=255)
    mobile = MobileField("mobile")
    address = LaravelCharField("address", max_length=500, required=False, allow_null=True)
    joined_on = LaravelDateField("joined_on")
    default_commission_rate = MoneyField(
        "default_commission_rate", allow_null=True, validators=[rate_between_0_and_100]
    )
    notes = LaravelCharField("notes", max_length=1000, required=False, allow_null=True)

    def __init__(self, *args, user: User | None = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        # The agent's own sign-in, when editing: their address is not "taken".
        self.user = user

    def validate_email(self, value: str) -> str:
        taken = User.objects.filter(email=value)

        if self.user is not None:
            taken = taken.exclude(pk=self.user.pk)

        if taken.exists():
            raise serializers.ValidationError(already_taken("email"))

        return value

    def validate_mobile(self, value):
        # The agent is somebody the office rings: a number is required.
        if value is None:
            raise serializers.ValidationError(required("mobile"))

        return value

    def validate_default_commission_rate(self, value):
        if value is None:
            raise serializers.ValidationError(required("default_commission_rate"))

        return value


class StoreAgentRequest(AgentFields):
    """`POST agents`. Without a password the agent is emailed a link to set
    their own, so a password need never pass through the Super Admin."""

    password = PasswordField("password", required=False, allow_null=True)


class UpdateAgentRequest(AgentFields):
    """`PATCH agents/{id}`: any of the fields, each checked as when added."""

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("partial", True)
        super().__init__(*args, **kwargs)


class AgentStatusRequest(AgentForm):
    """`POST agents/{id}/status`: switch an agent on, pause them, or end
    their account for good - with a reason for the record."""

    status = LaravelCharField("status")
    reason = LaravelCharField("reason", max_length=500, required=False, allow_null=True)

    def validate_status(self, value: str) -> str:
        if value not in AgentStatus.values:
            raise serializers.ValidationError(selected_is_invalid("status"))

        return value


class AgentSettingsRequest(AgentForm):
    """`PATCH agent-settings`: the platform's commission rules."""

    commission_hold_days = LaravelIntegerField(
        "commission_hold_days", required=False, min_value=0, max_value=HOLD_DAYS_MAX
    )
    payout_minimum = MoneyField("payout_minimum", minimum="1", required=False, allow_null=True)

    def validate_payout_minimum(self, value):
        if value is None:
            raise serializers.ValidationError(required("payout_minimum"))

        if value > PAYOUT_MINIMUM_MAX:
            raise serializers.ValidationError(at_most("payout_minimum", PAYOUT_MINIMUM_MAX))

        return value


class AssignAgentRequest(AgentForm):
    """`POST schools/{id}/agent`: give the school to an agent - or change
    the agent, or the rate - from today or a later day."""

    agent_id = LaravelIntegerField("agent_id")
    commission_rate = MoneyField("commission_rate", required=False, allow_null=True)
    starts_on = LaravelDateField("starts_on", required=False, allow_null=True)
    reason = LaravelCharField("reason", max_length=500, required=False, allow_null=True)

    def validate_commission_rate(self, value):
        if value is not None and (value <= 0 or value > RATE_MAX):
            raise serializers.ValidationError(must_be_between("commission_rate", "0.01", "100"))

        return value


class EndAssignmentRequest(AgentForm):
    """`POST schools/{id}/agent/end`: the school has no agent from a day."""

    ends_on = LaravelDateField("ends_on", required=False, allow_null=True)
    reason = LaravelCharField("reason", max_length=500, required=False, allow_null=True)


# -- payout requests (AG5) -----------------------------------------------------

PAYOUT_MODES = ("cash", "bank_transfer", "upi", "cheque", "online")


class PayoutRequestForm(AgentForm):
    """`POST agent/payouts`: how much, in which currency, and any remarks.
    Whether it is enough and not too much is checked under the lock."""

    currency_code = LaravelCharField("currency_code", max_length=3)
    amount = MoneyField("amount", minimum="0.01", allow_null=True)
    remarks = LaravelCharField("remarks", max_length=500, required=False, allow_null=True)

    def validate_currency_code(self, value: str) -> str:
        if len(value) != 3 or not value.isalpha():
            raise serializers.ValidationError(selected_is_invalid("currency_code"))

        return value.upper()

    def validate_amount(self, value):
        if value is None:
            raise serializers.ValidationError(required("amount"))

        return value


class RejectPayoutForm(AgentForm):
    """`POST agent-payouts/{id}/reject`: always with a reason the agent reads."""

    reason = LaravelCharField("reason", max_length=500, min_length=3)


class PayPayoutForm(AgentForm):
    """`POST agent-payouts/{id}/pay`: when, how, and the transaction's reference."""

    paid_on = LaravelDateField("paid_on")
    payment_mode = LaravelCharField("payment_mode", max_length=20)
    payment_reference = LaravelCharField("payment_reference", max_length=100)

    def validate_payment_mode(self, value: str) -> str:
        if value not in PAYOUT_MODES:
            raise serializers.ValidationError(selected_is_invalid("payment_mode"))

        return value

    def validate_paid_on(self, value):
        from .assignments import platform_today

        if value > platform_today():
            raise serializers.ValidationError("The payment date can't be in the future.")

        return value
