"""DingTalk document synchronization."""

from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, Mapping, Optional
from urllib.parse import quote, urlsplit

import fcntl
import httpx


class DingTalkAPIError(RuntimeError):
    """Raised when a DingTalk API operation fails."""


_JOB_COLUMNS = (
    ("title", "岗位"),
    ("company", "公司"),
    ("city", "城市"),
    ("district", "区域"),
    ("salary", "薪资"),
    ("experience", "经验"),
    ("education", "学历"),
    ("job_type", "职位类型"),
    ("headcount", "人数"),
    ("benefits", "福利"),
    ("description", "职位描述"),
    ("publish_time", "发布时间"),
    ("source_site", "来源站点"),
    ("source_url", "来源链接"),
    ("crawl_time", "抓取时间"),
    ("quality_status", "质量状态"),
    ("failure_reason", "失败原因"),
)


def _escape_markdown_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return (
        text.replace("\\", r"\\")
        .replace("[", r"\[")
        .replace("]", r"\]")
        .replace("|", r"\|")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br>")
    )


def _safe_http_url(value: Any) -> Optional[str]:
    raw_url = str(value).strip()
    try:
        parsed = urlsplit(raw_url)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return quote(raw_url, safe=":/?#[]@!$&'(*+,;=%")


def _job_value(job: Mapping[str, Any], field: str) -> Any:
    aliases = {
        "publish_time": ("published_at",),
        "source_site": ("source_platform",),
        "crawl_time": ("crawled_at",),
        "source_url": ("url", "detail_url"),
    }
    value = job.get(field)
    if value not in (None, ""):
        return value
    for alias in aliases.get(field, ()):
        value = job.get(alias)
        if value not in (None, ""):
            return value
    return ""


def _render_table(jobs: list[dict]) -> list[str]:
    lines = [
        "| {} |".format(" | ".join(label for _, label in _JOB_COLUMNS)),
        "| {} |".format(" | ".join("---" for _ in _JOB_COLUMNS)),
    ]
    for job in jobs:
        cells = []
        for field, _ in _JOB_COLUMNS:
            value = _job_value(job, field)
            if field == "source_url":
                safe_url = _safe_http_url(value) if value else None
                value = (
                    "[{}]({})".format(_escape_markdown_cell(value), safe_url)
                    if safe_url
                    else ""
                )
            else:
                value = _escape_markdown_cell(value)
            cells.append(str(value))
        lines.append("| {} |".format(" | ".join(cells)))
    return lines


def render_jobs_markdown(
    jobs: list[dict],
    exported_at: str = "",
    site_id: str = "",
    title: str = "招聘岗位数据",
) -> str:
    """Render every job in deterministic sections of at most 100 rows."""
    lines = ["# {}".format(_escape_markdown_cell(title)), "", "共 {} 条".format(len(jobs))]
    if site_id:
        lines.extend(["", "站点：{}".format(_escape_markdown_cell(site_id))])
    if exported_at:
        lines.extend(["", "导出时间：{}".format(_escape_markdown_cell(exported_at))])

    if not jobs:
        lines.extend([""] + _render_table([]))
    for start in range(0, len(jobs), 100):
        section = jobs[start : start + 100]
        lines.extend(
            [
                "",
                "## 岗位 {}-{}".format(start + 1, start + len(section)),
                "",
            ]
            + _render_table(section)
        )
    return "\n".join(lines)


def _find_mapping_with_keys(value: Any, keys: Iterable[str]) -> Optional[Mapping[str, Any]]:
    required = tuple(keys)
    if isinstance(value, Mapping):
        if all(key in value for key in required):
            return value
        for nested in value.values():
            found = _find_mapping_with_keys(nested, required)
            if found is not None:
                return found
    elif isinstance(value, list):
        for nested in value:
            found = _find_mapping_with_keys(nested, required)
            if found is not None:
                return found
    return None


def _find_named_value(value: Any, name: str) -> Any:
    if isinstance(value, Mapping):
        if name in value:
            return value[name]
        for nested in value.values():
            found = _find_named_value(nested, name)
            if found is not None:
                return found
    elif isinstance(value, list):
        for nested in value:
            found = _find_named_value(nested, name)
            if found is not None:
                return found
    return None


