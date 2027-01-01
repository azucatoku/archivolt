"""Which fields a card and a line of store/judged/ have, and which values: forms.json (JSON Schema, draft 2020-12) says it, this module holds things against it.

  faults(name, x)      [(place, what is wrong)] of `x` as the form `name` of forms.json; a place is ("points", 3, "evidence", 0, "mode"), () the whole
  said(place, what)    the two in words: points[3].evidence[0].mode: 'quotation' is none of quote, paraphrase, context

It knows the keywords that forms.json uses. Another one stops it when it is loaded, so that nothing is passed over in silence."""

import json
import os
import re

TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int, "null": type(None)}
KNOWN = {"$ref", "type", "enum", "pattern", "minItems", "maxItems", "items", "properties", "required", "additionalProperties", "description"}

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "forms.json"), encoding="utf-8") as _f:
    FORMS = json.load(_f)["$defs"]


def known(form):
    """stops on what `held` would pass over"""
    if form.keys() - KNOWN or "properties" in form and form.get("additionalProperties") is not False:
        raise ValueError(f"forms.json: forms.py does not know {', '.join(form.keys() - KNOWN) or 'an object that is open to other fields'}")
    for part in [*form.get("properties", {}).values(), *([form["items"]] if "items" in form else [])]:
        known(part)


for _form in FORMS.values():
    known(_form)


def faults(name, x):
    return list(held(FORMS[name], x, ()))


def said(place, what):
    at = "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in place).lstrip(".")
    return f"{at}: {what}" if at else what


def held(form, x, at):
    if "$ref" in form:
        yield from held(FORMS[form["$ref"].removeprefix("#/$defs/")], x, at)
    types = form.get("type", [])
    types = [types] if isinstance(types, str) else types
    if types and not any(isinstance(x, TYPES[t]) and (t == "boolean" or not isinstance(x, bool)) for t in types):
        yield at, f"must be {' or '.join(types)}, not {json.dumps(x, ensure_ascii=False)[:80]}"
        return
    if "enum" in form and x not in form["enum"]:
        yield at, f"{x!r} is none of {', '.join('null' if v is None else v for v in form['enum'])}"
    if isinstance(x, str) and not re.search(form.get("pattern", ""), x):
        yield at, f"{x!r} is not {form['description']}" if x.strip() else "is empty"
    if isinstance(x, list):
        least, most = form.get("minItems", 0), form.get("maxItems", len(x))
        if not least <= len(x) <= most:
            yield at, f"holds {len(x)} entries, " + (f"at least {least} needed" if len(x) < least else f"at most {most} allowed")
        for n, one in enumerate(x):
            yield from held(form.get("items", {}), one, (*at, n))
    if isinstance(x, dict) and "properties" in form:
        for k in (k for k in x if k not in form["properties"]):
            yield (*at, k), f"there is no such field, only {', '.join(form['properties'])}"
        for k in form.get("required", []):
            if k not in x:
                yield (*at, k), "is missing"
        for k, one in form["properties"].items():
            if k in x:
                yield from held(one, x[k], (*at, k))
