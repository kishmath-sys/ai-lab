"""Word copy: turns an HTML page or a Markdown file into a .docx with real headings and lists."""
import re
from html.parser import HTMLParser
from pathlib import Path

try:
    import docx  # python-docx
    from docx.shared import Pt
except Exception:  # missing, or blocked by Windows security: the Word copy is skipped with a note
    docx = None

SKIP = {"script", "style", "noscript", "svg", "button", "nav", "head", "template", "select", "input"}


class _Builder(HTMLParser):
    def __init__(self, document):
        super().__init__(convert_charrefs=True)
        self.d = document
        self.para = None
        self.skip = 0
        self.bold = 0
        self.ital = 0
        self.lists = []
        self.table = None
        self.row = None
        self.cell_text = None

    def _new(self, style=None):
        try:
            self.para = self.d.add_paragraph(style=style) if style else self.d.add_paragraph()
        except KeyError:
            self.para = self.d.add_paragraph()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in SKIP or a.get("aria-hidden") == "true" or a.get("hidden") is not None:
            if tag not in ("input",):
                self.skip += 1
            return
        if self.skip:
            return
        if re.fullmatch(r"h[1-6]", tag):
            self._new(f"Heading {min(int(tag[1]), 4)}")
        elif tag in ("p", "div", "section", "article", "figcaption", "blockquote", "details", "summary", "dt", "dd"):
            if self.table is None:
                self._new()
        elif tag in ("ul", "ol"):
            self.lists.append(tag)
        elif tag == "li":
            self._new("List Number" if self.lists and self.lists[-1] == "ol" else "List Bullet")
        elif tag in ("strong", "b"):
            self.bold += 1
        elif tag in ("em", "i"):
            self.ital += 1
        elif tag == "br" and self.para is not None:
            self.para.add_run().add_break()
        elif tag == "img":
            alt = a.get("alt")
            if alt:
                self._new()
                self.para.add_run(f"[Image: {alt}]").italic = True
        elif tag == "table":
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
            self.table.append(self.row)
        elif tag in ("td", "th") and self.row is not None:
            self.cell_text = []

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        elif tag in ("strong", "b"):
            self.bold = max(0, self.bold - 1)
        elif tag in ("em", "i"):
            self.ital = max(0, self.ital - 1)
        elif tag in ("td", "th") and self.row is not None and self.cell_text is not None:
            self.row.append(" ".join("".join(self.cell_text).split()))
            self.cell_text = None
        elif tag == "table" and self.table is not None:
            rows = [r for r in self.table if r]
            if rows:
                cols = max(len(r) for r in rows)
                t = self.d.add_table(rows=len(rows), cols=cols)
                try:
                    t.style = "Table Grid"
                except (KeyError, ValueError):
                    pass
                for i, r in enumerate(rows):
                    for j, val in enumerate(r):
                        t.cell(i, j).text = val
            self.table, self.row = None, None
            self.para = None
        elif re.fullmatch(r"h[1-6]|p|li", tag):
            self.para = None

    def handle_data(self, data):
        if self.skip:
            return
        if self.cell_text is not None:
            self.cell_text.append(data)
            return
        text = re.sub(r"\s+", " ", data)
        if not text.strip():
            return
        if self.para is None:
            self._new()
        run = self.para.add_run(text)
        run.bold = self.bold > 0 or None
        run.italic = self.ital > 0 or None


def _md_to_html(md):
    out, in_list = [], None
    for line in md.splitlines():
        s = line.rstrip()
        m = re.match(r"^(#{1,6})\s+(.*)", s)
        li = re.match(r"^\s*[-*+]\s+(.*)", s)
        ol = re.match(r"^\s*\d+[.)]\s+(.*)", s)
        if (li and in_list != "ul") or (ol and in_list != "ol") or (not li and not ol and in_list):
            if in_list:
                out.append(f"</{in_list}>")
                in_list = None
        if m:
            out.append(f"<h{len(m.group(1))}>{_inline(m.group(2))}</h{len(m.group(1))}>")
        elif li or ol:
            if not in_list:
                in_list = "ul" if li else "ol"
                out.append(f"<{in_list}>")
            out.append(f"<li>{_inline((li or ol).group(1))}</li>")
        elif s.strip():
            out.append(f"<p>{_inline(s)}</p>")
    if in_list:
        out.append(f"</{in_list}>")
    return "\n".join(out)


def _inline(t):
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<!\*)\*(?!\*)(.+?)\*", r"<em>\1</em>", t)
    return t


def make_word_copy(src):
    """Create src.docx next to src. Returns the new path, or raises RuntimeError with a plain reason."""
    if docx is None:
        raise RuntimeError("Word copies need python-docx, which is missing or was blocked by Windows. Run install.py again.")
    src = Path(src)
    text = src.read_text(encoding="utf-8", errors="replace")
    html = _md_to_html(text) if src.suffix.lower() in (".md", ".markdown", ".txt") else text
    document = docx.Document()
    style = document.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    _Builder(document).feed(html)
    dest = src.with_suffix(".docx")
    document.save(str(dest))
    return dest
