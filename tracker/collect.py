"""從 GitHub 抓取原始資料，整理成 data/latest.json。

輸出只保留計算指標需要的欄位，且都帶時間戳，所以任何一天的數字都能從這份資料重算。
"""

from datetime import datetime, timezone

AUTHORED_PR_FIELDS = """
... on PullRequest {
  number title url state isDraft createdAt mergedAt closedAt
  files(first: 100) { nodes { path } }
  closingIssuesReferences(first: 10) { nodes { number } }
  commits(last: 1) { nodes { commit { committedDate } } }
  comments(last: 10) { nodes { createdAt author { login __typename } } }
  reviews(last: 10) { nodes { submittedAt author { login __typename } } }
  reviewThreads(last: 20) {
    nodes { isResolved comments(last: 1) { nodes { createdAt author { login __typename } } } }
  }
}
"""

REVIEWED_PR_FIELDS = """
... on PullRequest {
  number title url state createdAt mergedAt closedAt
  author { login }
  files(first: 100) { nodes { path } }
  reviews(first: 30, author: $user) { nodes { state body submittedAt comments { totalCount } } }
}
"""

REQUESTED_PR_FIELDS = """
... on PullRequest { number title url createdAt author { login } }
"""

ASSIGNED_ISSUE_FIELDS = """
... on Issue {
  number title url createdAt
  timelineItems(last: 50, itemTypes: [ASSIGNED_EVENT, CROSS_REFERENCED_EVENT]) {
    nodes {
      __typename
      ... on AssignedEvent { createdAt assignee { ... on User { login } } }
      ... on CrossReferencedEvent { source { ... on PullRequest { number author { login } } } }
    }
  }
}
"""

AUTHORED_ISSUE_FIELDS = """
... on Issue { number title url state createdAt }
"""


def _is_human_other(author, user):
    """非本人、非 bot 的帳號。帳號已刪除時 author 為 None，也視為非他人。"""
    if not author:
        return False
    if author.get("__typename") == "Bot" or author["login"].endswith("[bot]"):
        return False
    return author["login"].lower() != user.lower()


def _is_me(author, user):
    return bool(author) and author["login"].lower() == user.lower()


def _latest(timestamps):
    timestamps = [t for t in timestamps if t]
    return max(timestamps) if timestamps else None


def normalize_authored_pr(node, user):
    comments = node["comments"]["nodes"]
    reviews = node["reviews"]["nodes"]
    # 只看還沒 resolve 的討論串，已 resolve 的不需要回覆。
    open_threads = [
        thread["comments"]["nodes"][0]
        for thread in node["reviewThreads"]["nodes"]
        if not thread["isResolved"] and thread["comments"]["nodes"]
    ]
    commit_dates = [c["commit"]["committedDate"] for c in node["commits"]["nodes"]]

    my_last = _latest(
        commit_dates
        + [c["createdAt"] for c in comments if _is_me(c["author"], user)]
        + [r["submittedAt"] for r in reviews if _is_me(r["author"], user)]
        + [t["createdAt"] for t in open_threads if _is_me(t["author"], user)]
    )
    others_last = _latest(
        [c["createdAt"] for c in comments if _is_human_other(c["author"], user)]
        + [r["submittedAt"] for r in reviews if _is_human_other(r["author"], user)]
        + [t["createdAt"] for t in open_threads if _is_human_other(t["author"], user)]
    )
    last_other_login = None
    if others_last:
        for entry in comments + open_threads:
            if entry["createdAt"] == others_last and _is_human_other(entry["author"], user):
                last_other_login = entry["author"]["login"]
        for review in reviews:
            if review["submittedAt"] == others_last and _is_human_other(review["author"], user):
                last_other_login = review["author"]["login"]

    return {
        "number": node["number"],
        "title": node["title"],
        "url": node["url"],
        "state": node["state"],  # OPEN / MERGED / CLOSED
        "is_draft": node["isDraft"],
        "created_at": node["createdAt"],
        "merged_at": node["mergedAt"],
        "closed_at": node["closedAt"],
        "files": [f["path"] for f in node["files"]["nodes"]],
        "closes_issues": [i["number"] for i in node["closingIssuesReferences"]["nodes"]],
        "my_last_at": my_last,
        "others_last_at": others_last,
        "others_last_login": last_other_login,
    }


