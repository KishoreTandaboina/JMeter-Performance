#!/usr/bin/env python3
"""Convert /jmeter-analyze Markdown reports into Word documents for stakeholders.

Each run folder named in the report gets a "Test results dashboard" section with
the JMeter HTML dashboard's APDEX, statistics and error tables, and charts drawn
from the run's results (JTL), so the Word file is the only artifact to share.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

HEADER_FILL = "1F4E78"
RUN_FOLDER = re.compile(r"^\d{8}-\d{6}-[A-Za-z0-9_.-]+$")
RUNS_FOLDER = "excel-html-reports"
INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


# ---------------------------------------------------------------- Markdown ---

@dataclass
class Block:
    kind: str  # heading, para, bullet, number, table, code
    text: str = ""
    level: int = 0
    marker: str = ""
    rows: list | None = None


def _split_row(line: str) -> list[str]:
    cells = line.strip().strip("|").split("|")
    return [cell.strip() for cell in cells]


def parse_markdown(text: str) -> list[Block]:
    """Parse the Markdown subset used by the analysis reports."""
    blocks: list[Block] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or re.fullmatch(r"-{3,}|\*{3,}", stripped):
            i += 1
            continue
        if stripped.startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            blocks.append(Block("code", "\n".join(code)))
            i += 1
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            blocks.append(Block("heading", heading.group(2).strip(), len(heading.group(1))))
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.fullmatch(r"\|?[\s:|-]+\|?", lines[i + 1].strip()):
            rows = [_split_row(stripped)]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_split_row(lines[i]))
                i += 1
            blocks.append(Block("table", rows=rows))
            continue
        indent = len(line) - len(line.lstrip(" "))
        item = re.match(r"^([-*+]|\d+\.)\s+(.*)$", stripped)
        if item:
            body = [item.group(2)]
            i += 1
            # Continuation lines are indented further than the marker and are not new items.
            while i < len(lines) and lines[i].strip() and not lines[i].strip().startswith("|") \
                    and len(lines[i]) - len(lines[i].lstrip(" ")) > indent \
                    and not re.match(r"^([-*+]|\d+\.)\s+", lines[i].strip()):
                body.append(lines[i].strip())
                i += 1
            level = 1 if indent < 2 else 2 if indent < 6 else 3
            if item.group(1)[0].isdigit():
                blocks.append(Block("number", " ".join(body), level, item.group(1)))
            else:
                blocks.append(Block("bullet", " ".join(body), level))
            continue
        para = [stripped]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,6}\s|```|\||([-*+]|\d+\.)\s)", lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        blocks.append(Block("para", " ".join(para)))
    return blocks


def add_inline(paragraph, text: str, bold: bool = False, size: Pt | None = None) -> None:
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            add_inline(paragraph, part[2:-2], bold=True, size=size)
            continue
        if part.startswith("`") and part.endswith("`"):
            run = paragraph.add_run(part[1:-1])
            run.font.name = "Consolas"
            run.font.size = Pt(size.pt - 1) if size else Pt(9)
        else:
            link = re.fullmatch(r"\[([^\]]+)\]\([^)]+\)", part)
            run = paragraph.add_run(link.group(1) if link else part)
            if size:
                run.font.size = size
        run.bold = bold or None


# ------------------------------------------------------------------ Word ----

def shade(cell, fill: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), fill)
    properties.append(shading)


def add_table(document, rows: list[list[str]], font_size: float = 8.5) -> None:
    columns = max(len(row) for row in rows)
    table = document.add_table(rows=len(rows), cols=columns)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for r, row in enumerate(rows):
        header = r == 0
        for c in range(columns):
            cell = table.cell(r, c)
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(0)
            text = row[c] if c < len(row) else ""
            add_inline(paragraph, str(text), bold=header, size=Pt(font_size))
            if header:
                shade(cell, HEADER_FILL)
                for run in paragraph.runs:
                    run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            elif r % 2 == 0:
                shade(cell, "EAF1F8")
    # Repeat the header row on each page.
    header_row = table.rows[0]._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    header_row.append(repeat)
    document.add_paragraph().paragraph_format.space_after = Pt(2)


def add_block(document, block: Block) -> None:
    if block.kind == "heading":
        document.add_heading(re.sub(r"[*`]", "", block.text), level=min(block.level - 1, 4) if block.level > 1 else 0)
    elif block.kind == "para":
        add_inline(document.add_paragraph(), block.text)
    elif block.kind == "bullet":
        style = "List Bullet" if block.level == 1 else f"List Bullet {min(block.level, 3)}"
        add_inline(document.add_paragraph(style=style), block.text)
    elif block.kind == "number":
        # Literal numbers avoid Word continuing one numbering sequence across separate lists.
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.left_indent = Inches(0.3 * block.level)
        paragraph.paragraph_format.first_line_indent = Inches(-0.25)
        paragraph.add_run(f"{block.marker} ")
        add_inline(paragraph, block.text)
    elif block.kind == "table":
        add_table(document, block.rows)
    elif block.kind == "code":
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.left_indent = Inches(0.2)
        run = paragraph.add_run(block.text)
        run.font.name = "Consolas"
        run.font.size = Pt(9)


def add_page_number_footer(section, note: str) -> None:
    paragraph = section.footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(f"{note}    Page ")
    run.font.size = Pt(8)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    number = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    number.append(text)
    field.append(number)
    paragraph._p.append(field)


# --------------------------------------------------------------- Run data ---

def find_runs(markdown: str, reports: Path) -> list[Path]:
    """Run folders whose names appear in the report, in order of first mention.

    Looks in ``reports/excel-html-reports`` and in ``reports`` itself."""
    found = {}
    for root in (reports / RUNS_FOLDER, reports):
        if not root.is_dir():
            continue
        for folder in root.iterdir():
            if folder.name in found or not (folder.is_dir() and RUN_FOLDER.match(folder.name)):
                continue
            match = re.search(re.escape(folder.name) + r"(?![\w])(?!-\d+(?![\w-]))", markdown)
            if match and any(folder.glob("*.jtl")):
                found[folder.name] = (match.start(), folder)
    return [folder for _, folder in sorted(found.values())]


def dashboard_tables(dashboard: Path) -> dict[str, dict]:
    """APDEX, statistics and error tables embedded in the dashboard's dashboard.js."""
    script = dashboard / "content" / "js" / "dashboard.js"
    tables = {}
    if not script.is_file():
        return tables
    text = script.read_text(encoding="utf-8", errors="replace")
    decoder = json.JSONDecoder()
    for match in re.finditer(r'createTable\(\$\("#(\w+)"\),\s*', text):
        try:
            tables[match.group(1)], _ = decoder.raw_decode(text, match.end())
        except ValueError:
            continue
    return tables


