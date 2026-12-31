"""Whether a sentence about the numbers of a report is true. A small model reads "-12 000" beside the costs and writes that they fell, but it
means that they grew and took that much from the profit. So every "rose" and "fell" is compared with what the amount did."""
import re

from ..summarize.verify import _years, held, pool_of

UP = re.compile(r"pieaug|palielin|\baug|\bkāp(?:a|j)|uzlaboj|lielāk|augstāk|(?<!vis)vairāk|increas|\bgrew|\bgrow|\brose\b|\brais|\brise|went up|higher|more than|improv|stronger|вырос|увелич|\bрост|выше|больше(?! всего)|повыс|улучш", re.I)
DOWN = re.compile(r"samazin|\bkrit|sarūk|saruk|(?<!vis)mazāk|zemāk|pasliktin|decreas|\bfell\b|\bfall|\bdrop|went down|lower|less than|declin|reduc|\bcut\b|weaker|сниз|сниж|уменьш|упал|сократ|сокращ|ниже|меньше(?! всего)|ухудш", re.I)
_CLAUSE = re.compile(r"\s*;\s*|,\s+|\s+[–—-]\s+|\s+(?:and|while|whereas|but|although|though|un|bet|savukārt|kaut|и|а|но|хотя)\s+", re.I)
_DOES = re.compile(r"^(?:rais|lower(?:ed|ing)|reduc|cut\b|samazin(?:a|āja|ājuši)\b|palielin(?:a|āja|ājuši)\b|(?:сниз|увелич|повыс|уменьш)\w*?(?:л|ла|ло|ли|ет|ют)\b)", re.I)          # done by something to something else: "the costs lowered the profit"
_BOTH = re.compile(r"^(?:increas|decreas|improv)\w*\s+(?:the|our|its|net|annual)\b", re.I)                               # the same, when something comes after it
_IT = re.compile(r"(?:\bto|\bit|\bwhich|\bthat|\bkas|\bчто|\bкотор\w+|\bего|\bэто)\s*$", re.I)
_COSTS = r"\bcosts?\b|expens|expenditure|izmaks|izdevum|расход|затрат"
# what people call a line, whatever the report calls it. The special ones come first: the "cost of sales" are no sales
_CALLED = [(k, re.compile(v, re.I)) for k, v in (
    ("cost", r"costs? of (?:the )?(?:goods|sales|production|services|materials)[^,.;]{0,12}?(?:sold)?|goods sold|(?:production|purchase) costs?|pašizmaks\w*|iegādes izmaks\w*|себестоимост\w*"),
    ("selling", r"(?:selling|distribution) (?:costs?|expenses?)|pārdošanas izmaks\w*|(?:коммерческ\w+ расход|расход\w* на продаж)\w*"),
    ("admin", r"admin\w* (?:costs?|expenses?)|administrācijas izmaks\w*|административн\w+ (?:расход|затрат)\w*"),
    ("interest", r"interest(?: costs?| expenses?| payments?)?|procentu (?:maksāj|izmaks)\w*|процентн?\w* (?:расход|платеж)\w*"),
    ("tax", r"(?:income |corporate )?tax(?:es)?\b|ienākuma nodok\w*|налог\w* на прибыль"),
    ("grossm", r"gross (?:profit )?margin|bruto (?:peļņas )?rentabil\w*|валов\w+ рентабельност\w*"), ("netm", r"net (?:profit )?margin|neto rentabil\w*|чист\w+ рентабельност\w*"),
    ("gross", r"gross profit|bruto peļņ\w*|валов\w+ прибыл\w*"), ("equityr", r"equity ratio|pašu kapitāla īpatsvar\w*|дол\w+ собственного капитала"), ("equity", r"\bequity\b|pašu kapitāl\w*|собственн\w+ капитал\w*"),
    ("short", r"(?:short.term|current) liabilities|īstermiņa (?:saistīb|parād|kreditor)\w*|краткосрочн\w+ обязательств\w*"), ("current", r"current assets|apgrozām\w+ līdzek\w*|оборотн\w+ (?:средств|актив)\w*"),
    ("assets", r"balance sheet total|total assets|bilances kopsumm\w*|aktīvu kopsumm\w*|итог\w* баланса"), ("debtors", r"(?:trade )?(?:debtors|receivables)|pircēju (?:un pasūtītāju )?parād\w*|debitor\w*|долг\w* покупател\w*"),
    ("loans", r"\bloans?\b|borrowings?|aizņēmum\w*|займ\w*|кредит\w*"), ("cash", r"\bcash\b(?! flow)|naudas (?:atlikum|līdzek)\w*|\bnauda\b|остат\w+ денег|денежн\w+ средств\w*"), ("liquid", r"liquidity|likviditāt\w*|ликвидност\w*"),
    ("costs", _COSTS + r"\w*"), ("sales", r"revenues?|\bsales\b|turnover|neto apgrozījum\w*|apgrozījum\w*|ieņēmum\w*|выручк\w*|оборот(?!н)\w*|продаж\w*"),
    ("net", r"(?:net |annual |final )?(?:profit|result|earnings)\b|peļņ\w*|rezultāt\w*|прибыл\w*|результат\w*"),
)]
_COST = re.compile(_COSTS + r"|nodok|maksājum|nolietoj|\btax\b|depreciation|себестоим|налог|aufwand|steuer", re.I)


