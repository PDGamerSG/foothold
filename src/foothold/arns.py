"""Small helpers for AWS ARNs."""

from __future__ import annotations


def principal_type(arn: str) -> str:
    """'user', 'role', 'group', 'root' or 'unknown' for an IAM ARN."""
    parts = arn.split(":", 5)
    if len(parts) < 6 or parts[2] not in ("iam", "sts"):
        return "unknown"
    resource = parts[5]
    if resource == "root":
        return "root"
    head = resource.split("/", 1)[0]
    if head == "assumed-role":
        return "role"
    return head if head in ("user", "role", "group") else "unknown"


def name_of(arn: str) -> str:
    return arn.rsplit("/", 1)[-1] if "/" in arn else arn.rsplit(":", 1)[-1]


def account_of(arn: str) -> str:
    parts = arn.split(":", 5)
    return parts[4] if len(parts) > 4 else ""


def service_of(arn: str) -> str:
    parts = arn.split(":", 5)
    return parts[2] if len(parts) > 2 else ""
