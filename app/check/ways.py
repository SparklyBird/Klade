"""Does a sentence say "fell" where the tables show growth? Only plain sentences are compared: one item, one verb, this year against the
last one. "Sales in Germany fell", plans, months and everything else that may speak of something the tables do not show is left alone."""
import re

from ..helpers.sober import _CALLED, _CLAUSE, _stem

_UP = re.compile(r"\b(?:increased|grew|grown|rose|risen|went up|gone up)\b|\bpieau(?:ga|dzis|gusi|guši|gušas)\b|\bpalielinā(?:jās|jies|jusies|jušies|jušās)\b|\b(?:вырос(?:ла|ло|ли)?|возрос(?:ла|ло|ли)?|увеличил(?:ся|ась|ось|ись)|повысил(?:ся|ась|ось|ись))\b", re.I)
_DOWN = re.compile(r"\b(?:decreased|fell|fallen|dropped|declined|went down|gone down|shrank|shrunk)\b|\bsamazinā(?:jās|jies|jusies|jušies|jušās)\b|\b(?:kritās|kritušās|sarucis|sarukusi|sarukušas|sarukuši|saruka)\b|\b(?:снизил(?:ся|ась|ось|ись)|уменьшил(?:ся|ась|ось|ись)|сократил(?:ся|ась|ось|ись)|упал(?:а|о|и)?)\b", re.I)
_UP_NOUN = re.compile(r"\b(?:(?:an? |the )?(?:increase|growth|rise) (?:in|of))\b|\b(?:pieaugum[sua]\w*|palielinājum[sua]\w*)\b|\b(?:рост|увеличение|повышение)\b", re.I)
_DOWN_NOUN = re.compile(r"\b(?:(?:an? |the )?(?:decrease|decline|fall|drop) (?:in|of))\b|\b(?:samazinājum[sua]\w*|kritum[sua]\w*)\b|\b(?:снижение|уменьшение|сокращение|падение)\b", re.I)
_OTHER_WAY = {a: b for x, y in (("increased", "decreased"), ("grew", "fell"), ("rose", "fell"), ("risen", "fallen"), ("grown", "fallen"), ("went up", "went down"), ("gone up", "gone down"), ("pieaugusi", "samazinājusies"), ("pieaudzis", "samazinājies"), ("palielinājās", "samazinājās"),
                                ("palielinājies", "samazinājies"), ("palielinājusies", "samazinājusies"), ("palielinājušies", "samazinājušies"), ("palielinājušās", "samazinājušās"), ("увеличился", "уменьшился"), ("увеличилась", "уменьшилась"), ("увеличилось", "уменьшилось"), ("увеличились", "уменьшились"),
                                ("повысился", "снизился"), ("повысилась", "снизилась"), ("повысилось", "снизилось"), ("повысились", "снизились"), ("выросла", "упала"), ("вырос", "упал"), ("выросло", "упало"), ("выросли", "упали")) for a, b in ((x, y), (y, x))}
_OTHER_WAY.update({"fell": "rose", "declined": "increased", "dropped": "increased", "pieauga": "samazinājās", "saruka": "pieauga", "сократился": "увеличился", "сократилась": "увеличилась", "сократились": "увеличились"})
# what was not, what is only planned, and what is said about a part of the year or against something else than the year before
_MAYBE = re.compile(r"\b(?:not|never|neither|without|plans?|planned|planning|expect\w*|forecast\w*|budget\w*|target\w*|goal|aims?|will|would|could|should|may|might|if|unless|until|instead of|prevent|avoid|risk|faster|slower|less than|more than|inflation|average (?:in|of) the|market|industry|competitors?)\b|n['’]t\b"
                    r"|\bne(?:samaz|palie|pieau|krit|saruk)\w*|\b(?:nav|nevis|bez|plān\w*|paredz\w*|prognoz\w*|sagaid\w*|budžet\w*|mērķ\w*|varētu|ja|lai|risk\w*|straujāk|lēnāk|inflācij\w*|nozar\w*|tirg(?:us|ū)\w*|konkurent\w*)\b"
                    r"|\b(?:не|нет|без|план\w*|ожида\w*|прогноз\w*|бюджет\w*|цел[ьи]\w*|если|чтобы|бы|риск\w*|быстрее|медленнее|инфляц\w*|отрасл\w*|рын\w+|конкурент\w*)\b", re.I)
