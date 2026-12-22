"""Filtry ofert pracy (czyste funkcje, łatwe do testowania i zmiany)."""
import re
import unicodedata


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s)


# --- stanowiska (PM / PMO i pokrewne) ---
ROLE = re.compile(
    r"\bproject manag|\bprojekt ?manag|\bpmo\b|\(pm\)|project management office|portfolio (office|analyst|coordinator)|"
    r"project (coordinator|co-ordinator|officer|assistant|analyst|specialist|lead|controller|support|administrator)|"
    r"program(me)? (manager|coordinator|officer|analyst|specialist|assistant)|"
    r"koordynator\w* (ds\.? )?projekt|kierownik\w* projekt|kierownicz\w* projekt|specjalist\w* (ds\.? )?(projekt|pmo|zarzadzania projekt)|"
    r"asystent\w* (ds\.? )?(projekt|pm\b|kierownika projekt)|menedzer\w* projekt|manager\w* projekt|"
    r"opiekun\w* projekt|analityk\w* (ds\.? )?projekt|biur\w* projekt\w* (?!archit)|"
    r"scrum ?master|agile (coach|delivery|project)|product owner|proxy po\b|"
    r"(junior|digital|technical|it|ai|software|saas|platform|data|mobile|web|e-?commerce|fintech|banking|payments?) product manager|"
    r"delivery (manager|lead|coordinator|specialist)|service delivery manager|"
    r"implementation (manager|consultant|specialist|project|coordinator)|wdrozeniow|wdrozen|"
    r"release (manager|coordinator)|transition (manager|lead|coordinator)|change (manager|coordinator)|"
    r"governance (analyst|specialist|coordinator)|project ?& ?portfolio|koordynator\w* projektow|projekt(u|ow|ami)\b.*(it|ue|unijn|wdroz)")

# rzeczy, które pasują do ROLE, ale to nie to (np. budowa, "PM" w godzinach)
NOT_ROLE = re.compile(
    r"kierownik budowy|kierownik robot|inzynier budowy|site manager|construction|budowlan|"
    r"property manager|facility manager|account manager|key account|sales manager|"
    r"przedstawiciel handlow|kierownik sklepu|store manager|produkcj\w* (operator|pracownik)|"
    r"\bpm ?\d|\d ?pm\b|magazyn|kierowca|driver|kurier\b|courier\b|warehouse operative|"
    r"marketing manager|brand manager|trade marketing|influencer|projektant|handlowiec|sprzedawc|"
    r"freelance|\bb2b\b|holandii|niemczech|zbiorach|angielski online|korepetyt|nauczyciel")

# --- poziom: junior / mid (odrzucamy senior/lead/head/dyrektor) ---
TOO_SENIOR = re.compile(
    r"\bsenior\b|\bsr\.?\b|\blead\b|\bleader\b|\bhead\b|\bprincipal\b|\bstaff\b|\bdirector\b|\bdyrektor|"
    r"\bvp\b|vice president|\bchief\b|\bexpert\b|\bekspert|\bstarszy\b|\bglown\w* |\bkierownik dzialu|"
    r"\bmanager of|\bpartner\b|\bexecutive\b|\bavp\b")
JUNIOR_MID = re.compile(r"\bjunior\b|\bjr\.?\b|\bmid\b|\bregular\b|\bmlodszy|\bassociate\b|\bassistant\b|"
                        r"\basystent|\bstazyst|\bstaz\b|\btrainee\b|\bintern\b|\bgraduate\b|\bentry\b")

# --- lokalizacja ---
KRAKOW_AREA = re.compile(
    r"krakow|cracow|krakau|wieliczk|skawin|zabierzow|niepolomic|zielonki|liszki|kryspinow|mogilany|"
    r"michalowice|wegrzce|modlnica|balice|bibice|swiatniki|biskupice|tarnow\b|tarnowie")
REMOTE = re.compile(r"\bzdaln|\bremote\b|home ?office|praca z domu|\bfully remote|100% remote|anywhere in poland")
HYBRID = re.compile(r"hybryd|hybrid")
POLAND = re.compile(r"polska|poland|\bpl\b|cala polska|whole poland|polsce")
PL_CITY = re.compile(r"krakow|warszawa|warsaw|wroclaw|gdansk|gdynia|poznan|lodz|katowice|lublin|bialystok|"
                     r"szczecin|bydgoszcz|torun|rzeszow|kielce|olsztyn|opole|gliwice|tarnow|sopot|czestochowa|radom|bielsko")
