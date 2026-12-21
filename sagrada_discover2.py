#!/usr/bin/env python3
"""
Diagnostyka 2: klika przykładowy DOSTĘPNY dzień (nie nasze daty), żeby zobaczyć,
jak każda strona zwraca godziny i ceny. Nic nie kupuje, nie loguje się, nie wpisuje danych.
Wyniki: sagrada_debug2/<serwis>/...
"""
import json
import re
import shutil
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).with_name("sagrada_debug2")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
INTERESTING = re.compile(r"availab|calendar|timeslot|time-slot|inventor|events|variants|rates|price|slots|"
                         r"web_api|/pdp/api/|api-front\.clorian|api\.headout|api-ho\.headout", re.I)
SKIP = re.compile(r"analytics|google|sentry|hotjar|facebook|clarity|segment|amplitude|coralogix|"
                  r"openai|trustpilot|riskified|zendesk|privacy-center|creativecdn|cdnwidget|awswaf|"
                  r"reviews|translations|\.svg|top/list|nearby|_next/data", re.I)
REJECT_COOKIES = re.compile(r"^(reject all|reject|decline|decline all|only necessary|rechazar todo|rechazar)$", re.I)


def save(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, str):
        data = json.dumps(data, ensure_ascii=False, indent=1)
    p.write_text(data, encoding="utf-8")


class Probe:
    def __init__(self, browser, name):
        self.name, self.dir, self.resp, self.log = name, OUT / name, [], []
        self.ctx = browser.new_context(locale="en-US", timezone_id="Europe/Madrid", user_agent=UA,
                                       viewport={"width": 1366, "height": 1000})
        self.page = self.ctx.new_page()
        self.page.on("response", self._on)
        self.shot = 0

    def _on(self, r):
        try:
            if r.request.resource_type not in ("xhr", "fetch") or SKIP.search(r.url):
                return
            e = {"url": r.url[:600], "status": r.status, "method": r.request.method}
            if INTERESTING.search(r.url):
                try:
                    e["body"] = r.text()[:1500000]
                except Exception as ex:
                    e["err"] = str(ex)[:200]
                if r.request.post_data:
                    e["post"] = r.request.post_data[:3000]
            self.resp.append(e)
        except Exception:
            pass

    def note(self, **kw):
        self.log.append(kw)
        print(self.name, kw, flush=True)

    def snap(self, label):
        self.shot += 1
        try:
            self.page.screenshot(path=str(self.dir / f"{self.shot:02d}_{label}.png"))
            save(self.dir / f"{self.shot:02d}_{label}.txt", self.page.inner_text("body")[:30000])
        except Exception as e:
            self.note(snap_error=str(e)[:200])

    def goto(self, url):
        self.dir.mkdir(parents=True, exist_ok=True)
        r = self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
        self.note(goto=url, status=r.status if r else None)
        self.idle()
        try:
            b = self.page.get_by_role("button", name=REJECT_COOKIES)
            if b.count() and b.first.is_visible():
                b.first.click(timeout=3000)
                self.note(cookies="rejected")
        except Exception:
            pass
        self.snap("loaded")

    def idle(self, t=15000, extra=2.5):
        try:
            self.page.wait_for_load_state("networkidle", timeout=t)
        except Exception:
            pass
        time.sleep(extra)

    def click(self, label, locator, timeout=5000):
        try:
            n = locator.count()
            for i in range(min(n, 10)):
                el = locator.nth(i)
                if el.is_visible():
                    el.click(timeout=timeout)
                    self.note(clicked=label)
                    self.idle()
                    self.snap(label)
                    return True
            self.note(not_found=label, count=n)
        except Exception as e:
            self.note(click_error=label, err=str(e)[:300])
        return False

    def dump_labels(self, fname, selector="[aria-label]"):
        try:
            labels = self.page.eval_on_selector_all(
                selector, "els => els.filter(e => e.offsetParent !== null).map(e => [e.tagName, e.getAttribute('aria-label'), e.getAttribute('aria-disabled'), e.className && e.className.toString().slice(0,120), (e.innerText||'').trim().slice(0,40)])")
            save(self.dir / fname, labels[:800])
        except Exception as e:
            self.note(dump_error=str(e)[:200])

    def close(self):
        save(self.dir / "responses.json", self.resp)
        save(self.dir / "log.json", self.log)
        self.ctx.close()


