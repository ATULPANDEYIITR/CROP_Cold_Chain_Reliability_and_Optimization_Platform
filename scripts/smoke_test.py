"""Read-only post-deployment smoke checks for a running CROP instance."""

from __future__ import annotations

import argparse
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request_json(base_url: str, path: str, api_key: str) -> dict:
    headers = {"Accept": "application/json"}
    if api_key:
        headers["X-API-Key"] = api_key
    request = Request(base_url.rstrip("/") + path, headers=headers)
    with urlopen(request, timeout=8) as response:
        if response.status != 200:
            raise RuntimeError(f"{path}: expected HTTP 200, received {response.status}")
        payload = json.loads(response.read().decode("utf-8"))
        if not isinstance(payload, dict):
            raise TypeError(f"{path}: expected a JSON object response.")
        return payload


def request_text(base_url: str, path: str) -> str:
    request = Request(base_url.rstrip("/") + path, headers={"Accept": "text/html, */*"})
    with urlopen(request, timeout=8) as response:
        if response.status != 200:
            raise RuntimeError(f"{path}: expected HTTP 200, received {response.status}")
        body = response.read().decode("utf-8")
        if not body.strip():
            raise RuntimeError(f"{path}: response body is empty.")
        return body


def main() -> int:
    parser = argparse.ArgumentParser(description="Run read-only CROP deployment smoke checks.")
    parser.add_argument(
        "--base-url",
        default=os.getenv("CROP_BASE_URL", "http://127.0.0.1:8000"),
        help="CROP base URL (or set CROP_BASE_URL).",
    )
    parser.add_argument(
        "--api-key",
        default=os.getenv("CROP_API_KEY", ""),
        help="API key (or set CROP_API_KEY).",
    )
    args = parser.parse_args()

    failures = 0
    static_checks = (
        ("/", "dashboard HTML"),
        ("/assets/app.js", "dashboard JavaScript"),
        ("/assets/styles.css", "dashboard stylesheet"),
    )
    for path, label in static_checks:
        try:
            body = request_text(args.base_url, path)
            if path == "/" and "/assets/app.js" not in body:
                raise RuntimeError("Dashboard HTML does not reference its application script.")
            print(f"PASS {label}: {path}")
        except (URLError, TimeoutError, ValueError, RuntimeError, TypeError) as exc:
            print(f"FAIL {label}: {exc}", file=sys.stderr)
            failures += 1

    checks = (
        ("/health/live", "process"),
        ("/health/ready", "database"),
        ("/api/v1/dashboard", "dashboard API"),
    )
    for path, label in checks:
        try:
            payload = request_json(args.base_url, path, args.api_key)
            if payload.get("status") != "ok" and path.startswith("/health/"):
                raise RuntimeError(f"{path}: unhealthy response {payload!r}")
            print(f"PASS {label}: {path}")
        except HTTPError as exc:
            print(f"FAIL {label}: HTTP {exc.code} for {path}", file=sys.stderr)
            if exc.code == 401 and not args.api_key:
                print("      Set CROP_API_KEY for a protected deployment.", file=sys.stderr)
            failures += 1
        except (URLError, TimeoutError, ValueError, RuntimeError) as exc:
            print(f"FAIL {label}: {exc}", file=sys.stderr)
            failures += 1

    if failures:
        print(f"Smoke test failed: {failures} check(s) failed.", file=sys.stderr)
        return 1
    print("Smoke test passed: all read-only checks succeeded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
