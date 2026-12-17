"""Descargas con caché en disco, reintentos y registro de procedencia."""

from __future__ import annotations

import hashlib
import json
import logging
import ssl
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import certifi
import httpx

log = logging.getLogger("pipeline")
USER_AGENT = "geo-observatorio/0.1 (open data research)"
RETRY_STATUS = {406, 408, 425, 429, 500, 502, 503, 504}


@dataclass
class Source:
    """Ficha de un dataset: es lo que hace rastreable cada simulación."""

    key: str
    name: str
    provider: str
    url: str
    license: str
    version: str
    resolution: str
    period: str
    notes: str = ""
    retrieved_at: str = ""
    sha256: str = ""

    def save(self, folder: Path, *files: Path) -> None:
        """Firma los archivos derivados y guarda la ficha junto a ellos."""
        h = hashlib.sha256()
        newest = 0.0
        for f in sorted(files):
            h.update(f.read_bytes())
            newest = max(newest, f.stat().st_mtime)
        self.sha256 = h.hexdigest()
        self.retrieved_at = datetime.fromtimestamp(newest, timezone.utc).isoformat(timespec="seconds")
        (folder / f"{self.key}.source.json").write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2), "utf-8"
        )


@dataclass
class Client:
    ca_extra: Path | None = None
    timeout: float = 180
    _http: httpx.Client | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        # ca_extra completa la cadena de servidores que no envían su certificado
        # intermedio. La verificación TLS permanece activa.
        ctx = ssl.create_default_context(cafile=certifi.where())
        if self.ca_extra:
            ctx.load_verify_locations(cafile=str(self.ca_extra))
        self._http = httpx.Client(
            verify=ctx, timeout=httpx.Timeout(self.timeout, connect=20), follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )

    def request(self, method: str, url: str, *, attempts: int = 6, wait: float = 4, **kw) -> httpx.Response:
        for i in range(1, attempts + 1):
            try:
                r = self._http.request(method, url, **kw)
                if r.status_code not in RETRY_STATUS:
                    r.raise_for_status()
                    return r
                reason = f"HTTP {r.status_code}"
            except httpx.TransportError as e:
                reason = type(e).__name__
            if i == attempts:
                raise RuntimeError(f"{url}: {reason} tras {attempts} intentos")
            pause = min(wait * 2 ** (i - 1), 90)
            log.warning("%s en %s; reintento %d en %.0f s", reason, url[:90], i, pause)
            time.sleep(pause)
        raise AssertionError

    def cached(self, dest: Path, method: str, url: str, **kw) -> Path:
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            body = self.request(method, url, **kw).content
            tmp = dest.with_suffix(dest.suffix + ".part")
            tmp.write_bytes(body)
            tmp.rename(dest)
        return dest
