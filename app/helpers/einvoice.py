"""An invoice as XML: UBL 2.1 in the form of Peppol BIS Billing 3.0, which follows the European standard EN 16931. Latvia uses the same one.
Klade does not send it anywhere."""
import re
from decimal import Decimal
from pathlib import Path

from lxml import etree

CBC, CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2", "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
ROOT = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
UNITS = {                                       # code of UN/ECE Recommendation 20, and how people write it
    "gab": {"code": "H87", "lv": "gab.", "en": "pcs", "ru": "шт."}, "pak": {"code": "C62", "lv": "pakalp.", "en": "service", "ru": "услуга"}, "st": {"code": "HUR", "lv": "st.", "en": "h", "ru": "ч"},
    "d": {"code": "DAY", "lv": "dienas", "en": "days", "ru": "дни"}, "men": {"code": "MON", "lv": "mēn.", "en": "months", "ru": "мес."}, "kg": {"code": "KGM", "lv": "kg", "en": "kg", "ru": "кг"}, "t": {"code": "TNE", "lv": "t", "en": "t", "ru": "т"},
    "l": {"code": "LTR", "lv": "l", "en": "l", "ru": "л"}, "m": {"code": "MTR", "lv": "m", "en": "m", "ru": "м"}, "m2": {"code": "MTK", "lv": "m²", "en": "m²", "ru": "м²"}, "m3": {"code": "MTQ", "lv": "m³", "en": "m³", "ru": "м³"},
    "km": {"code": "KMT", "lv": "km", "en": "km", "ru": "км"}, "kompl": {"code": "SET", "lv": "kompl.", "en": "sets", "ru": "компл."}, "kwh": {"code": "KWH", "lv": "kWh", "en": "kWh", "ru": "кВт·ч"},
}
REASON = {"AE": "VATEX-EU-AE", "K": "VATEX-EU-IC", "G": "VATEX-EU-G", "O": "VATEX-EU-O"}
# the address in the Peppol network is made from the VAT number
_BY_VAT = {"HU": "9910", "AT": "9914", "BE": "9925", "BG": "9926", "CY": "9928", "CZ": "9929", "DE": "9930", "EE": "9931", "GB": "9932", "EL": "9933", "GR": "9933", "HR": "9934", "IE": "9935", "LI": "9936", "LT": "9937", "LU": "9938", "LV": "9939",
           "MT": "9943", "NL": "9944", "PL": "9945", "PT": "9946", "RO": "9947", "SI": "9949", "SK": "9950", "SM": "9951"}


def address(party: dict) -> tuple:
    """(scheme, number) of the electronic address, or (None, "")"""
    if party["vat"][:2] in _BY_VAT:
        return _BY_VAT[party["vat"][:2]], party["vat"]
    if party["country"] == "LV" and re.fullmatch(r"\d{11}", party["reg"]):
        return "0218", party["reg"]
    return None, ""


