"""What a report says itself about the business, its risks and its plans. It stands under a heading of that name, or in a sentence that is easy to
know. No model takes part, so nothing is overlooked and nothing is made up."""
import re

from .base import line
from .dates import _sentences

_REPORT = re.compile(r"^(?:[IVX\d]+\.\s*)?(?:vadības ziņojums|management report|directors.? report|отч[её]т руководства)\b", re.I)
_HEADS = {k: re.compile(v, re.I) for k, v in {
    "about": r"(?:uzņēmuma|sabiedrības) (?:pamat)?darbīb\w*(?: veid\w*)?$|^(?:pamat)?darbības veid|principal activit|about (?:the company|us)|nature of (?:the )?business|(?:деятельность|о) компании",
    "events": r"notikum\w* (?:pēc|gada laikā)|events (?:after|since)|subsequent events|after the (?:balance sheet|reporting) date|событи\w+ после",
    "future": r"nākotnes (?:perspektīv|izredz|plān)|turpmāk\w* (?:sabiedrības |uzņēmuma )?attīstīb|future (?:development|prospects|plans)|^outlook|prospects|перспектив|дальнейше\w+ развити",
    "profit": r"peļņas (?:izliet|sadal)|(?:use|appropriation|distribution) of (?:the )?profit|dividend|(?:распределени|использовани)\w+ прибыл",
    "risks": r"\brisk|риск"}.items()}
_SAYS = {k: re.compile(v, re.I) for k, v in {
    "about": r"pamatdarbīb|nodarbojas ar|galven\w+ darbības veid|principal activit|main (?:business|activit)|(?:the )?company (?:rents|sells|makes|produces|offers|provides|imports)|\w+ (?:ltd|llc)\.? (?:rents|sells|makes|produces|offers|provides|imports)|основн\w+ вид\w* деятельност|занимается",
    "events": r"(?:pēc|kopš) (?:pārskata|bilances|gada)|(?:gada noslēgum|gada pēdēj)\w*[^.]*notikum|notikum\w*[^.]*(?:gada noslēgum|gada pēdēj)|(?:after|since) the (?:end of the|balance|reporting)|после (?:окончания|конца|отч[её]тн|даты)",
    "future": r"\bplāno|\bparedz|\bnākotnē|\bturpinās|\bplans? to\b|\bexpects?\b|\bintends?\b|\bwill\b|планиру|ожида|намер|\bбудет\b",
    "profit": r"peļņ\w*[^.]*(?:atstāt|izliet|sadal|izmaks|dividend|ieguld)|(?:atstāt|sadalīt|izmaksāt)[^.]*peļņ|dividend|(?:proposes?|retain|distribut)[^.]*profit|profit[^.]*(?:retain|distribut|paid out)|прибыл[^.]*(?:оставить|распредел|выплат|направ)",
    "risks": r"\brisk|nenoteiktīb|uncertaint|риск|неопредел[её]нн"}.items()}
_WHY = re.compile(r"\w+(?:nāja|ināja) (?:uzņēmuma |sabiedrības )?(?:izmaks|apgroz|peļņ|ieņēm)|(?:izmaks|apgroz|peļņ|ieņēm|pārdošan)\w*[^.]*(?:\bdēļ\b|pateicoties|sakarā ar|, jo\b|ietekmēja)|(?:\bdēļ\b|pateicoties|sakarā ar|ietekmēja)[^.]*(?:izmaks|apgroz|peļņ|ieņēm|pārdošan)"
                  r"|(?:costs?|sales|turnover|revenue|profit|expenses|demand)\b[^.]*(?:because|due to|thanks to|as a result|driven by)|(?:because|due to|thanks to|driven by)[^.]*(?:costs?|sales|turnover|revenue|profit|expenses|demand)\b"
                  r"|(?:расход|затрат|выручк|прибыл|продаж)\w*[^.]*(?:из-за|благодаря|в связи с|так как|потому что|вследствие)|(?:из-за|благодаря|в связи с|вследствие)[^.]*(?:расход|затрат|выручк|прибыл|продаж)", re.I)
_POLICY = re.compile(r"uzskait|novērtē|atzīst|aplēs|vērtības samazin|nolietojum|tiek (?:atzīt|aprēķin|iekļaut)|(?:is|are) (?:recogni[sz]ed|measured|valued)|признаются|учитыва|оценива", re.I)
_ALONE = ("about", "profit")                                                    # so clear that no heading is needed
_MOST = {"about": 3, "events": 2, "future": 4, "profit": 2, "risks": 4}
_NONE = re.compile(r"_{3,}|\.{5,}|[☐□]")


def own_words(doc) -> dict:
    """{part: [sentences]} of the parts the report writes about, and under "why" what it gives as a reason for a change"""
    parts, inside, head = [], False, ""                                         # (in the management report, heading, sentences)
    for b in doc.blocks:
        if b.kind == "heading":
            inside, head = inside or bool(_REPORT.search(b.text)), line(b.text, 200)
            parts.append((inside, head, []))
        elif b.text and not _NONE.search(b.text) and not b.text.isupper():
            if not parts:
                parts.append((False, "", []))
            parts[-1][2].extend(s for s in _sentences(b.text) if len(s.split()) > 3)
    out = {}
    for k, find in _HEADS.items():
        best = []
        for within, name, said in sorted(parts, key=lambda p: not p[0]):        # what stands in the management report comes first
            if not said or not (find.search(name) or k == "about" and _REPORT.search(name)):
                continue
            some = [s for s in said if _SAYS[k].search(s)] or (said if k in ("events", "risks", "profit") else [])
            if some:
                best = some
                break
        if not best and k in _ALONE:
            best = [s for _, _, said in sorted(parts, key=lambda p: not p[0]) for s in said if _SAYS[k].search(s)][:1]
        if best and k == "about":                                               # the sentences right after it belong to it
            said = next(said for _, _, said in parts if best[0] in said)
            best = [s for s in said[said.index(best[0]):][:_MOST[k]] if s in best or re.search(r"\bir\b|\bis\b|\bare\b|—", s)]
        if best:
            out[k] = list(dict.fromkeys(best))[:_MOST[k]]
    if why := [s for within, _, said in sorted(parts, key=lambda p: not p[0]) for s in said if len(s) < 600 and _WHY.search(s) and not _POLICY.search(s)]:
        out["why"] = list(dict.fromkeys(why))[:3]
    return out
