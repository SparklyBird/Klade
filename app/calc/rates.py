"""Rates of the state and of the ECB: what is built in, what the official sources say today, and what the user typed. The numbers a calculation uses
come from here. Only public tables are downloaded, nothing of a document leaves the PC.

A check asks the VAT table of the European Commission, the interest and exchange rates of the ECB, the pages of VID and likumi.lv with the tax rates, and
the table of Klade itself, which is kept up to date on GitHub. There is no service for the tax rates, so a page counts only when its own numbers agree with
each other. Without a connection the built-in table is used, and the window says so."""
import csv
import datetime
import html
import io
import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .. import config
from ..util import UserError, swap

log = logging.getLogger("klade.rates")
BUILT_IN = Path(__file__).with_name("rates.json")
KLADE = "https://raw.githubusercontent.com/SparklyBird/Klade/main/app/calc/rates.json"
ECB = "https://data-api.ecb.europa.eu/service/data"
TEDB = "https://ec.europa.eu/taxation_customs/tedb/ws/"
EXEMPT, WAGE = "https://www.vid.gov.lv/lv/neapliekamais-minimums", "https://likumi.lv/ta/id/278067"
SOCIAL, SOCIAL_MORE = "https://likumi.lv/ta/id/45466", "https://likumi.lv/ta/id/319695"          # the law for everybody, the regulation for pensioners
BANK = "https://www.bank.lv/vk/ecb.xml"
WAIT = 6                                            # seconds for one answer
AGAIN = 3600                                        # and until a source that was down is asked again
today = datetime.date.today


def online() -> bool:
    return os.getenv("KLADE_RATES", "on") != "off"


def ask(url: str, body: Optional[str] = None, headers: Optional[dict] = None, wait: float = WAIT) -> str:
    import httpx
    with httpx.Client(timeout=wait, follow_redirects=True, headers={"User-Agent": "Klade", **(headers or {})}) as web:
        r = web.post(url, content=body.encode()) if body else web.get(url)
        r.raise_for_status()
        return r.text


# ── what the sources say: {key: [[first day, value], ...]} ───────────────────────────────────────
def _words(page: str) -> str:
    """The text of a page, with single spaces"""
    page = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).replace("\u00a0", " ").split())


def _amount(text: str) -> float:
    return float(text.replace(" ", "").replace(",", "."))


def from_klade(day: datetime.date) -> dict:
    data = json.loads(ask(KLADE))
    return {"stand": data["stand"], "rates": {k: v["values"] for k, v in data["rates"].items()}}


def from_ecb(day: datetime.date) -> dict:
    rows = list(csv.DictReader(io.StringIO(ask(f"{ECB}/FM/B.U2.EUR.4F.KR.MRR_FR.LEV?format=csvdata"))))
    out = []
    for at, value in sorted((r["TIME_PERIOD"], float(r["OBS_VALUE"])) for r in rows if r.get("OBS_VALUE")):
        if at >= "2016-03-16" and (not out or out[-1][1] != value):
            out.append([at, value])
    if len(out) < 3 or not all(-1 <= v <= 20 for _, v in out):
        raise ValueError("no interest rates")
    return {"ecb": out}


