#!/usr/bin/env python3
"""
Diagnostyka do monitora ofert pracy: otwiera portale i strony kariery firm, zapisuje,
z jakiego systemu ogłoszeń (ATS) / API korzystają. Nic nie wysyła, nie loguje się, nie aplikuje.
Wyniki: jobs_debug/<nazwa>/...
"""
import json
import re
import shutil
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).with_name("jobs_debug")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

BOARDS = {
    "pracuj_krk": "https://www.pracuj.pl/praca/project%20manager;kw/krakow;wp?rd=30",
    "pracuj_remote": "https://www.pracuj.pl/praca/project%20manager;kw?wm=home-office",
    "justjoin": "https://justjoin.it/job-offers/krakow?keyword=project+manager",
    "rocketjobs": "https://rocketjobs.pl/oferty-pracy/krakow?keyword=project+manager",
    "nofluff": "https://nofluffjobs.com/pl/krakow?criteria=keyword%3Dproject%20manager",
    "theprotocol": "https://theprotocol.it/filtry/project-manager;sp/krakow;wp",
    "olx": "https://www.olx.pl/praca/krakow/q-project-manager/",
}

COMPANIES = {
    # banki / finanse / centra usług
    "hsbc": "https://mycareer.hsbc.com/en_GB/external/SearchJobs/?1017=%5B67228%5D&1017_format=812&listFilterMode=1",
    "ubs": "https://jobs.ubs.com/TGnewUI/Search/home/HomeWithPreLoad?partnerid=25008&siteid=5012",
    "citi": "https://jobs.citi.com/location/poland-jobs/287/798544/2",
    "statestreet": "https://careers.statestreet.com/global/en/search-results?keywords=project%20manager",
    "erste_santander": "https://www.erste.pl/kariera?sr=1",
    "pkobp": "https://kariera.pkobp.pl/oferty-pracy",
    "pekao": "https://www.pekao.com.pl/kariera.html".replace("kariera.html", "o-banku/kariera.html"),
    "mbank": "https://www.mbank.pl/kariera/",
    "ing": "https://www.ing.pl/kariera",
    "millennium": "https://www.bankmillennium.pl/o-banku/kariera",
    "aon": "https://jobs.aon.com/jobs?location=Krakow",
    "lufthansa_gbs": "https://www.lufthansagroup.careers/en/jobs?location=Krakow",
    # konsulting / outsourcing (duzi pracodawcy w Krakowie)
    "accenture": "https://www.accenture.com/pl-pl/careers/jobsearch?jk=project&jl=Krak%C3%B3w",
    "pwc": "https://jobs-cee.pwc.com/ce/en/search-results?keywords=project&location=Krakow",
    "ey": "https://careers.ey.com/ey/search/?q=project&locationsearch=Krakow",
    "deloitte": "https://apply.deloittece.com/en_US/careers/SearchJobs/?jobOffset=0",
    "kpmg": "https://kpmg.com/pl/pl/home/kariera.html",
    "capgemini": "https://www.capgemini.com/pl-pl/kariera/oferty-pracy/",
    # IT / technologia
    "comarch": "https://career.comarch.com/",
    "asseco": "https://pl.asseco.com/kariera/",
    "motorola": "https://motorolasolutions.wd5.myworkdayjobs.com/Careers",
    "aptiv": "https://aptiv.wd5.myworkdayjobs.com/APTIV_CAREERS",
    "sabre": "https://sabre.wd1.myworkdayjobs.com/SabreJobs",
    "cisco": "https://jobs.cisco.com/jobs/SearchJobs/krakow",
    "ibm": "https://www.ibm.com/careers/search?field_keyword_05[0]=Poland",
    "hitachi_energy": "https://www.hitachienergy.com/careers/open-jobs",
    "abb": "https://careers.abb/global/en/search-results?keywords=krakow",
    "nokia": "https://jobs.nokia.com/en/sites/CX_1/requisitions?location=Krakow",
    "ericsson": "https://jobs.ericsson.com/careers?location=Krakow",
    "epam": "https://www.epam.com/careers/job-listings?country=Poland",
    "sii": "https://sii.pl/oferty-pracy/",
    "globallogic": "https://www.globallogic.com/pl/careers/",
    "ocado": "https://careers.ocadogroup.com/",
    "pmi": "https://www.pmi.com/careers/explore-our-job-opportunities",
    "shell": "https://www.shell.com/careers/about-careers-at-shell/job-search.html",
    "allegro": "https://jobs.allegro.eu/",
    # kurierzy / logistyka
    "inpost": "https://inpost.pl/kariera",
    "dhl": "https://careers.dhl.com/global/en/search-results?keywords=project%20manager",
    "fedex": "https://careers.fedex.com/fedex/jobs?location=Poland",
    "dpd": "https://kariera.dpd.com.pl/",
    "ups": "https://www.jobs-ups.com/search-jobs/Poland",
    "gls": "https://gls-group.com/PL/pl/kariera/",
    # produkty cyfrowe / startupy / cyberbezpieczenstwo
    "brainly": "https://careers.brainly.com/",
    "miquido": "https://careers.miquido.com/",
    "softwaremind": "https://softwaremind.com/careers/",
    "synerise": "https://synerise.com/careers",
    "revolut": "https://www.revolut.com/careers/?city=Krakow",
    "docplanner": "https://www.docplanner.com/careers",
    "akamai": "https://akamai.wd1.myworkdayjobs.com/akamai_careers",
    "grapeup": "https://grapeup.com/careers/",
    "netguru": "https://www.netguru.com/career",
    "euvic": "https://euvic.com/kariera/",
}

