"""Mechanical grounding checks: every kept statement must quote the report and use its numbers."""
import re
import unicodedata

_WORD = re.compile(r"\w+(?:[.,]\w+)*%?")
_NUM = re.compile(r"\d[\d.,]*%?")


def tokens(s: str) -> list:
    s = unicodedata.normalize("NFKC", s).lower()
    return _WORD.findall(s)


def _variants(tok: str) -> set:
    t = tok.strip(".,%")
    if not t:
        return set()
    v = {t, t.replace(",", ".")}
    grouped = re.sub(r"[.,](?=\d{3}(?:\D|$))", "", t)
    v.update({grouped, grouped.replace(",", ".")})
    return v


def number_variants(s: str) -> list:
    """One variant-set per number appearing in s."""
    return [_variants(m) for m in _NUM.findall(unicodedata.normalize("NFKC", s))]


def _whole(text: str) -> str:
    """1 234 567 as one number"""
    return re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}(?!\d))", "", text)


def pool_of(*texts) -> set:
    """All numbers of these texts in every way to write them: 1 240 is 1240 and 1,240, but 1 and 240 too."""
    return set().union(set(), *(v for t in texts for s in (str(t), _whole(str(t))) for v in number_variants(s)))


def held(text: str, pool: set) -> bool:
    """Every number of the text is in the pool, with or without a space between the thousands."""
    return any(all(v & pool for v in number_variants(s)) for s in (text, _whole(text)))


def _within(some: list, all_: list) -> bool:
    return " " + " ".join(some) + " " in " " + " ".join(all_) + " "


