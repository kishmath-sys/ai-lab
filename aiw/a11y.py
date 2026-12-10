"""Accessibility screening for HTML files (WCAG 2.1 A/AA issues that can be found in the code).

This is a screening tool, not a conformance test. Some issues can only be found with a browser,
a screen reader or a person (reading order, meaningful alt text, captions, and more).
"""
import re
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
NAMED = {"black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "blue": "#0000ff",
         "gray": "#808080", "grey": "#808080", "yellow": "#ffff00", "orange": "#ffa500", "navy": "#000080",
         "silver": "#c0c0c0", "maroon": "#800000", "purple": "#800080", "teal": "#008080"}


def _hex(color):
    color = (color or "").strip().lower()
    color = NAMED.get(color, color)
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", color)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", color)
    if m:
        return tuple(int(x) for x in m.groups())
    return None


def contrast(fg, bg):
    def lum(rgb):
        out = []
        for c in rgb:
            c = c / 255
            out.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]
    a, b = lum(fg), lum(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _style(s):
    out = {}
    for part in (s or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


class _Scan(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.issues = []
        self.has_lang = False
        self.has_title = False
        self.in_title = False
        self.title_text = ""
        self.ids = {}
        self.label_for = set()
        self.inputs = []
        self.heading_levels = []
        self.stack = []
        self.has_main = False
        self.text_buf = None
        self.tables = []
        self.labels_open = 0

    def add(self, level, rule, msg, where=""):
        self.issues.append({"level": level, "rule": rule, "message": msg, "where": where[:160]})

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        pos = f"line {self.getpos()[0]}"
        if a.get("id"):
            self.ids[a["id"]] = self.ids.get(a["id"], 0) + 1
        if tag == "html" and a.get("lang"):
            self.has_lang = True
        if tag == "title":
            self.in_title = True
        if tag == "main" or a.get("role") == "main":
            self.has_main = True
        if tag == "img":
            if "alt" not in a and a.get("role") != "presentation" and a.get("aria-hidden") != "true":
                self.add("error", "1.1.1", "Image has no alt text.", f"{pos}: {a.get('src', '')}")
        if tag == "label":
            self.labels_open += 1
            if a.get("for"):
                self.label_for.add(a["for"])
        if tag in ("input", "select", "textarea"):
            t = a.get("type", "text").lower()
            if t not in ("hidden", "submit", "button", "reset", "image"):
                named = bool(a.get("aria-label") or a.get("aria-labelledby") or a.get("title")) or self.labels_open > 0
                self.inputs.append((a.get("id", ""), named, pos))
        if re.fullmatch(r"h[1-6]", tag):
            level = int(tag[1])
            if self.heading_levels and level > self.heading_levels[-1] + 1:
                self.add("warning", "1.3.1", f"Heading level jumps from h{self.heading_levels[-1]} to h{level}.", pos)
            self.heading_levels.append(level)
        if tag == "iframe" and not a.get("title"):
            self.add("error", "4.1.2", "Frame has no title.", pos)
        if a.get("tabindex", "").lstrip("-").isdigit() and int(a["tabindex"]) > 0:
            self.add("warning", "2.4.3", "Positive tabindex changes the natural tab order.", pos)
        if tag in ("div", "span") and any(k.startswith("onclick") for k in a) and not a.get("role"):
            self.add("error", "2.1.1", "Clickable div or span: keyboard users can't reach it. Use a button.", pos)
        if tag == "table":
            self.tables.append({"th": False, "pos": pos, "presentation": a.get("role") == "presentation"})
        if tag == "th" and self.tables:
            self.tables[-1]["th"] = True
        st = _style(a.get("style"))
        fg, bg = _hex(st.get("color")), _hex(st.get("background-color") or st.get("background"))
        if fg and bg:
            ratio = contrast(fg, bg)
            size = st.get("font-size", "")
            big = bool(re.match(r"(\d+(\.\d+)?)px", size) and float(re.match(r"(\d+(\.\d+)?)", size).group(1)) >= 24)
            need = 3.0 if big else 4.5
            if ratio < need:
                self.add("error", "1.4.3", f"Text contrast {ratio:.2f}:1 is below {need}:1.", pos)
        if tag in ("button", "a", "h1", "h2", "h3", "h4", "h5", "h6") and tag not in VOID:
            self.stack.append({"tag": tag, "text": "", "label": a.get("aria-label") or a.get("aria-labelledby")
                               or a.get("title"), "pos": pos, "href": a.get("href")})
        elif tag == "img" and self.stack:
            if a.get("alt"):
                self.stack[-1]["text"] += a["alt"]

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
            self.has_title = bool(self.title_text.strip())
        if tag == "label":
            self.labels_open = max(0, self.labels_open - 1)
        if tag == "table" and self.tables:
            t = self.tables.pop()
            if not t["th"] and not t["presentation"]:
                self.add("warning", "1.3.1", "Table has no header cells (th).", t["pos"])
        if self.stack and self.stack[-1]["tag"] == tag:
            item = self.stack.pop()
            empty = not item["text"].strip() and not item["label"]
            if empty and tag == "button":
                self.add("error", "4.1.2", "Button has no name.", item["pos"])
            elif empty and tag == "a" and item.get("href") is not None:
                self.add("error", "2.4.4", "Link has no text.", item["pos"])
            elif empty and tag.startswith("h"):
                self.add("error", "1.3.1", "Empty heading.", item["pos"])
            elif tag == "a" and item["text"].strip().lower() in ("click here", "here", "more", "read more", "link"):
                self.add("warning", "2.4.4", f"Link text '{item['text'].strip()}' doesn't say where it goes.", item["pos"])
            if self.stack:
                self.stack[-1]["text"] += item["text"]

    def handle_data(self, data):
        if self.in_title:
            self.title_text += data
        if self.stack:
            self.stack[-1]["text"] += data


def scan_html(text):
    s = _Scan()
    try:
        s.feed(text)
        s.close()
    except Exception as exc:  # broken HTML should still give a report
        s.add("warning", "4.1.1", f"The HTML could not be read completely: {exc}")
    if not s.has_lang:
        s.add("error", "3.1.1", "The page doesn't set its language (lang on the html tag).")
    if not s.has_title:
        s.add("error", "2.4.2", "The page has no title.")
    if not s.has_main:
        s.add("warning", "1.3.1", "No main landmark (a main element).")
    if not s.heading_levels:
        s.add("warning", "1.3.1", "No headings, so screen reader users can't skim the page.")
    for input_id, named, pos in s.inputs:
        if not named and input_id not in s.label_for:
            s.add("error", "1.3.1", "Form field has no label.", pos)
    for i, count in s.ids.items():
        if count > 1:
            s.add("warning", "4.1.1", f"The id '{i}' is used {count} times.")
    errors = sum(1 for i in s.issues if i["level"] == "error")
    return {"errors": errors, "warnings": len(s.issues) - errors, "issues": s.issues}
