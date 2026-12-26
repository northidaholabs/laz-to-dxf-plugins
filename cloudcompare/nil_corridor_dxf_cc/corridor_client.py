"""Zero-dependency Python client for North Idaho Labs Corridor LAZ-to-DXF API.

Uses only the Python standard library so desktop and server plugins (QGIS,
WebODM, CloudCompare, FreeCAD) can vendor or import this single module without
installing `requests`, `boto3`, or any third-party packages.

Works identically against both:
  - Hosted API:      https://northidaholabs.com/api/corridor
  - Local container: http://127.0.0.1:8787/api/corridor  (python -m corridor.server)
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import ssl
import sys
import time
import urllib.parse
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_BASE_URL = "https://northidaholabs.com/api/corridor"
UPLOAD_CHUNK_BYTES = 1024 * 1024  # 1 MiB
DOWNLOAD_CHUNK_BYTES = 1024 * 1024  # 1 MiB
USER_AGENT = "nil-corridor-client/0.1"
ALLOWED_URL_SCHEMES = frozenset({"http", "https"})
MAX_REDIRECTS = 5
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


class CorridorError(RuntimeError):
    """Base error for corridor API client failures."""


class CorridorAPIError(CorridorError):
    """HTTP error returned by the corridor API or upload/download endpoint."""

    def __init__(self, status: int, message: str, body: dict[str, Any] | None = None) -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.message = message
        self.body = body or {}


class CorridorCancelledError(CorridorError):
    """Raised when a caller-supplied `is_cancelled` callback returns True."""


@dataclass(frozen=True)
class RunResult:
    job_id: str
    zip_path: Path
    extract_dir: Path | None = None
    dxf_path: Path | None = None
    qa_json_path: Path | None = None
    qa_html_path: Path | None = None
    summary_path: Path | None = None
    geojson_path: Path | None = None
    csv_path: Path | None = None
    receipt_path: Path | None = None
    classified_laz_path: Path | None = None
    gpkg_path: Path | None = None
    remaining_runs: int | None = None


def _origin(url: str) -> tuple[str, str]:
    parsed = urllib.parse.urlsplit(url)
    return parsed.scheme.lower(), parsed.netloc.lower()


def parse_http_url(url: str) -> urllib.parse.SplitResult:
    """Parse `url` and reject every scheme other than http/https."""
    parsed = urllib.parse.urlsplit(url)
    scheme = parsed.scheme.lower()
    if scheme not in ALLOWED_URL_SCHEMES:
        raise CorridorError(f"unsupported URL scheme: {scheme!r} (only http and https are allowed)")
    if not parsed.hostname:
        raise CorridorError(f"invalid URL (missing host): {url!r}")
    return parsed


def _request_target(parsed: urllib.parse.SplitResult) -> str:
    target = parsed.path or "/"
    if parsed.query:
        target = f"{target}?{parsed.query}"
    return target


def _parse_error_message(raw: bytes, fallback: str) -> tuple[str, dict[str, Any]]:
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        text = raw.decode("utf-8", errors="replace").strip()
        return (text[:300] if text else fallback), {}
    if isinstance(doc, dict):
        msg = doc.get("error") or doc.get("message") or fallback
        return str(msg), doc
    return fallback, {}


def extract_deliverable(zip_path: Path, dest_dir: Path) -> dict[str, Path | None]:
    """Safely unpack a deliverable ZIP into `dest_dir` and return key artifact paths."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    root = dest_dir.resolve()
    dxf_path: Path | None = None
    qa_json_path: Path | None = None
    qa_html_path: Path | None = None
    summary_path: Path | None = None
    geojson_path: Path | None = None
    csv_path: Path | None = None
    receipt_path: Path | None = None
    classified_laz_path: Path | None = None
    gpkg_path: Path | None = None

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            member = Path(info.filename)
            if member.is_absolute() or ".." in member.parts:
                raise CorridorError(f"unsafe path in deliverable ZIP: {info.filename!r}")
            target = (root / member).resolve()
            if root != target and root not in target.parents:
                raise CorridorError(f"path escapes extract_dir: {info.filename!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                while True:
                    chunk = src.read(DOWNLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    dst.write(chunk)
            low = target.name.lower()
            if low.endswith(".dxf") and dxf_path is None:
                dxf_path = target
            elif (low.endswith("-qa.json") or low == "qa_flags.json") and qa_json_path is None:
                qa_json_path = target
            elif (low.endswith("-qa.html") or low == "qa.html") and qa_html_path is None:
                qa_html_path = target
            elif low in ("summary.txt", "summary.json") and summary_path is None:
                summary_path = target
            elif low.endswith(".geojson") and geojson_path is None:
                geojson_path = target
            elif low.endswith(".csv") and csv_path is None:
                csv_path = target
            elif (low == "receipt.json" or low.endswith("-receipt.json")) and receipt_path is None:
                receipt_path = target
            elif (
                low.endswith(("-classified.laz", "-classified.las", "canopy_segmented.laz", "canopy_segmented.las"))
                and classified_laz_path is None
            ):
                classified_laz_path = target
            elif low.endswith(".gpkg") and gpkg_path is None:
                gpkg_path = target

    return {
        "dxf_path": dxf_path,
        "qa_json_path": qa_json_path,
        "qa_html_path": qa_html_path,
        "summary_path": summary_path,
        "geojson_path": geojson_path,
        "csv_path": csv_path,
        "receipt_path": receipt_path,
        "classified_laz_path": classified_laz_path,
        "gpkg_path": gpkg_path,
    }


class CorridorClient:
    """Thin stdlib HTTP client for hosted `/api/corridor` and local `corridor.server`."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        *,
        token: str | None = None,
        timeout_s: float = 60.0,
        user_agent: str = USER_AGENT,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        parse_http_url(self.base_url)
        self.token = token.strip() if token else None
        self.timeout_s = timeout_s
        self.user_agent = user_agent
        self.ssl_context = ssl_context

    def _same_origin(self, url: str) -> bool:
        return _origin(url) == _origin(self.base_url)

    def _connection_for(self, parsed: urllib.parse.SplitResult) -> http.client.HTTPConnection:
        host = parsed.hostname
        if not host:
            raise CorridorError(f"invalid URL (missing host): {parsed.geturl()!r}")
        scheme = parsed.scheme.lower()
        port = parsed.port or (443 if scheme == "https" else 80)
        if scheme == "https":
            return http.client.HTTPSConnection(host, port, timeout=self.timeout_s, context=self.ssl_context)
        return http.client.HTTPConnection(host, port, timeout=self.timeout_s)

    def _open_http(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None = None,
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse, str]:
        """Open an http/https URL with http.client, following a small number of redirects."""
        current_url = url
        current_method = method
        current_headers = dict(headers)
        current_body = body
        for _ in range(MAX_REDIRECTS + 1):
            parsed = parse_http_url(current_url)
            conn = self._connection_for(parsed)
            try:
                conn.request(current_method, _request_target(parsed), body=current_body, headers=current_headers)
                resp = conn.getresponse()
            except (OSError, http.client.HTTPException) as exc:
                conn.close()
                raise CorridorError(f"network error calling {current_method} {current_url}: {exc}") from None

            if resp.status not in REDIRECT_STATUSES:
                return conn, resp, current_url

            location = resp.getheader("Location")
            resp.read()
            conn.close()
            if not location:
                raise CorridorError(f"redirect from {current_url} missing Location header")
            next_url = urllib.parse.urljoin(current_url, location)
            parse_http_url(next_url)
            if _origin(next_url) != _origin(current_url):
                current_headers.pop("Authorization", None)
            if resp.status in (301, 302, 303) and current_method not in ("GET", "HEAD"):
                current_method = "GET"
                current_body = None
                current_headers.pop("Content-Type", None)
                current_headers.pop("Content-Length", None)
            current_url = next_url
        raise CorridorError(f"too many redirects starting from {url}")

    def _json_request(self, method: str, path: str, body: dict[str, Any] | None = None, *, auth: bool = True) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {
            "Accept": "application/json",
            "User-Agent": self.user_agent,
        }
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data: bytes | None = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        conn, resp, final_url = self._open_http(method, url, headers, data)
        try:
            raw = resp.read()
            status = resp.status
            reason = resp.reason
        finally:
            conn.close()

        if not (200 <= status < 300):
            msg, err_body = _parse_error_message(raw, reason or f"HTTP {status}")
            raise CorridorAPIError(status, msg, err_body)

        if not raw.strip():
            return {}
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise CorridorError(f"invalid JSON from {method} {final_url}: {exc}") from None
        if not isinstance(parsed, dict):
            raise CorridorError(f"unexpected non-object JSON from {method} {final_url}")
        return parsed

    def health(self) -> dict[str, Any]:
        return self._json_request("GET", "/health", auth=False)

    def request_code(self, email: str) -> dict[str, Any]:
        return self._json_request("POST", "/code", {"email": email}, auth=False)

    def verify_code(self, email: str, code: str) -> dict[str, Any]:
        payload: dict[str, Any] = {"email": email, "code": code}
        # Assigned separately so Bandit B105 does not treat the JSON flag name as a secret.
        payload["return_token"] = True
        resp = self._json_request("POST", "/verify", payload, auth=False)
        tok = resp.get("token")
        if isinstance(tok, str) and tok:
            self.token = tok
        return resp

    def me(self) -> dict[str, Any]:
        return self._json_request("GET", "/me")

    def create_job(
        self,
        path: Path,
        *,
        options: dict[str, bool] | None = None,
        job_type: str | None = None,
    ) -> dict[str, Any]:
        if not path.is_file():
            raise FileNotFoundError(f"input file not found: {path}")
        size_bytes = path.stat().st_size
        payload: dict[str, Any] = {"filename": path.name, "size_bytes": size_bytes}
        if job_type:
            payload["job_type"] = job_type
        if options:
            payload["options"] = dict(options)
        return self._json_request("POST", "/jobs", payload)

    def upload_file(
        self,
        upload_url: str,
        path: Path,
        headers: dict[str, str] | None = None,
        *,
        on_progress: Callable[[int, int], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> None:
        """Stream `path` to `upload_url` via HTTP PUT without buffering the whole file in RAM."""
        if not path.is_file():
            raise FileNotFoundError(f"point cloud not found: {path}")
        total = path.stat().st_size
        parsed = parse_http_url(upload_url)
        scheme = parsed.scheme.lower()
        host = parsed.hostname
        if not host:
            raise CorridorError(f"invalid upload URL: {upload_url!r}")
        port = parsed.port or (443 if scheme == "https" else 80)
        target = _request_target(parsed)

        req_headers = {"User-Agent": self.user_agent, "Content-Length": str(total)}
        if headers:
            req_headers.update(headers)
        if "Content-Type" not in req_headers and "content-type" not in {k.lower() for k in req_headers}:
            req_headers["Content-Type"] = "application/octet-stream"
        # Forward Bearer token only to same-origin local servers; never to presigned S3 URLs.
        if self.token and self._same_origin(upload_url):
            req_headers["Authorization"] = f"Bearer {self.token}"

        conn: http.client.HTTPConnection
        if scheme == "https":
            conn = http.client.HTTPSConnection(host, port, timeout=self.timeout_s, context=self.ssl_context)
        else:
            conn = http.client.HTTPConnection(host, port, timeout=self.timeout_s)

        sent = 0
        try:
            conn.putrequest("PUT", target)
            for k, v in req_headers.items():
                conn.putheader(k, v)
            conn.endheaders()

            with path.open("rb") as fh:
                while True:
                    if is_cancelled and is_cancelled():
                        raise CorridorCancelledError("upload cancelled")
                    chunk = fh.read(UPLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    conn.send(chunk)
                    sent += len(chunk)
                    if on_progress:
                        on_progress(sent, total)

            resp = conn.getresponse()
            raw = resp.read()
            if not (200 <= resp.status < 300):
                msg, err_body = _parse_error_message(raw, resp.reason or f"HTTP {resp.status}")
                raise CorridorAPIError(resp.status, msg, err_body)
        except CorridorError:
            raise
        except (OSError, http.client.HTTPException) as exc:
            raise CorridorError(f"upload failed after {sent}/{total} bytes: {exc}") from None
        finally:
            conn.close()

    def start_job(self, job_id: str) -> dict[str, Any]:
        return self._json_request("POST", f"/jobs/{urllib.parse.quote(job_id, safe='')}/start", {})

    def get_job(self, job_id: str) -> dict[str, Any]:
        return self._json_request("GET", f"/jobs/{urllib.parse.quote(job_id, safe='')}")

    def wait_for_job(
        self,
        job_id: str,
        *,
        poll_s: float = 5.0,
        timeout_s: float = 3600.0,
        on_status: Callable[[dict[str, Any]], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> dict[str, Any]:
        deadline = monotonic() + timeout_s
        while True:
            if is_cancelled and is_cancelled():
                raise CorridorCancelledError("job polling cancelled")
            status = self.get_job(job_id)
            if on_status:
                on_status(status)
            state = str(status.get("state") or "")
            if state == "finished":
                return status
            if state == "failed":
                raise CorridorError(str(status.get("error") or "processing failed"))
            if monotonic() >= deadline:
                raise CorridorError(f"timed out after {timeout_s:.0f}s waiting for job {job_id} (last state: {state})")
            sleep(poll_s)

    def download_deliverable(
        self,
        download_url: str,
        dest_zip: Path,
        *,
        on_progress: Callable[[int, int], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> Path:
        headers = {"User-Agent": self.user_agent}
        if self.token and self._same_origin(download_url):
            headers["Authorization"] = f"Bearer {self.token}"
        dest_zip.parent.mkdir(parents=True, exist_ok=True)
        part = dest_zip.with_suffix(dest_zip.suffix + ".part")
        written = 0
        conn: http.client.HTTPConnection | None = None
        try:
            conn, resp, _final_url = self._open_http("GET", download_url, headers)
            if not (200 <= resp.status < 300):
                raw = resp.read()
                msg, err_body = _parse_error_message(raw, resp.reason or f"HTTP {resp.status}")
                raise CorridorAPIError(resp.status, msg, err_body)
            raw_len = resp.getheader("Content-Length")
            total = int(raw_len) if raw_len and raw_len.isdigit() else 0
            with part.open("wb") as fh:
                while True:
                    if is_cancelled and is_cancelled():
                        raise CorridorCancelledError("download cancelled")
                    chunk = resp.read(DOWNLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    fh.write(chunk)
                    written += len(chunk)
                    if on_progress:
                        on_progress(written, total)
            part.replace(dest_zip)
            return dest_zip
        except CorridorError:
            part.unlink(missing_ok=True)
            raise
        except (OSError, http.client.HTTPException) as exc:
            part.unlink(missing_ok=True)
            raise CorridorError(f"download failed after {written} bytes: {exc}") from None
        finally:
            if conn is not None:
                conn.close()

    def run(
        self,
        laz_path: Path,
        out_zip: Path,
        *,
        extract_dir: Path | None = None,
        options: dict[str, bool] | None = None,
        job_type: str | None = None,
        poll_s: float = 5.0,
        timeout_s: float = 3600.0,
        on_stage: Callable[[str], None] | None = None,
        on_upload_progress: Callable[[int, int], None] | None = None,
        on_download_progress: Callable[[int, int], None] | None = None,
        on_status: Callable[[dict[str, Any]], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> RunResult:
        """End-to-end helper: create job -> upload -> start -> poll -> download -> optional extract."""
        if on_stage:
            on_stage("creating_job")
        job = self.create_job(laz_path, options=options, job_type=job_type)
        job_id = str(job["job_id"])
        upload_url = str(job["upload_url"])
        upload_headers = job.get("headers") if isinstance(job.get("headers"), dict) else None

        if on_stage:
            on_stage("uploading")
        self.upload_file(upload_url, laz_path, upload_headers, on_progress=on_upload_progress, is_cancelled=is_cancelled)

        if on_stage:
            on_stage("starting")
        started = self.start_job(job_id)
        remaining = started.get("remaining_runs") if isinstance(started.get("remaining_runs"), int) else None

        if on_stage:
            on_stage("processing")
        finished = self.wait_for_job(
            job_id,
            poll_s=poll_s,
            timeout_s=timeout_s,
            on_status=on_status,
            is_cancelled=is_cancelled,
        )
        download_url = str(finished["download_url"])

        if on_stage:
            on_stage("downloading")
        self.download_deliverable(download_url, out_zip, on_progress=on_download_progress, is_cancelled=is_cancelled)

        extracted: dict[str, Path | None] = {}
        if extract_dir is not None:
            if on_stage:
                on_stage("extracting")
            extracted = extract_deliverable(out_zip, extract_dir)

        return RunResult(
            job_id=job_id,
            zip_path=out_zip,
            extract_dir=extract_dir,
            dxf_path=extracted.get("dxf_path"),
            qa_json_path=extracted.get("qa_json_path"),
            qa_html_path=extracted.get("qa_html_path"),
            summary_path=extracted.get("summary_path"),
            geojson_path=extracted.get("geojson_path"),
            csv_path=extracted.get("csv_path"),
            receipt_path=extracted.get("receipt_path"),
            classified_laz_path=extracted.get("classified_laz_path"),
            gpkg_path=extracted.get("gpkg_path"),
            remaining_runs=remaining,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CLI client for North Idaho Labs LAZ-to-DXF API (hosted or local).")
    parser.add_argument(
        "--url",
        default=os.environ.get("CORRIDOR_API_URL", DEFAULT_BASE_URL),
        help=f"API base URL (default: {DEFAULT_BASE_URL} or CORRIDOR_API_URL)",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("CORRIDOR_API_TOKEN", "").strip() or None,
        help="Bearer token or nilc_ API key (or CORRIDOR_API_TOKEN)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("health", help="Check API health")
    sub.add_parser("me", help="Inspect current account / remaining runs")

    p_login = sub.add_parser("login", help="Sign in via 6-digit email code and print a Bearer session token")
    p_login.add_argument("--email", required=True, help="Work email address")
    p_login.add_argument("--code", default=None, help="6-digit verification code (omit to request a new code and prompt)")

    p_run = sub.add_parser("run", help="Upload a .las/.laz scan, wait for processing, and download the deliverable ZIP")
    p_run.add_argument("cloud", type=Path, help="Input .las or .laz file")
    p_run.add_argument("--out-zip", type=Path, required=True, help="Output ZIP path")
    p_run.add_argument("--extract-dir", type=Path, default=None, help="Optional directory to unpack DXF + QA files")
    p_run.add_argument("--include-curb", action="store_true")
    p_run.add_argument("--curb-pair", action="store_true")
    p_run.add_argument("--split-marking-color", action="store_true")
    p_run.add_argument("--poll-s", type=float, default=5.0)
    p_run.add_argument("--timeout-s", type=float, default=3600.0)

    args = parser.parse_args(argv)
    client = CorridorClient(args.url, token=args.token)

    try:
        if args.cmd == "health":
            print(json.dumps(client.health(), indent=2))
            return 0
        if args.cmd == "me":
            print(json.dumps(client.me(), indent=2))
            return 0
        if args.cmd == "login":
            code = args.code
            if not code:
                client.request_code(args.email)
                print(f"Sent 6-digit code to {args.email}.", file=sys.stderr)
                code = input("Enter 6-digit code: ").strip()
            resp = client.verify_code(args.email, code)
            print(json.dumps(resp, indent=2))
            return 0
        if args.cmd == "run":
            opts = {
                "include_curb": bool(args.include_curb),
                "curb_pair": bool(args.curb_pair),
                "split_marking_color": bool(args.split_marking_color),
            }
            res = client.run(
                args.cloud,
                args.out_zip,
                extract_dir=args.extract_dir,
                options=opts,
                poll_s=args.poll_s,
                timeout_s=args.timeout_s,
                on_stage=lambda st: print(f"[{st}]", file=sys.stderr, flush=True),
            )
            print(
                json.dumps(
                    {
                        "job_id": res.job_id,
                        "zip_path": str(res.zip_path),
                        "dxf_path": str(res.dxf_path) if res.dxf_path else None,
                        "qa_json_path": str(res.qa_json_path) if res.qa_json_path else None,
                        "qa_html_path": str(res.qa_html_path) if res.qa_html_path else None,
                        "summary_path": str(res.summary_path) if res.summary_path else None,
                        "remaining_runs": res.remaining_runs,
                    },
                    indent=2,
                )
            )
            return 0
    except (CorridorError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
