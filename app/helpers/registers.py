"""Public registers: VAT numbers in VIES of the European Commission, and Latvian companies in the open data of the Register of Enterprises and of VID.
Only the number itself is sent. What a register does not answer stays unknown, it never counts as wrong.

python -m app.helpers.registers asks every one of them once and says what it answers."""
import datetime
import json
import logging
import re
import time
from urllib.parse import urlencode

from ..calc import rates

log = logging.getLogger("klade.registers")
VIES = "https://ec.europa.eu/taxation_customs/vies/rest-api/ms/{}/vat/{}"
DATA = "https://data.gov.lv/dati/api/3/action/datastore_search?"
COMPANIES, INSOLVENCY, STOPPED = "25e80bf3-f107-4ab4-89ef-251b5b9374e9", "8065ad80-1a4d-4afb-b1d1-d93b9a62b1cc", "074fe277-64a8-47ea-a9f6-12aee57c8964"
PATIENT = 25                                    # seconds: VIES asks the tax office of that country first, and some of them are slow
BUSY = ("MS_MAX_CONCURRENT_REQ", "GLOBAL_MAX_CONCURRENT_REQ", "MS_MAX_CONCURRENT_REQ_TIME", "GLOBAL_MAX_CONCURRENT_REQ_TIME", "SERVICE_UNAVAILABLE", "TIMEOUT")
VAT = {"AT": r"U\d{8}", "BE": r"[01]\d{9}", "BG": r"\d{9,10}", "CY": r"\d{8}[A-Z]", "CZ": r"\d{8,10}", "DE": r"\d{9}", "DK": r"\d{8}", "EE": r"\d{9}", "EL": r"\d{9}", "ES": r"[A-Z0-9]\d{7}[A-Z0-9]", "FI": r"\d{8}", "FR": r"[A-Z0-9]{2}\d{9}", "HR": r"\d{11}", "HU": r"\d{8}",
       "IE": r"\d[A-Z0-9+*]\d{5}[A-Z]{1,2}", "IT": r"\d{11}", "LT": r"(?:\d{12}|\d{9})", "LU": r"\d{8}", "LV": r"\d{11}", "MT": r"\d{8}", "NL": r"[A-Z0-9]{9}B[A-Z0-9]{2}", "PL": r"\d{10}", "PT": r"\d{9}", "RO": r"\d{2,10}", "SE": r"\d{12}", "SI": r"\d{8}", "SK": r"\d{10}", "XI": r"\d{9}(?:\d{3})?"}


def online() -> bool:
    return rates.online()


def vies(vat: str) -> dict:
    """{"valid": True | False | None, "name", "address", "why"}"""
    for again in (True, False):
        try:
            d = json.loads(rates.ask(VIES.format(vat[:2], vat[2:]), headers={"Accept": "application/json"}, wait=PATIENT))
        except Exception as e:  # noqa: BLE001 - down, blocked or something new: it is not known then
            log.info("VIES: %r", e)
            return {"valid": None, "name": "", "address": "", "why": "offline"}
        d = d if isinstance(d, dict) else {}
        said = next((x.get("error") for x in d.get("errorWrappers") or [] if isinstance(x, dict)), None) or d.get("userError") or ""
        if said in BUSY and again:
            time.sleep(1.5)
            continue
        break
    valid = d.get("isValid", d.get("valid"))
    if not isinstance(valid, bool) or said not in ("", "VALID", "INVALID"):
        return {"valid": None, "name": "", "address": "", "why": "busy" if said in BUSY or said == "MS_UNAVAILABLE" else "refused"}
    text = lambda k: " ".join(re.sub(r"^-+$", "", str(d.get(k) or "").strip()).split())
    return {"valid": valid, "name": text("name"), "address": text("address"), "why": ""}


def _rows(resource: str, field: str, code: str) -> list:
    d = json.loads(rates.ask(DATA + urlencode({"resource_id": resource, "filters": json.dumps({field: code}), "limit": 50})))
    if d.get("success") is not True:
        raise ValueError("no answer")
    return [r for r in d["result"]["records"] if re.sub(r"\.0+$", "", str(r.get(field))) == code]        # never the company of somebody else


def _date(text) -> str:
    m = re.match(r"(\d{4}-\d\d-\d\d)|(\d\d)\.(\d\d)\.(\d{4})", str(text or ""))
    return "" if not m else m[1] or f"{m[4]}-{m[3]}-{m[2]}"


def company(code: str) -> dict:
    """{"known": True | False | None, "name", "address", "ended": day, "insolvent": day, "stopped": day, "gaps": [what did not answer]}"""
    out = {"known": None, "name": "", "address": "", "ended": "", "insolvent": "", "stopped": "", "gaps": []}
    today = rates.today().isoformat()
    try:
        some = _rows(COMPANIES, "regcode", code)
        out["known"] = bool(some)
        if some:
            r = some[0]
            out |= {"name": " ".join(str(r.get("name") or "").split()), "address": " ".join(str(r.get("address") or "").split()), "ended": _date(r.get("terminated")) or ("?" if str(r.get("closed") or "").strip() else "")}
    except Exception as e:  # noqa: BLE001
        log.info("company register: %r", e)
        out["gaps"].append("company")
        return out
    if not some or out["ended"]:
        return out
    try:
        out["insolvent"] = max((_date(r.get("proceeding_started_on")) or "?" for r in _rows(INSOLVENCY, "debtor_registration_number", code) if not r.get("proceeding_ended_on")), default="")
    except Exception as e:  # noqa: BLE001
        log.info("insolvency register: %r", e)
        out["gaps"].append("insolvency")
    try:
        for r in _rows(STOPPED, "Registracijas_kods", code):
            first, last = _date(r.get("Aizliegts_veikt_darijumus_no")), _date(r.get("Aizliegts_veikt_darijumus_lidz"))
            if first and first <= today and (not last or last >= today) and not str(r.get("Lemuma_par_atjaunosanu_datums") or "").strip():
                out["stopped"] = max(out["stopped"], first)
    except Exception as e:  # noqa: BLE001
        log.info("VID, stopped companies: %r", e)
        out["gaps"].append("stopped")
    return out


def look() -> int:
    bad = 0
    own = "40003032949"                                         # the state's power company, it will still be there next year
    for name, ask, good in (("VIES, a valid number", lambda: vies("LV" + own), lambda d: d["valid"] is not False), ("VIES, a company in Ireland", lambda: vies("IE6388047V"), lambda d: d["valid"] is not False),
                            ("VIES, an invalid one", lambda: vies("LV40003032940"), lambda d: d["valid"] is not True),
                            ("companies", lambda: company(own), lambda d: d["known"] and d["name"] and not d["ended"] and not d["gaps"]), ("a company that is gone", lambda: company("41202013815"), lambda d: d["known"] and d["ended"] == "2014-04-10"), ("nobody", lambda: company("40000000000"), lambda d: d["known"] is False)):
        t = datetime.datetime.now()
        d = ask()
        ok = good(d)
        bad += not ok
        print(f"{'ok  ' if ok else 'LOOK'} {name}: {d} ({(datetime.datetime.now() - t).total_seconds():.1f} s)")
    return bad


if __name__ == "__main__":
    raise SystemExit(look())
