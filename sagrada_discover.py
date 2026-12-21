#!/usr/bin/env python3
"""
Diagnostyka stron z biletami do Sagrada Familia (krok 1 z 2).

Otwiera każdą stronę w prawdziwej przeglądarce (Playwright/Chromium), NICZEGO nie kupuje,
nie loguje się i nie wpisuje żadnych danych. Zapisuje do katalogu sagrada_debug/:
  - zrzuty ekranu (przed i po otwarciu kalendarza),
  - tekst strony i linki,
  - adresy i treść odpowiedzi JSON (z nich czytana jest dostępność),
żeby na tej podstawie napisać dokładny monitor (krok 2).
Jeśli strona pokaże CAPTCHA lub blokadę - zostaje to tylko zapisane, bez prób obejścia.
"""

import json
import re
import shutil
import sys
import time
import traceback
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).with_name("sagrada_debug")

TARGETS = {
    "official": "https://tickets.sagradafamilia.org/",
    "official_info": "https://sagradafamilia.org/es/entrada-sagrada-familia",
    "tiqets_fasttrack": "https://www.tiqets.com/en/barcelona-attractions-c66342/tickets-for-sagrada-familia-fast-track-p918256/",
    "tiqets_list": "https://www.tiqets.com/en/sagrada-familia-tickets-l133161/",
    "gyg_list": "https://www.getyourguide.com/sagrada-familia-l2699/",
    "civitatis": "https://www.civitatis.com/es/barcelona/entradas-sagrada-familia/",
    "headout_fasttrack": "https://www.headout.com/sagrada-familia-tickets/sagrada-familia-fast-track-tickets-e-11369/",
    "headout_audio": "https://www.headout.com/sagrada-familia-tickets/sagrada-familia-skip-the-line-tickets-with-audioguide-e-7324",
    "headout_list": "https://www.headout.com/sagrada-familia-tickets-c-327/",
}

# przyciski, które tylko pokazują kalendarz / dostępność (nic nie rezerwują)
OPEN_CALENDAR = re.compile(
    r"check availability|see availability|select date|choose date|show dates|view dates|"
    r"comprobar disponibilidad|ver disponibilidad|consultar disponibilidad|elegir fecha|"
    r"seleccionar fecha|select a date|book tickets|buy tickets|comprar|tickets|entradas|"
    r"book now|reservar", re.I)
# odrzucanie ciasteczek (najbardziej prywatna opcja)
REJECT_COOKIES = re.compile(
    r"^(reject all|reject|decline|decline all|only necessary|necessary only|use necessary cookies only|"
    r"rechazar|rechazar todo|rechazar todas|solo necesarias|només necessàries|rebutjar)$", re.I)
BLOCK_HINTS = re.compile(r"captcha|are you a robot|verify you are human|access denied|"
                         r"pardon our interruption|unusual traffic|blocked|cf-challenge|datadome", re.I)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, (dict, list)):
        data = json.dumps(data, ensure_ascii=False, indent=1)
    path.write_text(data, encoding="utf-8")


def click_first(page, pattern, roles=("button", "link"), timeout=1500):
    for role in roles:
        try:
            loc = page.get_by_role(role, name=pattern)
            n = loc.count()
            for i in range(min(n, 8)):
                el = loc.nth(i)
                if el.is_visible():
                    txt = (el.inner_text(timeout=timeout) or "").strip()[:80]
                    el.click(timeout=timeout * 3)
                    return f"{role}: {txt}"
        except Exception:
            continue
    return None


def run_target(browser, name, url):
    d = OUT / name
    d.mkdir(parents=True, exist_ok=True)
    log = {"url": url, "steps": []}
    responses = []

    ctx = browser.new_context(locale="en-US", timezone_id="Europe/Madrid", user_agent=UA,
                              viewport={"width": 1366, "height": 900})
    page = ctx.new_page()

    def on_response(resp):
        try:
            ct = resp.headers.get("content-type", "")
            rtype = resp.request.resource_type
            if rtype in ("image", "font", "stylesheet", "media"):
                return
            entry = {"url": resp.url[:500], "status": resp.status, "type": rtype, "ct": ct[:80],
                     "method": resp.request.method}
            if "json" in ct or rtype in ("xhr", "fetch"):
                try:
                    body = resp.text()
                    entry["len"] = len(body)
                    entry["body"] = body[:60000]
                    pd = resp.request.post_data
                    if pd:
                        entry["post_data"] = pd[:3000]
                except Exception as e:
                    entry["body_error"] = str(e)[:200]
            responses.append(entry)
        except Exception:
            pass

    page.on("response", on_response)
    try:
        r = page.goto(url, wait_until="domcontentloaded", timeout=45000)
        log["status"] = r.status if r else None
        log["final_url"] = page.url
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        time.sleep(3)
        log["steps"].append({"cookies": click_first(page, REJECT_COOKIES)})
        time.sleep(1)
        page.screenshot(path=str(d / "1_loaded.png"), full_page=False)
        text = page.inner_text("body")[:40000]
        save(d / "1_text.txt", text)
        log["blocked_hint"] = bool(BLOCK_HINTS.search(text[:3000] + page.title()))
        log["title"] = page.title()
        links = page.eval_on_selector_all(
            "a[href]", "els => els.map(e => [e.innerText.trim().slice(0,120), e.href]).filter(x => x[1])")
        save(d / "links.json", [l for l in links if re.search(r"sagrada|p\d{5,}|-t\d{4,}|e-\d{3,}|tickets|entrad", l[1], re.I)][:400])

        # spróbuj otworzyć kalendarz (do 2 kliknięć), zrzut po każdym
        for step in (2, 3):
            clicked = click_first(page, OPEN_CALENDAR)
            log["steps"].append({f"click_{step}": clicked})
            if not clicked:
                break
            try:
                page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass
            time.sleep(4)
            page.screenshot(path=str(d / f"{step}_after_click.png"), full_page=False)
            save(d / f"{step}_text.txt", page.inner_text("body")[:40000])
            log[f"url_after_{step}"] = page.url
        # HTML (skrócony) i ewentualne dane wbudowane w stronę
        html = page.content()
        save(d / "page.html", html[:400000])
        for marker in ("__NEXT_DATA__", "__NUXT__", "__APOLLO_STATE__", "__INITIAL_STATE__", "window.__"):
            if marker in html:
                log.setdefault("embedded", []).append(marker)
    except Exception as e:
        log["error"] = f"{type(e).__name__}: {e}"[:1000]
        log["trace"] = traceback.format_exc()[-2000:]
        try:
            page.screenshot(path=str(d / "error.png"))
        except Exception:
            pass
    finally:
        save(d / "responses.json", responses)
        save(d / "log.json", log)
        ctx.close()
    return log


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    only = sys.argv[1:]
    summary = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for name, url in TARGETS.items():
            if only and name not in only:
                continue
            print(f"== {name}: {url}", flush=True)
            try:
                lg = run_target(browser, name, url)
                summary[name] = {k: lg.get(k) for k in ("status", "final_url", "title", "blocked_hint", "error", "steps")}
            except Exception as e:
                summary[name] = {"error": str(e)[:500]}
            print(json.dumps(summary[name], ensure_ascii=False)[:600], flush=True)
        browser.close()
    save(OUT / "summary.json", summary)


if __name__ == "__main__":
    main()
