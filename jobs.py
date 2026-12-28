#!/usr/bin/env python3
"""
💼 Monitor ofert pracy: PM / PMO i pokrewne, junior–mid, UoP.
Zdalnie z całej Polski; hybrydowo/stacjonarnie: Kraków z okolicami i Tarnów.

Źródła:
  portale: Pracuj.pl, Just Join IT, RocketJobs, No Fluff Jobs, OLX Praca
  firmy (bezpośrednio z ich systemów rekrutacyjnych): Motorola Solutions, Aptiv, Sabre, Akamai,
  Hitachi Energy, Ericsson, Nokia, Ocado, Software Mind, Netguru, Synerise
  (pozostałe duże firmy – HSBC, Comarch, Asseco, InPost, DHL, banki itd. – publikują na Pracuj.pl,
   więc są łapane stamtąd; ich własne strony to kolejny etap)

Pierwsze uruchomienie: jedno zestawienie wszystkich pasujących ofert. Potem: każda nowa oferta = osobne powiadomienie.
Tylko odczyt: nic nie wysyła do firm, nie loguje się, nie aplikuje.
"""

import datetime as dt
import json
import os
import re
import sys
import time
import traceback
import urllib.request
from pathlib import Path
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from curl_cffi import requests as http

import jobs_filters as F

TITLE = "💼 Praca"
TZ = ZoneInfo("Europe/Warsaw")
STATE = Path(__file__).with_name("jobs_state.json")
TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CHAT_IDS = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_IDS", "").split(",") if c.strip()]

def _extra_chat_ids():
    from pathlib import Path as _P
    f = _P(__file__).with_name("telegram_chats.txt")
    if not f.exists():
        return []
    return [l.strip() for l in f.read_text().splitlines() if l.strip() and not l.strip().startswith("#")]


CHAT_IDS = list(dict.fromkeys(CHAT_IDS + _extra_chat_ids()))
DRY_RUN = os.environ.get("DRY_RUN", "") in ("1", "true")
MAX_SINGLE_MESSAGES = 25
NEW_MAX_AGE_DAYS = 7              # "nowa" = dodana w ostatnich 7 dniach (starsze, wcześniej niewidziane -> po cichu)
BUMP_MIN_GAP_DAYS = 7             # ta sama oferta jako "podbita" najwyżej raz na tydzień          # powyżej tylu nowych ofert w jednym przebiegu -> jedno zbiorcze zestawienie
SITE_ALERT_AFTER = 6

KEYWORDS = ["project manager", "pmo", "project coordinator", "koordynator projektów", "kierownik projektu",
            "scrum master", "product owner", "delivery manager", "wdrożeniowiec", "program manager",
            "asystent projektu", "specjalista ds. projektów", "implementation manager"]
PRACUJ_KEYWORDS = ["project manager", "pmo", "koordynator projektu", "kierownik projektu", "scrum master",
                   "product owner", "delivery manager", "wdrożeniowiec", "asystent projektu", "program manager"]

H = {"Accept": "application/json, text/plain, */*", "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8"}


def get(url, **kw):
    for attempt in range(3):
        r = http.get(url, headers={**H, **kw.pop("headers", {})}, timeout=30, impersonate="chrome", **kw)
        if r.status_code == 429:
            time.sleep(3 + attempt * 4)
            continue
        r.raise_for_status()
        return r
    r.raise_for_status()


def post(url, body, **kw):
    for attempt in range(3):
        r = http.post(url, json=body, headers={**H, "Content-Type": "application/json", **kw.pop("headers", {})},
                      timeout=30, impersonate="chrome", **kw)
        if r.status_code == 429:
            time.sleep(3 + attempt * 4)
            continue
        r.raise_for_status()
        return r
    r.raise_for_status()


def job(source, title, company, url, locations="", workplace="", contract="", level="", salary="",
        published="", remote=None, extra="", bumped=""):
    return {"source": source, "title": (title or "").strip(), "company": (company or "").strip(), "url": url,
            "locations": locations, "workplace": workplace, "contract": contract, "level": level,
            "salary": salary, "published": published, "remote": remote, "extra": extra, "bumped": bumped or ""}


# ============================ portale ============================

