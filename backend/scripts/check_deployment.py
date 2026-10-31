"""Verify a deployed Cricket Atlas site and measure its response times.

Usage (from ``backend/``; standard library only)::

    python scripts/check_deployment.py --site https://your-frontend.example
    python scripts/check_deployment.py --site https://... --api https://your-api.example \\
        --expect-direct-forbidden --expect-matches 8361 --expect-ipl-matches 1243 \\
        --auth --runs 3 --json report.json

``--site`` is the public website (the API is reached through its ``/api`` proxy, exactly as a
browser does). ``--api`` is the backend host, used only for ``/health`` and ``/health/ready``
and to confirm that direct API calls are refused when the trusted-proxy secret is configured.

``--expect-matches`` checks the total of all imported matches; ``--expect-ipl-matches`` checks
the IPL count (IPL is optional coverage, but when present it must stay separate: unfiltered
statistics must list only Test, ODI and T20I).

``--auth`` registers a throwaway account (``deploy-check-<random>@example.com`` with a random
password that is never printed), then exercises login state, cookies, CSRF, favourites, saved
comparisons and logout, then changes the password (a second login must be signed out) and
deletes the account (old cookies must stop working), so no test account is left behind. It
writes to the target database, so use it deliberately.

Every check prints PASS/FAIL; timings show the first (cold) call and the median of the rest.
Exit code 1 if any check failed. Nothing here reads or prints secrets.
"""

import argparse
import http.cookiejar
import json
import secrets
import statistics
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

ROOT, KOHLI = "a343262c", "ba607b88"  # long Test career; long ODI career
ANDERSON = "d12143bf"
SCORECARD_MATCH = "1384429"  # Sri Lanka v Bangladesh, 2023 World Cup (timed-out dismissal)

TIMED = [
    ("search", "/api/v1/players?q=kohli"),
    ("profile", f"/api/v1/players/{ROOT}"),
    ("stats Test (longest career)", f"/api/v1/players/{ROOT}/stats?format=test"),
    (
        "stats ODI 2008-09 (historical range)",
        f"/api/v1/players/{KOHLI}/stats?format=odi&from=2008-01-01&to=2009-12-31",
    ),
    ("stats all formats", f"/api/v1/players/{ROOT}/stats"),
    ("splits by opponent", f"/api/v1/players/{ROOT}/splits/opponent?format=test"),
    ("form", f"/api/v1/players/{ROOT}/form?format=test"),
    ("match history page", f"/api/v1/players/{ROOT}/matches?format=test"),
    ("compare Test", f"/api/v1/compare?player_a={ROOT}&player_b={KOHLI}&format=test"),
    ("matchup", f"/api/v1/matchups?batter={KOHLI}&bowler={ANDERSON}&format=test"),
    ("scorecard", f"/api/v1/matches/{SCORECARD_MATCH}"),
    ("similar (Test, bowler)", f"/api/v1/players/{ANDERSON}/similar?format=test"),
    ("coverage", "/api/v1/coverage"),
]
DEEP_LINKS = ["/", f"/players/{KOHLI}?format=test&tab=similar", "/compare", "/matches", "/saved"]


@dataclass
class Report:
    checks: list[dict[str, Any]] = field(default_factory=list)
    timings: list[dict[str, Any]] = field(default_factory=list)

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"check": name, "ok": bool(ok), "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
        return bool(ok)

    @property
    def ok(self) -> bool:
        return all(c["ok"] for c in self.checks)


class Client:
    def __init__(self, base: str, timeout: float) -> None:
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf: str | None = None

    def request(self, method: str, path: str, body: Any = None, csrf: bool = True):
        headers = {"Accept": "application/json", "Origin": self.base}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if csrf and self.csrf and method != "GET":
            headers["X-CSRF-Token"] = self.csrf
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)  # noqa: S310 - http(s) only, see http_url
        started = time.perf_counter()
        try:
            resp = self.opener.open(req, timeout=self.timeout)
            status, raw, hdrs = resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as exc:
            status, raw, hdrs = exc.code, exc.read(), exc.headers
        elapsed = time.perf_counter() - started
        try:
            payload = json.loads(raw) if raw else None
        except ValueError:
            payload = raw.decode(errors="replace")
        return status, payload, hdrs, elapsed


INTERNATIONAL = {"test", "odi", "t20i"}


