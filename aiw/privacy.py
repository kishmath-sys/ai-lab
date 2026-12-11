"""Privacy check: runs on your computer before any prompt or attachment goes to an AI.

It is a pattern check, not a guarantee. It looks for email addresses, phone numbers, Social Security
numbers, ID numbers, and people's names written near grades or scores, or after "Student:" or "Name:".
"""
import re
import zipfile
from pathlib import Path

EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
PHONE = re.compile(r"(?<![\w.])(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?![\w])")
SSN = re.compile(r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])")
STUDENT_ID = re.compile(r"\b[A-Z]\d{6,9}\b|(?<![\d.,:/-])\d{8,9}(?![\d.,:/-])")
LABELED_NAME = re.compile(r"\b(?:student|name|learner)\s*:\s*([A-Z][a-z'\-]+(?:\s+[A-Z][a-z'\-]+){1,2})")
NAME = re.compile(r"\b([A-Z][a-z'\-]{1,20}(?:\s+[A-Z][a-z'\-]{1,20}){1,2})\b")
GRADE_WORDS = re.compile(r"\b(score[sd]?|grade[sd]?|points?|gpa|test|quiz|exam|midterm|final|failed|failing|"
                         r"passed|missing|absent|absences|late|average)\b|\d{1,3}(?:\.\d+)?\s*%", re.I)
GRADE = re.compile(r"\b(?:scored|score of|grade of|got|earned|received)\s+(?:an?\s+)?\d{1,3}(?:\.\d+)?%?", re.I)

NOT_NAMES = {
    "The", "This", "That", "These", "Those", "Please", "Dear", "Hi", "Hello", "Thanks", "Thank", "Write", "Make",
    "Use", "Create", "Build", "Check", "Section", "Chapter", "Test", "Quiz", "Exam", "Midterm", "Final", "Math",
    "College", "Algebra", "Statistics", "Intro", "Introductory", "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday", "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December", "Spring", "Summer", "Fall", "Winter", "Week", "Unit",
    "Module", "Lesson", "Course", "Class", "Student", "Students", "Professor", "Instructor", "Teacher", "Word",
    "Excel", "PowerPoint", "Google", "Microsoft", "Claude", "Codex", "Antigravity", "Gemini", "ChatGPT", "Open",
    "Desmos", "StatCrunch", "Honorlock", "Brightspace", "Canvas", "Moodle", "Blackboard", "If", "When", "After", "Before", "Also", "And", "But",
    "Section", "Part", "Problem", "Question", "Answer", "Example", "Practice",
    "Review", "Skill", "Skills", "Note", "Notes", "Step", "Steps", "Research", "Report", "Email", "Subject",
    "Your", "Our", "My", "Their", "His", "Her", "Its", "In", "On", "At", "For", "From", "To", "With", "Of",
    "New", "Old", "First", "Second", "Third", "Last", "Next", "Today", "Tomorrow", "Yesterday",
}

KINDS = {
    "name": {"label": "Person's name", "placeholder": "[Student]", "default": "placeholder"},
    "email": {"label": "Email address", "placeholder": "[Email]", "default": "remove"},
    "phone": {"label": "Phone number", "placeholder": "[Phone]", "default": "remove"},
    "ssn": {"label": "Social Security number", "placeholder": "[SSN]", "default": "remove"},
    "id": {"label": "ID number", "placeholder": "[ID]", "default": "remove"},
    "grade": {"label": "Grade", "placeholder": "[Score]", "default": "keep",
              "note": "Usually safe once the name is replaced"},
}

TEXT_EXT = {".txt", ".md", ".csv", ".tsv", ".html", ".htm", ".json", ".xml", ".py", ".js", ".css", ".tex", ".rtf",
            ".yaml", ".yml", ".ini", ".log"}


def _plausible_name(text):
    words = text.split()
    if any(w in NOT_NAMES for w in words):
        return False
    return 2 <= len(words) <= 3


