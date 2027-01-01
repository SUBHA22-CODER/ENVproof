"""The few GitHub calls the service needs."""

from __future__ import annotations

import time
from typing import Any

import httpx
import jwt

from envproof.server.settings import Settings

ATTEMPTS = 3
MAX_WAIT = 30.0


class GitHubError(Exception):
    """A GitHub call failed. The message never includes credentials."""


class GitHub:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self._settings = settings
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        self._client = httpx.Client(
            base_url=settings.github_api_url, headers=headers, timeout=20, transport=transport, follow_redirects=False
        )

    def close(self) -> None:
        self._client.close()

    def _app_jwt(self) -> str:
        key = self._settings.github_private_key
        if key is None or self._settings.github_app_id is None:
            raise GitHubError("The GitHub App is not configured.")
        issued = int(time.time())
        claims = {"iat": issued - 60, "exp": issued + 540, "iss": self._settings.github_app_id}
        return jwt.encode(claims, key.get_secret_value(), algorithm="RS256")

    def _request(
        self, method: str, path: str, token: str, body: dict[str, Any] | None = None, attempts: int = ATTEMPTS
    ) -> Any:
        problem = "no response"
        for attempt in range(attempts):
            wait = 2.0**attempt
            try:
                response = self._client.request(method, path, json=body, headers={"Authorization": f"Bearer {token}"})
            except httpx.TransportError as error:
                problem = type(error).__name__
            else:
                if response.is_success:
                    return response.json() if response.content else None
                problem = f"HTTP {response.status_code}"
                limited = response.status_code == 403 and response.headers.get("x-ratelimit-remaining") == "0"
                if response.status_code != 429 and response.status_code < 500 and not limited:
                    break
                after = response.headers.get("retry-after", "")
                wait = float(after) if after.isdigit() else wait
            if attempt < attempts - 1:
                time.sleep(min(wait, MAX_WAIT))
        raise GitHubError(f"{method} {path} failed: {problem}")

    def installation_token(self, installation_id: int, repository: str) -> str:
        """A token limited to one repository and to the permissions a run needs."""
        body = {
            "repositories": [repository.split("/")[1]],
            "permissions": {"contents": "read", "pull_requests": "write", "checks": "write"},
        }
        path = f"/app/installations/{installation_id}/access_tokens"
        return str(self._request("POST", path, self._app_jwt(), body)["token"])

    def start_check(self, token: str, repository: str, sha: str, link: str) -> int:
        body = {"name": "ENVPROOF", "head_sha": sha, "status": "in_progress", "details_url": link}
        return int(self._request("POST", f"/repos/{repository}/check-runs", token, body)["id"])

    def finish_check(
        self, token: str, repository: str, check_id: int, *, conclusion: str, title: str, summary: str
    ) -> None:
        output = {"title": title[:250], "summary": summary[:65_000]}
        body = {"status": "completed", "conclusion": conclusion, "output": output}
        self._request("PATCH", f"/repos/{repository}/check-runs/{check_id}", token, body)

    def upsert_comment(self, token: str, repository: str, number: int, marker: str, body: str) -> None:
        """Keep one comment per pull request.

        A failed POST may still have created the comment, so each new attempt looks for it first.
        """
        for attempt in range(ATTEMPTS):
            try:
                return self._upsert_comment(token, repository, number, marker, body)
            except GitHubError:
                if attempt == ATTEMPTS - 1:
                    raise
                time.sleep(2.0**attempt)

    def _upsert_comment(self, token: str, repository: str, number: int, marker: str, body: str) -> None:
        base = f"/repos/{repository}/issues"
        for page in range(1, 11):
            comments = self._request("GET", f"{base}/{number}/comments?per_page=100&page={page}", token)
            for comment in comments:
                mine = comment.get("performed_via_github_app") or {}
                if str(mine.get("id")) == self._settings.github_app_id and marker in (comment.get("body") or ""):
                    self._request("PATCH", f"{base}/comments/{comment['id']}", token, {"body": body})
                    return
            if len(comments) < 100:
                break
        self._request("POST", f"{base}/{number}/comments", token, {"body": body}, attempts=1)