def normalize_reviewed_pr(node):
    return {
        "number": node["number"],
        "title": node["title"],
        "url": node["url"],
        "state": node["state"],
        "author": (node["author"] or {}).get("login"),
        "merged_at": node["mergedAt"],
        "closed_at": node["closedAt"],
        "files": [f["path"] for f in node["files"]["nodes"]],
        "reviews": [
            {
                "state": r["state"],
                "submitted_at": r["submittedAt"],
                "has_body": bool((r["body"] or "").strip()),
                "inline_comments": r["comments"]["totalCount"],
            }
            for r in node["reviews"]["nodes"]
            if r["submittedAt"]  # PENDING 的 review 還沒送出，沒有時間
        ],
    }


def normalize_assigned_issue(node, user):
    assigned_at = None
    linked_prs = []
    for event in node["timelineItems"]["nodes"]:
        if event["__typename"] == "AssignedEvent" and _is_me(event.get("assignee"), user):
            assigned_at = event["createdAt"]  # 取最後一次指派
        if event["__typename"] == "CrossReferencedEvent":
            source = event.get("source") or {}
            if "number" in source and _is_me(source.get("author"), user):
                linked_prs.append(source["number"])
    return {
        "number": node["number"],
        "title": node["title"],
        "url": node["url"],
        "created_at": node["createdAt"],
        "assigned_at": assigned_at,
        "linked_prs": sorted(set(linked_prs)),
    }


def find_owner_lines(text, user):
    """回傳檔案中出現帳號的行號（從 1 起算）。"""
    needle = user.lower()
    return [i for i, line in enumerate(text.splitlines(), start=1) if needle in line.lower()]


def collect_project(gh, user, project):
    repo = project["repo"]
    scope = f"repo:{repo}"

    authored = gh.search(f"is:pr author:{user} {scope}", AUTHORED_PR_FIELDS)
    reviewed = gh.search(
        f"is:pr reviewed-by:{user} -author:{user} {scope}", REVIEWED_PR_FIELDS, variables={"user": user}
    )
    requested = gh.search(f"is:pr is:open review-requested:{user} {scope}", REQUESTED_PR_FIELDS)
    assigned = gh.search(f"is:issue is:open assignee:{user} {scope}", ASSIGNED_ISSUE_FIELDS)
    authored_issues = gh.search(f"is:issue author:{user} {scope}", AUTHORED_ISSUE_FIELDS)

    owner_files = {}
    for path in project.get("owner_files", []):
        text = gh.file_text(repo, path)
        owner_files[path] = None if text is None else {"lines": find_owner_lines(text, user)}

    return {
        "repo": repo,
        "authored_prs": [normalize_authored_pr(n, user) for n in authored],
        "reviewed_prs": [normalize_reviewed_pr(n) for n in reviewed],
        "review_requests": [
            {"number": n["number"], "title": n["title"], "url": n["url"],
             "created_at": n["createdAt"], "author": (n["author"] or {}).get("login")}
            for n in requested
        ],
        "assigned_issues": [normalize_assigned_issue(n, user) for n in assigned],
        "authored_issues": [
            {"number": n["number"], "title": n["title"], "url": n["url"],
             "state": n["state"], "created_at": n["createdAt"]}
            for n in authored_issues
        ],
        "issues_commented": gh.search_count(f"is:issue commenter:{user} {scope}"),
        "owner_files": owner_files,
    }


def collect_profile_repo(gh, user, repo):
    """profile 用的其他專案：只需要 PR 清單。"""
    nodes = gh.search(f"is:pr author:{user} repo:{repo}", AUTHORED_PR_FIELDS)
    return {"repo": repo, "authored_prs": [normalize_authored_pr(n, user) for n in nodes]}


def collect_all(gh, plan):
    user = plan["user"]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "user": user,
        "projects": {key: collect_project(gh, user, project) for key, project in plan["projects"].items()},
        "extra_repos": [
            collect_profile_repo(gh, user, repo) for repo in plan.get("profile", {}).get("extra_repos", [])
        ],
        "token_expiration": gh.token_expiration,
    }
