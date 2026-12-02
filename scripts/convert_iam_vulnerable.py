"""Convert BishopFox IAM Vulnerable Terraform into the files Foothold scans.

IAM Vulnerable (https://github.com/BishopFox/iam-vulnerable, MIT) builds its
scenarios with Terraform. Foothold reads `aws iam get-account-authorization-details`
output, so this script evaluates the IAM resources in the Terraform by hand and
writes that shape, without an AWS account:

    uv run python scripts/convert_iam_vulnerable.py <iam-vulnerable checkout> eval/iam-vulnerable

It reads the default modules (privesc-paths and tool-testing) and the optional
Lambda module, which is the only optional module whose resources Foothold reads.
The output is committed; the script exists so anyone can regenerate it.

Two things are modelled that Terraform leaves to the deployer:

* `var.aws_assume_role_arn`, "an already existing principal that can assume into
  any roles that are created", becomes the user `iam-vulnerable-operator`, with
  AdministratorAccess. It is the account administrator that escalations aim at.
* AWS managed policies other than AdministratorAccess are left out; none of them
  grants anything a scenario depends on.

Only the HCL that IAM Vulnerable uses is supported: blocks, attributes, strings,
numbers, booleans, lists, objects, `jsonencode(...)` and references. Anything else
stops the script with an error instead of guessing.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ACCOUNT_ID = "111122223333"
OPERATOR = "iam-vulnerable-operator"
ADMIN_POLICY = "arn:aws:iam::aws:policy/AdministratorAccess"
REGION = "us-east-1"
KNOWN = {
    "aws_iam_access_key",
    "aws_iam_group",
    "aws_iam_group_membership",
    "aws_iam_group_policy_attachment",
    "aws_iam_instance_profile",
    "aws_iam_policy",
    "aws_iam_role",
    "aws_iam_role_policy_attachment",
    "aws_iam_user",
    "aws_iam_user_policy_attachment",
    "aws_lambda_function",
}
MODULES = (
    "modules/free-resources/privesc-paths",
    "modules/free-resources/tool-testing",
    "modules/non-free-resources/lambda",
)


# ---- a small HCL reader -------------------------------------------------------

TOKEN = re.compile(
    r"""
    (?P<ws>[ \t\r\n]+)
  | (?P<comment>\#[^\n]*|//[^\n]*|/\*.*?\*/)
  | (?P<heredoc><<-?(?P<tag>[A-Z_]+)\n(?P<body>.*?)\n[ \t]*(?P=tag)\b)
  | (?P<string>"(?:[^"\\]|\\.)*")
  | (?P<number>-?\d+(?:\.\d+)?)
  | (?P<ident>[A-Za-z_][A-Za-z0-9_\-]*(?:\.[A-Za-z0-9_\-*]+)*)
  | (?P<punct>[{}\[\](),=:])
    """,
    re.VERBOSE | re.DOTALL,
)


@dataclass(frozen=True)
class Ref:
    path: str  # e.g. aws_iam_user.privesc4-CreateAccessKey-user.name


@dataclass(frozen=True)
class Call:
    name: str
    args: tuple


def tokenize(text: str, where: str) -> list[tuple[str, str]]:
    out, pos = [], 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if m is None:
            line = text.count("\n", 0, pos) + 1
            raise SystemExit(f"{where}:{line}: cannot read {text[pos : pos + 30]!r}")
        pos = m.end()
        kind = m.lastgroup if m.lastgroup != "tag" and m.lastgroup != "body" else "heredoc"
        if m.group("heredoc"):
            out.append(("heredoc", m.group("body")))
        elif kind not in ("ws", "comment"):
            out.append((kind, m.group(kind)))
    return out


class Parser:
    def __init__(self, tokens: list[tuple[str, str]], where: str) -> None:
        self.t, self.i, self.where = tokens, 0, where

    def peek(self) -> tuple[str, str] | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self, value: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None or (value is not None and tok[1] != value):
            raise SystemExit(f"{self.where}: expected {value!r}, found {tok!r}")
        self.i += 1
        return tok

    def body(self, end: str | None = None) -> list[tuple]:
        """Items of a file or block: ("attr", name, value) or ("block", type, labels, body)."""
        items = []
        while (tok := self.peek()) is not None and tok[1] != end:
            name = self.take()[1]
            if self.peek() and self.peek()[1] == "=":
                self.take("=")
                items.append(("attr", name, self.expr()))
                continue
            labels = []
            while self.peek() and self.peek()[0] == "string":
                labels.append(json.loads(self.take()[1]))
            self.take("{")
            items.append(("block", name, labels, self.body("}")))
            self.take("}")
        return items

    def expr(self):
        kind, value = self.take()
        if kind == "string":
            return json.loads(value)
        if kind == "heredoc":
            return value
        if kind == "number":
            return float(value) if "." in value else int(value)
        if value == "[":
            items = []
            while self.peek()[1] != "]":
                items.append(self.expr())
                if self.peek()[1] == ",":
                    self.take(",")
            self.take("]")
            return items
        if value == "{":
            obj = {}
            while self.peek()[1] != "}":
                key_kind, key = self.take()
                key = json.loads(key) if key_kind == "string" else key
                self.take("=" if self.peek()[1] == "=" else ":")
                obj[key] = self.expr()
                if self.peek()[1] == ",":
                    self.take(",")
            self.take("}")
            return obj
        if kind == "ident":
            if value in ("true", "false"):
                return value == "true"
            if value == "null":
                return None
            if self.peek() and self.peek()[1] == "(":
                self.take("(")
                args = []
                while self.peek()[1] != ")":
                    args.append(self.expr())
                    if self.peek()[1] == ",":
                        self.take(",")
                self.take(")")
                return Call(value, tuple(args))
            return Ref(value)
        raise SystemExit(f"{self.where}: unexpected {value!r}")


def attrs(body: list[tuple]) -> dict:
    return {item[1]: item[2] for item in body if item[0] == "attr"}


def blocks(body: list[tuple], kind: str) -> list[list[tuple]]:
    return [item[3] for item in body if item[0] == "block" and item[1] == kind]


# ---- evaluating the IAM resources --------------------------------------------


class Module:
    def __init__(self) -> None:
        self.resources: dict[tuple[str, str], dict] = {}
        self.data: dict[tuple[str, str], list[tuple]] = {}
        self.order: list[tuple[str, str]] = []

    def load(self, path: Path, root: Path) -> None:
        where = path.relative_to(root).as_posix()
        for item in Parser(tokenize(path.read_text(), where), where).body():
            if item[0] != "block" or item[1] not in ("resource", "data"):
                continue
            rtype, name = item[2]
            if item[1] == "resource":
                key = (rtype, name)
                if key in self.resources:
                    raise SystemExit(f"{where}: duplicate resource {rtype}.{name}")
                self.resources[key] = {"_body": item[3], "_file": where, **attrs(item[3])}
                self.order.append(key)
            else:
                self.data[(rtype, name)] = item[3]

    def of_type(self, rtype: str) -> list[tuple[str, dict]]:
        return [(n, self.resources[(t, n)]) for t, n in self.order if t == rtype]

    # references -------------------------------------------------------------

    def resolve(self, value):
        if isinstance(value, Ref):
            return self.ref(value.path)
        if isinstance(value, Call):
            if value.name == "jsonencode":
                return self.resolve(value.args[0])
            raise SystemExit(f"unsupported function {value.name}()")
        if isinstance(value, list):
            return [self.resolve(v) for v in value]
        if isinstance(value, dict):
            return {k: self.resolve(v) for k, v in value.items() if not k.startswith("_")}
        return value

    def ref(self, path: str):
        parts = path.split(".")
        if parts[0] == "var":
            if parts[1] == "aws_assume_role_arn":
                return f"arn:aws:iam::{ACCOUNT_ID}:user/{OPERATOR}"
            if parts[1] == "aws_root_user":
                return f"arn:aws:iam::{ACCOUNT_ID}:root"
            raise SystemExit(f"unknown variable {path}")
        if parts[0] == "data":
            rtype, name, attr = parts[1], parts[2], parts[3]
            if rtype == "aws_iam_policy_document" and attr == "json":
                return policy_document(self.data[(rtype, name)], self)
            if rtype == "aws_iam_policy" and attr == "arn":
                return self.resolve(attrs(self.data[(rtype, name)])["arn"])
            raise SystemExit(f"unsupported data reference {path}")
        rtype, name, attr = parts
        res = self.resources[(rtype, name)]
        if attr == "name":
            return self.resolve(res["name"])
        if attr == "arn":
            kind = {"aws_iam_user": "user", "aws_iam_role": "role", "aws_iam_group": "group"}
            if rtype in kind:
                return iam_arn(kind[rtype], res)
            if rtype == "aws_iam_policy":
                return iam_arn("policy", res)
            if rtype == "aws_lambda_function":
                fn = self.resolve(res["function_name"])
                return f"arn:aws:lambda:{REGION}:{ACCOUNT_ID}:function:{fn}"
        raise SystemExit(f"unsupported reference {path}")


def iam_arn(kind: str, res: dict) -> str:
    path = res.get("path") or "/"
    return f"arn:aws:iam::{ACCOUNT_ID}:{kind}{path}{res['name']}"


def policy_document(body: list[tuple], module: Module) -> dict:
    """Evaluate a `data "aws_iam_policy_document"` block."""
    statements = []
    for stmt in blocks(body, "statement"):
        a = module.resolve(attrs(stmt))
        out: dict = {"Effect": a.get("effect", "Allow").capitalize()}
        if "sid" in a:
            out["Sid"] = a["sid"]
        for src, dst in (
            ("actions", "Action"),
            ("not_actions", "NotAction"),
            ("resources", "Resource"),
            ("not_resources", "NotResource"),
        ):
            if src in a:
                out[dst] = a[src]
        for cond in blocks(stmt, "condition"):
            c = module.resolve(attrs(cond))
            out.setdefault("Condition", {}).setdefault(c["test"], {})[c["variable"]] = c["values"]
        if blocks(stmt, "principals"):
            raise SystemExit("principals blocks in policy documents are not supported")
        statements.append(out)
    return {"Version": "2012-10-17", "Statement": statements}


def document(module: Module, value) -> dict:
    doc = module.resolve(value)
    if isinstance(doc, str):
        doc = json.loads(doc)
    return doc


class Modules:
    """Every module read, each with its own names, as Terraform keeps them."""

    def __init__(self, modules: list[Module]) -> None:
        self.modules = modules

    def each(self, rtype: str) -> list[tuple[Module, str, dict]]:
        return [(m, n, res) for m in self.modules for n, res in m.of_type(rtype)]

    def types(self) -> set[str]:
        return {t for m in self.modules for t, _ in m.order}


def convert(src: Path) -> tuple[dict, dict, list[str]]:
    files = []
    loaded = []
    for rel in MODULES:
        paths = sorted((src / rel).glob("*.tf"))
        if not paths:
            continue
        module = Module()
        for path in paths:
            module.load(path, src)
            files.append(path.relative_to(src).as_posix())
        loaded.append(module)
    modules = Modules(loaded)

    unknown = sorted(modules.types() - KNOWN)
    if unknown:
        raise SystemExit(f"resource types this script does not model: {unknown}")

    policies = []
    for m, _, res in modules.each("aws_iam_policy"):
        doc = document(m, res["policy"])
        policies.append(
            {
                "PolicyName": m.resolve(res["name"]),
                "Arn": iam_arn("policy", m.resolve(res)),
                "Path": res.get("path", "/"),
                "DefaultVersionId": "v1",
                "AttachmentCount": 0,
                "IsAttachable": True,
                "PolicyVersionList": [
                    {"Document": doc, "VersionId": "v1", "IsDefaultVersion": True}
                ],
            }
        )
    policies.append(
        {
            "PolicyName": "AdministratorAccess",
            "Arn": ADMIN_POLICY,
            "Path": "/",
            "DefaultVersionId": "v1",
            "AttachmentCount": 0,
            "IsAttachable": True,
            "PolicyVersionList": [
                {
                    "Document": {
                        "Version": "2012-10-17",
                        "Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}],
                    },
                    "VersionId": "v1",
                    "IsDefaultVersion": True,
                }
            ],
        }
    )
    known_policies = {p["Arn"] for p in policies}

    def attach(kind: str, attr: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for m, _, res in modules.each(f"aws_iam_{kind}_policy_attachment"):
            out.setdefault(m.resolve(res[attr]), []).append(m.resolve(res["policy_arn"]))
        return out

    user_att, role_att, group_att = (
        attach("user", "user"),
        attach("role", "role"),
        attach("group", "group"),
    )
    membership: dict[str, list[str]] = {}
    for m, _, res in modules.each("aws_iam_group_membership"):
        for user in m.resolve(res["users"]):
            membership.setdefault(user, []).append(m.resolve(res["group"]))
    profiles: dict[str, list[dict]] = {}
    for m, _, res in modules.each("aws_iam_instance_profile"):
        name = m.resolve(res["name"])
        profiles.setdefault(m.resolve(res["role"]), []).append(
            {
                "InstanceProfileName": name,
                "Arn": iam_arn("instance-profile", {**res, "name": name}),
                "Path": res.get("path", "/"),
            }
        )

    def managed(arns: list[str]) -> list[dict]:
        seen = []
        for arn in arns:
            if arn in known_policies and arn not in seen:
                seen.append(arn)
        return [{"PolicyName": a.rsplit("/", 1)[-1], "PolicyArn": a} for a in seen]

    groups = []
    for m, _, res in modules.each("aws_iam_group"):
        name = m.resolve(res["name"])
        groups.append(
            {
                "GroupName": name,
                "Arn": iam_arn("group", {**res, "name": name}),
                "Path": res.get("path", "/"),
                "GroupPolicyList": [],
                "AttachedManagedPolicies": managed(group_att.get(name, [])),
            }
        )

    users = [
        {
            "UserName": OPERATOR,
            "Arn": f"arn:aws:iam::{ACCOUNT_ID}:user/{OPERATOR}",
            "Path": "/",
            "GroupList": [],
            "UserPolicyList": [],
            "AttachedManagedPolicies": managed([ADMIN_POLICY]),
        }
    ]
    for m, _, res in modules.each("aws_iam_user"):
        name = m.resolve(res["name"])
        users.append(
            {
                "UserName": name,
                "Arn": iam_arn("user", {**res, "name": name}),
                "Path": res.get("path", "/"),
                "GroupList": membership.get(name, []),
                "UserPolicyList": [],
                "AttachedManagedPolicies": managed(user_att.get(name, [])),
            }
        )

    roles = []
    for m, _, res in modules.each("aws_iam_role"):
        name = m.resolve(res["name"])
        attached = role_att.get(name, []) + m.resolve(res.get("managed_policy_arns", []))
        role = {
            "RoleName": name,
            "Arn": iam_arn("role", {**res, "name": name}),
            "Path": res.get("path", "/"),
            "AssumeRolePolicyDocument": document(m, res["assume_role_policy"]),
            "RolePolicyList": [],
            "AttachedManagedPolicies": managed(attached),
        }
        if name in profiles:
            role["InstanceProfileList"] = profiles[name]
        roles.append(role)

    authz = {
        "UserDetailList": users,
        "GroupDetailList": groups,
        "RoleDetailList": roles,
        "Policies": policies,
    }
    return authz, inventory(modules), files


def inventory(modules: Modules) -> dict:
    """resources.json: the resources that run as a role, one list per kind read."""
    out: dict = {"lambda_functions": []}
    for m, _, res in modules.each("aws_lambda_function"):
        fn = m.resolve(res["function_name"])
        out["lambda_functions"].append(
            {
                "name": fn,
                "arn": f"arn:aws:lambda:{REGION}:{ACCOUNT_ID}:function:{fn}",
                "role": m.resolve(res["role"]),
            }
        )
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        print("usage: convert_iam_vulnerable.py <checkout> <out dir>", file=sys.stderr)
        return 2
    src, out = Path(argv[1]), Path(argv[2])
    authz, resources, files = convert(src)
    (out / "aws").mkdir(parents=True, exist_ok=True)
    (out / "aws" / "authz.json").write_text(json.dumps(authz, indent=2) + "\n")
    (out / "aws" / "resources.json").write_text(json.dumps(resources, indent=2) + "\n")
    print(
        f"{len(authz['UserDetailList'])} users, {len(authz['RoleDetailList'])} roles, "
        f"{len(authz['GroupDetailList'])} groups, {len(authz['Policies'])} policies, "
        f"{len(resources['lambda_functions'])} functions from {len(files)} files"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
