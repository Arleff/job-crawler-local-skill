"""Deterministic, single-request availability checks for recruitment sites."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional

import httpx
from bs4 import BeautifulSoup


_BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
_CAPTCHA_MARKERS = (
    "captcha",
    "verify you are human",
    "security check",
    "unusual traffic",
    "验证码",
    "人机验证",
    "安全验证",
    "滑动验证",
)
_LOGIN_MARKERS = ("log in", "login", "sign in", "sign-in", "登录", "登入")


@dataclass(frozen=True)
class ProbeResult:
    """The outcome of a site probe, including non-sensitive diagnostics."""

    status: str
    reason: str
    http_status: Optional[int]
    candidates: int
    diagnostics: Dict[str, str] = field(default_factory=dict)


class SiteProbe:
    """Fetch one page and classify it without guessing site-specific selectors."""

    def __init__(
        self,
        http_client: Optional[httpx.AsyncClient] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        if http_client is not None and transport is not None:
            raise ValueError("provide either http_client or transport, not both")
        self._http_client = http_client
        self._transport = transport

    async def probe(self, url: str, list_selector: str = "") -> ProbeResult:
        """Issue exactly one GET request and classify its response."""
        if self._http_client is not None:
            return await self._probe_with_client(self._http_client, url, list_selector)

        async with httpx.AsyncClient(transport=self._transport) as http_client:
            return await self._probe_with_client(http_client, url, list_selector)

    async def _probe_with_client(
        self, http_client: httpx.AsyncClient, url: str, list_selector: str
    ) -> ProbeResult:
        try:
            response = await http_client.get(
                url,
                headers={"User-Agent": _BROWSER_USER_AGENT},
                follow_redirects=False,
            )
        except httpx.HTTPError as exc:
            return ProbeResult(
                status="blocked",
                reason="network_error",
                http_status=None,
                candidates=0,
                diagnostics={"exception": exc.__class__.__name__},
            )

        if response.status_code in (401, 403):
            return ProbeResult(
                status="blocked",
                reason="access_denied",
                http_status=response.status_code,
                candidates=0,
                diagnostics={"http_status": str(response.status_code)},
            )

        if response.is_error:
            return ProbeResult(
                status="blocked",
                reason="network_error",
                http_status=response.status_code,
                candidates=0,
                diagnostics={"http_status": str(response.status_code)},
            )

        page_text = response.text.casefold()
        if any(marker in page_text for marker in _CAPTCHA_MARKERS):
            return ProbeResult(
                status="blocked",
                reason="captcha_or_antibot",
                http_status=response.status_code,
                candidates=0,
                diagnostics={},
            )
        if any(marker in page_text for marker in _LOGIN_MARKERS):
            return ProbeResult(
                status="blocked",
                reason="login_required",
                http_status=response.status_code,
                candidates=0,
                diagnostics={},
            )

        candidates = self._find_candidates(response.text, list_selector)
        if candidates:
            return ProbeResult(
                status="ready",
                reason="",
                http_status=response.status_code,
                candidates=candidates,
                diagnostics={"list_selector": list_selector},
            )
        return ProbeResult(
            status="needs_configuration",
            reason="no_job_data_detected",
            http_status=response.status_code,
            candidates=0,
            diagnostics={"list_selector": list_selector},
        )

    @staticmethod
    def _find_candidates(html: str, list_selector: str) -> int:
        if not list_selector.strip():
            return 0
        try:
            return len(BeautifulSoup(html, "html.parser").select(list_selector))
        except Exception:
            return 0
