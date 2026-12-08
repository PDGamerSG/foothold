"""Scale benchmark: scan, path query and fix times on a synthetic AWS account.

    uv run python scripts/bench_scale.py --principals 1000 5000 10000

For each size it writes a fictional input folder (account 111122223333):

- `n` IAM principals, two thirds roles and one third users, each with a small inline
  policy of routine S3 and Lambda actions on its own resources;
- one service role per 50 principals that Lambda can assume, every tenth of them with
  read access to the crown-jewel bucket;
- a fixed share of escalation edges: 1 in 50 principals may pass one service role to
  Lambda and create and invoke functions (technique lambda-001), 1 in 100 may assume
  another role;
- 50 declared developers, half holding AWS keys for a user and half a GitHub token;
- one repository with 20 workflows, each assuming one deploy role through OIDC.

It then times a full `run_scan`, a second run of the path query on the written store,
and `foothold fix` for the first finding, and prints a Markdown table. The generator is
seeded, so the inputs are the same on every run.
"""

from __future__ import annotations

import argparse
import json
import platform
import random
import shutil
import tempfile
import time
from pathlib import Path

from foothold.fixes.verify import plan_fix
from foothold.paths import _PATH_QUERY, MAX_HOPS
from foothold.scan import run_scan
from foothold.store import open_store, query

ACCT = "111122223333"
BUCKET = "arn:aws:s3:::bench-customer-data"
OIDC = f"arn:aws:iam::{ACCT}:oidc-provider/token.actions.githubusercontent.com"


def _role(name: str, trust: list[dict], statements: list[dict]) -> dict:
    return {
        "RoleName": name,
        "Arn": f"arn:aws:iam::{ACCT}:role/{name}",
        "AssumeRolePolicyDocument": {"Version": "2012-10-17", "Statement": trust},
        "AttachedManagedPolicies": [],
        "RolePolicyList": [
            {
                "PolicyName": "work",
                "PolicyDocument": {"Version": "2012-10-17", "Statement": statements},
            }
        ],
    }


def _routine(name: str) -> dict:
    return {
        "Effect": "Allow",
        "Action": ["s3:GetObject", "s3:PutObject", "lambda:GetFunction"],
        "Resource": [
            f"arn:aws:s3:::bench-{name}/*",
            f"arn:aws:lambda:us-east-1:{ACCT}:function:{name}",
        ],
    }


