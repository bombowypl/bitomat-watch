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
    "jjit_offers": ("GET", f"https://justjoin.it/api/candidate-api/offers?city=Krak%C3%B3w&cityRadius=30&keywords={K}&keywordType=any&sortBy=published&orderBy=descending&from=0&itemsCount=100", None),
    "jjit_offers_pm_cat": ("GET", "https://justjoin.it/api/candidate-api/offers?categories=pm&sortBy=published&orderBy=descending&from=0&itemsCount=100", None),
    "jjit_api_v2": ("GET", "https://api.justjoin.it/v2/user-panel/offers?categories[]=pm&page=1&sortBy=published&orderBy=DESC&perPage=100&salaryCurrencies=PLN", None),
    "rocket_offers": ("GET", f"https://rocketjobs.pl/api/candidate-api/offers?city=Krak%C3%B3w&cityRadius=30&keywords={K}&keywordType=any&sortBy=published&orderBy=descending&from=0&itemsCount=100", None),
    "nfj_search": ("POST", "https://nofluffjobs.com/api/search/posting?pageTo=1&pageSize=100&withSalaryMatch=true&salaryCurrency=PLN&salaryPeriod=month&region=pl&language=pl-PL",
                   {"rawSearch": "category=project-manager", "page": 1}),
    "nfj_search2": ("POST", "https://nofluffjobs.com/api/search/posting?page=1&salaryCurrency=PLN&salaryPeriod=month&region=pl&language=pl-PL",
                    {"criteriaSearch": {"category": ["project-manager"]}, "page": 1}),
    "olx_offers": ("GET", f"https://www.olx.pl/api/v1/offers/?offset=0&limit=50&category_id=4&query={K}&city_id=8959&sort_by=created_at%3Adesc", None),
    "wd_motorola": ("POST", "https://motorolasolutions.wd5.myworkdayjobs.com/wday/cxs/motorolasolutions/Careers/jobs",
                    {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "project Krakow"}),
    "wd_aptiv": ("POST", "https://aptiv.wd5.myworkdayjobs.com/wday/cxs/aptiv/APTIV_CAREERS/jobs",
                 {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "project Krakow"}),
    "wd_sabre": ("POST", "https://sabre.wd1.myworkdayjobs.com/wday/cxs/sabre/SabreJobs/jobs",
                 {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "project Krakow"}),
    "wd_akamai": ("POST", "https://akamai.wd1.myworkdayjobs.com/wday/cxs/akamai/akamai_careers/jobs",
                  {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "project Krakow"}),
    "wd_hitachi": ("POST", "https://hitachi.wd1.myworkdayjobs.com/wday/cxs/hitachi/hitachi/jobs",
                   {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "project Krakow"}),
    "ericsson": ("GET", "https://jobs.ericsson.com/api/pcsx/search?domain=ericsson.com&query=project&location=Krakow&start=0", None),
    "nokia": ("GET", "https://fa-evmr-saasfaprod1.fa.ocs.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.workLocation,requisitionList.otherWorkLocations&finder=findReqs;siteNumber=CX_1,keyword=project,location=Krakow,limit=50,sortBy=POSTING_DATES_DESC", None),
    "workable_netguru": ("POST", "https://apply.workable.com/api/v3/accounts/netguru/jobs", {"query": "", "location": [], "department": [], "worktype": [], "remote": []}),
    "greenhouse_ocado": ("GET", "https://boards-api.greenhouse.io/v1/boards/ocadogroup/jobs", None),
    "sr_softwaremind": ("GET", "https://api.smartrecruiters.com/v1/companies/SoftwareMind/postings?limit=100", None),
    "synerise": ("GET", "https://www.synerise.com/api/cms/job-postings?lang=en", None),
    "accenture": ("POST", "https://www.accenture.com/api/accenture/elastic/findjobs",
                  {"f": 1, "s": 20, "k": "project", "lang": "pl", "cs": "pl-pl", "df": "[{\"metadatafieldname\":\"location\",\"items\":[{\"term\":\"krakow\",\"selected\":true}]}]", "c": "Poland", "sf": 1, "syn": False, "isPk": False, "wordDistance": 0, "userId": ""}),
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