def write(state: dict, sums: dict, say: dict, out: Path):
    root = etree.Element(f"{{{ROOT}}}Invoice", nsmap={None: ROOT, "cac": CAC, "cbc": CBC})

    def put(parent, name, text=None, **more):
        """name with a small letter "." in front stands for cac, the others for cbc"""
        e = etree.SubElement(parent, f"{{{CAC}}}{name[1:]}" if name[0] == "." else f"{{{CBC}}}{name}", **more)
        if text is not None:
            e.text = str(text)
        return e
    money = lambda parent, name, value: put(parent, name, f"{value:.2f}", currencyID="EUR")
    seller, buyer, taxed = state["seller"], state["buyer"], bool(state["seller"]["vat"])
    kind_of = lambda rate: "O" if not taxed else "S" if Decimal(rate) else state["why"]
    zero = {kind_of(r["rate"]) for r in state["rows"]} - {"S"}

    put(root, "CustomizationID", "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0")
    put(root, "ProfileID", "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0")
    put(root, "ID", state["number"])
    put(root, "IssueDate", state["date"])
    if state["due"]:
        put(root, "DueDate", state["due"])
    put(root, "InvoiceTypeCode", "386" if state["kind"] == "advance" else "380")
    if state["note"]:
        put(root, "Note", state["note"])
    put(root, "DocumentCurrencyCode", "EUR")
    put(root, "BuyerReference", state["ref"] or "NA")

    for name, p in ((".AccountingSupplierParty", seller), (".AccountingCustomerParty", buyer)):
        party = put(put(root, name), ".Party")
        scheme, code = address(p)
        put(party, "EndpointID", code, schemeID=scheme)
        put(put(party, ".PartyName"), "Name", p["name"])
        where = put(party, ".PostalAddress")
        for tag, key in (("StreetName", "street"), ("CityName", "city"), ("PostalZone", "post")):
            if p[key]:
                put(where, tag, p[key])
        put(put(where, ".Country"), "IdentificationCode", p["country"] or "LV")
        if p["vat"] and "O" not in zero:                        # outside of VAT no VAT number may stand there
            tax = put(party, ".PartyTaxScheme")
            put(tax, "CompanyID", p["vat"])
            put(put(tax, ".TaxScheme"), "ID", "VAT")
        legal = put(party, ".PartyLegalEntity")
        put(legal, "RegistrationName", p["name"])
        if p["reg"]:
            put(legal, "CompanyID", p["reg"], **({"schemeID": "0218"} if p["country"] == "LV" and re.fullmatch(r"\d{11}", p["reg"]) else {}))
        if p["email"] or p["phone"]:
            contact = put(party, ".Contact")
            for tag, key in (("Telephone", "phone"), ("ElectronicMail", "email")):
                if p[key]:
                    put(contact, tag, p[key])

    if state["served"] or "K" in zero:
        there = put(root, ".Delivery")
        put(there, "ActualDeliveryDate", state["served"] or state["date"])
        if "K" in zero:
            put(put(put(put(there, ".DeliveryLocation"), ".Address"), ".Country"), "IdentificationCode", buyer["country"])
    pay = put(root, ".PaymentMeans")
    put(pay, "PaymentMeansCode", "30")
    put(pay, "PaymentID", state["number"])
    account = put(pay, ".PayeeFinancialAccount")
    put(account, "ID", seller["iban"])
    put(account, "Name", seller["name"])
    if seller["bic"]:
        put(put(account, ".FinancialInstitutionBranch"), "ID", seller["bic"])
    if not state["due"]:
        put(put(root, ".PaymentTerms"), "Note", say["total"])

    def category(parent, tag, rate, reason=False):
        kind = kind_of(rate)
        c = put(parent, tag)
        put(c, "ID", kind)
        if kind != "O":
            put(c, "Percent", rate)
        if reason and kind not in ("S", "Z"):
            if kind in REASON:
                put(c, "TaxExemptionReasonCode", REASON[kind])
            put(c, "TaxExemptionReason", state["reason"] or say[kind])
        put(put(c, ".TaxScheme"), "ID", "VAT")
    whole = put(root, ".TaxTotal")
    money(whole, "TaxAmount", sums["vat"])
    for rate, net, vat in sums["rates"]:
        part = put(whole, ".TaxSubtotal")
        money(part, "TaxableAmount", net)
        money(part, "TaxAmount", vat)
        category(part, ".TaxCategory", rate, True)
    ends = put(root, ".LegalMonetaryTotal")
    for tag, value in (("LineExtensionAmount", sums["net"]), ("TaxExclusiveAmount", sums["net"]), ("TaxInclusiveAmount", sums["total"]), ("PayableAmount", sums["total"])):
        money(ends, tag, value)
    rows = [(r, net) for r, net in zip(state["rows"], sums["lines"]) if r["name"]]
    for i, (r, net) in enumerate(rows, 1):
        one = put(root, ".InvoiceLine")
        put(one, "ID", i)
        put(one, "InvoicedQuantity", r["count"], unitCode=UNITS[r["unit"]]["code"])
        money(one, "LineExtensionAmount", net)
        item = put(one, ".Item")
        put(item, "Name", r["name"])
        category(item, ".ClassifiedTaxCategory", r["rate"])
        put(put(one, ".Price"), "PriceAmount", r["price"], currencyID="EUR")
    etree.ElementTree(root).write(str(out), encoding="UTF-8", xml_declaration=True, pretty_print=True)