_PART = re.compile(r"\b(?:quarter\w*|half|month\w*|weeks?|ceturks\w*|pusgad\w*|mēne\w*|nedēļ\w*|квартал\w*|полугоди\w*|месяц\w*|недел\w*|q[1-4]|january|february|march|april|june|july|august|september|october|november|december"
                   r"|janvār\w*|februār\w*|mart[āsa]\w*|aprīl\w*|maij\w*|jūnij\w*|jūlij\w*|august\w*|septembr\w*|oktobr\w*|novembr\w*|decembr\w*|январ\w*|феврал\w*|март\w*|апрел\w*|ма[йея]|июн\w*|июл\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*)\b", re.I)
_DAY = re.compile(r"\b(?:\d{1,2}(?:st|nd|rd|th)?\.?\s+(?:of\s+)?[^\W\d_]{3,}|(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}(?:st|nd|rd|th)?,?)(?=\s+(?:19|20)\d\d)", re.I)
_DAY_LV = re.compile(r"\b((?:19|20)\d\d)\.?\s+gada\s+\d{1,2}\.\s*[^\W\d_]{3,}", re.I)
_AGAINST = re.compile(r",?\s*\(?\b(?:(?:as |when )?compared (?:to|with)|in comparison (?:to|with)|against|from|than in|over|salīdzin(?:ot|ājumā) ar|attiecībā pret|pret|по сравнению с|относительно)\s+((?:the |to |with |that |of |in |a |an |gada |gadu |года |годом |периодом |аналогичн\w+ |прошл\w+ |предыдущ\w+ |last |previous |prior |preceding |financial |reporting |year(?:'s|’s)?|before|earlier|iepriekšēj\w+ |pagāj\w+ |pārskata |attiecīg\w+ |perioda? ?|gadu|gada|gads|годом|году|года|(?:19|20)\d\d\.?\s*)+)\)?,?", re.I)
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_PLAIN = re.compile(r"(?:but|and|while|whereas|although|though|bet|savukārt|kaut|а|но|хотя|the|an?|its|our|this|total|overall|annual|whole|final|company|company['’]s|companys|firm|group|society|of|in|for|during|at|by|to|per|year|years|yearly|financial|reporting|past|last|has|have|had|was|is|been|also|again|slightly|significantly|considerably|substantially|sharply|strongly|steadily|markedly|further|therefore|both|respectively|there|we|recorded|saw|eur|euros?|dollars?|pounds?|usd|gbp|thousand|million|percent|only|even|still|however|unfortunately|almost|nearly|about|approximately|around|as|a|result|end|balance|sheet|date"
                    r"|uzņēmum\w{1,3}|vērojam\w{1,2}|noti\w{1,3}|reģistrēt\w|sabiedrīb\w{1,3}|sia|firmas|kopēj\w{1,4}|kopā|kopum\w|visas|gad[aāus]|gadu|pārskata|finanšu|saimniecisk\w+|ir|bija|tika|būtiski|ievērojami|nedaudz|strauji|krasi|vērā|ņemami|arī|par|no|uz|līdz|un|vēl|atkal|tikai|gandrīz|aptuveni|apmēram|tūkst|milj|eiro|procent\w*|mūsu|tās|tā|šaj\w|beigās|datumā|bilances"
                    r"|компани\w{1,2}|обществ\w{1,2}|предприяти\w{1,2}|фирмы|общ(?:ая|ие|ий|ее|ей|его|их)|вся|все|весь|годов\w{2,3}|год[ауе]?|отч[её]тн\w{2,3}|финансов\w{2,3}|в|на|за|по|до|с|от|к|и|значительно|существенно|немного|незначительно|резко|заметно|также|снова|почти|около|примерно|только|тыс|млн|евро|процент\w*|наш\w{1,3}|е[её]|его|конец|конце|дату|баланса"
                    r"|\d[\d\s.,]*%?|%|€|\$|q)\Z", re.I)
