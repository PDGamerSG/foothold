from foothold.iam.policy import ANY_RESOURCE, Statement, evaluate, wildcard_match
from foothold.model import Evidence

EV = Evidence("t.json", "/x", "test")


def stmt(**raw):
    return Statement.from_json(raw, source="test", evidence=EV)


def test_wildcards():
    assert wildcard_match("arn:aws:s3:::b/*", "arn:aws:s3:::b/k/x")
    assert wildcard_match("lambda:*Function*", "lambda:UpdateFunctionCode")
    assert wildcard_match("a?c", "abc") and not wildcard_match("a?c", "abbc")
    assert wildcard_match("IAM:passrole", "iam:PassRole", ignore_case=True)
    assert not wildcard_match("arn:aws:s3:::b[1]", "arn:aws:s3:::b1")


def test_explicit_deny_wins():
    s = [
        stmt(Effect="Allow", Action="iam:PassRole", Resource="arn:aws:iam::1:role/ec2-*"),
        stmt(Effect="Deny", Action="iam:PassRole", Resource="arn:aws:iam::1:role/ec2-admin*"),
    ]
    assert evaluate(s, "iam:PassRole", "arn:aws:iam::1:role/ec2-app").verdict == "reachable"
    d = evaluate(s, "iam:PassRole", "arn:aws:iam::1:role/ec2-admin-x")
    assert d.verdict == "unreachable" and d.deny


def test_not_action_and_not_resource():
    s = [stmt(Effect="Allow", NotAction="iam:*", NotResource="arn:aws:s3:::secret/*")]
    assert evaluate(s, "s3:GetObject", "arn:aws:s3:::public/x").verdict == "reachable"
    assert evaluate(s, "iam:CreateUser", "*").verdict == "unreachable"
    assert evaluate(s, "s3:GetObject", "arn:aws:s3:::secret/x").verdict == "unreachable"


def test_unsupported_condition_is_unknown():
    s = [
        stmt(
            Effect="Allow",
            Action="s3:GetObject",
            Resource="*",
            Condition={"IpAddress": {"aws:SourceIp": "10.0.0.0/8"}},
        )
    ]
    assert evaluate(s, "s3:GetObject", "arn:aws:s3:::b/k").verdict == "unknown"


def test_conditional_deny_makes_allow_unknown():
    s = [
        stmt(Effect="Allow", Action="*", Resource="*"),
        stmt(
            Effect="Deny",
            Action="*",
            Resource="*",
            Condition={"Bool": {"aws:MultiFactorAuthPresent": "false"}},
        ),
    ]
    assert evaluate(s, "s3:GetObject", "arn:aws:s3:::b/k").verdict == "unknown"


def test_passed_to_service_condition():
    s = [
        stmt(
            Effect="Allow",
            Action="iam:PassRole",
            Resource="*",
            Condition={"StringEquals": {"iam:PassedToService": "lambda.amazonaws.com"}},
        )
    ]
    ctx = {"iam:PassedToService": "lambda.amazonaws.com"}
    assert evaluate(s, "iam:PassRole", "arn:aws:iam::1:role/r", ctx).verdict == "reachable"
    ctx = {"iam:PassedToService": "ec2.amazonaws.com"}
    assert evaluate(s, "iam:PassRole", "arn:aws:iam::1:role/r", ctx).verdict == "unreachable"


def test_attacker_chosen_resource():
    allow_some = [stmt(Effect="Allow", Action="lambda:CreateFunction", Resource="arn:x:fn:pre-*")]
    assert evaluate(allow_some, "lambda:CreateFunction", ANY_RESOURCE).verdict == "reachable"
    deny_some = allow_some + [
        stmt(Effect="Deny", Action="lambda:CreateFunction", Resource="arn:x:fn:pre-admin")
    ]
    assert evaluate(deny_some, "lambda:CreateFunction", ANY_RESOURCE).verdict == "reachable"
    deny_all = allow_some + [stmt(Effect="Deny", Action="lambda:*", Resource="*")]
    assert evaluate(deny_all, "lambda:CreateFunction", ANY_RESOURCE).verdict == "unreachable"


NOW = {"aws:CurrentTime": "2026-12-02T12:00:00Z", "aws:EpochTime": "1796212800"}


def timed(op, key, value):
    return [stmt(Effect="Allow", Action="s3:GetObject", Resource="*", Condition={op: {key: value}})]


def test_date_conditions_compare_with_the_request_time():
    get = "s3:GetObject"
    assert (
        evaluate(
            timed("DateLessThan", "aws:CurrentTime", "2027-01-01T00:00:00Z"), get, "*", NOW
        ).verdict
        == "reachable"
    )
    assert (
        evaluate(
            timed("DateGreaterThan", "aws:CurrentTime", "2027-01-01T00:00:00Z"), get, "*", NOW
        ).verdict
        == "unreachable"
    )
    # Epoch seconds and ISO dates mix, as AWS allows.
    assert (
        evaluate(
            timed("DateGreaterThanEquals", "aws:CurrentTime", "1796212800"), get, "*", NOW
        ).verdict
        == "reachable"
    )
    assert (
        evaluate(timed("NumericLessThan", "aws:EpochTime", "1796212801"), get, "*", NOW).verdict
        == "reachable"
    )
    assert (
        evaluate(
            timed("DateNotEquals", "aws:CurrentTime", "2026-12-02T12:00:00Z"), get, "*", NOW
        ).verdict
        == "unreachable"
    )


def test_date_conditions_without_the_key_or_a_parseable_value():
    get = "s3:GetObject"
    # aws:TokenIssueTime is only present with temporary credentials.
    assert (
        evaluate(
            timed("DateGreaterThan", "aws:TokenIssueTime", "2020-01-01T00:00:01Z"), get, "*", NOW
        ).verdict
        == "unreachable"
    )
    assert (
        evaluate(
            timed("DateGreaterThanIfExists", "aws:TokenIssueTime", "2020-01-01T00:00:01Z"),
            get,
            "*",
            NOW,
        ).verdict
        == "reachable"
    )
    assert (
        evaluate(timed("DateLessThan", "aws:CurrentTime", "next tuesday"), get, "*", NOW).verdict
        == "unknown"
    )
    # A date on a key Foothold does not model stays unknown.
    assert (
        evaluate(timed("DateLessThan", "aws:MultiFactorAuthAge", "1"), get, "*", NOW).verdict
        == "unknown"
    )