def src_pracuj():
    out = []
    locs = [("krakow;wp", {"rd": "30"}), ("tarnow;wp", {"rd": "10"}), (None, {"wm": "home-office"})]
    for kw in PRACUJ_KEYWORDS:
        for loc, params in locs:
            path = f"https://www.pracuj.pl/praca/{quote(kw)};kw" + (f"/{loc}" if loc else "")
            url = path + "?" + urlencode(params)
            html = get(url, headers={"Accept": "text/html"}).text
            m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
            if not m:
                raise RuntimeError("brak danych na stronie wyników (możliwa blokada)")
            data = json.loads(m.group(1))
            for q in data["props"]["pageProps"]["dehydratedState"]["queries"]:
                d = q.get("state", {}).get("data")
                if not isinstance(d, dict) or "groupedOffers" not in d:
                    continue
                for g in d["groupedOffers"]:
                    offers = g.get("offers") or [{}]
                    places = [o.get("displayWorkplace", "") for o in offers]
                    # wybierz link do lokalizacji w Krakowie/Tarnowie, jeśli jest
                    link = next((o.get("offerAbsoluteUri") for o in offers
                                 if F.KRAKOW_AREA.search(F.norm(o.get("displayWorkplace", "")))), offers[0].get("offerAbsoluteUri"))
                    modes = g.get("workModes") or []
                    out.append(job("Pracuj.pl", g.get("jobTitle"), g.get("companyName"), link,
                                   locations="; ".join(places[:6]) + (f" (+{len(places) - 6})" if len(places) > 6 else ""),
                                   workplace=", ".join(modes), contract=", ".join(g.get("typesOfContract") or []),
                                   level=", ".join(g.get("positionLevels") or []), salary=g.get("salaryDisplayText") or "",
                                   published=g.get("initialPublicated") or g.get("lastPublicated") or "",
                                   bumped=g.get("lastPublicated") or "",
                                   remote=any("zdaln" in F.norm(x) for x in modes)))
            time.sleep(0.4)
    return out


def _jjit_like(base, source):
    out = []
    variants = [{"city": "Kraków", "cityRadius": "30"}, {"city": "Tarnów", "cityRadius": "15"}, {"workplaceType": "remote"}]
    for kw in KEYWORDS:
        for v in variants:
            q = {**v, "keywords": kw, "keywordType": "any", "sortBy": "publishedAt", "orderBy": "descending",
                 "from": "0", "itemsCount": "100"}
            d = get(f"{base}/api/candidate-api/offers?" + urlencode(q)).json()
            for o in d.get("data", []):
                et = o.get("employmentTypes") or []
                contract = ", ".join(sorted({{"permanent": "umowa o pracę", "b2b": "B2B", "mandate_contract": "zlecenie",
                                              "specific_task_contract": "o dzieło", "internship": "staż"}.get(e.get("type"), e.get("type") or "")
                                             for e in et}))
                sal = ""
                for e in et:
                    if e.get("type") == "permanent" and e.get("from"):
                        sal = f"{int(e['from']):,}–{int(e.get('to') or e['from']):,} {e.get('currency', 'PLN').upper()} (UoP)".replace(",", " ")
                cities = [l.get("city", "") for l in (o.get("locations") or [])] or [o.get("city", "")]
                out.append(job(source, o.get("title"), o.get("companyName"),
                               f"{base}/job-offer/{o.get('slug')}",
                               locations="; ".join(dict.fromkeys(cities)), workplace=o.get("workplaceType", ""),
                               contract=contract, level=o.get("experienceLevel", ""), salary=sal,
                               published=min([d for d in (o.get("lastPublishedAt"), o.get("publishedAt")) if d] or [""]),
                               bumped=max([d for d in (o.get("lastPublishedAt"), o.get("publishedAt")) if d] or [""]),
                               remote=o.get("workplaceType") == "remote"))
            time.sleep(0.2)
    return out


def src_justjoin():
    return _jjit_like("https://justjoin.it", "Just Join IT")


def src_rocketjobs():
    return _jjit_like("https://rocketjobs.pl", "RocketJobs")