def generate(root: Path, n: int, seed: int = 7) -> None:
    rng = random.Random(seed)
    roles, users = [], []
    services = [f"svc-{i}" for i in range(max(2, n // 50))]
    for i, name in enumerate(services):
        stmts = [_routine(name)]
        if i % 10 == 0:
            stmts.append({"Effect": "Allow", "Action": "s3:GetObject", "Resource": BUCKET + "/*"})
        trust = [
            {
                "Effect": "Allow",
                "Principal": {"Service": "lambda.amazonaws.com"},
                "Action": "sts:AssumeRole",
            }
        ]
        roles.append(_role(name, trust, stmts))
    deploy = [f"deploy-{i}" for i in range(20)]
    for name in deploy:
        trust = [
            {
                "Effect": "Allow",
                "Principal": {"Federated": OIDC},
                "Action": "sts:AssumeRoleWithWebIdentity",
                "Condition": {
                    "StringLike": {"token.actions.githubusercontent.com:sub": "repo:bench/app:*"}
                },
            }
        ]
        roles.append(_role(name, trust, [_routine(name)]))
    others = n - len(services) - len(deploy)
    for i in range(others):
        name = f"p-{i}"
        stmts = [_routine(name)]
        if i % 50 == 0:
            target = rng.choice(services)
            stmts.append(
                {
                    "Effect": "Allow",
                    "Action": ["iam:PassRole", "lambda:CreateFunction", "lambda:InvokeFunction"],
                    "Resource": [f"arn:aws:iam::{ACCT}:role/{target}", "*"],
                }
            )
        if i % 100 == 0:
            target = f"p-{rng.randrange(others)}"
            stmts.append(
                {
                    "Effect": "Allow",
                    "Action": "sts:AssumeRole",
                    "Resource": f"arn:aws:iam::{ACCT}:role/{target}",
                }
            )
        if i % 3 == 0:
            users.append(
                {
                    "UserName": name,
                    "Arn": f"arn:aws:iam::{ACCT}:user/{name}",
                    "GroupList": [],
                    "AttachedManagedPolicies": [],
                    "UserPolicyList": [
                        {"PolicyName": "work", "PolicyDocument": {"Statement": stmts}}
                    ],
                }
            )
        else:
            trust = [
                {
                    "Effect": "Allow",
                    "Principal": {"AWS": f"arn:aws:iam::{ACCT}:root"},
                    "Action": "sts:AssumeRole",
                }
            ]
            roles.append(_role(name, trust, stmts))
    # Deploy roles can pass a service role too, so some workflows reach the data.
    for r in roles[len(services) : len(services) + len(deploy) : 4]:
        r["RolePolicyList"][0]["PolicyDocument"]["Statement"].append(
            {
                "Effect": "Allow",
                "Action": ["iam:PassRole", "lambda:CreateFunction", "lambda:InvokeFunction"],
                "Resource": [f"arn:aws:iam::{ACCT}:role/{services[0]}", "*"],
            }
        )
    (root / "aws").mkdir(parents=True)
    authz = {
        "UserDetailList": users,
        "GroupDetailList": [],
        "RoleDetailList": roles,
        "Policies": [],
    }
    (root / "aws" / "authz.json").write_text(json.dumps(authz))
    (root / "foothold.yml").write_text(
        f'org: bench\naws_account: "{ACCT}"\nrepos:\n  - full_name: bench/app\n'
        "    path: repos/app\n    visibility: private\ncrown_jewels:\n"
        f'  - arn: {BUCKET}\n    reason: data\n    actions: ["s3:GetObject"]\n'
    )
    idents = ["identities:"]
    user_names = [u["UserName"] for u in users]
    for i in range(50):
        if i % 2 == 0 and user_names:
            cred = (
                f"      - id: key-{i}\n        kind: aws-access-key\n"
                f"        authenticates_as: arn:aws:iam::{ACCT}:user/{rng.choice(user_names)}\n"
            )
        else:
            cred = (
                f"      - id: gh-{i}\n        kind: github-token\n        can_push:\n"
                '          - repo: bench/app\n            branches: ["*"]\n'
            )
        idents.append(f"  - id: dev-{i}\n    kind: developer\n    credentials:\n{cred}")
    (root / "identities.yml").write_text("\n".join(idents) + "\n")
    wf = root / "repos" / "app" / ".github" / "workflows"
    wf.mkdir(parents=True)
    for i, name in enumerate(deploy):
        (wf / f"deploy-{i}.yml").write_text(
            "on:\n  push:\n    branches: [main]\npermissions:\n  id-token: write\njobs:\n"
            "  deploy:\n    runs-on: ubuntu-latest\n    steps:\n"
            "      - uses: aws-actions/configure-aws-credentials@"
            "dc15517bef6b1d2dbba9c6871a971c61ecfbc08e\n"
            f"        with:\n          role-to-assume: arn:aws:iam::{ACCT}:role/{name}\n"
        )


def bench(n: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="foothold-bench-") as tmp:
        root = Path(tmp) / "input"
        generate(root, n)
        store = Path(tmp) / "scan.rl"
        t0 = time.perf_counter()
        result = run_scan(root, store)
        scan_s = time.perf_counter() - t0
        size = (
            sum(f.stat().st_size for f in store.rglob("*"))
            if store.is_dir()
            else store.stat().st_size
        )
        with open_store(store, readonly=True) as db:
            t0 = time.perf_counter()
            routes = len(query(db, _PATH_QUERY % MAX_HOPS))
            query_s = time.perf_counter() - t0
        fix_s = None
        if result.findings:
            t0 = time.perf_counter()
            plan_fix(root, result.findings[0].id)
            fix_s = time.perf_counter() - t0
        shutil.rmtree(root, ignore_errors=True)
        return {
            "principals": n,
            "nodes": result.counts["nodes"],
            "relationships": result.counts["relationships"],
            "findings": len(result.findings),
            "routes": routes,
            "scan_s": scan_s,
            "store_kb": size / 1024,
            "query_ms": query_s * 1000,
            "fix_s": fix_s,
        }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--principals", type=int, nargs="+", default=[1000, 5000, 10000])
    args = ap.parse_args()
    print(
        f"Machine: {platform.machine()}, {platform.system()} {platform.release()}, "
        f"Python {platform.python_version()}"
    )
    print()
    print(
        "| Principals | Nodes | Relationships | Findings | Routes | Scan (s) | Store (KB) "
        "| Path query (ms) | Fix one finding (s) |"
    )
    print("|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for n in args.principals:
        r = bench(n)
        fix = f"{r['fix_s']:.1f}" if r["fix_s"] is not None else "n/a"
        print(
            f"| {r['principals']:,} | {r['nodes']:,} | {r['relationships']:,} | {r['findings']} | "
            f"{r['routes']} | {r['scan_s']:.1f} | {r['store_kb']:,.0f} | {r['query_ms']:.0f} | "
            f"{fix} |",
            flush=True,
        )


if __name__ == "__main__":
    main()
