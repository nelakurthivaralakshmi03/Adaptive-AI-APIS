"""OCR and structural parsing for syllabus uploads."""

import json
import os
import re
from dataclasses import dataclass
from itertools import groupby

import pytesseract
from PIL import Image, ImageOps


TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
if os.path.exists(TESSERACT_PATH):
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH

ROMAN_NUMERALS = dict(zip("I II III IV V VI VII VIII IX X".split(), range(1, 11)))
DIGIT_ALIASES = {"§": 5, "S": 5, "$": 5, "L": 1, "|": 1, "!": 1, "B": 8}
HEADING = re.compile(r"^(?:u[nr]\s*[i1l!]?t|umt)(?=[\W\d]|$)"
                     r"\s*(?:[-–—:]\s*)?(?P<number>[^\s:.)–—-]+)?"
                     r"\s*[-:.)–—]*\s*(?P<title>.*)$", re.I)
PERIODS = re.compile(r"\s*[,;:(\[–—-]?\s*(\d+)\s+periods?\b[\s.)\]]*$", re.I)
OUTCOMES = re.compile(r"^(?:unit\s+)?learning\s+outco(?:m|rn)es?\b\s*[:–—-]?\s*", re.I)
OUTCOME_INTRO = re.compile(
    r"^(?:at the end of (?:this|the) (?:unit|unt)\b|(?:the\s+)?students?\s+(?:will|should)\b)",
    re.I,
)
INLINE_OUTCOME = re.compile(r"(?<=[.!?;])\s+(?=\(?\d+[.),:]\s+[A-Z])")
NUMBERED = re.compile(r"^\(?\d+[.),:]\s+")
BULLET = re.compile(r"^(?:[•●▪*]|[-–—])\s+")
TOPICS = re.compile(r"^(?:topics(?: covered)?|contents?)\s*:\s*", re.I)
END_SECTION = re.compile(r"^(?:references|text\s*books|recommended reading|bibliography)"
                         r"\s*:?\s*$", re.I)

# Rules apply to complete OCR tokens in the specified textual context.
DEFAULT_CORRECTIONS = {
    "Ckssification": ("Classification", r"\bLLMs\s+for\s+\S+"),
    "Ponts": ("Points", r"\bCritical\s+\S+"),
    "Sourees": ("Sources", r"\b\S+\s+for\s+Context\b"),
    "ReAet": ("ReAct", r"\b\S+\s*:\s*Iterative Reasoning\b"),
    "Too!": ("Tool", r"\bGuidelines for \S+\s+Definitions\b"),
    "Al": ("AI", r"^Unit\s+\d+.*\bConversational\s+\S+\s+\d+\s+Periods?\b"),
}
TOKEN = re.compile(r"[\w]+(?:!)?")
PIPELINE_VERSION = 2


@dataclass(frozen=True)
class OCRWord:
    text: str
    confidence: float
    page: int
    block: int
    paragraph: int
    line: int
    box: tuple[int, int, int, int]


@dataclass(frozen=True)
class OCRLine:
    text: str
    page: int
    paragraph: tuple[int, int] | None = None


def preprocess(image):
    image = ImageOps.exif_transpose(image).convert("RGBA")
    background = Image.new("RGBA", image.size, "white")
    background.alpha_composite(image)
    gray = ImageOps.autocontrast(background.convert("L"), cutoff=0.5)
    scale = min(2, 1800 / gray.width, 4500 / max(gray.size))
    if scale > 1.1:
        gray = gray.resize(tuple(round(side * scale) for side in gray.size),
                           Image.Resampling.LANCZOS)
    return gray


def read_words(image, page):
    data = pytesseract.image_to_data(image, config="--oem 3 --psm 6",
                                     output_type=pytesseract.Output.DICT)
    return [
        OCRWord(value.strip(), float(data["conf"][i]), page, data["block_num"][i],
                data["par_num"][i], data["line_num"][i],
                (data["left"][i], data["top"][i],
                 data["left"][i] + data["width"][i], data["top"][i] + data["height"][i]))
        for i, value in enumerate(data["text"]) if value.strip()
    ]


def correction_rules():
    rules = DEFAULT_CORRECTIONS.copy()
    for wrong, rule in json.loads(os.getenv("SYLLABUS_OCR_CORRECTIONS", "{}")).items():
        rules[wrong] = (rule["replacement"], rule["context"])
    return {wrong.casefold(): (replacement, re.compile(context, re.I))
            for wrong, (replacement, context) in rules.items()}