def check_api(
    site: Client,
    report: Report,
    expect_matches: int | None,
    expect_ipl_matches: int | None = None,
) -> None:
    status, body, headers, _ = site.request("GET", "/api/v1")
    report.check("API reachable through the site proxy", status == 200, f"HTTP {status}")
    report.check(
        "API responses are not cacheable",
        headers.get("cache-control") == "no-store",
        headers.get("cache-control") or "missing",
    )
    status, body, _, _ = site.request("GET", "/api/v1/coverage")
    if report.check("coverage", status == 200, f"HTTP {status}"):
        cov = body["coverage"]
        formats = {d["format"]: d for d in cov["dataset"]}
        report.check("coverage lists Test, ODI and T20I", set(formats) >= INTERNATIONAL)
        unexpected = sorted(set(formats) - INTERNATIONAL - {"ipl"})
        report.check("no unexpected formats", not unexpected, ", ".join(unexpected) or "none")
        total = sum(d["matches"] for d in cov["dataset"])
        if expect_matches is not None:
            report.check("imported match count", total == expect_matches, f"{total} matches")
        ipl = formats.get("ipl")
        if expect_ipl_matches is not None:
            count = ipl["matches"] if ipl else 0
            report.check("IPL match count", count == expect_ipl_matches, f"{count} matches")
        if ipl is not None:
            report.check(
                "IPL coverage starts with the 2008 season",
                str(ipl["first_match_date"]).startswith("2008"),
                str(ipl["first_match_date"]),
            )
        earliest = min(d["first_match_date"] for f, d in formats.items() if f in INTERNATIONAL)
        report.check("historical coverage (pre-2005 matches)", earliest < "2005-01-01", earliest)
        if ipl is not None:
            check_ipl_separation(site, report)
        report.check(
            "requested target reported", "requested_from" in cov, str(cov.get("requested_from"))
        )
    status, body, _, _ = site.request("GET", "/api/v1/players?q=virat%20kohli")
    report.check(
        "player search",
        status == 200 and any(i["id"] == KOHLI for i in body.get("items", [])),
        f"HTTP {status}",
    )
    status, body, _, _ = site.request(
        "GET", f"/api/v1/players/{KOHLI}/stats?format=odi&from=2008-01-01&to=2009-12-31"
    )
    matches = body["results"][0]["sample"]["matches"] if status == 200 else None
    report.check("historical statistics (Kohli ODIs 2008-09)", bool(matches), f"{matches} matches")
    status, body, _, _ = site.request(
        "GET", f"/api/v1/compare?player_a={ROOT}&player_b={KOHLI}&format=test"
    )
    report.check(
        "player comparison", status == 200 and len(body.get("players", [])) == 2, f"HTTP {status}"
    )
    status, body, _, _ = site.request("GET", f"/api/v1/matches/{SCORECARD_MATCH}")
    report.check("match scorecard", status == 200 and bool(body.get("innings")), f"HTTP {status}")
    status, body, _, _ = site.request("GET", f"/api/v1/players/{ANDERSON}/similar?format=test")
    if report.check("similar players", status == 200 and body.get("eligible"), f"HTTP {status}"):
        report.check("similar players have results", len(body["results"]) > 0)
        report.check(
            "similarity features are current (not stale)",
            body["features_stale"] is False,
            f"built {body['features_built_at']}",
        )
    status, body, _, _ = site.request("GET", "/api/v1/players/ffffffff")
    report.check(
        "unknown player returns 404 envelope",
        status == 404 and body["error"]["code"] == "player_not_found",
    )


def check_pages(site: Client, report: Report) -> None:
    for path in DEEP_LINKS:
        req = urllib.request.Request(site.base + path, headers={"Accept": "text/html"})  # noqa: S310 - http(s) only, see http_url
        try:
            resp = urllib.request.urlopen(req, timeout=site.timeout)  # noqa: S310 - http(s) only, see http_url
            html = resp.read().decode(errors="replace")
            ok = resp.status == 200 and '<div id="root">' in html
            report.check(f"direct page load {path}", ok, f"HTTP {resp.status}")
        except urllib.error.HTTPError as exc:
            report.check(f"direct page load {path}", False, f"HTTP {exc.code}")


def check_backend(api: str, report: Report, timeout: float, expect_forbidden: bool) -> None:
    for path in ("/health", "/health/ready"):
        try:
            resp = urllib.request.urlopen(api.rstrip("/") + path, timeout=timeout)  # noqa: S310 - http(s) only, see http_url
            report.check(f"backend {path}", resp.status == 200, f"HTTP {resp.status}")
        except urllib.error.HTTPError as exc:
            report.check(f"backend {path}", False, f"HTTP {exc.code}")
    if expect_forbidden:
        try:
            urllib.request.urlopen(api.rstrip("/") + "/api/v1/coverage", timeout=timeout)  # noqa: S310 - http(s) only, see http_url
            report.check("direct API access is refused", False, "HTTP 200")
        except urllib.error.HTTPError as exc:
            report.check("direct API access is refused", exc.code == 403, f"HTTP {exc.code}")


