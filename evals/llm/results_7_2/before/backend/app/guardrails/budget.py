"""Spending rules. A limit the user states for a request is strict and is enforced by the
cart. The rules here do not block a cart: they say what the user must approve first."""

from typing import Literal

HIGH_VALUE_THRESHOLD = 2000

Approval = Literal["over_default_budget", "over_2000"]


def approvals_needed(total: int, default_budget: int | None) -> list[Approval]:
    approvals: list[Approval] = []
    if default_budget is not None and total > default_budget:
        approvals.append("over_default_budget")
    if total > HIGH_VALUE_THRESHOLD:
        approvals.append("over_2000")
    return approvals