class DingTalkDocsClient:
    """Small synchronous client for creating and overwriting DingTalk docs."""

    _STATE_FIELDS = (
        "workspace_id",
        "root_node_id",
        "node_id",
        "doc_key",
        "url",
        "updated_at",
    )

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        operator_id: str,
        http_client: Optional[httpx.Client] = None,
        api_base: str = "https://api.dingtalk.com",
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.operator_id = operator_id
        self.api_base = api_base.rstrip("/")
        self._owns_http_client = http_client is None
        self._http_client = (
            http_client if http_client is not None else httpx.Client(timeout=30.0)
        )
        self._sensitive_values = [client_id, client_secret]

    def close(self) -> None:
        if self._owns_http_client:
            self._http_client.close()

    def __enter__(self) -> "DingTalkDocsClient":
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()

    def _redact(self, value: Any) -> str:
        text = str(value)
        for sensitive in self._sensitive_values:
            if sensitive:
                text = text.replace(sensitive, "[REDACTED]")
        return text

    def _api_error(
        self,
        status: Any,
        code: Any,
        message: Any,
    ) -> DingTalkAPIError:
        return DingTalkAPIError(
            "DingTalk API failed: HTTP {}; code={}; message={}".format(
                status,
                self._redact(code or "Unknown"),
                self._redact(message or "Unknown error"),
            )
        )

    def _request(
        self,
        method: str,
        path: str,
        access_token: str = "",
        require_success: bool = False,
        **kwargs: Any
    ) -> Dict[str, Any]:
        headers = dict(kwargs.pop("headers", {}))
        if access_token:
            headers["x-acs-dingtalk-access-token"] = access_token
        try:
            response = self._http_client.request(
                method,
                "{}{}".format(self.api_base, path),
                headers=headers,
                **kwargs
            )
        except httpx.RequestError as exc:
            raise self._api_error("unavailable", "RequestError", exc) from None

        try:
            payload = response.json() if response.content else {}
        except ValueError:
            if response.is_success and response.content:
                raise self._api_error(
                    response.status_code,
                    "InvalidResponse",
                    "response body is not valid JSON",
                ) from None
            payload = {}

        code = _find_named_value(payload, "code")
        message = _find_named_value(payload, "message")
        success = _find_named_value(payload, "success")
        code_is_error = code not in (None, "", 0, "0", "success", "Success")
        if (
            require_success
            and response.is_success
            and not code_is_error
            and success is not True
        ):
            raise self._api_error(
                response.status_code,
                "InvalidResponse",
                "overwrite response must contain success=true",
            )
        if response.is_error or code_is_error or success is False:
            raise self._api_error(
                response.status_code,
                code or "HTTPError",
                message or response.reason_phrase,
            )
        if not isinstance(payload, dict):
            raise self._api_error(
                response.status_code,
                "InvalidResponse",
                "response must be a JSON object",
            )
        return payload

    def _access_token(self) -> str:
        payload = self._request(
            "POST",
            "/v1.0/oauth2/accessToken",
            json={"appKey": self.client_id, "appSecret": self.client_secret},
        )
        token = _find_named_value(payload, "accessToken")
        if not token:
            raise self._api_error(
                200, "InvalidResponse", "accessToken is missing from response"
            )
        token_text = str(token)
        self._sensitive_values.append(token_text)
        return token_text

    def _discover_workspace(self, access_token: str) -> Dict[str, str]:
        payload = self._request(
            "GET",
            "/v2.0/wiki/mineWorkspaces",
            access_token=access_token,
            params={"operatorId": self.operator_id},
        )
        workspace = payload.get("workspace")
        if not isinstance(workspace, Mapping) or not all(
            key in workspace for key in ("workspaceId", "rootNodeId")
        ):
            raise self._api_error(
                200, "WorkspaceNotFound", "no workspace is available"
            )
        return {
            "workspace_id": str(workspace["workspaceId"]),
            "root_node_id": str(workspace["rootNodeId"]),
        }

    def _create_document(
        self,
        access_token: str,
        workspace_id: str,
        root_node_id: str,
        title: str,
    ) -> Dict[str, str]:
        payload = self._request(
            "POST",
            "/v1.0/doc/workspaces/{}/docs".format(workspace_id),
            access_token=access_token,
            json={
                "docType": "DOC",
                "name": title,
                "operatorId": self.operator_id,
                "parentNodeId": root_node_id,
            },
        )
        document = _find_mapping_with_keys(payload, ("docKey", "nodeId"))
        if document is None:
            raise self._api_error(
                200, "InvalidResponse", "created document identifiers are missing"
            )
        return {
            "workspace_id": str(document.get("workspaceId", workspace_id)),
            "root_node_id": root_node_id,
            "node_id": str(document["nodeId"]),
            "doc_key": str(document["docKey"]),
            "url": str(document.get("url", "")),
        }

    def _overwrite_document(
        self,
        access_token: str,
        doc_key: str,
        content: str,
    ) -> None:
        self._request(
            "POST",
            "/v1.0/doc/suites/documents/{}/overwriteContent".format(doc_key),
            access_token=access_token,
            require_success=True,
            params={"operatorId": self.operator_id},
            json={
                "content": content,
                "dataType": "markdown",
            },
        )

    def _delete_document(
        self,
        access_token: str,
        workspace_id: str,
        node_id: str,
    ) -> None:
        self._request(
            "DELETE",
            "/v1.0/doc/workspaces/{}/docs/{}".format(workspace_id, node_id),
            access_token=access_token,
            params={"operatorId": self.operator_id},
        )

    def _load_state(self, state_path: Path) -> Dict[str, Any]:
        try:
            with state_path.open("r", encoding="utf-8") as state_file:
                state = json.load(state_file)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise DingTalkAPIError(
                "Unable to read DingTalk state: {}".format(self._redact(exc))
            ) from None
        if not isinstance(state, dict):
            raise DingTalkAPIError(
                "Invalid DingTalk state: top-level JSON value must be an object"
            )
        if state:
            doc_key = state.get("doc_key")
            if not isinstance(doc_key, str) or not doc_key.strip():
                raise DingTalkAPIError(
                    "Invalid DingTalk state: doc_key must be a non-empty string"
                )
        return state

    def _write_state(self, state_path: Path, state: Mapping[str, Any]) -> None:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(state_path.parent),
                prefix=".{}.".format(state_path.name),
                suffix=".tmp",
                delete=False,
            ) as state_file:
                temporary_path = Path(state_file.name)
                json.dump(
                    state,
                    state_file,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
                state_file.write("\n")
                state_file.flush()
                os.fsync(state_file.fileno())
            os.replace(str(temporary_path), str(state_path))
        except OSError as exc:
            if temporary_path is not None:
                try:
                    temporary_path.unlink()
                except OSError:
                    pass
            raise DingTalkAPIError(
                "Unable to write DingTalk state: {}".format(self._redact(exc))
            ) from None

    @contextmanager
    def _state_lock(self, state_path: Path) -> Iterator[None]:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = state_path.with_name("{}.lock".format(state_path.name))
        try:
            with lock_path.open("a", encoding="utf-8") as lock_file:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        except OSError as exc:
            raise DingTalkAPIError(
                "Unable to lock DingTalk state: {}".format(self._redact(exc))
            ) from None

    def sync_jobs(
        self,
        jobs: list[dict],
        state_path: Any,
        title: str = "招聘岗位数据",
        site_id: str = "",
    ) -> dict:
        """Create or reuse a DingTalk doc, overwrite it, and persist its state."""
        path = Path(state_path)
        with self._state_lock(path):
            state = self._load_state(path)
            created = not bool(state.get("doc_key"))
            access_token = self._access_token()

            if not created:
                document_state = {
                    field: state.get(field, "")
                    for field in self._STATE_FIELDS
                    if field != "updated_at"
                }
            else:
                workspace = self._discover_workspace(access_token)
                document_state = self._create_document(
                    access_token,
                    workspace["workspace_id"],
                    workspace["root_node_id"],
                    title,
                )
                document_state["updated_at"] = ""
                created_state = {
                    field: document_state.get(field, "")
                    for field in self._STATE_FIELDS
                }
                try:
                    self._write_state(path, created_state)
                except DingTalkAPIError:
                    try:
                        self._delete_document(
                            access_token,
                            document_state["workspace_id"],
                            document_state["node_id"],
                        )
                    except DingTalkAPIError:
                        pass
                    raise

            self._overwrite_document(
                access_token,
                str(document_state["doc_key"]),
                render_jobs_markdown(jobs, site_id=site_id, title=title),
            )
            document_state["updated_at"] = (
                datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            )
            saved_state = {
                field: document_state.get(field, "") for field in self._STATE_FIELDS
            }
            self._write_state(path, saved_state)
            result = dict(saved_state)
            result["created"] = created
            return result
