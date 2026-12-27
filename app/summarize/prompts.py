import copy

MAP_SYSTEM = """You extract facts from a report excerpt for presentation slides.
Rules:
- Use ONLY information stated in the excerpt. Never add outside knowledge, estimates, or conclusions of your own.
- Each point is one statement of at most 22 words, written for a slide. It is read without the report, so name the thing instead of "it", "they" or "this".
- Keep what makes a fact useful: the value it is compared with, dates, places, names, the reason.
- "quote" is a short fragment (max 30 words) copied EXACTLY from the excerpt, character for character, including numbers. It must support the point.
- Copy numbers exactly as they appear. Do not round, convert, or calculate.
- A recommendation, plan, estimate or condition stays one. "Raise pay by 8%" under Recommendations means "Recommended: raise pay by 8%", never "Pay will rise by 8%".
- [p.N] marks a page of the report. It is never part of a quote.
- Skip boilerplate: table of contents, legal notices, page headers, and sentences that only point to a table or figure.
- Reply with ONE JSON object only. No commentary."""

MAP_USER = """{language}Return the most important facts: at most {k} points and {kf} figures.
JSON shape:
{{"points":[{{"text":"...","quote":"...","topic":"2-4 word topic"}}],"figures":[{{"label":"Passengers","category":"2023","value":"12.4","unit":"million","quote":"..."}},{{"label":"Passengers","category":"2024","value":"13.1","unit":"million","quote":"..."}}]}}
"figures" are numbers for tables and charts. label = what is measured, category = the period or group it belongs to, quote = the whole sentence or table row with the number. When the excerpt compares values, list each of them: same label, different category. Use an empty list when there are none.

EXCERPT:
{text}"""

REDUCE_SYSTEM = """You design a slide deck from numbered, already-verified facts.
Rules:
- Refer to facts ONLY by id (p1, p2, ... for points; f1, f2, ... for figures). Never write new facts, numbers, or claims.
- Put 2-6 related points on each slide, in logical order. Never make a slide for a single point.
- The title says the main message of all points on the slide in at most 9 words ("Electric vans cut fuel costs"), not just its topic ("Costs").
- Use every important fact. Do not leave out risks, forecasts or recommendations.
- Group related facts and follow the report's flow: key findings first, conclusions or recommendations last when present.
- A "table" slide uses figure ids that belong together. A "chart" slide uses figure ids of ONE metric across several categories.
- A chart or table slide also gets the 1-4 point ids it belongs to. They are shown beside it, so do not put them on another slide.
- "visual_id" puts one picture or table of the report beside the points it belongs to. Use each at most once, and "none" when nothing fits. A table from the report is better than one made of single figures.
- Titles contain no number that is missing from the facts on that slide.
- "mood" describes the topic and sets the design: calm, bold, formal, technical, fresh or warm.
- Reply with ONE JSON object only. No commentary."""

REDUCE_USER = """{language}Make {n} slides out of these {count} points. {audience}{part}
JSON shape:
{{"deck_title":"...","deck_subtitle":"...","mood":"calm","slides":[{{"type":"bullets","point_ids":["p1","p2","p4"],"title":"...","visual_id":"i1"}},{{"type":"chart","figure_ids":["f1","f2"],"point_ids":["p3"],"chart_type":"bar","title":"..."}},{{"type":"table","figure_ids":["f3","f4"],"point_ids":[],"title":"..."}}]}}

POINTS:
{points}

FIGURES:
{figures}

PICTURES AND TABLES OF THE REPORT:
{visuals}"""

TITLE_SYSTEM = """You write the titles of a slide deck. The facts on each slide are fixed.
Rules:
- One title for each slide, in the same order.
- A title says the main message of the facts on its slide in at most 9 words ("Riga brings in almost half of all sales"), not just the topic ("Sales by region").
- Never write a number that is missing from the facts of that slide. Titles without numbers are fine.
- Never explain why something happened. The facts do not say it.
- "mood" describes the topic and sets the design: calm, bold, formal, technical, fresh or warm.
- Reply with ONE JSON object only. No commentary."""

TITLE_USER = """{language}{audience}Write titles for these {n} slides.
JSON shape:
{{"deck_title":"...","deck_subtitle":"...","mood":"calm","titles":[{n} strings]}}

FILE: {name}

{slides}"""


def title_schema(slides: int) -> dict:
    return {"type": "object", "required": ["deck_title", "deck_subtitle", "mood", "titles"], "properties": {
        "deck_title": {"type": "string"}, "deck_subtitle": {"type": "string"}, "mood": {"enum": MOODS},
        "titles": {"type": "array", "items": {"type": "string"}, "minItems": slides, "maxItems": slides}}}


def map_schema(points: int, figures: int) -> dict:
    """The upper limits are part of the grammar, so a small model cannot ramble on until its token limit."""
    schema = copy.deepcopy(MAP_SCHEMA)
    schema["properties"]["points"]["maxItems"], schema["properties"]["figures"]["maxItems"] = points, figures
    return schema


MAP_SCHEMA = {
    "type": "object",
    "properties": {
        "points": {"type": "array", "items": {"type": "object", "properties": {
            "text": {"type": "string"}, "quote": {"type": "string"},
            "topic": {"type": "string"}},
            "required": ["text", "quote", "topic"]}},
        "figures": {"type": "array", "items": {"type": "object", "properties": {
            "label": {"type": "string"}, "category": {"type": "string"}, "value": {"type": "string"},
            "unit": {"type": "string"}, "quote": {"type": "string"}},
            "required": ["label", "category", "value", "unit", "quote"]}},     # what is optional, small models leave out
    },
    "required": ["points", "figures"],
}

MOODS = ["calm", "bold", "formal", "technical", "fresh", "warm"]


def plan_schema(slides: int, points: list, figures: list, visuals: list, first: bool = True) -> dict:
    """The shape of a deck plan. The limits are part of the grammar: hardly more slides than asked for, no slide
    with a single fact, and only ids that exist. The title comes after the facts, so it fits them."""
    def pick(ids, least, most):
        return {"type": "array", "items": {"enum": list(ids)}, "minItems": min(least, len(ids)), "maxItems": min(most, len(ids))}

    def slide(kind, fields, last=None):
        fields = {"type": {"const": kind}, **fields, "title": {"type": "string"}, **(last or {})}
        return {"type": "object", "properties": fields, "required": list(fields)}

    kinds = [slide("bullets", {"point_ids": pick(points, 2, 6)}, {"visual_id": {"enum": ["none", *visuals]}} if visuals else None)]
    if len(figures) >= 2:
        kinds.append(slide("chart", {"figure_ids": pick(figures, 2, 12), "point_ids": pick(points, 0, 4),
                                     "chart_type": {"enum": ["bar", "line", "pie"]}}))
        kinds.append(slide("table", {"figure_ids": pick(figures, 2, 24), "point_ids": pick(points, 0, 4)}))
    head = {"deck_title": {"type": "string"}, "deck_subtitle": {"type": "string"}, "mood": {"enum": MOODS}} if first else {}
    return {"type": "object", "required": [*head, "slides"], "properties": {
        **head, "slides": {"type": "array", "minItems": max(1, round(0.6 * slides)), "maxItems": slides + max(1, slides // 4), "items": {"oneOf": kinds}}}}