def check_ipl_separation(site: Client, report: Report) -> None:
    """IPL must never appear in international (unfiltered) statistics."""
    status, body, _, _ = site.request("GET", f"/api/v1/players/{KOHLI}/stats")
    listed = [r["format"] for r in body.get("results", [])] if status == 200 else []
    report.check(
        "unfiltered statistics are international only",
        status == 200 and listed == ["test", "odi", "t20i"],
        ", ".join(listed) or f"HTTP {status}",
    )
    status, body, _, _ = site.request("GET", f"/api/v1/players/{KOHLI}/stats?format=ipl")
    results = body.get("results", []) if status == 200 else []
    report.check(
        "IPL statistics are served separately",
        len(results) == 1 and results[0]["format"] == "ipl" and results[0]["sample"]["matches"] > 0,
        f"HTTP {status}",
    )


def check_auth(site: Client, report: Report) -> None:
    email = f"deploy-check-{secrets.token_hex(4)}@example.com"
    password = secrets.token_urlsafe(18)  # random test credential; never printed
    status, body, headers, _ = site.request(
        "POST", "/api/v1/auth/register", {"email": email, "password": password}
    )
    if not report.check("register", status == 201, f"HTTP {status}"):
        return
    site.csrf = body["csrf_token"]
    cookies = headers.get_all("set-cookie") or []
    for name in ("ci_access", "ci_refresh"):
        line = next((c for c in cookies if c.startswith(name + "=")), "")
        flags = line.lower()
        report.check(
            f"{name} cookie is HttpOnly, Secure, SameSite",
            "httponly" in flags and "secure" in flags and "samesite" in flags,
        )
    status, _, _, _ = site.request("GET", "/api/v1/auth/session")
    report.check("session restored from cookies", status == 200, f"HTTP {status}")
    status, body, _, _ = site.request("PUT", f"/api/v1/me/favorites/{KOHLI}", csrf=False)
    report.check("write without CSRF token is refused", status == 403, f"HTTP {status}")
    status, _, _, _ = site.request("PUT", f"/api/v1/me/favorites/{KOHLI}")
    report.check("add favourite", status in (200, 201), f"HTTP {status}")
    status, body, _, _ = site.request("GET", "/api/v1/me/favorites")
    report.check("list favourites", status == 200 and body["total"] == 1, f"HTTP {status}")
    config = {
        "title": "Deployment check",
        "player_a": ROOT,
        "player_b": KOHLI,
        "format": "test",
        "from": "2012-01-01",
        "to": "2016-12-31",
    }
    status, body, _, _ = site.request("POST", "/api/v1/me/comparisons", config)
    if report.check("save comparison", status == 201, f"HTTP {status}"):
        cid = body["id"]
        status, body, _, _ = site.request("GET", f"/api/v1/me/comparisons/{cid}/result")
        report.check(
            "re-run saved comparison", status == 200 and len(body["result"]["players"]) == 2
        )
        status, _, _, _ = site.request("DELETE", f"/api/v1/me/comparisons/{cid}")
        report.check("delete saved comparison", status == 204, f"HTTP {status}")
    site.request("DELETE", f"/api/v1/me/favorites/{KOHLI}")
    status, body, _, _ = site.request("POST", "/api/v1/auth/refresh", csrf=False)
    report.check("refresh rotates the session", status == 200, f"HTTP {status}")
    if status == 200:
        site.csrf = body["csrf_token"]
    status, _, _, _ = site.request("POST", "/api/v1/auth/logout")
    report.check("logout", status == 204, f"HTTP {status}")
    status, _, _, _ = site.request("GET", "/api/v1/auth/session")
    report.check("session ended after logout", status == 401, f"HTTP {status}")
    check_account_management(site, report, email, password)


def login(client: Client, email: str, password: str) -> int:
    status, body, _, _ = client.request(
        "POST", "/api/v1/auth/login", {"email": email, "password": password}, csrf=False
    )
    if status == 200:
        client.csrf = body["csrf_token"]
    return status


