"""Registry for HTTP(S) job sites and their isolated local state."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Union
from urllib.parse import urlsplit, urlunsplit

import yaml


@dataclass(frozen=True)
class SitePaths:
    root: Path
    site_id: str

    @classmethod
    def from_root(cls, root: Path, site_id: str) -> "SitePaths":
        return cls(Path(root), site_id)

    @property
    def config_path(self) -> Path:
        return self.root / "config" / "sites" / f"{self.site_id}.yaml"

    @property
    def processed_dir(self) -> Path:
        return self.root / "data" / "sites" / self.site_id / "processed"

    @property
    def state_path(self) -> Path:
        return self.root / "data" / "sites" / self.site_id / "state.json"


@dataclass
class SiteRecord:
    site_id: str
    url: str
    display_name: str
    paths: SitePaths
    created_at: str = ""
    updated_at: str = ""
    runtime: Dict[str, Any] = field(default_factory=dict)

    def with_runtime(self, runtime: Dict[str, Any]) -> "SiteRecord":
        return replace(self, runtime=dict(runtime))


class SiteRegistry:
    def __init__(self, root: Union[Path, str]):
        self.root = Path(root)
        self.config_dir = self.root / "config" / "sites"

    def register(self, url: str, display_name: str = "") -> SiteRecord:
        canonical_url = _canonical_url(url)
        for config_path in self.config_dir.glob("*.yaml"):
            data = _read_yaml(config_path)
            if data.get("url") == canonical_url:
                return self._record_from_data(data, config_path.stem)

        base_id = _slug_for_url(canonical_url)
        site_id = base_id
        suffix_number = 0
        while (self.config_dir / f"{site_id}.yaml").exists():
            suffix_number += 1
            if suffix_number == 1:
                suffix = hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()[:8]
            else:
                suffix = hashlib.sha256(
                    f"{canonical_url}:{suffix_number}".encode("utf-8")
                ).hexdigest()[:8]
            site_id = f"{base_id}-{suffix}"

        now = _timestamp()
        record = SiteRecord(
            site_id=site_id,
            url=canonical_url,
            display_name=display_name,
            paths=SitePaths.from_root(self.root, site_id),
            created_at=now,
            updated_at=now,
        )
        self.save(record)
        _atomic_write_json(
            record.paths.state_path,
            {
                "site_id": record.site_id,
                "url": record.url,
                "status": "registered",
                "created_at": now,
                "updated_at": now,
            },
        )
        record.paths.processed_dir.mkdir(parents=True, exist_ok=True)
        return record

    def load(self, site_id: str) -> SiteRecord:
        if not _valid_site_id(site_id):
            raise ValueError("invalid site_id")
        config_path = self.config_dir / f"{site_id}.yaml"
        data = _read_yaml(config_path)
        return self._record_from_data(data, site_id)

    def save(self, record: SiteRecord) -> None:
        if not _valid_site_id(record.site_id):
            raise ValueError("invalid site_id")
        canonical_url = _canonical_url(record.url)
        record.url = canonical_url
        if not record.created_at:
            record.created_at = _timestamp()
        record.updated_at = _timestamp()
        _atomic_write_yaml(
            self.config_dir / f"{record.site_id}.yaml",
            {
                "site_id": record.site_id,
                "url": record.url,
                "display_name": record.display_name,
                "runtime": record.runtime,
                "created_at": record.created_at,
                "updated_at": record.updated_at,
            },
        )

    def _record_from_data(self, data: dict, site_id: str) -> SiteRecord:
        return SiteRecord(
            site_id=site_id,
            url=_canonical_url(data["url"]),
            display_name=data.get("display_name", ""),
            paths=SitePaths.from_root(self.root, site_id),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            runtime=data.get("runtime") or {},
        )


def _canonical_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("site URL must use http or https")
    if not parsed.hostname:
        raise ValueError("site URL must include a host")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("site URL has an invalid port") from exc
    host = parsed.hostname.lower()
    netloc = host
    if ":" in host and not host.startswith("["):
        netloc = f"[{host}]"
    if port is not None and not ((parsed.scheme.lower() == "http" and port == 80) or (parsed.scheme.lower() == "https" and port == 443)):
        netloc = f"{netloc}:{port}"
    path = parsed.path or "/"
    if path != "/":
        path = path.rstrip("/") or "/"
    return urlunsplit((parsed.scheme.lower(), netloc, path, parsed.query, ""))


def _slug_for_url(url: str) -> str:
    parsed = urlsplit(url)
    value = f"{parsed.hostname or ''}{parsed.path}"
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "site"


def _valid_site_id(site_id: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", site_id))


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _atomic_write_yaml(path: Path, data: dict) -> None:
    _atomic_write(path, yaml.safe_dump(data, sort_keys=False))


def _atomic_write_json(path: Path, data: dict) -> None:
    _atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
