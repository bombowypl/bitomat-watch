#!/usr/bin/env python3
"""
⛪ Monitor biletów do Sagrada Familia (uruchamiany co ~5 min przez GitHub Actions).

Sprawdza dostępność dla PEOPLE osób na daty DATES w serwisach:
  - oficjalna strona (tickets.sagradafamilia.org): wejście 26 € i wejście z przewodnikiem 30 €
  - Tiqets: Fast Track (samo wejście) + wycieczki z przewodnikiem
  - Civitatis: wejście z audioprzewodnikiem
  - Headout: wejście z hostem + wycieczki z przewodnikiem
  - GetYourGuide: NIESPRAWDZANE - strona blokuje automaty (Cloudflare), nie obchodzimy tego.

Zasady:
  * tylko odczyt: nic nie kupuje, nie loguje się, nie wpisuje danych,
  * samo wejście -> powiadomienie zawsze; z przewodnikiem -> tylko gdy cena <= GUIDED_MAX_EUR,
  * wieże i pakiety combo są pomijane,
  * powiadomienie tylko gdy pojawi się NOWA oferta (serwis + produkt + data), posortowane od najtańszej,
  * błąd/blokada jednej strony nie zatrzymuje pozostałych (strona = "niesprawdzona"),
  * po ostatniej dacie skrypt kończy działanie i wyłącza swój workflow.

Sekrety: TELEGRAM_TOKEN, TELEGRAM_CHAT_IDS (te same co dla bitomatów).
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
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
from zoneinfo import ZoneInfo

# ---------------- ustawienia ----------------
DATES = ["2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03"]
PEOPLE = 2
MAX_PRICE_EUR = 80.0            # powiadamiaj tylko o biletach TAŃSZYCH niż tyle (za osobę) – mamy już bilety za 83 €
GUIDED_MAX_EUR = MAX_PRICE_EUR         # próg ceny (za osobę) dla wycieczek z przewodnikiem
TITLE = "⛪ Sagrada Familia"
SITE_ALERT_AFTER = 6           # po ilu nieudanych sprawdzeniach z rzędu (~30 min) dać znać o problemie ze stroną
# --------------------------------------------

TZ = ZoneInfo("Europe/Madrid")
STATE = Path(__file__).with_name(os.environ.get("SAGRADA_STATE") or "sagrada_state.json")
WORKFLOW_FILE = os.environ.get("WORKFLOW_FILE") or "sagrada.yml"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CHAT_IDS = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_IDS", "").split(",") if c.strip()]

def _extra_chat_ids():
    from pathlib import Path as _P
    f = _P(__file__).with_name("telegram_chats.txt")
    if not f.exists():
        return []
    return [l.strip() for l in f.read_text().splitlines() if l.strip() and not l.strip().startswith("#")]


CHAT_IDS = list(dict.fromkeys(CHAT_IDS + _extra_chat_ids()))
DRY_RUN = os.environ.get("DRY_RUN", "") in ("1", "true")   # test: nic nie wysyła i nie zapisuje stanu
if DRY_RUN and os.environ.get("TEST_DATES"):                 # test na innych datach (tylko w trybie testowym)
    DATES = [d.strip() for d in os.environ["TEST_DATES"].split(",") if d.strip()]

OFFICIAL_PRODUCTS = [
    # (productId, nazwa, rodzaj, slug, cena zapasowa)
    (4375, "Sagrada Família – wejście (oficjalny)", "entry", "sagrada-familia", 26.0),
    (4374, "Sagrada Família z przewodnikiem (oficjalny)", "guided", "sagrada-familia-amb-visita-guiada", 30.0),
]
TIQETS_PAGES = [
    # (id strony, rodzaj, URL)
    (918256, "entry", "https://www.tiqets.com/en/barcelona-attractions-c66342/tickets-for-sagrada-familia-fast-track-p918256/"),
    (1111513, "guided", "https://www.tiqets.com/en/barcelona-attractions-c66342/tickets-for-sagrada-familia-guided-tour-p1111513/"),
    (1111443, "guided", "https://www.tiqets.com/en/barcelona-attractions-c66342/tickets-for-sagrada-familia-go-with-a-local-guided-tour-p1111443/"),
    (1120182, "guided", "https://www.tiqets.com/en/barcelona-attractions-c66342/tickets-for-sagrada-familia-fast-track-small-group-guided-tour-for-families-p1120182/"),
]
CIVITATIS_PAGES = [
    (222146, "entry", "https://www.civitatis.com/es/barcelona/entradas-sagrada-familia/"),
]
HEADOUT_GROUPS = [17925, 10117]

WEEKDAYS = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]


# ============================ pomocnicze ============================

def today_madrid():
    return dt.datetime.now(TZ).date()


def active_dates():
    t = today_madrid().isoformat()
    return [d for d in DATES if d >= t]


def fmt_date(d):
    x = dt.date.fromisoformat(d)
    return f"{x.day:02d}.{x.month:02d} ({WEEKDAYS[x.weekday()]})"


def eur(v):
    return f"{v:,.2f} €".replace(",", " ").replace(".", ",")


def is_tower(name):
    return bool(re.search(r"tower|torre|towers|torres", name or "", re.I))


def is_combo(name):
    return bool(re.search(r"park g[uü]ell|casa batll|pedrera|casa mil|montserrat|bundle|pass\b|combo|"
                          r"hotel pick|old town|gaud[ií] highlights|\+ ?park", name or "", re.I))


def guided_name(name):
    return bool(re.search(r"guid|tour|gu[ií]a|visita guiada|local", name or "", re.I)) and \
        not re.search(r"audio ?guide|audiogu[ií]a|admission ticket|hosted entry", name or "", re.I)


def make_offer(site, product, kind, date, price, url, times=None, price_from=False, note="", links=None):
    return {"site": site, "product": product, "kind": kind, "date": date,
            "price": round(float(price), 2) if price is not None else None, "price_from": price_from,
            "times": sorted(set(times or [])), "url": url, "note": note, "links": links or []}


# Tiqets: identyfikator biletu "dorosły" w produkcie -> link prosto do kasy z liczbą biletów
TIQETS_ADULT_VARIANT = {918256: "55518"}


def tiqets_links(url, pid, date, times):
    """Linki z wybraną datą i godziną (oraz PEOPLE biletami, gdy znamy wariant 'dorosły')."""
    from urllib.parse import quote
    slug = re.search(r"/(tickets-for-[^/]+-p\d+)/?", url)
    out = []
    for t in sorted(times)[:3]:
        q = f"selected_date={date}&selected_timeslot_id={quote(t)}"
        if pid in TIQETS_ADULT_VARIANT and slug:
            out.append((t, f"https://www.tiqets.com/en/checkout/{slug.group(1)}/booking_details/?{q}"
                           f"&selected_variants={TIQETS_ADULT_VARIANT[pid]}%3D{PEOPLE}", True))
        else:
            out.append((t, f"{url.split('?')[0]}?{q}", False))
    return out


def wanted(o):
    """Czy ofertę zgłaszać: samo wejście zawsze, przewodnik tylko poniżej progu, bez wież i combo."""
    if is_tower(o["product"]) or is_combo(o["product"]):
        return False
    if o["price"] is None:
        return o["kind"] == "entry"      # samo wejście bez ceny (oficjalne ~26 €) – zgłaszamy
    return o["price"] < MAX_PRICE_EUR


# ============================ parsery (czyste funkcje) ============================

def parse_clorian_month(body):
    """{'2026-12-31': 'no-availability', ...} -> dict"""
    d = json.loads(body) if isinstance(body, str) else body
    return {k: v for k, v in d.items() if re.match(r"\d{4}-\d{2}-\d{2}$", k)}


def parse_clorian_events(body, date):
    evs = json.loads(body) if isinstance(body, str) else body
    times = []
    for e in evs or []:
        start = e.get("startDatetime", "")
        if not start.startswith(date):
            continue
        if e.get("status", "enabled") != "enabled" or e.get("sold") is True:
            continue
        if (e.get("totalAvailability") or 0) >= PEOPLE:
            times.append(start[11:16])
    return times


def parse_tiqets_dates(body, dates):
    """dates endpoint -> {date: price} gdy maxTickets >= PEOPLE"""
    d = json.loads(body) if isinstance(body, str) else body
    out = {}
    for x in d.get("dates", []):
        if x.get("date") in dates and (x.get("maxTickets") or 0) >= PEOPLE:
            out[x["date"]] = (x.get("listingPrice") or {}).get("price")
    return out


def parse_tiqets_groups(body, dates):
    """groups endpoint -> {(productId, date): price}"""
    d = json.loads(body) if isinstance(body, str) else body
    out = {}
    for x in d.get("dates", []):
        if x.get("date") not in dates:
            continue
        for p in x.get("availableProducts", []):
            out[(p["productId"], x["date"])] = (p.get("listingPrice") or {}).get("price")
    return out


def parse_tiqets_timeslots(body):
    d = json.loads(body) if isinstance(body, str) else body
    slots = [t for t in d.get("timeslots", []) if (t.get("maxTickets") or 0) >= PEOPLE]
    prices = [t.get("listingPrice") for t in slots if t.get("listingPrice") is not None]
    return [t.get("display") for t in slots], (min(prices) if prices else None)


def parse_civitatis(body, activity_id, dates):
    """-> {date: (times, price_per_person)}"""
    d = json.loads(body) if isinstance(body, str) else body
    cal = d["calendar"]
    rates = {r["id"]: r for r in cal.get("rates", [])}
    out = {}
    for x in cal.get("dates", []):
        if x.get("date") not in dates:
            continue
        times, prices = [], []
        for rid in (x.get("allRateIds") or {}).get(str(activity_id), []):
            for h in rates.get(rid, {}).get("hours", []):
                quota = h.get("quota", -1)
                if quota != -1 and quota < PEOPLE:
                    continue
                for m in h.get("modalities", []):
                    if m.get("quota", -1) not in (-1, None) and m.get("quota") < PEOPLE:
                        continue
                    for tt in m.get("ticketTypes", []):
                        if tt.get("canBookAlone") and not (tt.get("price") or {}).get("free"):
                            cp = (tt["price"].get("currentPrice") or [{}])[0]
                            if cp.get("amount") is not None:
                                prices.append(int(cp["amount"]) / 100)
                                times.append(h.get("time"))
        if times:
            out[x["date"]] = ([t for t in times if t], min(prices))
    return out


def parse_headout(calendar_body, variants_body, tgid, dates):
    """-> lista (date, kind, names, price_from)"""
    cal = json.loads(calendar_body) if isinstance(calendar_body, str) else calendar_body
    var = json.loads(variants_body) if isinstance(variants_body, str) else variants_body
    names = {}
    g = (var.get("tourGroupVariants") or {}).get(str(tgid)) or {}
    for v in (g.get("variants") or []) + (g.get("hostedVariants") or []):
        for t in v.get("tours", []):
            names[t["id"]] = v.get("name") or t.get("name") or str(t["id"])
    out = []
    for d in dates:
        x = (cal.get("dates") or {}).get(d)
        if not x:
            continue
        tours = [names.get(t, f"opcja {t}") for t in x.get("availableTourIds", [])]
        tours = [n for n in tours if not is_tower(n) and not is_combo(n)]
        if not tours:
            continue
        entry = [n for n in tours if not guided_name(n)]
        guided = [n for n in tours if guided_name(n)]
        price = x.get("listingPrice")
        if entry:
            out.append((d, "entry", entry, price))
        if guided:
            out.append((d, "guided", guided, price))
    return out


# ============================ przeglądarka ============================

class Page:
    def __init__(self, browser):
        self.ctx = browser.new_context(locale="en-US", timezone_id="Europe/Madrid", user_agent=UA,
                                       viewport={"width": 1366, "height": 1000})
        self.page = self.ctx.new_page()
        self.responses = []
        self.page.on("response", self._on)

    def _on(self, r):
        try:
            if r.request.resource_type in ("xhr", "fetch"):
                self.responses.append(r)
        except Exception:
            pass

    def goto(self, url):
        r = self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
        if r is not None and r.status >= 400:
            raise RuntimeError(f"HTTP {r.status}")
        self.idle()
        title = (self.page.title() or "").lower()
        if any(k in title for k in ("just a moment", "access denied", "attention required", "captcha")):
            raise RuntimeError("blokada/CAPTCHA – pomijam")
        self.reject_cookies()

    def idle(self, timeout=15000, extra=2.0):
        try:
            self.page.wait_for_load_state("networkidle", timeout=timeout)
        except Exception:
            pass
        time.sleep(extra)

    def reject_cookies(self):
        pat = re.compile(r"^(reject all|reject|decline|decline all|rechazar todo|rechazar|rechazar opcionales)$", re.I)
        try:
            b = self.page.get_by_role("button", name=pat)
            if b.count() and b.first.is_visible():
                b.first.click(timeout=3000)
        except Exception:
            pass

    def find(self, pattern, since=0):
        for r in self.responses[since:]:
            if re.search(pattern, r.url):
                try:
                    return r, r.text()
                except Exception:
                    continue
        return None, None

    def find_all(self, pattern):
        out = []
        for r in self.responses:
            if re.search(pattern, r.url):
                try:
                    out.append((r, r.text()))
                except Exception:
                    pass
        return out

    def wait_for(self, pattern, since, timeout=20):
        end = time.time() + timeout
        while time.time() < end:
            r, body = self.find(pattern, since)
            if r is not None:
                return r, body
            self.page.wait_for_timeout(500)
        return None, None

    def fetch_json(self, url):
        """Zapytanie z wnętrza strony - dokładnie tak jak robi to sama strona."""
        res = self.page.evaluate(
            """async (u) => { const r = await fetch(u, {headers: {'Accept': 'application/json'}});
                              return [r.status, await r.text()]; }""", url)
        status, text = res
        if status >= 400:
            raise RuntimeError(f"API {status}: {url[:120]}")
        return json.loads(text)

    def close(self):
        try:
            self.ctx.close()
        except Exception:
            pass


# ============================ serwisy ============================

def _official_times(p, url, d):
    """Ładuje stronę produktu od nowa, klika dzień i czyta godziny z odpowiedzi strony.
    Zwraca (lista godzin z >= PEOPLE miejsc, surowe terminy) albo (None, None) gdy brak odpowiedzi."""
    p.page.goto(url, wait_until="domcontentloaded", timeout=45000)
    p.idle(15000, 2)
    y, m, dd = d.split("-")
    cell = p.page.locator(f"div[data-date-id='{dd}/{m}/{y}']")
    for _ in range(3):
        try:
            cell.first.wait_for(state="visible", timeout=5000)
            break
        except Exception:
            nxt = p.page.locator("[aria-label*='next month' i], [aria-label*='siguiente' i], "
                                 ".DayPickerNavigation_rightButton__horizontalDefault")
            if nxt.count():
                nxt.last.click(timeout=5000)
                p.page.wait_for_timeout(1500)
    # dzień zablokowany w kalendarzu strony (np. przed chwilą wykupiony) -> traktujemy jako brak biletów
    try:
        td_disabled = cell.first.evaluate("e => { const td = e.closest('td'); return !!(td && td.getAttribute('aria-disabled') === 'true') "
                                          "|| e.hasAttribute('disabled') || e.getAttribute('aria-disabled') === 'true'; }")
    except Exception:
        td_disabled = False
    if td_disabled or not cell.first.is_enabled():
        print(f"  oficjalny {d}: w kalendarzu strony dzień jest zablokowany – pomijam")
        return [], []
    since = len(p.responses)
    cell.first.click(timeout=10000)
    _, body = p.wait_for(r"/events/available\?", since, timeout=25)
    if body is None:
        return None, None
    return parse_clorian_events(body, d), json.loads(body)


def _official_product(browser, dates, pid, name, kind, slug, fallback_price):
    offers = []
    url = f"https://tickets.sagradafamilia.org/es/1-individual/{pid}-{slug}"
    p = Page(browser)
    try:
        p.goto(url)
        # kalendarz doładowuje się chwilę po stronie - czekamy na odpowiedzi z miesiącami
        months, end = {}, time.time() + 30
        while time.time() < end:
            for _, body in p.find_all(rf"/product/{pid}/availability\?"):
                try:
                    months.update(parse_clorian_month(body))
                except Exception:
                    pass
            if all(d in months for d in dates):
                break
            p.page.wait_for_timeout(1000)
        if not months:
            raise RuntimeError(f"brak danych kalendarza ({p.page.url[:80]})")
        price = fallback_price
        _, info = p.find(rf"/salesGroups/1/product/{pid}/views/")
        if info:
            try:
                price = float(json.loads(info).get("basePrice") or fallback_price)
            except Exception:
                pass
        for d in dates:
            st = months.get(d)
            print(f"  oficjalny {pid} {d}: {st}")
            if st != "availability":
                continue
            times, raw = None, None
            for attempt in (1, 2):
                try:
                    times, raw = _official_times(p, url, d)
                    if times is not None:
                        break
                except Exception as e:
                    print(f"  oficjalny {pid} {d}: próba {attempt} – nie udało się odczytać godzin: {str(e)[:200]}")
            if times is None:
                # bez potwierdzenia wolnych miejsc dla PEOPLE osób nie wysyłamy (unikamy fałszywych alarmów)
                print(f"  oficjalny {pid} {d}: dzień 'dostępny', ale godzin nie potwierdzono – bez powiadomienia")
            elif times:
                offers.append(make_offer("Oficjalna strona", name, kind, d, price, url, times))
            else:
                print(f"  oficjalny {pid} {d}: {len(raw)} terminów, brak miejsc dla {PEOPLE} os.")
    finally:
        p.close()
    return offers


def site_official(browser, dates):
    offers, errors = [], []
    for args in OFFICIAL_PRODUCTS:
        try:
            offers += _official_product(browser, dates, *args)
        except Exception as e:
            errors.append(f"{args[0]}: {e}")
            print(f"  oficjalny {args[0]} błąd: {e}")
    if len(errors) == len(OFFICIAL_PRODUCTS):
        raise RuntimeError("; ".join(errors))
    return offers


def _with_params(url, **params):
    u = urlparse(url)
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    for k, v in params.items():
        if v is None:
            q.pop(k, None)
        else:
            q[k] = v
    return urlunparse(u._replace(query=urlencode(q)))


def site_tiqets(browser, dates):
    offers = []
    base = "https://www.tiqets.com/web_api/availability"
    for page_id, kind, url in TIQETS_PAGES:
        p = Page(browser)
        try:
            p.goto(url)
            title = (p.page.locator("h1").first.inner_text(timeout=5000) or "").strip() or f"Tiqets {page_id}"
            if is_combo(title) or is_tower(title):
                continue
            r_groups, _ = p.find(r"/web_api/availability/groups\?")
            found = {}  # (productId, date) -> price
            if r_groups is not None:
                q = _with_params(r_groups.url, currency="EUR", fromDate=dates[0],
                                 numberOfDaysToFetch=str((dt.date.fromisoformat(dates[-1]) - dt.date.fromisoformat(dates[0])).days + 1))
                found = parse_tiqets_groups(p.fetch_json(q), dates)
            else:
                r_dates, _ = p.find(r"/web_api/availability/dates\?")
                pid = page_id
                if r_dates is not None:
                    pid = int(parse_qs(urlparse(r_dates.url).query).get("productId", [page_id])[0])
                q = f"{base}/dates?" + urlencode({"productId": pid, "currency": "EUR", "salesChannel": "tiqets.com",
                                                  "distributorId": 1, "fromDate": dates[0], "untilDate": dates[-1],
                                                  "includeOrderCurrencyPrices": "false"})
                found = {(pid, d): pr for d, pr in parse_tiqets_dates(p.fetch_json(q), dates).items()}
            for (pid, d), price in sorted(found.items(), key=lambda x: x[0][1]):
                print(f"  tiqets {page_id}/{pid} {d}: {price}")
                times, slot_price = [], None
                try:
                    ts = p.fetch_json(f"{base}/timeslots?" + urlencode({
                        "productId": pid, "currency": "EUR", "salesChannel": "tiqets.com",
                        "distributorId": 1, "date": d}))
                    times, slot_price = parse_tiqets_timeslots(ts)
                    if not times and ts.get("timeslots"):
                        continue  # są godziny, ale żadna nie ma miejsc dla PEOPLE osób
                except Exception as e:
                    print(f"  tiqets timeslots {pid} {d}: {e}")
                name = title if pid == page_id else f"{title} (wariant {pid})"
                offers.append(make_offer("Tiqets", name, kind, d, slot_price or price, url, times,
                                         links=tiqets_links(url, pid, d, times)))
        finally:
            p.close()
    return offers


def site_civitatis(browser, dates):
    offers = []
    for act_id, kind, url in CIVITATIS_PAGES:
        p = Page(browser)
        try:
            p.goto(url)
            title = (p.page.locator("h1").first.inner_text(timeout=5000) or "").strip() or "Civitatis"
            cal = p.fetch_json(f"https://www.civitatis.com/pdp/api/activities/{act_id}/calendar?"
                               + urlencode({"lang": "es", "currency": "EUR", "activityId": act_id}))
            for d, (times, price) in parse_civitatis(cal, act_id, dates).items():
                print(f"  civitatis {act_id} {d}: {price} {times[:5]}")
                offers.append(make_offer("Civitatis", title, kind, d, price, url, times))
        finally:
            p.close()
    return offers


def site_headout(browser, dates):
    offers = []
    for tgid in HEADOUT_GROUPS:
        url = f"https://www.headout.com/tour/{tgid}"
        p = Page(browser)
        try:
            p.goto(url)
            title = (p.page.locator("h1").first.inner_text(timeout=5000) or "").strip() or f"Headout {tgid}"
            cal = p.fetch_json(f"https://api.headout.com/api/v8/tour-groups/{tgid}/calendar/?currency=EUR&include-hosted-variants=true")
            var = p.fetch_json(f"https://api-ho.headout.com/api/v7/tour-groups/variants/?tour-group-ids={tgid}&populate-tours=true&language=EN&currency=EUR")
            for d, kind, names, price in parse_headout(cal, var, tgid, dates):
                print(f"  headout {tgid} {d} {kind}: od {price} {names}")
                offers.append(make_offer("Headout", f"{title}: " + " / ".join(sorted(set(names))), kind, d, price,
                                         p.page.url, price_from=True,
                                         note="godzinę wybierasz na stronie po wybraniu opcji"))
        finally:
            p.close()
    return offers


SITES = [
    ("Oficjalna strona", site_official),
    ("Tiqets", site_tiqets),
    ("Civitatis", site_civitatis),
    ("Headout", site_headout),
]
_only = [x.strip() for x in os.environ.get("ONLY_SITES", "").split(",") if x.strip()]
_skip = [x.strip() for x in os.environ.get("SKIP_SITES", "").split(",") if x.strip()]
SITES = [(n, f) for n, f in SITES if (not _only or n in _only) and n not in _skip]

STATIC_UNCHECKED = {} if os.environ.get("ONLY_SITES") else {"GetYourGuide": "blokada Cloudflare dla automatów – nie obchodzimy zabezpieczeń"}


# ============================ Telegram / stan ============================

def telegram(text):
    print("TELEGRAM:\n" + text)
    if DRY_RUN or not TOKEN or not CHAT_IDS:
        print("  (brak sekretów Telegrama – nie wysyłam)")
        return
    for chat in CHAT_IDS:
        for chunk in [text[i:i + 3900] for i in range(0, len(text), 3900)]:
            try:
                req = urllib.request.Request(
                    f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                    data=json.dumps({"chat_id": chat, "text": chunk, "disable_web_page_preview": True}).encode(),
                    headers={"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=15).read()
            except Exception as e:
                print(f"  Telegram ({chat}) błąd: {e}")


def offer_key(o):
    return f"{o['site']}|{o['product']}|{o['date']}"


def format_offer(i, o):
    per = (("od " if o["price_from"] else "") + eur(o["price"])) if o["price"] is not None else "cena na stronie"
    tot = f" · {eur(o['price'] * PEOPLE)} za {PEOPLE} os." if o["price"] is not None else ""
    kind = "🎟 wejście" if o["kind"] == "entry" else "🧑‍🏫 z przewodnikiem"
    lines = [f"{i}. {per}/os.{tot}", f"   {o['site']} – {o['product']} ({kind})", f"   📅 {fmt_date(o['date'])}"]
    if o["times"]:
        shown = ", ".join(o["times"][:14]) + (f" (+{len(o['times']) - 14})" if len(o["times"]) > 14 else "")
        lines.append(f"   🕐 {shown}")
    if o["note"]:
        lines.append(f"   ℹ️ {o['note']}")
    for t, link, checkout in o.get("links") or []:
        if checkout:
            lines.append(f"   🛒 KASA {t} ({PEOPLE} bilety już wybrane): {link}")
        else:
            lines.append(f"   🛒 {t} (data i godzina wybrane, dodaj {PEOPLE} bilety): {link}")
    if o["site"] == "Oficjalna strona":
        lines.append(f"   👉 na stronie kliknij {fmt_date(o['date'])[:5]} i godzinę, potem {PEOPLE} os.")
    lines.append(f"   🔗 {o['url']}")
    return "\n".join(lines)


def sort_key(o):
    return (o["price"] if o["price"] is not None else 9999, o["date"])


def disable_workflow():
    repo, tok = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not repo or not tok:
        return
    try:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/actions/workflows/{WORKFLOW_FILE}/disable", method="PUT",
            headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"})
        urllib.request.urlopen(req, timeout=15).read()
        print("Workflow wyłączony.")
    except Exception as e:
        print("Nie udało się wyłączyć workflow:", e)


def main():
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    dates = active_dates()

    if not dates:
        if not state.get("finished"):
            telegram(f"{TITLE}: monitoring zakończony (minęła ostatnia data {fmt_date(DATES[-1])}).")
            state["finished"] = True
            STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True))
        disable_workflow()
        return

    from playwright.sync_api import sync_playwright

    all_offers, status = [], {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for name, fn in SITES:
            t0 = time.time()
            try:
                found = fn(browser, dates)
                all_offers += found
                status[name] = "ok"
                print(f"[{name}] ok, {len(found)} ofert, {time.time() - t0:.0f}s")
            except Exception as e:
                status[name] = f"{type(e).__name__}: {str(e)[:150]}"
                print(f"[{name}] NIESPRAWDZONE: {status[name]}")
                traceback.print_exc()
        browser.close()

    good = sorted([o for o in all_offers if wanted(o)], key=sort_key)
    other = sorted([o for o in all_offers if not wanted(o) and not is_tower(o["product"]) and not is_combo(o["product"])], key=sort_key)
    prev_keys = set(state.get("offers", {}))
    new = [o for o in good if offer_key(o) not in prev_keys]

    first_run = "started" not in state
    if first_run:
        st = "\n".join([f"• {n}: ✅" if s == "ok" else f"• {n}: ⚠️ niesprawdzone ({s})" for n, s in status.items()] +
                       [f"• {n}: ⚠️ niesprawdzane ({why})" for n, why in STATIC_UNCHECKED.items()])
        mode = os.environ.get("MODE_LABEL", "")
        msg = (f"{TITLE}: start monitoringu{(' – ' + mode) if mode else ''}\n📅 {', '.join(fmt_date(d) for d in DATES)} · {PEOPLE} os. · {os.environ.get('FREQ_LABEL', 'co ~5 min')}\n"
               f"Powiadomię tylko o biletach tańszych niż {eur(MAX_PRICE_EUR)}/os. (wejście lub z przewodnikiem)\n\n{st}")
        if not good:
            msg += "\n\nNa razie brak takich biletów."
        if other:
            msg += "\n\nDla info – teraz dostępne, ale powyżej progu ceny:\n" + "\n".join(
                f"• {fmt_date(o['date'])}: {o['site']} – {o['product'][:70]} – od {eur(o['price'])}/os." for o in other[:8])
        telegram(msg)
        state["started"] = dt.datetime.now(TZ).isoformat(timespec="minutes")

    if new:
        msg = f"{TITLE}: SĄ BILETY! ({PEOPLE} os.)\n\n" + "\n\n".join(format_offer(i + 1, o) for i, o in enumerate(new))
        still = [o for o in good if offer_key(o) in prev_keys]
        if still:
            msg += "\n\nNadal dostępne wcześniej zgłoszone: " + "; ".join(
                f"{o['site']} {fmt_date(o['date'])} {eur(o['price'])}" for o in still[:6])
        telegram(msg)

    # oferty, które zniknęły z serwisu, który działa -> usuń (żeby ponowne pojawienie się dało powiadomienie)
    cur = {offer_key(o): {"price": o["price"], "times": len(o["times"])} for o in good}
    kept = {k: v for k, v in state.get("offers", {}).items()
            if k in cur or status.get(k.split("|")[0], "ok") != "ok"}
    kept.update(cur)
    state["offers"] = kept

    # problemy ze stronami: komunikat po SITE_ALERT_AFTER nieudanych sprawdzeniach z rzędu i po naprawie
    fails = state.get("fails", {})
    for name, s in status.items():
        if s == "ok":
            if fails.get(name, 0) >= SITE_ALERT_AFTER:
                telegram(f"{TITLE}: {name} znowu sprawdzane ✅")
            fails[name] = 0
        else:
            fails[name] = fails.get(name, 0) + 1
            if fails[name] == SITE_ALERT_AFTER:
                telegram(f"{TITLE}: ⚠️ {name} – niesprawdzone od ~{SITE_ALERT_AFTER * 5} min ({s}). Pozostałe serwisy sprawdzam dalej.")
    state["fails"] = fails
    if DRY_RUN:
        print("DRY_RUN – stan nie zapisany. Wszystkie oferty:", json.dumps(all_offers, ensure_ascii=False)[:4000])
        return
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True))


if __name__ == "__main__":
    loop_s = int(os.environ.get("LOOP_SECONDS", "0") or 0)
    every = int(os.environ.get("LOOP_EVERY", "60") or 60)
    end = time.time() + loop_s
    while True:
        t0 = time.time()
        try:
            main()
        except Exception:
            traceback.print_exc()
        if time.time() + every > end or not active_dates():
            break
        time.sleep(max(1, every - (time.time() - t0)))
    sys.exit(0)