FOREIGN_ONLY = re.compile(r"\b(germany|niemcy|uk|united kingdom|london|usa|united states|india|ireland|spain|"
                          r"portugal|czech|romania|hungary|ukraine|netherlands|france|italy|mexico|brazil|"
                          r"philippines|china|singapore|los angeles|new york|san francisco|chicago|boston|seattle|austin|"
                          r"toronto|berlin|munich|monachium|hamburg|frankfurt|amsterdam|paris|madrid|barcelona|lisbon|"
                          r"dublin|prague|praga|bucharest|budapest|kyiv|kijow|lviv|lwow|vilnius|wilno|riga|tallinn|"
                          r"bangalore|bengaluru|hyderabad|pune|chennai|manila|cairo|dubai|tel aviv|sydney|melbourne|"
                          r"zurich|geneva|vienna|wieden|stockholm|oslo|copenhagen|helsinki|brussels|bruksela|milan|rome)\b")

# --- umowa: tylko umowa o pracę (gdy podano typ umowy) ---
UOP = re.compile(r"umowa o prace|umowie o prace|\buop\b|permanent|employment contract|contract of employment|"
                 r"pelny etat|full[- ]time employment|\bperm\b")
NOT_UOP = re.compile(r"\bb2b\b|umowa zlecen|zlecenie|umowa o dzielo|kontrakt b2b|freelance|contractor|"
                     r"umowa o staz|umowa agencyjn")

# --- języki: tylko polski / angielski ---
OTHER_LANG = re.compile(r"\b(german|niemiecki\w*|deutsch|french|francusk\w*|dutch|niderlandzk\w*|holendersk\w*|"
                        r"italian|wlosk\w*|spanish|hiszpansk\w*|portuguese|portugalsk\w*|swedish|szwedzk\w*|"
                        r"norwegian|norwesk\w*|danish|dunsk\w*|finnish|finsk\w*|czech|czesk\w*|hungarian|wegiersk\w*|"
                        r"romanian|rumunsk\w*|ukrainian|ukrainsk\w*|russian|rosyjsk\w*|japanese|japonsk\w*|"
                        r"chinese|chinsk\w*|turkish|tureck\w*|hebrew|arabic|greek|grecki\w*)\b")


def role_ok(title):
    t = norm(title)
    return bool(ROLE.search(t)) and not NOT_ROLE.search(t)


def level_ok(title, level_field=""):
    t = norm(title)
    lv = norm(level_field)
    if JUNIOR_MID.search(t) or JUNIOR_MID.search(lv):
        return not re.search(r"\bsenior\b|\bhead\b|\bdirector\b|\bdyrektor", t)
    if TOO_SENIOR.search(t):
        return False
    if lv and re.search(r"senior|lead|expert|manager|director|head|ekspert|kierown|c-level|executive", lv) \
            and not re.search(r"junior|mid|regular|specjalist|specialist|asystent|assistant|stazyst|praktykant", lv):
        return False
    return True


def location_ok(locations_text, workplace_text="", remote_flag=None):
    """Zdalnie: cała Polska. Hybrydowo/stacjonarnie: Kraków z okolicami lub Tarnów."""
    loc = norm(locations_text)
    wp = norm(workplace_text)
    both = f"{loc} {wp}"
    fully_remote = remote_flag is True or (REMOTE.search(both) and not HYBRID.search(wp) and not re.search(r"stacjonar|on-?site|office", wp))
    if KRAKOW_AREA.search(loc):
        return True
    if fully_remote:
        # zdalna oferta zagraniczna (bez Polski) -> odrzuć
        if FOREIGN_ONLY.search(loc) and not POLAND.search(loc) and not PL_CITY.search(loc):
            return False
        return True
    return False


def contract_ok(contract_text):
    c = norm(contract_text)
    if not c.strip():
        return True                     # nie podano -> przepuszczamy
    if UOP.search(c):
        return True
    return not NOT_UOP.search(c)


def language_ok(text):
    """Odrzuca, gdy w tytule/wymaganiach jest inny język niż PL/EN (np. 'Project Manager with German')."""
    t = norm(text)
    return not OTHER_LANG.search(t)


def matches(title, locations="", workplace="", contract="", level="", lang_text="", remote_flag=None):
    reasons = []
    if not role_ok(title):
        reasons.append("stanowisko")
    if not level_ok(title, level):
        reasons.append("poziom")
    if not location_ok(locations, workplace, remote_flag):
        reasons.append("lokalizacja")
    if not contract_ok(contract):
        reasons.append("umowa")
    if not language_ok(f"{title} {lang_text}"):
        reasons.append("jezyk")
    return not reasons, reasons