def src_nofluff():
    out = []
    for raw in ("category=project-manager", "category=agile", "category=product-management"):
        url = ("https://nofluffjobs.com/api/search/posting?pageTo=3&pageSize=100&withSalaryMatch=true"
               "&salaryCurrency=PLN&salaryPeriod=month&region=pl&language=pl-PL")
        d = post(url, {"rawSearch": raw, "page": 1}).json()
        for p in d.get("postings", []):
            loc = p.get("location") or {}
            cities = [pl.get("city", "") for pl in loc.get("places", []) if pl.get("city")]
            sal = p.get("salary") or {}
            # NFJ w wynikach wyszukiwania podaje jeden typ umowy przy widełkach; "b2b" = brak potwierdzonej UoP -> odrzucamy
            contract = {"permanent": "umowa o pracę", "b2b": "B2B", "zlecenie": "zlecenie", "mandate": "zlecenie"}.get(sal.get("type"), "")
            salary = ""
            if sal.get("from"):
                salary = f"{int(sal['from']):,}–{int(sal.get('to') or sal['from']):,} {sal.get('currency', 'PLN')} ({sal.get('type')})".replace(",", " ")
            out.append(job("No Fluff Jobs", p.get("title"), p.get("name"), f"https://nofluffjobs.com/pl/job/{p.get('url')}",
                           locations="; ".join(dict.fromkeys(cities)), workplace=loc.get("type", ""),
                           contract=contract, level=", ".join(p.get("seniority") or []), salary=salary,
                           published=dt.datetime.fromtimestamp((p.get("posted") or p.get("renewed") or 0) / 1000, dt.timezone.utc).isoformat(),
                           bumped=dt.datetime.fromtimestamp((p.get("renewed") or 0) / 1000, dt.timezone.utc).isoformat() if p.get("renewed") else "",
                           remote=bool(p.get("fullyRemote") or loc.get("fullyRemote"))))
    return out


def src_olx():
    out = []
    for kw in ("project manager", "koordynator projektu", "kierownik projektu", "pmo", "scrum master", "product owner"):
        for city in ("city_id=8959", "city_id=8964"):   # Kraków, Tarnów (zdalne i tak mają miasto firmy)
            d = get(f"https://www.olx.pl/api/v1/offers/?offset=0&limit=50&category_id=4&query={quote(kw)}&{city}&sort_by=created_at%3Adesc").json()
            for o in d.get("data", []):
                params = {p.get("key"): ((p.get("value") or {}).get("label") if isinstance(p.get("value"), dict) else p.get("value"))
                          for p in o.get("params", [])}
                wp = params.get("workplace") or ""
                out.append(job("OLX Praca", o.get("title"), (o.get("user") or {}).get("name") or (o.get("user") or {}).get("company_name") or "",
                               o.get("url"), locations=((o.get("location") or {}).get("city") or {}).get("name", ""),
                               workplace=wp, contract=params.get("agreement") or "", salary=params.get("salary") or "",
                               published=o.get("created_time", ""), remote="zdaln" in F.norm(wp)))
            time.sleep(0.3)
    return out


# ============================ firmy ============================

WORKDAY = [
    ("Motorola Solutions", "motorolasolutions", "wd5", "Careers"),
    ("Aptiv", "aptiv", "wd5", "APTIV_CAREERS"),
    ("Sabre", "sabre", "wd1", "SabreJobs"),
    ("Akamai", "akamai", "wd1", "akamai_careers"),
    ("Hitachi Energy", "hitachi", "wd1", "hitachi"),
]