def _stem(text: str) -> str:
    return re.sub(r"\W+$", "", text.lower())[:max(6, len(text) - 3)]


class Truth:
    """What rose and what fell. facts and bridge as in explain.py."""

    def __init__(self, facts: list, bridge: list):
        way = lambda x: None if x["now"] < 0 <= x["before"] or x["before"] < 0 <= x["now"] else (abs(x["now"]) > abs(x["before"])) - (abs(x["now"]) < abs(x["before"]))
        self.ways, by = [], {}
        for x in facts:
            w = way(x) if x["now"] >= 0 <= x["before"] else None
            by.setdefault(x.get("key"), w)
            self.ways += [(re.compile(rf"(?<!\w){re.escape(_stem(name))}\w*"), w, x.get("key")) for name in {x.get("row", ""), x["name"]} if len(name) > 3]
        costs = [x for x in bridge if _COST.search(x["name"]) or (x["now"] < 0 or x["before"] < 0)]
        for x in bridge:
            self.ways.append((re.compile(rf"(?<!\w){re.escape(_stem(x['name']))}\w*"), way(x), "line"))
        for key, find in _CALLED[:5]:
            some = [x for x in bridge if find.search(x["name"])]
            by[key] = way(some[0]) if len(some) == 1 else None
        if costs:
            total = sum(abs(x["now"]) - abs(x["before"]) for x in costs)
            by["costs"] = (total > 0) - (total < 0)
        self.ways.sort(key=lambda x: -len(x[0].pattern))
        self.ways += [(find, by.get(key), key) for key, find in _CALLED]

    def of(self, clause: str) -> tuple:
        """(how many statements of the clause are right, how many are wrong)"""
        low, about = clause.lower().replace("\u00a0", " "), []
        whole = low
        for find, way, key in self.ways:
            for m in list(find.finditer(low)):
                low = low[:m.start()] + "\x00" * len(m[0]) + low[m.end():]                # said, "sales" in "cost of sales" does not count again
                about.append((m.start(), m.end(), way, key))
        right = wrong = 0
        for find, sign in ((UP, 1), (DOWN, -1)):
            for m in find.finditer(low):
                a, b = m.start(), m.end()
                rest, does = whole[a:], bool(_DOES.match(whole[a:]))
                after = [x for x in about if x[0] >= b]
                if does and (_IT.search(whole[:a]) or re.match(r"\w*\s+(?:it|this|that|to|его|это)\b", whole[b:]) or any(x[3] == "net" for x in about)) or _BOTH.match(rest) and any(x[3] == "net" for x in after):
                    continue
                near = min(about, key=lambda x: a - x[1] if x[1] <= a else x[0] - b, default=None)
                if near and near[2] is not None:
                    right, wrong = right + (near[2] == sign), wrong + (near[2] != sign)
        return right, wrong

    def check(self, sentence: str) -> tuple:
        right = wrong = 0
        for c in _CLAUSE.split(sentence):
            if c:
                r, w = self.of(c)
                right, wrong = right + r, wrong + w
        return right, wrong


def sentences(text: str) -> list:
    """A full stop with a small letter after it ends nothing: "peļņa 2025. gadā", "on the 3. floor"."""
    out = []
    for s in filter(None, re.split(r"(?<=[.!?])\s+(?=[^\W\d_])", " ".join(text.split()))):
        if out and s[0].islower():
            out[-1] += " " + s
        else:
            out.append(s)
    return out


def sober(text: str, known: str, facts: list, bridge: list, strict=False) -> list:
    """The sentences that only say what is known: their numbers are there, and nothing rose that fell. strict: without the ones that say nothing."""
    pool, truth, out = pool_of(known) | _years(known), Truth(facts, bridge), []
    for s in sentences(text):
        numbers = [x for x in (x.strip(" .,") for x in re.findall(r"\d[\d \u00a0\u202f.,]*", s)) if x]
        right, wrong = truth.check(s)
        if wrong or not all(held(x, pool) for x in numbers) or strict and not right and not numbers:
            continue
        out.append(s)
    return out