ATS = {
    "workday": r"myworkdayjobs\.com|/wday/cxs/",
    "smartrecruiters": r"smartrecruiters\.com",
    "greenhouse": r"greenhouse\.io",
    "lever": r"lever\.co",
    "teamtailor": r"teamtailor\.com|teamtailor-cdn",
    "recruitee": r"recruitee\.com",
    "erecruiter": r"erecruiter\.pl",
    "phenom": r"phenompeople|/widgets\b|phenom",
    "oracle_hcm": r"oraclecloud\.com|hcmRestApi|/CandidateExperience",
    "successfactors": r"successfactors|sapsf|jobs\.sap\.com",
    "avature": r"avature\.net",
    "icims": r"icims\.com",
    "taleo": r"taleo\.net",
    "brassring": r"brassring|TGnewUI",
    "radancy": r"radancy|tmp\.com|jobs\.citi\.com/search-jobs/results",
    "workable": r"workable\.com",
    "personio": r"personio\.(de|com)",
    "breezy": r"breezy\.hr",
    "jobvite": r"jobvite\.com",
    "bamboohr": r"bamboohr\.com",
    "hrlink/elevato": r"elevato\.net|hrlink\.pl",
    "traffit": r"traffit\.com",
}
SKIP = re.compile(r"google|facebook|hotjar|sentry|clarity|doubleclick|analytics|tiktok|linkedin\.com/px|"
                  r"onetrust|cookielaw|cookiebot|usercentrics|bing\.|criteo|segment|amplitude|newrelic|"
                  r"datadog|optimizely|\.woff|\.png|\.jpg|\.svg|\.css", re.I)
JOBISH = re.compile(r"job|offer|oferty|posting|search|vacanc|requisition|career|position|listing|graphql|api", re.I)


def save(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, str):
        data = json.dumps(data, ensure_ascii=False, indent=1)
    p.write_text(data, encoding="utf-8")


def probe(browser, name, url, is_board):
    d = OUT / name
    d.mkdir(parents=True, exist_ok=True)
    hosts, reqs = set(), []
    ctx = browser.new_context(locale="pl-PL", timezone_id="Europe/Warsaw", user_agent=UA,
                              viewport={"width": 1366, "height": 1000})
    page = ctx.new_page()

    def on_resp(r):
        try:
            u = r.url
            hosts.add(re.sub(r"^https?://([^/]+).*", r"\1", u))
            if SKIP.search(u) or r.request.resource_type not in ("xhr", "fetch", "document"):
                return
            e = {"url": u[:700], "status": r.status, "method": r.request.method, "type": r.request.resource_type}
            ct = r.headers.get("content-type", "")
            if ("json" in ct or "xml" in ct) and JOBISH.search(u):
                try:
                    e["body"] = r.text()[: (400000 if is_board else 20000)]
                except Exception:
                    pass
                if r.request.post_data:
                    e["post"] = r.request.post_data[:3000]
            reqs.append(e)
        except Exception:
            pass

    page.on("response", on_resp)
    log = {"url": url}
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=40000)
        log["status"] = resp.status if resp else None
        try:
            page.wait_for_load_state("networkidle", timeout=12000)
        except Exception:
            pass
        time.sleep(2.5)
        log["final_url"] = page.url
        log["title"] = page.title()
        text = page.inner_text("body")[:20000]
        log["blocked"] = bool(re.search(r"just a moment|captcha|access denied|attention required|verify you are human|"
                                        r"przepraszamy.*zablokowan|unusual traffic", (log["title"] + text[:2000]), re.I))
        save(d / "text.txt", text)
        page.screenshot(path=str(d / "shot.png"))
        links = page.eval_on_selector_all("a[href]", "els => els.map(e => [e.innerText.trim().slice(0,100), e.href])")
        save(d / "links.json", [l for l in links if re.search(r"job|ofert|praca|career|kariera|position|vacanc|requisition", l[1], re.I)][:300])
        html = page.content()
        save(d / "page.html", html[: (600000 if is_board else 150000)])
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
        if m:
            save(d / "next_data.json", m.group(1)[:3000000])
        if is_board:
            # skrócone fragmenty HTML wokół linków do ofert (na wypadek braku API)
            save(d / "offer_snippets.html", "\n----\n".join(
                html[max(0, x.start() - 1500): x.start() + 1500]
                for x in list(re.finditer(r'href="[^"]*(oferta|/offers?/|job-offer|/oferty-pracy/|/praca/)[^"]*"', html))[:6]))
        allu = " ".join(hosts) + " " + page.url + " " + html[:300000]
        log["ats"] = [k for k, pat in ATS.items() if re.search(pat, allu, re.I)]
        log["embedded"] = [m for m in ("__NEXT_DATA__", "__NUXT__", "__APOLLO_STATE__", "window.__INITIAL_STATE__", "__remixContext")
                           if m in html]
        # iframe z ogłoszeniami?
        log["iframes"] = [f.url[:300] for f in page.frames if f.url and f.url != page.url][:10]
    except Exception as e:
        log["error"] = f"{type(e).__name__}: {e}"[:500]
    finally:
        log["hosts"] = sorted(hosts)[:150]
        save(d / "requests.json", reqs)
        save(d / "log.json", log)
        ctx.close()
    return log


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    summary = {}
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        for group, items in (("board", BOARDS), ("company", COMPANIES)):
            for name, url in items.items():
                lg = probe(b, name, url, group == "board")
                summary[name] = {k: lg.get(k) for k in ("status", "final_url", "title", "blocked", "ats", "embedded", "error")}
                print(name, json.dumps(summary[name], ensure_ascii=False)[:400], flush=True)
        b.close()
    save(OUT / "summary.json", summary)


if __name__ == "__main__":
    main()