def official(b):
    p = Probe(b, "official")
    try:
        p.goto("https://tickets.sagradafamilia.org/es/1-individual/4375-sagrada-familia")
        p.dump_labels("labels_before.json", "td.CalendarDay")
        # przejdź do stycznia i kliknij pierwszy dostępny dzień
        for _ in range(2):
            avail = p.page.locator("td.CalendarDay[aria-disabled='false']")
            if avail.count():
                break
            p.click("next_month", p.page.locator("[aria-label*='next' i], [aria-label*='siguiente' i], .DayPickerNavigation_rightButton__horizontalDefault"))
        p.dump_labels("labels_month.json", "td.CalendarDay")
        p.click("day", p.page.locator("td.CalendarDay[aria-disabled='false']"))
        p.idle(20000, 5)
        p.snap("after_day")
        p.dump_labels("labels_after_day.json", "button, [role=button], [role=radio], li, label")
    finally:
        p.close()


def tiqets(b, pid):
    p = Probe(b, f"tiqets_{pid}")
    try:
        p.goto(f"https://www.tiqets.com/en/barcelona-attractions-c66342/tickets-for-sagrada-familia-p{pid}/")
        p.click("select_date", p.page.get_by_role("button", name=re.compile(r"select a date|check availability", re.I)))
        p.dump_labels("labels_datepicker.json", "[aria-label]")
        ok = p.click("day", p.page.locator("[aria-label*='January 8' i], [aria-label*='8 January' i], [data-date='2027-01-08'], [aria-label*='2027-01-08']"))
        if not ok:
            p.click("day_any", p.page.locator("[role=dialog] button:not([disabled]) >> text=/^8$/"))
        p.idle(15000, 4)
        p.dump_labels("labels_after_day.json", "button, [role=radio], label, li")
        p.click("timeslot", p.page.get_by_role("radio"))
        p.snap("end")
    finally:
        p.close()


def civitatis(b):
    p = Probe(b, "civitatis")
    try:
        p.goto("https://www.civitatis.com/es/barcelona/entradas-sagrada-familia/")
        try:
            r = p.page.request.get("https://www.civitatis.com/pdp/api/activities/222146/calendar?lang=es&currency=EUR&activityId=222146")
            save(p.dir / "calendar_eur.json", r.text())
            p.note(calendar_eur=r.status)
        except Exception as e:
            p.note(calendar_err=str(e)[:200])
        p.dump_labels("labels.json", "[aria-label], [data-date]")
        p.click("day", p.page.locator("[data-date='2027-01-09'], [aria-label*='9 de enero' i], [aria-label*='enero 9' i]"))
        p.dump_labels("labels_after_day.json", "button, label, li, select, option")
        p.snap("end")
    finally:
        p.close()


def headout(b, tgid):
    p = Probe(b, f"headout_{tgid}")
    try:
        p.goto(f"https://www.headout.com/tour/{tgid}")
        for path in (f"https://api.headout.com/api/v8/tour-groups/{tgid}/calendar/?currency=EUR&include-hosted-variants=true",
                     f"https://api-ho.headout.com/api/v7/tour-groups/variants/?tour-group-ids={tgid}&populate-tours=true&language=EN&currency=EUR"):
            try:
                r = p.page.request.get(path)
                save(p.dir / (re.sub(r'\W+', '_', path.split('?')[0][-40:]) + ".json"), r.text())
                p.note(api=path[:80], status=r.status)
            except Exception as e:
                p.note(api_err=str(e)[:200])
        p.click("check_availability", p.page.get_by_role("button", name=re.compile(r"check availability|book now|select date", re.I)))
        p.dump_labels("labels_calendar.json", "[aria-label], [data-date], [data-testid]")
        p.click("day", p.page.locator("[aria-label*='January 8' i], [aria-label*='Jan 8' i], [data-date='2027-01-08'], [data-date*='2027-01-08']"))
        p.dump_labels("labels_after_day.json", "button, label, li, [data-testid]")
        p.snap("end")
    finally:
        p.close()


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    jobs = [("official", official, ()), ("tiqets", tiqets, ("918256",)), ("tiqets", tiqets, ("1111513",)),
            ("civitatis", civitatis, ()), ("headout", headout, ("17925",)), ("headout", headout, ("10117",))]
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        for name, fn, args in jobs:
            try:
                fn(b, *args)
            except Exception as e:
                print(name, args, "ERROR", e, flush=True)
        b.close()


if __name__ == "__main__":
    main()