def _years(text: str) -> set:
    return set(re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", str(text)))


_NOW = re.compile(r"pārskata (?:period|gad)|current (?:year|period)|reporting (?:year|period)|this year|(?:отч[её]тн|текущ)\w+ (?:год|период)", re.I)
_BEFORE = re.compile(r"iepriekšēj\w+ (?:pārskata )?(?:period|gad)|(?:previous|prior|last) (?:year|period)|(?:предыдущ|прошл)\w+ (?:год|период)", re.I)


def _period_of(head: str, year: str) -> set:
    """"Previous year" above a column is a year too, when the report says which one it is about."""
    if not year or re.search(r"\d", head):
        return _years(head)
    return {str(int(year) - 1)} if _BEFORE.search(head) else {year} if _NOW.search(head) else set()


def _reads(quote: str, row: list) -> bool:
    """The quote is this row, maybe without some of its cells."""
    parts, at = [tokens(p) for p in quote.split("|") if tokens(p)], 0
    for c in row:
        t = tokens(str(c))
        if at < len(parts) and t and (t == parts[at] or at == 0 and len(parts) > 1 and t[:len(parts[0])] == parts[0]):
            at += 1
    return len(parts) > 1 and at == len(parts)


def _fits(rows: list, row: list, statement: str, year: str = "") -> bool:
    """Every number of the statement is in this row or in the names above it, and amounts stand below the period that is named."""
    width = max(map(len, rows))
    above = [next((str(r[c]) for r in rows[:3] if r is not row and c < len(r) and (re.search(r"\d", str(r[c])) or _period_of(str(r[c]), year))), "") for c in range(width)]
    heads = [set().union(_period_of(h, year), *number_variants(h)) for h in above]
    cells = [set().union(set(), *number_variants(_whole(str(c)))) for c in row]
    amounts, named = [], set()
    for v in number_variants(_whole(statement)):
        at = {c for c in range(len(cells)) if v & cells[c]}
        under = {c for c in range(width) if (v | {y for x in v for y in _years(x)}) & heads[c]}
        if at:
            amounts.append(at)
        elif under:
            named |= under
        else:
            return False
    return bool(amounts) and (not named or all(at & (named | {0}) for at in amounts))


class SourceIndex:
    def __init__(self, doc):
        self.page_tokens = {}
        all_tokens = []
        for page, text in doc.text_lines():
            toks = tokens(text)
            all_tokens.extend(toks)
            if page:
                self.page_tokens.setdefault(page, []).extend(toks)
        self.block_tokens = [" " + " ".join(tokens(b.text)) + " " if b.text else
                             " " + " ".join(tokens(" | ".join(c for r in b.rows for c in r))) + " " for b in doc.blocks]
        self.joined = " " + " ".join(all_tokens) + " "
        self.shingles = {tuple(all_tokens[i:i + 3]) for i in range(len(all_tokens) - 2)}
        self.numbers = set()
        for v in number_variants(" ".join(all_tokens)):
            self.numbers |= v
        self.numbers |= pool_of(*(text for _, text in doc.text_lines()))
        self._page_joined = None
        self._texts = [[b.text] if b.text else [" | ".join(c for c in r if c) for r in b.rows] for b in doc.blocks]
        self._sentences = None
        self._tables = [b for b in doc.blocks if b.kind == "table" and len(b.rows) > 1]
        self._year = max((y for b in self._tables for r in b.rows[:2] for c in r[1:] for y in _years(c)), default="")

    def quote_found(self, quote: str, min_tokens: int = 3) -> bool:
        q = tokens(quote)
        if len(q) < min_tokens:
            return False
        if " " + " ".join(q) + " " in self.joined:
            return True
        if len(q) < 6:
            return False
        sh = [tuple(q[i:i + 3]) for i in range(len(q) - 2)]
        return sum(1 for s in sh if s in self.shingles) / len(sh) >= 0.85

    def locate_page(self, quote: str):
        if self._page_joined is None:
            self._page_joined = {p: " " + " ".join(t) + " " for p, t in self.page_tokens.items()}
        q = tokens(quote)
        for n in (len(q), 8, 5):             # a quote that runs over a page break belongs to the page it starts on
            needle = " " + " ".join(q[:n]) + " "
            for p in sorted(self._page_joined):
                if len(q) >= min(n, 5) and needle in self._page_joined[p]:
                    return p
        return None

    def locate_block(self, quote: str):
        """Index of the document block that holds the quote (or most of its beginning)."""
        q = tokens(quote)
        for n in (len(q), 6, 4):
            needle = " " + " ".join(q[:n]) + " "
            if len(q) >= 3:
                for i, t in enumerate(self.block_tokens):
                    if needle in t:
                        return i
        return None

    def support(self, statement: str) -> str:
        """The sentence of the report behind a statement that came with a bad quote: it must hold every number and
        most of the words. Models shorten quotes, or quote one sentence and use two."""
        if self._sentences is None:
            self._sentences = []
            for text in (t for texts in self._texts for t in texts):
                parts = re.split(r"(?<=[.!?])\s+", text)
                for n in (1, 2, 3):
                    for i in range(max(1 if n == 1 else 0, len(parts) - n + 1)):
                        s = " ".join(parts[i:i + n])
                        self._sentences.append((s, {t[:5] for t in tokens(s)}, pool_of(s), n))
        wanted, whole = number_variants(statement), number_variants(_whole(statement))
        words = {t[:5] for t in tokens(statement) if len(t) > 3 and not t[0].isdigit()}      # beginnings, because endings change
        best, found = 0.6 if wanted else 0.8, ""
        for s, have, pool, n in self._sentences:
            if len(words) >= 2 and (all(v & pool for v in wanted) or all(v & pool for v in whole)):
                share = len(words & have) / len(words) - 0.05 * (n - 1)          # the shortest passage wins
                if share > best or share == best and not found:
                    best, found = share, s
        return found

    def row(self, statement: str, quote: str) -> str:
        """The row of a table that a statement was read from, or nothing. "Assets on 31.12.2025 are 103 955" is right when the row says
        "Assets | 103 955 | 97 190" and 31.12.2025 stands above 103 955, not above 97 190."""
        q = tokens(quote)
        for b in self._tables:
            for r in b.rows[1:]:
                line = " | ".join(c for c in r if c)
                if len(q) > 1 and (_within(q, tokens(line)) or _reads(quote, r)) and _fits(b.rows, r, statement, self._year):
                    return line
        return ""

    def numbers_known(self, *texts) -> bool:
        """Every number in these texts occurs somewhere in the report."""
        return all(held(t, self.numbers) for t in texts)

    def numbers_supported(self, statement: str, quote: str, strict: bool) -> bool:
        return held(statement, pool_of(quote) if strict else self.numbers)


def check_point(index: SourceIndex, text: str, quote: str, strict: bool) -> bool:
    return bool(text.strip()) and index.quote_found(quote) and index.numbers_supported(text, quote, strict)


def check_figure(index: SourceIndex, value: str, quote: str) -> bool:
    if not number_variants(str(value)) or not index.quote_found(quote, min_tokens=2):   # table cells make short quotes
        return False
    return held(str(value), pool_of(quote))


def numbers_in(text: str, evidence) -> bool:
    """Every number in text occurs in one of the evidence strings."""
    return held(text, pool_of(*evidence))