def src_workday():
    out, errors = [], []
    for company, tenant, wd, site in WORKDAY:
        base = f"https://{tenant}.{wd}.myworkdayjobs.com"
        api = f"{base}/wday/cxs/{tenant}/{site}"
        try:
            seen = set()
            for term in ("project Poland", "PMO Poland", "scrum master Poland", "product owner Poland",
                         "delivery manager Poland", "program manager Poland", "project coordinator Poland"):
                d = post(f"{api}/jobs", {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": term}).json()
                for p in d.get("jobPostings", []):
                    path = p.get("externalPath")
                    if not path or path in seen or not F.role_ok(p.get("title", "")):
                        continue
                    seen.add(path)
                    loc, remote_type = p.get("locationsText", ""), ""
                    if not re.search(r"poland|polska|krak|remote", F.norm(loc)):
                        try:   # "2 Locations" itp. -> szczegóły
                            info = get(f"{api}{path}").json().get("jobPostingInfo", {})
                            loc = "; ".join([info.get("location", "")] + (info.get("additionalLocations") or []))
                            remote_type = info.get("remoteType", "") or ""
                        except Exception:
                            pass
                    out.append(job(company, p.get("title"), company, f"{base}/{site}{path}", locations=loc,
                                   workplace=remote_type, published=p.get("postedOn", ""),
                                   remote=bool(re.search(r"remote", F.norm(loc + " " + remote_type)))))
                time.sleep(0.5)
        except Exception as e:
            errors.append(f"{company}: {e}")
    if errors and not out:
        raise RuntimeError("; ".join(errors)[:300])
    return out


def src_ericsson():
    out = []
    for q in ("project", "program manager", "scrum", "product owner", "PMO"):
        d = get(f"https://jobs.ericsson.com/api/pcsx/search?domain=ericsson.com&query={quote(q)}&location=Poland&start=0").json()
        for p in d.get("data", {}).get("positions", []):
            out.append(job("Ericsson", p.get("name"), "Ericsson", "https://jobs.ericsson.com" + p.get("positionUrl", ""),
                           locations="; ".join(p.get("locations") or []), workplace=p.get("workLocationOption") or "",
                           published=dt.datetime.fromtimestamp(p.get("postedTs") or 0, dt.timezone.utc).isoformat(),
                           remote=(p.get("workLocationOption") == "remote")))
    return out


def src_nokia():
    out = []
    base = "https://fa-evmr-saasfaprod1.fa.ocs.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
    for kw in ("project", "program", "scrum", "product owner", "PMO"):
        url = (f"{base}?onlyData=true&expand=requisitionList.workLocation,requisitionList.otherWorkLocations"
               f"&finder=findReqs;siteNumber=CX_1,keyword={quote(kw)},location=Poland,limit=50,sortBy=POSTING_DATES_DESC")
        d = get(url).json()
        for it in d.get("items", []):
            for r in it.get("requisitionList", []):
                loc = r.get("PrimaryLocation") or ""
                others = "; ".join(w.get("TownOrCity", "") for w in (r.get("otherWorkLocations") or []) if isinstance(w, dict))
                out.append(job("Nokia", r.get("Title"), "Nokia", f"https://jobs.nokia.com/en/sites/CX_1/job/{r.get('Id')}",
                               locations=f"{loc}; {others}".strip("; "), workplace=r.get("WorkplaceTypeCode") or "",
                               published=r.get("PostedDate") or "", remote=(r.get("WorkplaceTypeCode") == "ORA_REMOTE")))
    return out


def src_greenhouse():
    out = []
    for company, token in (("Ocado Technology", "ocadogroup"),):
        d = get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs").json()
        for j in d.get("jobs", []):
            loc = (j.get("location") or {}).get("name", "")
            out.append(job(company, j.get("title"), company, j.get("absolute_url"), locations=loc,
                           published=j.get("first_published") or j.get("updated_at") or "", remote="remote" in F.norm(loc)))
    return out


def src_smartrecruiters():
    out = []
    for company, cid in (("Software Mind", "SoftwareMind"),):
        d = get(f"https://api.smartrecruiters.com/v1/companies/{cid}/postings?limit=100&country=pl").json()
        for p in d.get("content", []):
            loc = p.get("location") or {}
            out.append(job(company, p.get("name"), company, f"https://jobs.smartrecruiters.com/{cid}/{p.get('id')}",
                           locations=loc.get("fullLocation") or loc.get("city", ""),
                           workplace="remote" if loc.get("remote") else ("hybrid" if loc.get("hybrid") else ""),
                           contract="umowa o pracę" if (p.get("typeOfEmployment") or {}).get("id") == "permanent" else "",
                           level=(p.get("experienceLevel") or {}).get("label", ""), published=p.get("releasedDate", ""),
                           remote=bool(loc.get("remote"))))
    return out


def src_workable():
    out = []
    for company, acc in (("Netguru", "netguru"),):
        d = post(f"https://apply.workable.com/api/v3/accounts/{acc}/jobs",
                 {"query": "", "location": [], "department": [], "worktype": [], "remote": []}).json()
        for j in d.get("results", []):
            loc = j.get("location") or {}
            out.append(job(company, j.get("title"), company, f"https://apply.workable.com/{acc}/j/{j.get('shortcode')}/",
                           locations=f"{loc.get('city', '')}, {loc.get('country', '')}".strip(", "),
                           workplace=j.get("workplace", ""), contract="B2B" if j.get("type") == "contract" else "",
                           published=j.get("published", ""), remote=bool(j.get("remote"))))
    return out


def src_synerise():
    out = []
    for j in get("https://www.synerise.com/api/cms/job-postings?lang=en").json():
        if not j.get("isActive", True):
            continue
        out.append(job("Synerise", j.get("title"), "Synerise", j.get("postingUrl") or f"https://www.synerise.com/careers/{j.get('slug')}",
                       locations=str(j.get("location") or "Kraków"), workplace=str(j.get("type") or ""),
                       salary=str(j.get("salary") or ""), published=j.get("postedAt") or "",
                       remote="remote" in F.norm(str(j.get("location")) + str(j.get("type")))))
    return out


SOURCES = [
    ("Pracuj.pl", src_pracuj), ("Just Join IT", src_justjoin), ("RocketJobs", src_rocketjobs),
    ("No Fluff Jobs", src_nofluff), ("OLX Praca", src_olx), ("Workday (Motorola, Aptiv, Sabre, Akamai, Hitachi)", src_workday),
    ("Ericsson", src_ericsson), ("Nokia", src_nokia), ("Ocado", src_greenhouse), ("Software Mind", src_smartrecruiters),
    ("Netguru", src_workable), ("Synerise", src_synerise),
]


# ============================ logika ============================

LEGAL = re.compile(r"\b(sp\.? ?z ?o\.? ?o\.?|spolka z ograniczona odpowiedzialnoscia|s\.? ?a\.?|sp\.? ?k\.?|spolka akcyjna|"
                   r"sp\.? ?j\.?|ltd|gmbh|inc|llc|poland|polska|business services|services|group|global)\b")


def key_of(j):
    c = LEGAL.sub(" ", F.norm(j["company"]))
    c = re.sub(r"[^a-z0-9]+", "", c)
    t = re.sub(r"\(.*?\)|\[.*?\]|\b(k/m|m/k|f/m/x|m/f/d|k/m/n|m/f|f/m|all genders)\b", " ", F.norm(j["title"]))
    t = re.sub(r"[^a-z0-9]+", "", t)
    return f"{c}|{t}"


def level_note(j):
    lv = F.norm(j["level"])
    if lv and re.search(r"senior|starszy", lv) and not re.search(r"junior|mid|regular|asystent|assistant|mlodszy", lv):
        return "⚠️ w ogłoszeniu poziom senior"
    return ""


# źródła, w których "podbicie" to świadoma akcja firmy (No Fluff Jobs odświeża automatycznie co dzień -> pomijamy)
BUMP_SOURCES = {"Pracuj.pl", "Just Join IT", "RocketJobs"}

IT_SOURCES = {"Just Join IT", "No Fluff Jobs", "Motorola Solutions", "Aptiv", "Sabre", "Akamai", "Hitachi Energy",
              "Ericsson", "Nokia", "Ocado Technology", "Software Mind", "Netguru", "Synerise"}


def accept(j):
    ok, why = F.matches(j["title"], j["locations"], j["workplace"], j["contract"], level="", lang_text="",
                        remote_flag=j["remote"])
    if not ok:
        return False
    if not F.cv_fit(j["title"], j["company"]):
        return False   # nie pasuje do profilu z CV (branża / rola / poziom)
    lv = F.norm(j["level"])
    if re.search(r"senior|starszy|ekspert|expert|dyrektor|director|c-level|c_level|head|prezes|executive|lead", lv) and \
            not re.search(r"junior|mid|regular|asystent|assistant|mlodszy|praktykant|stazyst|intern|trainee|"
                          r"specjalista / specjalistka \(mid", lv):
        return False   # poziom senior/ekspert w ogłoszeniu -> nie wysyłamy
    return True


def parse_ts(s):
    try:
        x = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return x if x.tzinfo else x.replace(tzinfo=TZ)
    except Exception:
        return None


def real_bump(j):
    """Data podbicia, jeśli jest istotna: późniejsza od dodania o >= 1 dzień i nie w przyszłości."""
    a, b = parse_ts(j.get("published", "")), parse_ts(j.get("bumped", ""))
    if not b or b > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5):
        return None
    if a and b - a < dt.timedelta(days=1):
        return None
    return b


def fmt_date(s):
    try:
        x = dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(TZ)
        return x.strftime("%d.%m.%Y")
    except Exception:
        return s[:16] if s else ""


def fmt_job(j, sources=None):
    mode = j["workplace"]
    lines = [f"📌 {j['title']}", f"🏢 {j['company'] or '—'}"]
    if F.cv_fit(j["title"], j["company"]) == "high":
        lines.insert(0, "⭐ stanowisko bardzo pasuje do CV")
    loc = j["locations"][:120]
    lines.append(f"📍 {loc}" + (f" · {mode}" if mode else ""))
    info = [x for x in (j["contract"], j["level"][:60]) if x]
    if info:
        lines.append("📄 " + " · ".join(info))
    if j["salary"]:
        lines.append(f"💰 {j['salary']}")
    src = ", ".join(sources or [j["source"]])
    pub = fmt_date(j["published"])
    dates = []
    if pub:
        dates.append(f"dodana {pub}")
    rb = real_bump(j)
    if rb:
        dates.append(f"podbita {rb.astimezone(TZ).strftime('%d.%m.%Y')}")
    lines.append(f"🔎 {src}" + (" · " + " · ".join(dates) if dates else ""))
    lines.append(f"🔗 {j['url']}")
    return "\n".join(lines)


def telegram(text):
    print("TELEGRAM:\n" + text + "\n")
    if DRY_RUN or not TOKEN or not CHAT_IDS:
        return
    for chat in CHAT_IDS:
        for chunk in [text[i:i + 3900] for i in range(0, len(text), 3900)]:
            for attempt in range(4):
                try:
                    req = urllib.request.Request(
                        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                        data=json.dumps({"chat_id": chat, "text": chunk, "disable_web_page_preview": True}).encode(),
                        headers={"Content-Type": "application/json"})
                    urllib.request.urlopen(req, timeout=20).read()
                    time.sleep(0.5)
                    break
                except Exception as e:
                    print(f"  Telegram ({chat}) błąd (próba {attempt + 1}): {e}")
                    time.sleep(2 + attempt * 3)


def sort_key(j):
    try:
        return dt.datetime.fromisoformat(j["published"].replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0


def main():
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    resend = Path(__file__).with_name("jobs_resend.txt")
    if resend.exists():
        telegram(resend.read_text(encoding="utf-8"))
        if not DRY_RUN:
            resend.unlink()
    seen = state.get("seen", {})
    all_jobs, status = [], {}
    for name, fn in SOURCES:
        t0 = time.time()
        try:
            got = fn()
            all_jobs += got
            status[name] = "ok"
            print(f"[{name}] ok: {len(got)} ofert pobranych ({time.time() - t0:.0f}s)")
        except Exception as e:
            status[name] = f"{type(e).__name__}: {str(e)[:150]}"
            print(f"[{name}] BŁĄD: {status[name]}")
            traceback.print_exc()

    # filtr + deduplikacja (ta sama oferta z kilku portali/miast -> jedna)
    merged = {}
    for j in all_jobs:
        if not j["title"] or not j["url"] or not accept(j):
            continue
        k = key_of(j)
        if k in merged:
            if j["source"] not in merged[k]["sources"]:
                merged[k]["sources"].append(j["source"])
            continue
        merged[k] = {"job": j, "sources": [j["source"]]}
    print(f"Pasujące oferty (po deduplikacji): {len(merged)}")

    now = dt.datetime.now(TZ).isoformat(timespec="minutes")
    # stan: seen[key] = {"first": kiedy zobaczona, "bump": ostatnio znana data podbicia}
    seen = {k: (v if isinstance(v, dict) else {"first": v, "bump": None}) for k, v in seen.items()}
    new, bumped = [], []
    now_utc = dt.datetime.now(dt.timezone.utc)
    for k, v in merged.items():
        jb = v["job"]
        rb = real_bump(jb)
        added = parse_ts(jb.get("published", ""))
        recent_add = added is None or now_utc - added <= dt.timedelta(days=NEW_MAX_AGE_DAYS)
        if k not in seen:
            if recent_add:
                new.append(v)                       # naprawdę nowa oferta
            elif rb and now_utc - rb <= dt.timedelta(days=1) and jb["source"] in BUMP_SOURCES:
                bumped.append(v)                    # stara, ale świeżo podbita
            continue
        rec = seen[k]
        if rb and rec.get("bump") is not None and jb["source"] in BUMP_SOURCES:
            prev = parse_ts(rec["bump"]) if rec["bump"] else None
            last_sent = parse_ts(rec.get("bump_sent") or "")
            if (prev is None or rb - prev >= dt.timedelta(days=1)) and \
                    (last_sent is None or now_utc - last_sent >= dt.timedelta(days=BUMP_MIN_GAP_DAYS)):
                bumped.append(v)
    new.sort(key=lambda v: sort_key(v["job"]), reverse=True)
    bumped.sort(key=lambda v: real_bump(v["job"]).timestamp(), reverse=True)

    if not state.get("digest_sent"):
        ok = [n for n, s in status.items() if s == "ok"]
        bad = [f"{n} ({s[:60]})" for n, s in status.items() if s != "ok"]
        head = (f"{TITLE}: zestawienie pasujących ofert – {len(new)}\n"
                f"PM / PMO / koordynacja / Scrum / PO / delivery · junior–mid · UoP · zdalnie (PL) lub Kraków+okolice/Tarnów\n"
                f"Sprawdzane: {', '.join(ok)}" + (f"\n⚠️ Niesprawdzone: {', '.join(bad)}" if bad else "") +
                "\nOd jutra: każda nowa oferta = osobne powiadomienie.")
        telegram(head)
        for i in range(0, len(new), 8):
            part = new[i:i + 8]
            telegram("\n\n".join(f"{i + n + 1}. " + fmt_job(v["job"], v["sources"]) for n, v in enumerate(part)))
        state["digest_sent"] = now
    else:
        # najpierw NOWE (od najnowszej), potem PODBITE
        queue = [("🆕 nowa oferta", v) for v in new] + [("🔁 podbita oferta", v) for v in bumped]
        if 0 < len(queue) <= MAX_SINGLE_MESSAGES:
            for label, v in queue:
                telegram(f"{TITLE}: {label}\n" + fmt_job(v["job"], v["sources"]))
        elif queue:
            for label, items in (("nowe oferty", new), ("podbite oferty", bumped)):
                if not items:
                    continue
                telegram(f"{TITLE}: {len(items)} – {label}:")
                for i in range(0, len(items), 8):
                    part = items[i:i + 8]
                    telegram("\n\n".join(f"{i + n + 1}. " + fmt_job(v["job"], v["sources"]) for n, v in enumerate(part)))

    bumped_keys = {key_of(v["job"]) for v in bumped}
    for k, v in merged.items():
        rb = real_bump(v["job"])
        rec = seen.setdefault(k, {"first": now, "bump": None})
        rec["bump"] = rb.isoformat() if rb else (rec.get("bump") or "")
        if k in bumped_keys and state.get("digest_sent"):
            rec["bump_sent"] = dt.datetime.now(dt.timezone.utc).isoformat()
    # zapominamy oferty starsze niż 60 dni
    cutoff = (dt.datetime.now(TZ) - dt.timedelta(days=60)).isoformat()
    state["seen"] = {k: v for k, v in seen.items() if v["first"] >= cutoff}

    fails = state.get("fails", {})
    for name, s in status.items():
        if s == "ok":
            if fails.get(name, 0) >= SITE_ALERT_AFTER:
                telegram(f"{TITLE}: {name} znowu sprawdzane ✅")
            fails[name] = 0
        else:
            fails[name] = fails.get(name, 0) + 1
            if fails[name] == SITE_ALERT_AFTER:
                telegram(f"{TITLE}: ⚠️ {name} – nie udaje się sprawdzić od ~{SITE_ALERT_AFTER * 5} min ({s[:120]}). Reszta działa.")
    state["fails"] = fails

    if DRY_RUN:
        print("DRY_RUN – stan nie zapisany")
        return
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=0, sort_keys=True))


if __name__ == "__main__":
    main()
    sys.exit(0)
