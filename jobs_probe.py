#!/usr/bin/env python3
"""Szybki test zapytań API (bez przeglądarki). Wyniki: jobs_debug/probe/*.json"""
import json
from pathlib import Path
from urllib.parse import quote

from curl_cffi import requests as http

OUT = Path(__file__).with_name("jobs_debug") / "probe"
OUT.mkdir(parents=True, exist_ok=True)
H = {"Accept": "application/json, text/plain, */*", "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8"}
K = quote("project manager")

TESTS = {
    "jjit_match": ("GET", f"https://justjoin.it/api/candidate-api/offers?city=Krak%C3%B3w&cityRadius=30&keywords={K}&keywordType=any&sortBy=match&orderBy=descending&from=0&itemsCount=100", None),
    "jjit_newest": ("GET", f"https://justjoin.it/api/candidate-api/offers?keywords={K}&keywordType=any&sortBy=newest&orderBy=descending&from=0&itemsCount=100&workplaceType=remote", None),
    "jjit_pubdate": ("GET", f"https://justjoin.it/api/candidate-api/offers?keywords={K}&keywordType=any&sortBy=publishedAt&orderBy=descending&from=0&itemsCount=20", None),
    "jjit_cat": ("GET", "https://justjoin.it/api/candidate-api/offers?categories=pm&sortBy=match&orderBy=descending&from=0&itemsCount=100", None),
    "rocket_match": ("GET", f"https://rocketjobs.pl/api/candidate-api/offers?city=Krak%C3%B3w&cityRadius=30&keywords={K}&keywordType=any&sortBy=match&orderBy=descending&from=0&itemsCount=100", None),
}


def main():
    summary = {}
    for name, (m, url, body) in TESTS.items():
        try:
            if m == "GET":
                r = http.get(url, headers=H, timeout=30, impersonate="chrome")
            else:
                r = http.post(url, headers={**H, "Content-Type": "application/json"}, json=body, timeout=30, impersonate="chrome")
            txt = r.text
            summary[name] = {"status": r.status_code, "len": len(txt), "head": txt[:300]}
            (OUT / f"{name}.json").write_text(txt[:300000], encoding="utf-8")
        except Exception as e:
            summary[name] = {"error": str(e)[:300]}
        print(name, json.dumps(summary[name], ensure_ascii=False)[:250], flush=True)
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
