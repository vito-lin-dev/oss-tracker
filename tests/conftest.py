"""測試用的假資料：結構與 collect.py 的輸出相同，不打 API。"""

import pytest

from tracker.plan import load_plan


def pr(number, state="MERGED", created="2026-11-20T03:00:00Z", merged=None, files=(), draft=False,
       closes=(), my_last=None, others_last=None, others_login=None, title=None):
    return {
        "number": number, "title": title or f"PR {number}", "url": f"https://example.com/pull/{number}",
        "state": state, "is_draft": draft, "created_at": created,
        "merged_at": merged if state == "MERGED" else None, "closed_at": None,
        "files": list(files), "closes_issues": list(closes),
        "my_last_at": my_last, "others_last_at": others_last, "others_last_login": others_login,
    }


def reviewed(number, *reviews, author="someone"):
    return {
        "number": number, "title": f"PR {number}", "url": f"https://example.com/pull/{number}",
        "state": "OPEN", "author": author,
        "reviews": [
            {"state": state, "submitted_at": when, "has_body": body, "inline_comments": inline}
            for state, when, body, inline in reviews
        ],
    }


def project(repo, authored=(), reviewed_prs=(), assigned=(), issues=(), owner_files=None, requests=()):
    return {
        "repo": repo, "authored_prs": list(authored), "reviewed_prs": list(reviewed_prs),
        "review_requests": list(requests), "assigned_issues": list(assigned),
        "authored_issues": list(issues), "issues_commented": 3, "owner_files": owner_files or {},
    }


@pytest.fixture
def plan():
    return load_plan()


@pytest.fixture
def data():
    return {
        "generated_at": "2026-12-09T22:17:00+00:00",
        "user": "vito-lin-dev",
        "token_expiration": None,
        "extra_repos": [],
        "projects": {
            "lmcache": project(
                "LMCache/LMCache",
                authored=[pr(5001, state="OPEN", created="2026-12-08T02:00:00Z", draft=True, closes=[4698],
                             my_last="2026-12-08T02:00:00Z")],
                assigned=[{"number": 4698, "title": "pool unit", "url": "u", "created_at": "2026-11-01T00:00:00Z",
                           "assigned_at": "2026-12-01T00:00:00Z", "linked_prs": []}],
                owner_files={"MAINTAINERS.md": {"lines": []}, ".github/CODEOWNERS": {"lines": []}},
            ),
            "llm-d-router": project(
                "llm-d/llm-d-router",
                authored=[
                    pr(4293, merged="2026-11-17T08:00:00Z", files=["pkg/epp/framework/plugins/scheduling/filter/sloheadroomtier/filter.go"]),
                    pr(4335, merged="2026-11-25T08:00:00Z", files=["pkg/epp/datalayer/README.md"]),
                    pr(4711, merged="2026-11-28T08:00:00Z", files=["pkg/kvevents/events.go"]),
                    pr(4765, state="OPEN", created="2026-11-29T08:00:00Z", files=["pkg/epp/metrics/x.go"],
                       my_last="2026-11-30T08:00:00Z", others_last="2026-12-08T08:00:00Z", others_login="elevran"),
                ],
                reviewed_prs=[
                    reviewed(4801, ("COMMENTED", "2026-12-08T01:00:00Z", True, 2)),
                    reviewed(4823, ("APPROVED", "2026-12-09T01:00:00Z", False, 0)),
                    reviewed(4500, ("COMMENTED", "2026-11-20T01:00:00Z", True, 0)),
                ],
                owner_files={"CODEOWNERS": {"lines": []}, ".github/CODEOWNERS": None},
            ),
            "vllm": project(
                "vllm-project/vllm",
                authored=[pr(63580, merged="2026-11-14T08:00:00Z")]
                + [pr(n, state="OPEN") for n in (64069, 64768, 64991, 64995, 68709, 70611)],
                reviewed_prs=[reviewed(59368, ("COMMENTED", "2026-10-24T01:00:00Z", True, 0))],
            ),
            "nvsentinel": project(
                "NVIDIA/NVSentinel",
                authored=[pr(n, merged="2026-11-18T08:00:00Z") for n in (2415, 2416, 2420, 2421, 2430)],
                owner_files={"OWNERS": {"lines": []}, "OWNERS_ALIASES": {"lines": []}},
            ),
            "agent-router": project("theagentrouter/agent-router"),
        },
    }