def read_jtl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for record in csv.DictReader(stream):
            try:
                rows.append({
                    "ts": int(record["timeStamp"]), "elapsed": int(record["elapsed"]),
                    "label": record["label"], "ok": record["success"].strip().lower() == "true",
                    "threads": int(record.get("allThreads") or 0), "parent": record.get("URL") == "null",
                })
            except (KeyError, ValueError):
                continue
    return rows


def _fmt(value, digits: int = 0) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:,.{digits}f}"
    return f"{value:,}" if isinstance(value, int) else str(value)


def charts(rows: list[dict], folder: Path, title: str) -> list[tuple[Path, str]]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    if not rows:
        return []
    start, end = min(r["ts"] for r in rows), max(r["ts"] + r["elapsed"] for r in rows)
    span = max(1, (end - start) / 1000)
    step = 5 if span <= 600 else 30 if span <= 3600 else 60
    has_parents = any(r["parent"] for r in rows)
    timed = [r for r in rows if r["parent"]] if has_parents else rows
    requests = [r for r in rows if not r["parent"]]
    bucket = lambda r: (r["ts"] - start) // (step * 1000)
    when = lambda b: datetime.fromtimestamp((start + b * step * 1000 + step * 500) / 1000)
    images = []

    def save(fig, name, caption):
        path = folder / name
        fig.autofmt_xdate() if fig.axes and isinstance(fig.axes[0].xaxis.get_major_formatter(), mdates.DateFormatter) else None
        fig.tight_layout()
        fig.savefig(path, dpi=150)
        plt.close(fig)
        images.append((path, caption))

    def time_axes(ax, ylabel):
        ax.set_ylabel(ylabel)
        ax.grid(alpha=0.3)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
        ax.set_xlabel("Local time")

    # Active threads
    threads = defaultdict(int)
    for r in rows:
        threads[bucket(r)] = max(threads[bucket(r)], r["threads"])
    fig, ax = plt.subplots(figsize=(9, 3))
    keys = sorted(threads)
    ax.step([when(b) for b in keys], [threads[b] for b in keys], where="mid", color="#1F4E78")
    ax.fill_between([when(b) for b in keys], [threads[b] for b in keys], step="mid", alpha=0.15, color="#1F4E78")
    time_axes(ax, "Active users")
    ax.set_title(f"Active users over time ({title})")
    save(fig, "threads.png", "Active users (threads) over time.")

    # Response times over time per label
    fig, ax = plt.subplots(figsize=(9, 3.6))
    for label in sorted({r["label"] for r in timed}):
        series = defaultdict(list)
        for r in timed:
            if r["label"] == label:
                series[bucket(r)].append(r["elapsed"])
        keys = sorted(series)
        ax.plot([when(b) for b in keys], [statistics.mean(series[b]) for b in keys], marker=".", label=label)
    time_axes(ax, "Average response time (ms)")
    ax.set_title(f"Response times over time, {step} s average ({'transactions' if has_parents else 'requests'})")
    ax.legend(fontsize=8)
    save(fig, "response_times.png", f"Average response time per {'transaction' if has_parents else 'request'}, "
                                    f"in {step}-second intervals.")

    # Throughput and errors
    hits, errors = defaultdict(int), defaultdict(int)
    for r in requests or rows:
        hits[bucket(r)] += 1
        errors[bucket(r)] += not r["ok"]
    keys = sorted(hits)
    fig, ax = plt.subplots(figsize=(9, 3))
    ax.plot([when(b) for b in keys], [hits[b] / step for b in keys], color="#2E7D32", label="Requests/s")
    ax.plot([when(b) for b in keys], [errors[b] / step for b in keys], color="#C62828", label="Errors/s")
    time_axes(ax, "Per second")
    ax.set_title("Throughput and errors over time")
    ax.legend(fontsize=8)
    save(fig, "throughput.png", f"HTTP requests and errors per second, in {step}-second intervals.")

    # Percentiles per label
    labels = sorted({r["label"] for r in timed})
    def pct(values, p):
        values = sorted(values)
        return values[max(0, -(-len(values) * p // 100) - 1)]
    groups = {label: [r["elapsed"] for r in timed if r["label"] == label] for label in labels}
    measures = {"Average": [statistics.mean(groups[l]) for l in labels], "p90": [pct(groups[l], 90) for l in labels],
                "p95": [pct(groups[l], 95) for l in labels], "p99": [pct(groups[l], 99) for l in labels]}
    fig, ax = plt.subplots(figsize=(9, 0.6 + 0.55 * len(labels) * 1.6))
    height = 0.8 / len(measures)
    for i, (name, values) in enumerate(measures.items()):
        positions = [n + i * height for n in range(len(labels))]
        bars = ax.barh(positions, values, height=height, label=name)
        ax.bar_label(bars, fmt="%.0f", fontsize=7, padding=2)
    ax.set_yticks([n + height * 1.5 for n in range(len(labels))], labels)
    ax.invert_yaxis()
    ax.set_xlabel("Response time (ms)")
    ax.grid(axis="x", alpha=0.3)
    ax.legend(fontsize=8, loc="upper left", bbox_to_anchor=(1.01, 1))
    ax.set_title("Response time summary, whole run (nearest-rank percentiles)")
    save(fig, "percentiles.png", "Average and percentile response times per label over the whole run.")
    return images


def add_run_section(document, folder: Path, work: Path) -> None:
    document.add_heading(f"Test results dashboard: {folder.name}", level=1)
    add_inline(document.add_paragraph(),
               "Tables from the JMeter HTML dashboard for this run, and charts drawn from the same results file. "
               "Dashboard figures cover the whole run, including ramp-up, so they can differ from the "
               "steady-state figures above.")
    dashboard = folder / "dashboard"
    tables = dashboard_tables(dashboard)

    apdex = tables.get("apdexTable")
    if apdex:
        document.add_heading("APDEX (Application Performance Index)", level=2)
        rows = [["Label", "APDEX", "Satisfied up to", "Tolerated up to"]]
        for item in [apdex.get("overall")] + apdex.get("items", []):
            if item:
                score, satisfied, tolerated, label = item["data"]
                rows.append([label, f"{score:.3f}", f"{satisfied} ms", f"{tolerated} ms"])
        add_table(document, rows)

    stats_file = dashboard / "statistics.json"
    if stats_file.is_file():
        stats = json.loads(stats_file.read_text(encoding="utf-8"))
        document.add_heading("Statistics", level=2)
        rows = [["Label", "Samples", "Errors %", "Avg ms", "Min ms", "Max ms", "Median ms", "p90 ms", "p95 ms",
                 "p99 ms", "Req/s", "Recv KB/s"]]
        order = sorted((k for k in stats if k != "Total")) + (["Total"] if "Total" in stats else [])
        for key in order:
            s = stats[key]
            rows.append([s.get("transaction", key), _fmt(s.get("sampleCount")), _fmt(s.get("errorPct"), 2),
                         _fmt(s.get("meanResTime")), _fmt(s.get("minResTime")), _fmt(s.get("maxResTime")),
                         _fmt(s.get("medianResTime")), _fmt(s.get("pct1ResTime")), _fmt(s.get("pct2ResTime")),
                         _fmt(s.get("pct3ResTime")), _fmt(s.get("throughput"), 2),
                         _fmt(s.get("receivedKBytesPerSec"), 1)])
        add_table(document, rows, font_size=8)

    errors = tables.get("errorsTable")
    document.add_heading("Errors", level=2)
    if errors and errors.get("items"):
        rows = [errors.get("titles", ["Type of error", "Number of errors", "% in errors", "% in all samples"])]
        for item in errors["items"]:
            rows.append([f"{v:.2f}%" if isinstance(v, float) else str(v) for v in item["data"]])
        add_table(document, rows)
    else:
        document.add_paragraph("No errors were recorded in this run.")

    jtl = next(iter(sorted(folder.glob("*.jtl"))), None)
    rows = read_jtl(jtl) if jtl else []
    if rows:
        document.add_heading("Charts", level=2)
        images = work / folder.name
        images.mkdir()
        for path, caption in charts(rows, images, folder.name):
            document.add_picture(str(path), width=Inches(6.7))
            document.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            note = document.add_paragraph()
            note.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = note.add_run(caption)
            run.italic = True
            run.font.size = Pt(8)


# ----------------------------------------------------------------- Builder ---

BRANDING_KEYS = ("CLIENT", "PROJECT", "PREPARED_BY", "AUTHOR", "LOGO", "CLASSIFICATION")
DEFAULT_BRANDING = Path("config") / "_report.cfg"


def read_branding(path: Path) -> dict[str, str]:
    """Read report branding (KEY=value); unknown keys are errors so typos are caught."""
    branding = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        key, separator, value = line.partition("=")
        key = key.strip().upper()
        if not separator or key not in BRANDING_KEYS:
            raise ValueError(f"{path}:{number}: expected one of {', '.join(BRANDING_KEYS)} as KEY=value")
        value = value.strip().strip('"')
        if value:
            branding[key] = value
    return branding


WORD_IMAGE_FORMATS = {"PNG", "JPEG", "GIF", "BMP"}


def word_ready_image(path: Path, work: Path) -> Path:
    """The logo as a file Word can embed; other formats (AVIF, WebP, TIFF...) are converted to PNG."""
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(path) as image:
            if image.format in WORD_IMAGE_FORMATS:
                return path
            converted = work / "logo.png"
            image.convert("RGBA").save(converted, "PNG")
            return converted
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"Logo is not a readable image: {path} ({exc})") from exc


def add_cover(document, title: str, branding: dict[str, str], work: Path) -> None:
    logo = branding.get("LOGO")
    if logo:
        path = Path(logo).expanduser()
        if not path.is_file():
            raise ValueError(f"Logo not found: {path}")
        document.add_picture(str(word_ready_image(path, work)), width=Inches(2.0))
        document.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    spacer = document.add_paragraph()
    spacer.paragraph_format.space_before = Pt(90 if logo else 150)
    heading = document.add_heading(title, level=0)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = subtitle.add_run("Performance test report")
    run.font.size = Pt(16)
    run.font.color.rgb = RGBColor(0x1F, 0x4E, 0x78)
    details = [("Client", branding.get("CLIENT")), ("Project", branding.get("PROJECT")),
               ("Prepared by", ", ".join(v for v in (branding.get("AUTHOR"), branding.get("PREPARED_BY")) if v)),
               ("Date", f"{datetime.now():%d %B %Y}")]
    block = document.add_paragraph()
    block.alignment = WD_ALIGN_PARAGRAPH.CENTER
    block.paragraph_format.space_before = Pt(36)
    for label, value in details:
        if value:
            name = block.add_run(f"{label}: ")
            name.bold = True
            block.add_run(f"{value}\n")
    if branding.get("CLASSIFICATION"):
        note = document.add_paragraph()
        note.alignment = WD_ALIGN_PARAGRAPH.CENTER
        note.paragraph_format.space_before = Pt(48)
        run = note.add_run(branding["CLASSIFICATION"])
        run.bold = True
        run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    document.add_page_break()


def build(markdown_path: Path, output: Path | None = None, reports: Path | None = None,
          branding: dict[str, str] | None = None) -> Path:
    markdown = markdown_path.read_text(encoding="utf-8")
    reports = reports or markdown_path.resolve().parent.parent
    output = output or markdown_path.with_suffix(".docx")
    branding = branding or {}
    blocks = parse_markdown(markdown)
    runs = find_runs(markdown, reports)

    document = Document()
    section = document.sections[0]
    section.orientation = WD_ORIENT.PORTRAIT
    for side in ("left_margin", "right_margin"):
        setattr(section, side, Inches(0.7))
    section.top_margin = section.bottom_margin = Inches(0.7)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    # The cover page has no header or footer.
    section.different_first_page_header_footer = True
    header_text = " · ".join(v for v in (branding.get("CLIENT"), branding.get("PROJECT")) if v)
    if header_text:
        header = section.header.paragraphs[0]
        header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        run = header.add_run(header_text)
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor(0x59, 0x59, 0x59)
    footer = " · ".join(v for v in (branding.get("CLASSIFICATION"), "Performance test report",
                                     f"generated {datetime.now():%Y-%m-%d %H:%M}") if v)
    add_page_number_footer(section, footer)

    title = "Performance test report"
    if blocks and blocks[0].kind == "heading" and blocks[0].level == 1:
        title = re.sub(r"[*`]", "", blocks.pop(0).text)

    # The dashboard sections go before the findings, so readers see results before interpretation.
    insert_at = next((i for i, b in enumerate(blocks) if b.kind == "heading" and b.level == 2
                      and re.search(r"findings", b.text, re.IGNORECASE)), len(blocks))
    with tempfile.TemporaryDirectory() as work:
        add_cover(document, title, branding, Path(work))
        for index, block in enumerate(blocks):
            if index == insert_at:
                for folder in runs:
                    add_run_section(document, folder, Path(work))
            add_block(document, block)
        if insert_at == len(blocks):
            for folder in runs:
                add_run_section(document, folder, Path(work))
        document.save(output)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reports", nargs="+", type=Path,
                        help="Analysis .md files, or folders of them (for example reports\\analysis)")
    parser.add_argument("--runs-root", type=Path,
                        help="Folder holding the run folders, directly or in excel-html-reports "
                             "(default: the parent of the report's folder)")
    parser.add_argument("--branding", type=Path,
                        help=f"Branding file (KEY=value: {', '.join(BRANDING_KEYS)}); default {DEFAULT_BRANDING} "
                             "when it exists")
    for key in BRANDING_KEYS:
        parser.add_argument(f"--{key.lower().replace('_', '-')}", dest=key, help=f"Overrides {key} in the branding file")
    args = parser.parse_args(argv)
    branding = {}
    branding_file = args.branding or (DEFAULT_BRANDING if DEFAULT_BRANDING.is_file() else None)
    try:
        if branding_file is not None:
            branding = read_branding(branding_file)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    branding.update({key: getattr(args, key) for key in BRANDING_KEYS if getattr(args, key)})
    files = []
    for path in args.reports:
        files += sorted(path.glob("*.md")) if path.is_dir() else [path]
    if not files:
        print("Error: no Markdown reports found", file=sys.stderr)
        return 1
    status = 0
    for path in files:
        try:
            print(f"Word report: {build(path, reports=args.runs_root, branding=branding)}")
        except (OSError, ValueError) as exc:
            print(f"Error: {path}: {exc}", file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
