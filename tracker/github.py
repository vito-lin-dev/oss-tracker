"""GitHub API 的薄包裝：GraphQL 搜尋、讀檔、Issue 操作。

只處理 HTTP 細節（分頁、重試、錯誤），不含任何指標邏輯。
"""

import time

import requests

API = "https://api.github.com"


class GitHubError(RuntimeError):
    pass


class GitHub:
    def __init__(self, token):
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        # PAT 會在回應 header 告知到期時間；GITHUB_TOKEN 沒有。
        self.token_expiration = None

    def _request(self, method, url, **kwargs):
        for attempt in range(4):
            response = self.session.request(method, url, timeout=30, **kwargs)
            expiration = response.headers.get("github-authentication-token-expiration")
            if expiration:
                self.token_expiration = expiration
            retryable = response.status_code in (502, 503, 504) or (
                response.status_code in (403, 429) and "rate limit" in response.text.lower()
            )
            if not retryable:
                return response
            time.sleep(10 * (attempt + 1))
        return response

    def graphql(self, query, variables):
        response = self._request("POST", f"{API}/graphql", json={"query": query, "variables": variables})
        if response.status_code != 200:
            raise GitHubError(f"GraphQL HTTP {response.status_code}: {response.text[:300]}")
        body = response.json()
        if body.get("errors"):
            raise GitHubError(f"GraphQL errors: {body['errors']}")
        return body["data"]

    def search(self, query_text, node_fields, variables=None, page_size=25):
        """GitHub 搜尋（type: ISSUE，含 PR 與 issue），自動分頁並回傳所有 node。"""
        extra_defs = "".join(f", ${name}: String!" for name in (variables or {}))
        query = f"""
        query($q: String!, $cursor: String{extra_defs}) {{
          search(query: $q, type: ISSUE, first: {page_size}, after: $cursor) {{
            pageInfo {{ hasNextPage endCursor }}
            nodes {{ {node_fields} }}
          }}
        }}"""
        nodes, cursor = [], None
        while True:
            data = self.graphql(query, {"q": query_text, "cursor": cursor, **(variables or {})})
            page = data["search"]
            nodes.extend(node for node in page["nodes"] if node)
            if not page["pageInfo"]["hasNextPage"]:
                return nodes
            cursor = page["pageInfo"]["endCursor"]

    def search_count(self, query_text):
        data = self.graphql(
            "query($q: String!) { search(query: $q, type: ISSUE, first: 1) { issueCount } }",
            {"q": query_text},
        )
        return data["search"]["issueCount"]

    def file_text(self, repo, path):
        """預設分支上的檔案內容；不存在時回傳 None。"""
        response = self._request(
            "GET", f"{API}/repos/{repo}/contents/{path}",
            headers={"Accept": "application/vnd.github.raw"},
        )
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise GitHubError(f"讀取 {repo}/{path} 失敗：HTTP {response.status_code}")
        return response.text

    # ---- Issue 操作（tracker repo 自己的週 Issue） ----

    def list_issues(self, repo, label, state="open"):
        response = self._request(
            "GET", f"{API}/repos/{repo}/issues",
            params={"labels": label, "state": state, "per_page": 100},
        )
        if response.status_code != 200:
            raise GitHubError(f"列出 issue 失敗：HTTP {response.status_code}")
        return [issue for issue in response.json() if "pull_request" not in issue]

    def create_issue(self, repo, title, body, labels):
        response = self._request(
            "POST", f"{API}/repos/{repo}/issues",
            json={"title": title, "body": body, "labels": labels},
        )
        if response.status_code != 201:
            raise GitHubError(f"建立 issue 失敗：HTTP {response.status_code} {response.text[:200]}")
        return response.json()

    def get_issue(self, repo, number):
        response = self._request("GET", f"{API}/repos/{repo}/issues/{number}")
        if response.status_code != 200:
            raise GitHubError(f"讀取 issue #{number} 失敗：HTTP {response.status_code}")
        return response.json()

    def update_issue(self, repo, number, **fields):
        response = self._request("PATCH", f"{API}/repos/{repo}/issues/{number}", json=fields)
        if response.status_code != 200:
            raise GitHubError(f"更新 issue #{number} 失敗：HTTP {response.status_code}")
        return response.json()

    def comment_issue(self, repo, number, body):
        response = self._request("POST", f"{API}/repos/{repo}/issues/{number}/comments", json={"body": body})
        if response.status_code != 201:
            raise GitHubError(f"留言到 issue #{number} 失敗：HTTP {response.status_code}")