def from_vat(day: datetime.date) -> dict:
    ns, types = "urn:ec.europa.eu:taxud:tedb:services:v1:IVatRetrievalService", "urn:ec.europa.eu:taxud:tedb:services:v1:IVatRetrievalService:types"
    body = (f'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:v="{ns}" xmlns:t="{types}"><soapenv:Header/><soapenv:Body><v:retrieveVatRatesReqMsg>'
            f"<t:memberStates><t:isoCode>LV</t:isoCode></t:memberStates><t:situationOn>{day.isoformat()}</t:situationOn></v:retrieveVatRatesReqMsg></soapenv:Body></soapenv:Envelope>")
    page = ask(TEDB, body, {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": "urn:ec.europa.eu:taxud:tedb:services:v1:VatRetrievalService/RetrieveVatRates"})
    found = {"STANDARD": set(), "REDUCED": set()}
    for part in re.findall(r"<(?:\w+:)?vatRateResults\b.*?</(?:\w+:)?vatRateResults>", page, re.S):
        kind = re.search(r"<(?:\w+:)?type>\s*(STANDARD|REDUCED)\s*<", part)
        value = re.search(r"<(?:\w+:)?rate>.*?<(?:\w+:)?value>\s*([\d.]+)\s*<", part, re.S)
        if kind and value:
            found[kind[1]].add(float(value[1]))
    normal = found["STANDARD"]
    if len(normal) != 1 or not 15 <= min(normal) <= 30:
        raise ValueError("no VAT rates")
    low = sorted((v for v in found["REDUCED"] if 0 < v < min(normal)), reverse=True)
    return {"vat": [[day.isoformat(), min(normal)]], **({"vat_low": [[day.isoformat(), low[0]]], "vat_lowest": [[day.isoformat(), low[-1]]]} if len(low) == 2 else {})}


def from_exempt(day: datetime.date) -> dict:
    """"2026. gadā neapliekamais minimums ir 550 eiro mēnesī (6600 eiro gadā)": the month has to be a twelfth of the year"""
    out = {}
    for year, month, whole in re.findall(r"(20\d\d)\. ?gadā[^.()]{0,90}?(\d{3,4}(?:,\d\d)?) ?(?:eiro|euro|EUR) mēnesī \((\d[\d ]{3,6}(?:,\d\d)?) ?(?:eiro|euro|EUR) gadā", _words(ask(EXEMPT))):
        if abs(_amount(month) * 12 - _amount(whole)) < 0.01 and 300 <= _amount(month) <= 3000:
            out[f"{year}-01-01"] = _amount(month)
    if not out:
        raise ValueError("no exempt minimum")
    return {"exempt": [list(x) for x in sorted(out.items())]}


def _pair(page: str, text: str, tails: tuple, day: datetime.date) -> dict:
    """The part of the employer and of the employee, where both together give the whole. Of several the pair that is nearest to the one known so far."""
    pairs = {(_amount(a), _amount(b)) for whole, a, b in re.findall(text, page) if abs(_amount(whole) - _amount(a) - _amount(b)) < 0.005}
    known, out = built_in()["rates"], {}
    for tail in tails:
        firm, person = (value(known[k]["values"], day.isoformat()) for k in (f"social_firm{tail}", f"social{tail}"))
        near = min(pairs, key=lambda p: abs(p[0] - firm) + abs(p[1] - person), default=None)
        if not near or abs(near[0] - firm) + abs(near[1] - person) > 0.6:
            raise ValueError("no contributions")
        out |= {f"social_firm{tail}": [[day.isoformat(), near[0]]], f"social{tail}": [[day.isoformat(), near[1]]]}
    return out


def from_social(day: datetime.date) -> dict:
    """"34,09 procenti, no kuriem 23,59 procentus maksā darba devējs un 10,50 procentus \u2014 darba ņēmējs\""""
    return _pair(_words(ask(SOCIAL)), r"(\d\d,\d\d) procent\w*, no kuriem (\d\d?,\d\d) procent\w* maksā darba devējs,? (?:un|bet) (\d\d?,\d\d) procent\w* ?[—–-]? ?darba ņēmējs", ("",), day)


def from_social_more(day: datetime.date) -> dict:
    """"ir 30,02 % no obligāto iemaksu objekta. Obligāto iemaksu likmes sadalījums starp darba devēju un darba ņēmēju ir attiecīgi 20,77 % un 9,25 %\""""
    return _pair(_words(ask(SOCIAL_MORE)), r"(\d\d,\d\d) ?% no obligāto iemaksu objekta\. Obligāto iemaksu likmes sadalījums starp darba devēju un darba ņēmēju ir attiecīgi (\d\d?,\d\d) ?% un (\d\d?,\d\d) ?%", ("_pension", "_service"), day)


def from_wage(day: datetime.date) -> dict:
    m = re.search(r"[Mm]inimālā mēneša darba alga normālā darba laika ietvaros ir (\d{3,4}) ?(?:euro|eiro|EUR)", _words(ask(WAGE)))
    if not m or not 500 <= int(m[1]) <= 3000:
        raise ValueError("no minimum wage")
    return {"wage": [[day.isoformat(), float(m[1])]]}


SOURCES = {"ecb": (from_ecb, ("ecb",)), "vat": (from_vat, ("vat", "vat_low", "vat_lowest")), "exempt": (from_exempt, ("exempt",)), "wage": (from_wage, ("wage",)),
           "social": (from_social, ("social", "social_firm")), "pension": (from_social_more, ("social_pension", "social_firm_pension", "social_service", "social_firm_service"))}


# ── the table ────────────────────────────────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def built_in() -> dict:
    return json.loads(BUILT_IN.read_text("utf-8"))


def _file() -> Path:
    return config.HOME / "rates.json"


def _kept() -> dict:
    """{"at": when it was checked, "found": {source: {"at", "rates"}}, "own": {key: {"value", "from"}}, "money": {currency: {"from", "to", "values"}}}"""
    try:
        data = json.loads(_file().read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(data: dict):
    try:
        config.HOME.mkdir(parents=True, exist_ok=True)
        new = _file().with_suffix(".new")
        new.write_text(json.dumps(data), "utf-8")
        swap(new, _file())
    except OSError:
        log.warning("the rates could not be saved")


def value(values: list, day: str) -> Optional[float]:
    """The value that counts on a day, or None when it is too early for all of them"""
    return next((v for at, v in reversed(values) if at <= day), None)


def _merged(values: list, more: list) -> list:
    """What a source says today counts from that day on. When it says the same, nothing changes."""
    out = [list(x) for x in values]
    for at, v in more:
        if value(out, at) != v:
            out = sorted([x for x in out if x[0] != at] + [[at, v]])
    return out


def table(kept: Optional[dict] = None) -> dict:
    """{key: [[first day, value], ...]}"""
    base, kept = built_in(), _kept() if kept is None else kept
    out = {k: v["values"] for k, v in base["rates"].items()}
    found = kept.get("found", {})
    if (newer := found.get("klade", {})).get("stand", "") > base["stand"]:
        out |= {k: v for k, v in newer["rates"].items() if k in out}
    for name in SOURCES:
        for k, more in found.get(name, {}).get("rates", {}).items():
            if k in out:
                out[k] = more if name == "ecb" and more[-1][0] >= out[k][-1][0] else _merged(out[k], more)
    return out


@lru_cache(maxsize=1)
def _pool() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(8, "rates")


def check(force: bool = False, day: Optional[datetime.date] = None) -> dict:
    """Asks all sources, at most once a day. {"at", "failed": [sources]}"""
    kept, now = _kept(), today()
    if not online():
        return {"at": kept.get("at", ""), "failed": [*SOURCES]}
    if not force and (kept.get("at") == now.isoformat() and not kept.get("failed") or 0 <= time.time() - kept.get("tried", 0) < AGAIN):
        return {"at": kept.get("at", ""), "failed": kept.get("failed", [])}
    until = time.monotonic() + 1.5 * WAIT                       # nobody waits longer than that for a page that does not come
    jobs = {name: _pool().submit(fetch, now) for name, (fetch, _) in SOURCES.items()} | {"klade": _pool().submit(from_klade, now)}
    found, failed = dict(kept.get("found", {})), []
    for name, job in jobs.items():
        try:
            got = job.result(timeout=max(0.1, until - time.monotonic()))
            found[name] = {"at": now.isoformat(), **(got if name == "klade" else {"rates": got})}
        except Exception as e:  # noqa: BLE001 - no connection, a changed page, a service that is down: the table goes on
            log.info("rates from %s: %s", name, type(e).__name__)
            failed.append(name)
    kept = {**_kept(), "found": found, "failed": [n for n in failed if n != "klade"], "tried": time.time()}
    if len(failed) < len(jobs):
        kept["at"] = now.isoformat()
    _keep(kept)
    return {"at": kept.get("at", ""), "failed": kept["failed"]}


def about(keys: list, day: str, own: Optional[dict] = None) -> list:
    """For the window and the sheet: [{"key", "value", "unit", "from", "source", "how": "own" | "checked" | "built in", "at"}]"""
    base, kept, own = built_in(), _kept(), own or {}
    now, out = table(kept), []
    for k in keys:
        meta, usual = base["rates"][k], value(now[k], day)
        since = next((at for at, _ in reversed(now[k]) if at <= day), "")
        name = next((n for n, (_, ks) in SOURCES.items() if k in ks), "")
        seen = kept.get("found", {}).get(name, {}) if name else {}
        fits = k in seen.get("rates", {}) and value(seen["rates"][k], max(day, seen["rates"][k][0][0])) == usual
        out.append({"key": k, "value": own.get(k, usual), "unit": meta["unit"], "from": since, "source": meta["source"], "usual": usual,
                    "how": "own" if k in own else "checked" if fits else "built in", "at": seen["at"] if fits else max(base["stand"], kept.get("found", {}).get("klade", {}).get("stand", ""))})
    return out


def at(key: str, day: str) -> float:
    got = value(table()[key], day)
    if got is None:
        raise UserError(f"Klade knows these rates only from {table()[key][0][0][:4]} on. Choose a later month, or enter the rate yourself.")
    return got


# ── exchange rates ───────────────────────────────────────────────────────────────────────────────
def _before(values: dict, day: str) -> Optional[float]:
    """The rate that is in force when a day begins: the last one the ECB published before it"""
    last = max((d for d in values if d < day), default="")
    return values[last] if last and (datetime.date.fromisoformat(day) - datetime.date.fromisoformat(last)).days <= 10 else None


def money(wanted: set) -> dict:
    """{(currency, day)} -> {(currency, day): units for one euro}. What cannot be found is missing."""
    kept, out, news = _kept(), {}, False
    known, now = kept.get("money", {}), today().isoformat()
    for cur in sorted({c for c, _ in wanted}):
        days = sorted(d for c, d in wanted if c == cur)
        if cur == "EUR":
            out |= {(cur, d): 1.0 for d in days}
            continue
        have = known.get(cur, {"from": "9", "to": "", "values": {}})
        if online() and (days[0] < have["from"] or min(days[-1], now) > have["to"]):
            start = (datetime.date.fromisoformat(min(days[0], have["from"] if have["to"] else days[0])) - datetime.timedelta(days=12)).isoformat()
            end = min(max(days[-1], have["to"]), now)
            try:
                got = {r["TIME_PERIOD"]: float(r["OBS_VALUE"]) for r in csv.DictReader(io.StringIO(ask(f"{ECB}/EXR/D.{cur}.EUR.SP00.A?startPeriod={start}&endPeriod={end}&format=csvdata"))) if r.get("OBS_VALUE")}
            except Exception as e:  # noqa: BLE001
                log.info("exchange rate of %s: %s", cur, type(e).__name__)
                got = _from_bank(cur, days)
            if got:
                have = {"from": min(days[0], have["from"]), "to": max(end if max(got) >= end or end < now else max(got), have["to"]), "values": {**have["values"], **got}}
                known, news = {**known, cur: have}, True
        out |= {(cur, d): v for d in days if (v := _before(have["values"], d)) is not None}
    if news:
        _keep({**_kept(), "money": known})
    return out


def _from_bank(cur: str, days: list) -> dict:
    """The same from Latvijas Banka, which has a table for every day with the rate the ECB published on it. Asked is for the days before."""
    out, asked = {}, set()
    for d in list(dict.fromkeys(days))[:40]:
        for back in range(1, 6):                                # over a weekend or a holiday
            day = datetime.date.fromisoformat(d) - datetime.timedelta(days=back)
            if day.isoformat() in out:
                break
            if day in asked or day.weekday() > 4:
                continue
            asked.add(day)
            try:
                page = ask(f"{BANK}?date={day:%Y%m%d}")
            except Exception:  # noqa: BLE001
                return out
            told = re.search(r"<Date>\s*(\d{4})-?(\d\d)-?(\d\d)\s*</Date>", page)
            m = re.search(rf"<Currency>\s*<ID>{re.escape(cur)}</ID>\s*(?:<Units>\d+</Units>\s*)?<Rate>([\d.]+)</Rate>", page)
            if m and told and "-".join(told.groups()) <= day.isoformat():
                out["-".join(told.groups())] = float(m[1])
                break
    return out


# ── days off ─────────────────────────────────────────────────────────────────────────────────────
def holidays(year: int) -> list:
    """The public holidays of Latvia. When 4 May or 18 November fall on a weekend, the next working day is free."""
    a, b, c = year % 19, year // 100, year % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    m = (a + 11 * d + 22 * e) // 451
    easter = datetime.date(year, (d + e - 7 * m + 114) // 31, (d + e - 7 * m + 114) % 31 + 1)
    day, one = datetime.date, datetime.timedelta(days=1)
    may = day(year, 5, 1)
    out = {day(year, 1, 1), easter - 2 * one, easter, easter + one, may, day(year, 5, 4), may + ((6 - may.weekday()) % 7 + 7) * one, easter + 49 * one, day(year, 6, 23), day(year, 6, 24), day(year, 11, 18),
           day(year, 12, 24), day(year, 12, 25), day(year, 12, 26), day(year, 12, 31)}
    for free in (day(year, 5, 4), day(year, 11, 18)):
        if free.weekday() > 4:
            out.add(free + (7 - free.weekday()) * one)
    return sorted(out)


def look() -> int:
    """python -m app.calc.rates: asks every source once and says what it answers. Nothing is kept."""
    bad, day = 0, today()
    for name, (fetch, keys) in SOURCES.items():
        try:
            got = fetch(day)
            for k in keys:
                usual = [value(built_in()["rates"][k]["values"], at) for at, _ in got.get(k, [])]
                told = [v for _, v in got.get(k, [])]
                bad += told != usual
                bad += not told
                print(f"{name:8} {k:22} {told[-6:]}{'' if told == usual else f'   Klade has {usual[-6:]}'}")
        except Exception as e:  # noqa: BLE001
            bad += 1
            print(f"{name:8} {type(e).__name__}: {str(e)[:200]}")
    try:
        end = day.isoformat()
        got = {r["TIME_PERIOD"]: r["OBS_VALUE"] for r in csv.DictReader(io.StringIO(ask(f"{ECB}/EXR/D.USD.EUR.SP00.A?startPeriod={day - datetime.timedelta(days=9)}&endPeriod={end}&format=csvdata")))}
        print("USD, ECB", got)
        bank = _from_bank("USD", [end])
        print("USD, Latvijas Banka", bank)
        bad += any(float(got.get(d, v)) != v for d, v in bank.items())
        bad += not got
    except Exception as e:  # noqa: BLE001
        bad += 1
        print(f"USD      {type(e).__name__}: {str(e)[:200]}")
    return min(bad, 1)


if __name__ == "__main__":
    raise SystemExit(look())
