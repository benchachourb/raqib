#!/usr/bin/env python3
"""Raqib: check that websites work, keep the history and write an HTML report. No dependencies.

    python raqib.py sites.toml            # one check of every site
    python raqib.py sites.toml --every 60 # repeat every 60 seconds, until Ctrl+C
"""
import argparse
import asyncio
import html
import socket
import sqlite3
import ssl
import sys
import time
import tomllib
import urllib.error
import urllib.request
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = "CREATE TABLE IF NOT EXISTS checks (site TEXT, at REAL, ok INTEGER, ms INTEGER, problem TEXT)"


@dataclass(frozen=True)
class Site:
    name: str
    url: str
    contains: str = ""  # text the page must contain
    timeout: float = 10

    def __post_init__(self):
        if urlsplit(self.url).scheme not in ("http", "https"):
            raise ValueError(f"{self.name}: the address must start with http:// or https://")


@dataclass(frozen=True)
class Result:
    ok: bool
    ms: int
    problem: str = ""
    cert_days: int | None = None


def certificate_days(url: str, timeout: float) -> int | None:
    """Days until the site's certificate expires, or None if it cannot be read."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        return None
    try:
        with socket.create_connection((parts.hostname, parts.port or 443), timeout) as raw, \
                ssl.create_default_context().wrap_socket(raw, server_hostname=parts.hostname) as connection:
            end = ssl.cert_time_to_seconds(connection.getpeercert()["notAfter"])
        return int((end - time.time()) // 86400)
    except OSError:
        return None


def check(site: Site) -> Result:
    start = time.perf_counter()
    problem = ""
    try:
        request = urllib.request.Request(site.url, headers={"User-Agent": "raqib/1.0"})
        with urllib.request.urlopen(request, timeout=site.timeout) as response:
            body = response.read(1_000_000).decode("utf-8", "replace")
        if site.contains not in body:
            problem = f"text not found: {site.contains}"
    except urllib.error.HTTPError as error:
        problem = f"HTTP {error.code}"
    except (OSError, ValueError) as error:
        problem = str(getattr(error, "reason", error)) or type(error).__name__
    ms = round((time.perf_counter() - start) * 1000)
    return Result(not problem, ms, problem, certificate_days(site.url, site.timeout) if not problem else None)


async def check_all(sites: list[Site], at_once: int = 10) -> list[Result]:
    limit = asyncio.Semaphore(at_once)

    async def one(site: Site) -> Result:
        async with limit:
            return await asyncio.to_thread(check, site)

    return await asyncio.gather(*map(one, sites))


def save(db: sqlite3.Connection, sites: list[Site], results: list[Result], at: float) -> None:
    with db:
        db.executemany("INSERT INTO checks VALUES (?, ?, ?, ?, ?)",
                       [(s.name, at, r.ok, r.ms, r.problem) for s, r in zip(sites, results, strict=True)])


def report(db: sqlite3.Connection, sites: list[Site]) -> str:
    rows = []
    for site in sites:
        history = db.execute("SELECT ok, ms, at, problem FROM checks WHERE site = ? ORDER BY at DESC LIMIT 1000",
                             (site.name,)).fetchall()
        if not history:
            continue
        ok, ms, at, problem = history[0]
        uptime = 100 * sum(h[0] for h in history) / len(history)
        marks = "".join(f'<i class="{"up" if h[0] else "down"}" title="{datetime.fromtimestamp(h[2]):%d/%m %H:%M}"></i>'
                        for h in reversed(history[:40]))
        rows.append(f"<tr><td><b>{html.escape(site.name)}</b><br><small>{html.escape(site.url)}</small></td>"
                    f"<td>{'✓ Up' if ok else '✕ Down: ' + html.escape(problem)}</td><td>{ms} ms</td>"
                    f"<td>{uptime:.1f}%</td><td class=marks>{marks}</td><td>{datetime.fromtimestamp(at):%d/%m %H:%M}</td></tr>")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Raqib report</title><style>
:root{{color-scheme:light;--page:#f4f1e8;--surface:#fdfbf5;--line:#d9d3c2;--text:#1c2130;--muted:#565c6b;--brand:#1f45b8;--on-brand:#fdfbf5;--good:#1d6b3a;--bad:#a92c22}}
body{{font:16px/1.6 system-ui,sans-serif;background:var(--page);color:var(--text);max-width:1000px;margin:auto;padding:28px}}
table{{width:100%;background:var(--surface);border:1px solid var(--line);border-radius:8px;border-spacing:0;padding:12px}}td,th{{text-align:left;padding:12px;border-bottom:1px solid var(--line)}}
small{{color:var(--muted)}}.marks i{{display:inline-block;width:5px;height:22px;margin-right:2px;border-radius:2px}}.up{{background:var(--good)}}.down{{background:var(--bad)}}
</style><h1>Raqib</h1><table><tr><th>Site<th>Status<th>Response<th>Uptime<th>History<th>Last check</tr>{"".join(rows)}</table></html>"""


def load(path: Path) -> list[Site]:
    sites = [Site(**entry) for entry in tomllib.loads(path.read_text(encoding="utf-8")).get("site", [])]
    if not sites or len({s.name for s in sites}) != len(sites):
        raise ValueError("the file needs at least one [[site]], each with a different name")
    return sites


def run_once(db: sqlite3.Connection, sites: list[Site], output: Path) -> bool:
    results = asyncio.run(check_all(sites))
    save(db, sites, results, time.time())
    for site, r in zip(sites, results, strict=True):
        warning = f"  certificate expires in {r.cert_days} days" if r.cert_days is not None and r.cert_days < 21 else ""
        print(f"{'✓' if r.ok else '✕'} {site.name:<20} {r.ms:>6} ms  {r.problem}{warning}")
    output.write_text(report(db, sites), encoding="utf-8")
    return all(r.ok for r in results)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sites", type=Path)
    parser.add_argument("--every", type=int, metavar="SECONDS")
    parser.add_argument("--db", default="raqib.db")
    parser.add_argument("--report", type=Path, default=Path("report.html"))
    args = parser.parse_args()
    if args.every is not None and args.every < 10:
        parser.error("--every must be at least 10 seconds")
    try:
        sites = load(args.sites)
    except (OSError, ValueError, TypeError) as error:
        sys.exit(f"{args.sites}: {error}")
    with closing(sqlite3.connect(args.db)) as db:
        db.execute(SCHEMA)
        ok = run_once(db, sites, args.report)
        try:
            while args.every:
                time.sleep(args.every)
                print()
                ok = run_once(db, sites, args.report)
        except KeyboardInterrupt:
            pass
    sys.exit(not ok)  # lets a scheduler notice that a site is down


if __name__ == "__main__":
    main()
