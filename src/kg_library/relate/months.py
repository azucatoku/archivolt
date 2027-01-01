"""What a text says of its own time: the months it prints, and whether another work can have read it."""

import re

MONTH = (r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|"
         r"Nov(?:ember)?|Dec(?:ember)?)\b\.?")
MONTH_RE = re.compile(MONTH + r"\s*(?:\d{1,2}(?:\s*[\u2013-]\s*\d{1,2})?)?,?\s+((?:19|20)\d\d)\b")
# What a publisher prints of the first publication. Not "received" or "accepted"; and not a bare "Publication date:", which
# a template of the ACM prints on preprints too, with a date that means nothing.
FIRST_PRINTED_RE = re.compile(
    r"(?:(?:available|published)\s+online(?:\s+first)?|(?:first|online)\s+(?:published|first|publication)(?:\s+online)?|"
    r"e-?pub|advance\s+access\s+publication|date\s+of\s+publication)(?:\s+date)?[\s:,]*(?:on\s+)?(?:\d{1,2}(?:st|nd|rd|th)?\s+)?"
    + MONTH + r"\s*(?:\d{1,2},)?\s*((?:19|20)\d\d)\b", re.I)
# The cover of a report: a series and a number, like "Technical Report KSL 92-71"
REPORT_RE = re.compile(r"\bTechnical\s+Report\s+[A-Z]{2,}\s+\d+-\d+")
OPENING = 15                                    # passages: a publisher prints its dates on the first page or two
PRINTED = "printed in the text"                 # the source of such a date


def months(text, pattern=MONTH_RE):
    """The months with their year that a text prints, as YYYY-MM."""
    number = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    return [f"{y}-{number.index(m[:3].lower()) + 1:02d}" for m, y in pattern.findall(text or "")]


def first_printed(edition, passage):
    """(month, passage id) of the earliest first publication that the opening of an edition prints, or (None, None): what a
    publisher prints of it, or any month on the cover of a report. `passage(id)`: the text of a passage, or None"""
    places = [f"{edition}#{n}" for n in range(1, OPENING + 1)]
    found = [(m, p) for p in places for m in months(passage(p), FIRST_PRINTED_RE)]
    cover = passage(places[0]) or ""
    return min(found + [(m, places[0]) for m in months(cover) if REPORT_RE.search(cover)], default=(None, None))


def arxiv_version(label):
    v = re.search(r"arXiv:\S*?v(\d+)", label or "")
    return int(v[1]) if v else None


def not_read_by(first, label, year):
    """Whether READ, first public in ``first``, cannot have read the text held of OTHER, or may not have: a second or later
    arXiv version, or a text of a later month by what it prints, else by the year in the index."""
    held, first = max(months(label), default=str(year or "")), first or ""
    n = min(len(held), len(first))
    return (arxiv_version(label) or 1) > 1 or held[:n] > first[:n] or held[:n] == first[:n] and n < 7