_ENDS = re.compile(r"(?:because|due|since|as|thanks|mainly|mostly|while|which|so|reaching|and|or|with|owing|jo|sakarā|tāpēc|tādēļ|dēļ|pateicoties|galvenokārt|kas|sasniedzot|lai gan|tā|ar|потому|из-за|благодаря|так|главным|что|который|достигнув|составив|или)\Z", re.I)
_WORD = re.compile(r"\d[\d \u00a0.,]*%?|[^\W\d_][\w'’-]*|[%€$]")
_STAFF = re.compile(r"(?:average |total )?(?:number of (?:the )?(?:employees|staff|people employed)|headcount)|(?:vidējais |kopējais )?(?:nodarbināto |nodarbināto darbinieku |darbinieku )skait\w*|(?:средн\w+ |среднесписочн\w+ |общ\w+ )?(?:численност\w* (?:работник|сотрудник|персонал)\w*|(?:числ|количеств)\w* (?:работник|сотрудник)\w*)", re.I)
_LONG = {"en": "Costs", "lv": "Izmaksas", "ru": "Расходы"}


class Ways:
    """What rose and what fell between two years, by every table that has both of them"""

    def __init__(self, check):
        from ..helpers import explain                           # it uses the rules, too
        self.n = n = explain.Numbers(check.read)
        self.year, self.last, self.items, by = n.year, n.last, [], {}
        if not n.year or not n.last:
            return
        facts, bridge = explain._facts(n), explain._bridge(n)
        many = {key: sum(bool(find.search(t.label(r))) for t in n.sides for r in range(len(t.body)) if n.pair(t, r)[0] is not None) for key, find in (("loans", explain._LOANS), ("debtors", explain._DEBTORS), ("cash", explain.finance._CASH))}
        for x in facts:
            if x["now"] >= 0 <= x["before"] and many.get(x["key"], 1) == 1:
                show = n.money if x["kind"] == "money" else n.percent if x["kind"] == "percent" else lambda v: check.show(v, 2)
                by[x["key"]] = {"name": x["row"] or x["name"], "now": x["now"], "before": x["before"], "show": show}
        for key, find in _CALLED[:5]:
            some = [x for x in bridge if find.search(x["name"])]
            if len(some) == 1:
                by[key] = {"name": some[0]["name"], "now": abs(some[0]["now"]), "before": abs(some[0]["before"]), "show": n.money}
        costs = self._costs(explain) if by.get("sales") else None
        if costs:
            by["costs"] = costs
        rows = {}
        for t in check.tables:
            cols = n.columns(t)
            if len(cols) != 2 or [check.years[id(t)][c] for c in cols] != [self.year, self.last]:
                continue
            for r in range(len(t.body)):
                name, (now, before) = explain._label(t.label(r)), n.pair(t, r)
                if now is None or len(name) < 4 or self._blank(check, t, r, cols):
                    continue
                unit = t.columns[cols[0]].unit
                digits = max(check.digits(t, c) for c in cols)
                x = {"name": name, "now": abs(now), "before": abs(before), "show": lambda v, d=digits, u=unit: check.show(v, d) + (f"\u00a0{u}" if u else ""), "same": now * before >= 0}
                rows.setdefault(_stem(name), []).append(x)
                if _STAFF.search(name):
                    rows.setdefault("", []).append(x)
        way = lambda x: (x["now"] > x["before"]) - (x["now"] < x["before"])
        for stem, some in rows.items():
            fine = all(x["same"] for x in some) and len({way(x) for x in some}) == 1
            find = _STAFF if not stem else re.compile(rf"(?<!\w){re.escape(stem)}\w*")
            self.items.append((find, some[0] if fine else None))
        self.items.sort(key=lambda x: -len(x[0].pattern) if x[0] is not _STAFF else 0)
        ratio = lambda key: key in ("grossm", "netm", "equityr")
        self.items = [*[(find, by.get(key)) for key, find in _CALLED if ratio(key)], *self.items, *[(find, by.get(key)) for key, find in _CALLED if not ratio(key)]]

    @staticmethod
    def _blank(check, t, r, cols) -> bool:
        return any(check.number(t, r, c) is None for c in cols)

    def _costs(self, explain):
        """All costs together, when the profit statement says itself what the result is made of"""
        n = self.n
        at = n.row([n.profit], explain.finance._NET, True) or (n.profit, max(n.profit.totals)) if n.profit is not None and n.profit.totals else None
        made = [x for x in n.leaves(at[1]) if x[1] < 0 or x[2] < 0 or explain._COST.search(n.profit.label(x[0]))] if at else []
        if not made or any(x[1] > 0 or x[2] > 0 for x in made):
            return None
        return {"name": _LONG[n.lang], "now": -sum(x[1] for x in made), "before": -sum(x[2] for x in made), "show": n.money}

    def _time(self, sentence: str):
        """The sentence without its dates, or None when it is not about this year against the last one"""
        text = _DAY_LV.sub(r"\1. gadā", _DAY.sub("", sentence.replace("\u00a0", " ")))
        if _MAYBE.search(text) or _PART.search(text):
            return None
        for m in _AGAINST.finditer(text):
            if any(int(y) not in (self.last, self.year) for y in _YEAR.findall(m[0])):
                return None
        text = _AGAINST.sub(" ", text)
        years = {int(y) for y in _YEAR.findall(text)}
        return text if years <= {self.year, self.last} and (not years or self.year in years) else None

    def of(self, sentence: str) -> tuple:
        """(how many statements were compared, [(sure, up, the word, item)] of the wrong ones)"""
        text, seen, wrong = self._time(sentence) if self.items else None, 0, []
        if not text:
            return 0, []
        low, said = text.lower() if len(text.lower()) == len(text) else text, []
        for find, item in self.items:
            for m in list(find.finditer(low)):                  # what is found is taken out: "sales" in "cost of sales" is not said again
                end = m.end() + len(re.match(r"\w*", low[m.end():])[0])
                low = low[:m.start()] + "\x00" * (end - m.start()) + low[end:]
                said.append((m.start(), end, item))
        ends = [(m.start(), m.end()) for m in _CLAUSE.finditer(low)]
        for a, b in zip([0, *(e for _, e in ends)], [*(s for s, _ in ends), len(text)]):
            clause, about = low[a:b], [(s - a, e - a, item) for s, e, item in said if a <= s and e <= b]
            verbs = [(m, up, True) for find, up in ((_UP, True), (_DOWN, False)) for m in find.finditer(clause)]
            verbs = verbs or [(m, up, False) for find, up in ((_UP_NOUN, True), (_DOWN_NOUN, False)) for m in find.finditer(clause)]
            if len(verbs) != 1 or len(about) != 1 or about[0][2] is None:
                continue
            (verb, up, sure), (s, e, item), whole = verbs[0], about[0], text[a:b]
            (_, end), (start, until) = sorted((verb.span(), (s, e)))
            if end > start:
                continue
            words = lambda a, b: _WORD.findall(whole[a:b])
            before, between, after = words(0, min(s, verb.start())), words(end, start), words(until, len(whole))
            if any(not _PLAIN.match(w) for w in (*before[-3:], *between)):
                continue
            rest = next((w for w in after if not _PLAIN.match(w)), "")
            if rest and not _ENDS.match(rest):
                if start == s or re.search(r"(?:\b(?:in|at|for|within|across|among|from|to|of|by|no|ar|в|на|для|у)\s+(?:the\s+)?)$", whole[until:].split(rest)[0], re.I) or rest[:1].isupper() or re.search(r"(?:[āēīū]|os|ās|ēs|īs)$", rest):
                    continue                                    # something is said about a part only
                sure = False
            if item["now"] == item["before"]:
                continue
            seen += 1
            if (item["now"] > item["before"]) != up:
                wrong.append((sure, up, whole[verb.start():verb.end()], item))
        return seen, wrong


def other_way(word: str) -> str:
    return _OTHER_WAY.get(word.lower(), "")