def check_account_management(site: Client, report: Report, email: str, password: str) -> None:
    """Change the password, then delete the throwaway account, so the check leaves no account."""
    other = Client(site.base, site.timeout)  # a second device
    status = login(site, email, password)
    report.check("log in", status == 200, f"HTTP {status}")
    status = login(other, email, password)
    report.check("log in on a second device", status == 200, f"HTTP {status}")
    new_password = secrets.token_urlsafe(18)  # never printed
    status, _, _, _ = site.request(
        "POST",
        "/api/v1/me/password",
        {"current_password": new_password, "new_password": new_password},
    )
    report.check("wrong current password is refused (403)", status == 403, f"HTTP {status}")
    status, body, _, _ = site.request(
        "POST", "/api/v1/me/password", {"current_password": password, "new_password": new_password}
    )
    report.check(
        "change password ends the other sessions",
        status == 200 and body["other_sessions_ended"] >= 1,
        f"HTTP {status}",
    )
    status, _, _, _ = site.request("GET", "/api/v1/auth/session")
    report.check("this session stays signed in", status == 200, f"HTTP {status}")
    status, _, _, _ = other.request("GET", "/api/v1/me/favorites")
    report.check("the other device is signed out", status == 401, f"HTTP {status}")
    status = login(Client(site.base, site.timeout), email, password)
    report.check("the old password no longer works", status == 401, f"HTTP {status}")

    status, _, _, _ = site.request("PUT", f"/api/v1/me/favorites/{KOHLI}")
    report.check("add favourite before deletion", status in (200, 201), f"HTTP {status}")
    stale = Client(site.base, site.timeout)  # keeps copies of the cookies the deletion clears
    for cookie in site.jar:
        stale.jar.set_cookie(cookie)
    stale.csrf = site.csrf
    status, _, _, _ = site.request(
        "POST", "/api/v1/me/delete-account", {"password": new_password, "confirm": "delete"}
    )
    report.check("deletion needs DELETE typed exactly (422)", status == 422, f"HTTP {status}")
    status, _, _, _ = site.request(
        "POST", "/api/v1/me/delete-account", {"password": password, "confirm": "DELETE"}
    )
    report.check("deletion needs the current password (403)", status == 403, f"HTTP {status}")
    status, _, _, _ = site.request(
        "POST", "/api/v1/me/delete-account", {"password": new_password, "confirm": "DELETE"}
    )
    report.check("delete account", status == 204, f"HTTP {status}")
    status, _, _, _ = stale.request("GET", "/api/v1/me/favorites")
    report.check("old access cookie is refused after deletion", status == 401, f"HTTP {status}")
    status, _, _, _ = stale.request("POST", "/api/v1/auth/refresh", csrf=False)
    report.check("old refresh cookie is refused after deletion", status == 401, f"HTTP {status}")
    status = login(Client(site.base, site.timeout), email, new_password)
    report.check("deleted account cannot log in", status == 401, f"HTTP {status}")


def measure(site: Client, report: Report, runs: int) -> None:
    print(f"\nTimings (first call, then median of {runs}):")
    for label, path in TIMED:
        status, _, _, first = site.request("GET", path)
        rest = [site.request("GET", path)[3] for _ in range(runs)]
        median = statistics.median(rest) if rest else first
        report.timings.append(
            {
                "request": label,
                "path": path,
                "status": status,
                "first_s": round(first, 2),
                "median_s": round(median, 2),
            }
        )
        print(f"  {label:<38} HTTP {status}  first {first:6.2f} s  median {median:6.2f} s")


def http_url(value: str) -> str:
    """Only http(s) URLs (the script never opens file: or other schemes)."""
    if not value.startswith(("https://", "http://")):
        raise argparse.ArgumentTypeError(f"{value!r} must start with https:// or http://")
    return value.rstrip("/")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--site", required=True, type=http_url, help="public website URL")
    parser.add_argument("--api", type=http_url, help="backend URL for /health checks")
    parser.add_argument("--expect-direct-forbidden", action="store_true")
    parser.add_argument("--expect-matches", type=int, help="total imported matches")
    parser.add_argument("--expect-ipl-matches", type=int, help="imported IPL matches")
    parser.add_argument(
        "--auth", action="store_true", help="exercise accounts (creates a test account)"
    )
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--json", help="write the report to this file")
    args = parser.parse_args(argv)

    report = Report()
    site = Client(args.site, args.timeout)
    if args.api:
        check_backend(args.api, report, args.timeout, args.expect_direct_forbidden)
    check_pages(site, report)
    check_api(site, report, args.expect_matches, args.expect_ipl_matches)
    if args.auth:
        check_auth(site, report)
    measure(site, report, args.runs)
    failed = [c for c in report.checks if not c["ok"]]
    print(f"\n{len(report.checks) - len(failed)}/{len(report.checks)} checks passed")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(
                {"site": args.site, "checks": report.checks, "timings": report.timings},
                handle,
                indent=2,
            )
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