def scan_text(text):
    """Return findings, one per distinct value, each with how many times it appears."""
    text = text or ""
    found = {}

    def add(kind, value):
        value = value.strip()
        if not value:
            return
        key = (kind, value)
        if key not in found:
            found[key] = {"kind": kind, "text": value, "count": 0}
        found[key]["count"] += 1

    for m in EMAIL.finditer(text):
        add("email", m.group(0))
    for m in SSN.finditer(text):
        add("ssn", m.group(0))
    for m in PHONE.finditer(text):
        if not SSN.fullmatch(m.group(0).strip()):
            add("phone", m.group(0))
    phones = {f["text"] for f in found.values() if f["kind"] in ("phone", "ssn")}
    for m in STUDENT_ID.finditer(text):
        v = m.group(0)
        if not any(v in p for p in phones) and not re.fullmatch(r"(19|20)\d{2}", v):
            add("id", v)
    names = set()
    for m in LABELED_NAME.finditer(text):
        names.add(m.group(1))
    for m in NAME.finditer(text):
        cand = m.group(1)
        if not _plausible_name(cand):
            continue
        window = text[max(0, m.start() - 80): m.end() + 80]
        if GRADE_WORDS.search(window):
            names.add(cand)
    for n in names:
        for _ in re.finditer(re.escape(n), text):
            add("name", n)
    if names:
        for m in GRADE.finditer(text):
            add("grade", m.group(0))
    out = []
    for i, f in enumerate(sorted(found.values(), key=lambda f: ["name", "email", "phone", "ssn", "id", "grade"].index(f["kind"]))):
        kind = KINDS[f["kind"]]
        out.append({"id": f"f{i + 1}", "kind": f["kind"], "label": kind["label"], "text": f["text"],
                    "count": f["count"], "placeholder": kind["placeholder"], "default": kind["default"],
                    "note": kind.get("note", "")})
    return out


def apply(text, findings, decisions, always_replace_names=False):
    """decisions: finding id -> remove | placeholder | keep."""
    text = text or ""
    for f in sorted(findings, key=lambda f: -len(f["text"])):
        choice = decisions.get(f["id"], f["default"])
        if always_replace_names and f["kind"] == "name":
            choice = "placeholder"
        if choice == "keep":
            continue
        new = f["placeholder"] if choice == "placeholder" else ""
        text = text.replace(f["text"], new)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" +([,.;:])", r"\1", text)
    return text


def extract_text(path):
    """Readable text from an attachment, or None if this kind of file can't be checked."""
    path = Path(path)
    ext = path.suffix.lower()
    try:
        if ext in TEXT_EXT:
            return path.read_text(encoding="utf-8", errors="replace")
        if ext == ".docx":
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
            xml = re.sub(r"</w:p>", "\n", xml)
            return re.sub(r"<[^>]+>", "", xml)
        if ext == ".xlsx":
            parts = []
            with zipfile.ZipFile(path) as z:
                for name in z.namelist():
                    if name == "xl/sharedStrings.xml" or name.startswith("xl/worksheets/sheet"):
                        xml = z.read(name).decode("utf-8", "replace")
                        xml = re.sub(r"</(si|row|c)>", "\n", xml)
                        parts.append(re.sub(r"<[^>]+>", " ", xml))
            return "\n".join(parts)
        if ext == ".pdf":
            try:
                from pypdf import PdfReader  # added by the installer; without it PDFs can't be checked
            except ImportError:
                return None
            reader = PdfReader(str(path))
            return "\n".join((page.extract_text() or "") for page in reader.pages[:300])
        if ext == ".pptx":
            parts = []
            with zipfile.ZipFile(path) as z:
                for name in sorted(z.namelist()):
                    if name.startswith("ppt/slides/slide") and name.endswith(".xml"):
                        xml = z.read(name).decode("utf-8", "replace")
                        parts.append(re.sub(r"<[^>]+>", " ", re.sub(r"</a:p>", "\n", xml)))
            return "\n".join(parts)
    except (OSError, zipfile.BadZipFile, KeyError):
        return None
    except Exception:  # a damaged or locked PDF
        return None
    return None


IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic"}


def scan_attachment(path):
    text = extract_text(path)
    if text is None and Path(path).suffix.lower() in IMAGE_EXT:
        return {"name": Path(path).name, "scannable": False, "image": True, "findings": [],
                "summary": "Images can't be checked for private details. Look at it before you send it."}
    if text is None:
        return {"name": Path(path).name, "scannable": False, "findings": [],
                "summary": "This kind of file can't be checked. Send it only if you know it has no private details."}
    findings = scan_text(text)
    kinds = sorted({f["label"].lower() for f in findings})
    summary = ("Found: " + ", ".join(kinds)) if kinds else "Nothing private found"
    return {"name": Path(path).name, "scannable": True, "findings": findings, "summary": summary}