def corrected_line(words, image, rules, findings):
    raw = " ".join(word.text for word in words)
    parts = []
    offset = 0
    for word in words:
        token = TOKEN.search(word.text)
        rule = rules.get(token.group().casefold()) if token else None
        value = word.text
        if rule:
            replacement, context = rule
            start = offset + token.start()
            end = offset + token.end()
            matches_context = any(match.start() <= start and end <= match.end()
                                  for match in context.finditer(raw))
            if matches_context:
                # Re-read the source crop when context and confidence disagree.
                confirmed = word.confidence < 85
                if not confirmed:
                    crop = ImageOps.expand(image.crop(word.box), border=12, fill=255)
                    reread = pytesseract.image_to_string(crop, config="--oem 3 --psm 8")
                    confirmed = reread.strip(" \n\r.,:;").casefold() == replacement.casefold()
                if confirmed:
                    value = word.text[:token.start()] + replacement + word.text[token.end():]
                findings.append({
                    "kind": "ocr_correction" if confirmed else "ocr_correction_review",
                    "page": word.page, "box": list(word.box), "text": word.text,
                    "replacement": replacement, "confidence": word.confidence,
                })
        parts.append(value)
        offset += len(word.text) + 1
    return " ".join(parts)


def ocr_syllabus(image_path, *, correct=True):
    raw_pages = []
    lines = []
    findings = []
    rules = correction_rules() if correct else {}
    with Image.open(image_path) as source:
        for page in range(1, getattr(source, "n_frames", 1) + 1):
            source.seek(page - 1)
            image = preprocess(source)
            words = read_words(image, page)
            raw_lines = []
            for key, group in groupby(words, lambda word: (word.block, word.paragraph, word.line)):
                line_words = sorted(group, key=lambda word: word.box[0])
                raw_lines.append(" ".join(word.text for word in line_words))
                lines.append(OCRLine(corrected_line(line_words, image, rules, findings),
                                     page, key[:2]))
            raw_pages.append("\n".join(raw_lines))
    return "\f".join(raw_pages), lines, findings


def extract_syllabus_image_text(image_path: str) -> str:
    return ocr_syllabus(image_path, correct=False)[0].strip()


def extract_syllabus_image(image_path: str) -> dict:
    raw, lines, findings = ocr_syllabus(image_path)
    result = parse_lines(lines)
    result["full_text"] = raw
    result["findings"] = findings + result["findings"]
    return result


def extract_syllabus_structure(full_text: str) -> dict:
    lines = [OCRLine(line, page) for page, contents in enumerate(full_text.split("\f"), 1)
             for line in contents.splitlines()]
    return {"full_text": full_text, **parse_lines(lines)}


def get_unit_number(value: str) -> int:
    value = value.upper()
    return int(value) if value.isascii() and value.isdecimal() else ROMAN_NUMERALS.get(value, 0)


def clean_line(line):
    return re.sub(r"\s+", " ", line).strip()


def join_lines(parts):
    # Soft hyphens are formatting. Visible hyphens can be meaningful.
    value = "\n".join(parts).replace("\u00ad\n", "").replace("\u00ad", "")
    return re.sub(r"(?<=\w)-\n(?=[a-z])", "-", value).replace("\n", " ")


def split_topics(body):
    """Yield titles and signal punctuation whose role is unclear."""
    start = 0
    quote = None
    depth = 0
    for i, char in enumerate(body):
        if char == quote:
            quote = None
            continue
        if quote:
            continue
        if char in '"“' and ('”' if char == '“' else '"') in body[i + 1:]:
            quote = '”' if char == '“' else '"'
        elif char in "([":
            depth += 1
        elif char in ")]":
            depth = max(0, depth - 1)
        elif char in ",;.?!" and not depth:
            left = body[start:i].strip()
            right = body[i + 1:].lstrip()
            if not left:
                continue
            if not right:
                if char in ",;":
                    yield left, False
                    return
                continue
            if right[0] in ",;":
                continue
            if char == "." and (not body[i + 1].isspace() or re.search(
                    r"(?:\b(?:e\.g|i\.e|etc|vs|Dr|Mr|Fig)|\b[A-Z])$", left, re.I)):
                continue
            starts_title = bool(re.match(r'[“"‘]*(?:[A-Z]|\d)', right))
            if char == "," and re.match(r"[^,;.!?]+,\s*(?:and|or)\s+[^,;.!?]+(?:$|[;.!?])", right, re.I):
                # The Oxford comma provides evidence of a coordinated phrase.
                continue
            if char == "," and not starts_title:
                # Lowercase continuations and conjunctions can belong to a title.
                if not re.match(r"(?:and|or|including|such as)\b", right, re.I):
                    yield None, True
                continue
            if char in ".?!" and not starts_title:
                continue
            yield left + (char if char in "?!" else ""), False
            start = i + 1
    yield body[start:].strip(), bool(quote or depth)


