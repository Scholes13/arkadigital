r"""Intercept Sora API requests via Chrome CDP.

Connects to a running Chrome instance via CDP, intercepts ALL network
requests/responses to Sora/OpenAI domains, and logs full details:
URL, method, headers, request body, response body.

Usage:
  1) Start Chrome dedicated for Sora:
     powershell -ExecutionPolicy Bypass -File scripts\start_chrome_cdp_sora_dedicated.ps1

  2) Login to Sora and open https://sora.chatgpt.com/library

  3) Run this script:
     .\.venv\Scripts\python.exe scripts\intercept_sora_api.py --cdp-url http://127.0.0.1:9333

  4) Generate a video manually in the browser. All API calls will be captured.

  5) Press Ctrl+C to stop. Results saved to sora_api_capture.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path


INTERCEPT_DOMAINS = (
    "sora.chatgpt.com",
    "sora.com",
    "chatgpt.com",
    "openai.com",
    "videos.openai.com",
)

# Skip noisy static asset requests
SKIP_EXTENSIONS = (
    ".js", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico",
    ".woff", ".woff2", ".ttf", ".eot", ".map", ".webp",
)

SKIP_URL_PATTERNS = (
    "/_next/static/",
    "/assets/",
    "/fonts/",
    "/favicon",
    "statsig",
    "sentry",
    "analytics",
    "telemetry",
    "/cdn-cgi/",
)


def _should_capture(url: str) -> bool:
    """Return True if this URL is worth capturing."""
    lower = url.lower()
    if not any(domain in lower for domain in INTERCEPT_DOMAINS):
        return False
    if any(lower.endswith(ext) for ext in SKIP_EXTENSIONS):
        return False
    if any(pat in lower for pat in SKIP_URL_PATTERNS):
        return False
    return True


def _is_api_call(url: str, method: str) -> bool:
    """Return True if this looks like an actual API call (not page navigation)."""
    lower = url.lower()
    is_mutation = method.upper() in ("POST", "PUT", "PATCH", "DELETE")
    has_api_path = any(p in lower for p in (
        "/api/", "/backend-api/", "/v1/", "/graphql",
        "/generation", "/video", "/task", "/upload",
        "/conversation", "/storyboard",
    ))
    return is_mutation or has_api_path


def _sanitize_headers(headers: dict) -> dict:
    """Keep all headers but mark sensitive ones."""
    result = {}
    for k, v in headers.items():
        result[k] = v
    return result


class SoraApiInterceptor:
    def __init__(self, output_path: Path, verbose: bool = False):
        self.output_path = output_path
        self.verbose = verbose
        self.captured: list[dict] = []
        self._start_time = time.monotonic()

    def _log(self, msg: str):
        elapsed = time.monotonic() - self._start_time
        print(f"[{elapsed:7.1f}s] {msg}")

    async def _on_request(self, request):
        """Capture outgoing request details."""
        url = request.url
        method = request.method

        if not _should_capture(url):
            return

        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "direction": "request",
            "method": method,
            "url": url,
            "resource_type": request.resource_type,
            "headers": _sanitize_headers(request.headers),
            "post_data": None,
            "is_api_call": _is_api_call(url, method),
        }

        try:
            post_data = request.post_data
            if post_data:
                entry["post_data"] = post_data
                # Try to parse as JSON for readability
                try:
                    entry["post_data_parsed"] = json.loads(post_data)
                except (json.JSONDecodeError, TypeError):
                    pass
        except Exception:
            pass

        self.captured.append(entry)

        marker = " *** API ***" if entry["is_api_call"] else ""
        self._log(f">> {method} {url[:120]}{marker}")

        if self.verbose and entry.get("post_data_parsed"):
            body_preview = json.dumps(entry["post_data_parsed"], indent=2)[:500]
            print(f"   Body: {body_preview}")

    async def _on_response(self, response):
        """Capture response details and body for API calls."""
        url = response.url
        method = response.request.method
        status = response.status

        if not _should_capture(url):
            return

        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "direction": "response",
            "method": method,
            "url": url,
            "status": status,
            "headers": _sanitize_headers(response.headers),
            "body": None,
            "is_api_call": _is_api_call(url, method),
        }

        # Capture response body for API calls
        if entry["is_api_call"]:
            try:
                content_type = response.headers.get("content-type", "")
                if "json" in content_type or "text" in content_type:
                    body = await response.text()
                    entry["body"] = body
                    try:
                        entry["body_parsed"] = json.loads(body)
                    except (json.JSONDecodeError, TypeError):
                        pass
                else:
                    entry["body"] = f"[binary: {content_type}]"
            except Exception as exc:
                entry["body"] = f"[error reading body: {exc}]"

        self.captured.append(entry)

        marker = " *** API ***" if entry["is_api_call"] else ""
        self._log(f"<< {status} {method} {url[:120]}{marker}")

        if self.verbose and entry.get("body_parsed"):
            body_preview = json.dumps(entry["body_parsed"], indent=2)[:500]
            print(f"   Response: {body_preview}")

    async def _on_request_failed(self, request):
        """Log failed requests."""
        url = request.url
        if not _should_capture(url):
            return

        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "direction": "request_failed",
            "method": request.method,
            "url": url,
            "failure": request.failure,
        }
        self.captured.append(entry)
        self._log(f"!! FAILED {request.method} {url[:120]} - {request.failure}")

    def save(self):
        """Save captured data to JSON file."""
        api_calls = [e for e in self.captured if e.get("is_api_call")]
        all_calls = self.captured

        output = {
            "capture_info": {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "total_events": len(all_calls),
                "api_events": len(api_calls),
            },
            "api_calls": api_calls,
            "all_events": all_calls,
        }

        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.output_path.write_text(
            json.dumps(output, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        self._log(f"Saved {len(all_calls)} events ({len(api_calls)} API calls) to {self.output_path}")

    async def run(self, cdp_url: str):
        """Connect to Chrome CDP and start intercepting."""
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            print("Playwright belum terinstall.")
            print("Install: .\\.venv\\Scripts\\python.exe -m playwright install chromium")
            return 2

        async with async_playwright() as p:
            try:
                browser = await p.chromium.connect_over_cdp(cdp_url)
            except Exception as exc:
                print(f"Gagal connect ke Chrome CDP: {exc}")
                print(f"Pastikan Chrome jalan dengan --remote-debugging-port")
                return 2

            if not browser.contexts:
                print("Tidak ada browser context. Buka tab di Chrome dulu.")
                return 2

            # Find Sora page
            context = browser.contexts[0]
            page = None
            for candidate in context.pages:
                if any(d in candidate.url for d in ("sora.chatgpt.com", "sora.com")):
                    page = candidate
                    break

            if page is None:
                print("Tidak ada tab Sora yang terbuka.")
                print("Buka https://sora.chatgpt.com/library di Chrome dulu.")
                return 2

            self._log(f"Connected to: {page.url}")
            self._log(f"Attaching interceptors...")

            # Attach event listeners
            page.on("request", self._on_request)
            page.on("response", self._on_response)
            page.on("requestfailed", self._on_request_failed)

            # Also listen on new pages (popups, new tabs)
            def on_new_page(new_page):
                self._log(f"New page detected: {new_page.url}")
                new_page.on("request", self._on_request)
                new_page.on("response", self._on_response)
                new_page.on("requestfailed", self._on_request_failed)

            context.on("page", on_new_page)

            self._log("")
            self._log("=" * 60)
            self._log("INTERCEPTOR AKTIF - Sekarang generate video di Sora!")
            self._log("Tekan Ctrl+C untuk stop dan simpan hasil capture.")
            self._log("=" * 60)
            self._log("")

            # Keep running until Ctrl+C
            try:
                while True:
                    await asyncio.sleep(1)
            except (KeyboardInterrupt, asyncio.CancelledError):
                self._log("")
                self._log("Stopping interceptor...")

            self.save()

            # Print summary of API endpoints found
            api_calls = [e for e in self.captured if e.get("is_api_call")]
            if api_calls:
                self._log("")
                self._log("=" * 60)
                self._log("API ENDPOINTS DITEMUKAN:")
                self._log("=" * 60)

                seen = set()
                for call in api_calls:
                    key = f"{call['method']} {call['url']}"
                    if key not in seen:
                        seen.add(key)
                        direction = call.get("direction", "")
                        status = call.get("status", "")
                        status_str = f" [{status}]" if status else ""
                        self._log(f"  {call['method']} {call['url']}{status_str}")
            else:
                self._log("Tidak ada API call yang tercapture.")
                self._log("Pastikan kamu generate video saat interceptor aktif.")

            await browser.close()
            return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Intercept Sora API requests via Chrome CDP"
    )
    parser.add_argument(
        "--cdp-url",
        default="http://127.0.0.1:9333",
        help="Chrome DevTools endpoint (default: http://127.0.0.1:9333)",
    )
    parser.add_argument(
        "--output",
        default="sora_api_capture.json",
        help="Output JSON file (default: sora_api_capture.json)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Print request/response bodies in console",
    )
    return parser


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()

    interceptor = SoraApiInterceptor(
        output_path=Path(args.output).resolve(),
        verbose=args.verbose,
    )
    return asyncio.run(interceptor.run(cdp_url=args.cdp_url))


if __name__ == "__main__":
    raise SystemExit(main())
