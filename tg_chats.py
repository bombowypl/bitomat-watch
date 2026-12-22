#!/usr/bin/env python3
"""Odczytuje, kto pisał do bota (osoby i grupy), i wysyła listę numerów czatów na Telegram
do obecnych odbiorców (TELEGRAM_CHAT_IDS). Numery NIE trafiają do publicznych logów."""
import json
import os
import urllib.request

TOKEN = os.environ["TELEGRAM_TOKEN"].strip()
OWNERS = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_IDS", "").split(",") if c.strip()]
from pathlib import Path
_f = Path(__file__).with_name("telegram_chats.txt")
if _f.exists():
    OWNERS = list(dict.fromkeys(OWNERS + [l.strip() for l in _f.read_text().splitlines() if l.strip() and not l.startswith("#")]))


def api(method, payload=None):
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}",
                                 data=json.dumps(payload or {}).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=20).read())


if os.environ.get("MODE") == "test":
    ok = 0
    for i, chat in enumerate(OWNERS, 1):
        try:
            api("sendMessage", {"chat_id": chat, "text": "✅ Wiadomość testowa: alerty (bitomaty, Sagrada Familia, oferty pracy) docierają na ten czat."})
            ok += 1
            print(f"odbiorca {i}: OK")
        except Exception as e:
            print(f"odbiorca {i}: BŁĄD {type(e).__name__} {getattr(e, 'code', '')}")
    print(f"Wysłano {ok}/{len(OWNERS)}")
    raise SystemExit(0)

chats = {}
for u in api("getUpdates", {"allowed_updates": []}).get("result", []):
    for key in ("message", "edited_message", "channel_post", "my_chat_member", "chat_member"):
        c = (u.get(key) or {}).get("chat")
        if c:
            name = c.get("title") or " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x) or c.get("username") or "?"
            kind = {"private": "osoba", "group": "grupa", "supergroup": "grupa", "channel": "kanał"}.get(c.get("type"), c.get("type"))
            chats[c["id"]] = (name, kind)

print(f"Znaleziono czatów: {len(chats)}")   # bez numerów - repozytorium jest publiczne
if chats:
    lines = [f"• {name} ({kind}): {cid}" for cid, (name, kind) in chats.items()]
    all_ids = ",".join(str(c) for c in dict.fromkeys([*OWNERS, *[str(x) for x in chats]]))
    msg = ("🤖 Kto pisał do bota w ostatnich 24 h:\n" + "\n".join(lines) +
           f"\n\nŻeby wszyscy dostawali alerty, wpisz w GitHub → Settings → Secrets → TELEGRAM_CHAT_IDS:\n{all_ids}")
else:
    msg = ("🤖 Nikt nie pisał do bota w ostatnich 24 h. Niech nowa osoba (albo grupa z botem) wyśle botowi "
           "dowolną wiadomość i uruchom to jeszcze raz.")
for chat in OWNERS:
    api("sendMessage", {"chat_id": chat, "text": msg})
# każdemu nowemu czatowi wyślij jego własny numer
for cid in chats:
    if str(cid) not in OWNERS:
        try:
            api("sendMessage", {"chat_id": cid, "text": f"👋 Twój numer czatu dla tego bota: {cid}\nPrzekaż go osobie, która ustawia alerty."})
        except Exception as e:
            print("Nie udało się wysłać do jednego z czatów:", type(e).__name__)