def topic_records(lines, findings):
    groups = []
    for line in lines:
        value = re.sub(r"(?<!\w)‘(?=[A-Z])(?=[^’]*$)", "", line.text)
        explicit = BULLET.match(value) or NUMBERED.match(value)
        value = value[explicit.end():] if explicit else value
        if not groups or explicit:
            groups.append((bool(explicit), []))
        groups[-1][1].append(OCRLine(value, line.page, line.paragraph))

    seen = set()
    topics = []
    for explicit, group in groups:
        if not group:
            continue
        body = join_lines([line.text for line in group])
        for before, after in zip(group, group[1:]):
            if (before.page == after.page and before.paragraph != after.paragraph
                    and not before.text.endswith((",", ";", ".", "?", "!"))):
                findings.append({"kind": "topic_boundary_review", "page": after.page,
                                 "text": f"{before.text} / {after.text}"})
        candidates = [(body, False)] if explicit else split_topics(body)
        for topic, uncertain in candidates:
            if uncertain:
                findings.append({"kind": "topic_boundary_review", "page": group[0].page,
                                 "text": body})
            if not topic:
                continue
            topic = topic.strip().rstrip(",;").strip()
            if topic.startswith(('"', '“')) and topic.endswith(('"', '”')):
                topic = topic[1:-1].strip()
            if topic.endswith(".") and not re.search(r"(?:\b[A-Z]|\b(?:etc|e\.g|i\.e))\.$", topic):
                topic = topic[:-1]
            key = topic.casefold().rstrip(".")
            if key and key not in seen:
                topics.append(topic)
                seen.add(key)
    return topics


def parse_lines(lines):
    units = []
    findings = []
    unit = None
    body = []
    outcomes = []
    in_outcomes = False
    last_number = 0

    def flush():
        if unit is not None:
            unit["topics"] = topic_records(body, findings)
            unit["learning_outcomes"] = [join_lines(parts) for parts in outcomes if any(parts)]
        body.clear()
        outcomes.clear()

    for source in lines:
        line = clean_line(source.text)
        if not line or re.fullmatch(r"(?:page\s+\d+(?:\s+of\s+\d+)?|syllabus)", line, re.I):
            continue
        outcome_heading = OUTCOMES.match(line)
        outcome_intro = OUTCOME_INTRO.match(line)
        heading = None if outcome_heading or outcome_intro else HEADING.match(line)
        if (heading and not heading["title"] and heading["number"]
                and len(heading["number"]) > 1 and not get_unit_number(heading["number"])):
            # A topic such as "Unit Testing" is not a heading.
            heading = None
        if heading:
            flush()
            raw_number = heading["number"] or ""
            number = get_unit_number(raw_number)
            title = heading["title"]
            periods = PERIODS.search(title)
            if periods:
                title = title[:periods.start()].strip()
            alias = DIGIT_ALIASES.get(raw_number.upper())
            if not number and alias == last_number + 1 and title and (
                    periods or re.search(r"[:–—-]", line)):
                number = alias
                findings.append({"kind": "unit_number_inferred", "page": source.page,
                                 "text": line, "unit_number": number})
            if not number or number <= last_number:
                unit = None
                findings.append({"kind": "unit_heading_review", "page": source.page,
                                 "text": line})
                continue
            if number != last_number + 1:
                findings.append({"kind": "unit_sequence_review", "page": source.page,
                                 "text": line})
            last_number = number
            unit = {
                "unit_number": number, "unit_title": title or f"Unit {number}",
                "period_count": int(periods[1]) if periods else None,
                "unit_description": "", "topics": [], "learning_outcomes": [],
            }
            units.append(unit)
            in_outcomes = False
            continue

        if unit is None:
            continue
        if END_SECTION.fullmatch(line):
            flush()
            unit = None
            continue
        if (periods := PERIODS.fullmatch(line)) and not body and not in_outcomes:
            unit["period_count"] = int(periods[1])
            continue
        if (not body and not in_outcomes
                and unit["unit_title"] == f"Unit {unit['unit_number']}"
                and (periods := PERIODS.search(line))):
            unit["unit_title"] = line[:periods.start()].strip()
            unit["period_count"] = int(periods[1])
            continue
        if outcome_heading or outcome_intro:
            in_outcomes = True
            if outcome_heading:
                line = line[outcome_heading.end():].strip()
            if OUTCOME_INTRO.match(line):
                line = line.partition(":")[2].strip()
            if not line:
                continue
        if marker := TOPICS.match(line):
            in_outcomes = False
            line = line[marker.end():].strip()
            if not line:
                continue
        if in_outcomes:
            for part in INLINE_OUTCOME.split(line):
                marker = NUMBERED.match(part) or BULLET.match(part)
                if marker or not outcomes:
                    outcomes.append([part[marker.end():] if marker else part])
                else:
                    outcomes[-1].append(part)
        else:
            body.append(OCRLine(line, source.page, source.paragraph))

    flush()
    return {"units": units, "findings": findings}
