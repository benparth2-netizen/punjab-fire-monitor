"""One-off: download the CREAMS paddy bulletins for past seasons (default 2023, 2024, 2025)
and keep their text, for the village-level analysis. Does not touch the dashboard data.

For each season day it saves the bulletin's text (pdftotext -layout, gzipped) to
data/history/<year>/<date>.txt.gz, and writes data/history/fetch_log_<year>.txt listing
which file was found for each day and which days could not be found.

Run: python pipeline/fetch_history.py 2023 2024 2025
"""
import gzip
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch import LISTING, get  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://creams.iari.res.in/Creams_website_bulletin/"


def listing_links(year):
    """Every bulletin PDF link for this year on the CREAMS bulletin page, by day key (e.g. 03Nov)."""
    links, all_hrefs = {}, []
    try:
        html = get(LISTING).decode("utf-8", "ignore")
    except Exception as e:
        print(f"::warning::Listing page not reachable: {e}")
        return links, all_hrefs
    for href in re.findall(r'href="([^"]+\.pdf)"', html, flags=re.I):
        if str(year) in href:
            all_hrefs.append(href)
            m = re.search(r"Rice[^/]*?_(\d\d[A-Z][a-z]{2})_" + str(year), href)
            if m:
                links[m.group(1)] = urllib.parse.urljoin(LISTING, href.strip())
    return links, all_hrefs


def guesses(year, n, key, state):
    """File name guesses for day number n, best guess first."""
    folders = [f"Fire_bulletin_{year}/Fire_bulletin_{year}r/", f"Fire_bulletin_{year}/",
               f"Fire_bulletin_{year}r/"]
    folders.sort(key=lambda f: f != state.get("folder"))
    offsets = [state.get("offset", 0)] + [k for k in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5)
                                           if k != state.get("offset", 0)]
    for off in offsets:
        num = n + off
        if num < 1:
            continue
        for f in folders:
            for name in (f"{num:02d}.RiceResidueFireBulletin_{key}_{year}_ICAR.pdf",
                         f"{num}.RiceResidueFireBulletin_{key}_{year}_ICAR.pdf"):
                yield f, off, SITE + f + name


def pdf_to_text(body):
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(body)
    try:
        out = subprocess.run(["pdftotext", "-layout", tmp.name, "-"], capture_output=True, text=True)
        return out.stdout if out.returncode == 0 else None
    finally:
        os.remove(tmp.name)


def fetch_year(year):
    out_dir = os.path.join(ROOT, "data", "history", str(year))
    os.makedirs(out_dir, exist_ok=True)
    links, hrefs = listing_links(year)
    log = [f"Listing page: {len(hrefs)} PDF links mention {year}; {len(links)} matched to a day"]
    log += [f"  listed: {h}" for h in hrefs[:400]]
    state, missing, net_fail = {}, [], 0
    d, n = date(year, 9, 15), 1
    while d <= date(year, 11, 30):
        key, iso = d.strftime("%d%b"), d.isoformat()
        path = os.path.join(out_dir, iso + ".txt.gz")
        if os.path.exists(path):
            log.append(f"{iso}: already have")
        else:
            found = None
            tries = ([(state.get("folder"), state.get("offset", 0), links[key])] if key in links else []) \
                + list(guesses(year, n, key, state))
            for folder, off, url in tries:
                try:
                    body = get(url, tries=1)
                    net_fail = 0
                except RuntimeError as e:
                    net_fail += 1
                    log.append(f"{iso}: network error on {url} ({e})")
                    if net_fail >= 6:
                        log.append("Too many network errors; stopping this year.")
                        missing.append(iso)
                        break
                    continue
                if body and body[:4] == b"%PDF":
                    found = (folder, off, url, body)
                    break
                time.sleep(0.2)
            if net_fail >= 6:
                break
            if found:
                folder, off, url, body = found
                if folder:
                    state.update(folder=folder, offset=off)
                text = pdf_to_text(body)
                if text:
                    with gzip.open(path, "wt") as fh:
                        fh.write(text)
                    log.append(f"{iso}: {url}")
                    print(f"{year} {iso}: saved ({len(text)//1000} kB text)")
                else:
                    missing.append(iso)
                    log.append(f"{iso}: downloaded but could not read PDF ({url})")
            else:
                missing.append(iso)
                log.append(f"{iso}: NOT FOUND")
        d += timedelta(days=1)
        n += 1
    log.append(f"Missing days ({len(missing)}): {', '.join(missing)}")
    with open(os.path.join(ROOT, "data", "history", f"fetch_log_{year}.txt"), "w") as fh:
        fh.write("\n".join(log) + "\n")
    print(f"{year}: {len(missing)} days missing")


if __name__ == "__main__":
    for y in (sys.argv[1:] or ["2023", "2024", "2025"]):
        fetch_year(int(y))
