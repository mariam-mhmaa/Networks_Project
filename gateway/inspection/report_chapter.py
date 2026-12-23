"""Render the measured inspection chapter and original engineering diagrams.

Reads existing evidence only. Requires reportlab and Pillow for publication
output; never opens a station, runs a campaign or changes device configuration.
"""

import argparse
import html
from pathlib import Path
import re
import shutil


def diagrams():
    from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
    from reportlab.lib.colors import HexColor
    blue, ink = HexColor("#eaf1f7"), HexColor("#16324a")

    def drawing(height):
        return Drawing(470, height)

    def label(d, x, y, text, size=9, anchor="middle"):
        for index, line in enumerate(text.split("\n")):
            d.add(String(x, y - index * 12, line, fontName="Helvetica", fontSize=size,
                         fillColor=ink, textAnchor=anchor))

    def box(d, x, y, width, height, text):
        d.add(Rect(x, y, width, height, fillColor=blue, strokeColor=ink, rx=5, ry=5))
        label(d, x + width / 2, y + height / 2 + (5 if "\n" in text else -3), text)

    def arrow(d, x1, y1, x2, y2):
        import math
        d.add(Line(x1, y1, x2, y2, strokeColor=ink))
        angle = math.atan2(y2 - y1, x2 - x1)
        points = [x2, y2, x2 - 7 * math.cos(angle - .4), y2 - 7 * math.sin(angle - .4),
                  x2 - 7 * math.cos(angle + .4), y2 - 7 * math.sin(angle + .4)]
        d.add(Polygon(points, fillColor=ink, strokeColor=ink))

    architecture = drawing(225)
    box(architecture, 5, 135, 135, 55, "Gateway BClient\nBounded Controller")
    box(architecture, 170, 135, 125, 55, "TCP / MQTT / Modbus\nCarrier adapters")
    box(architecture, 325, 135, 140, 55, "ESP32 B protocol\nIDs / history / admission")
    arrow(architecture, 140, 163, 170, 163)
    arrow(architecture, 295, 163, 325, 163)
    box(architecture, 325, 40, 140, 55, "B application\nTimer and PASS/FAIL")
    arrow(architecture, 395, 135, 395, 95)
    label(architecture, 205, 95, "Same application contract on every carrier")
    label(architecture, 175, 65, "Gateway validates matching outcomes;\nB alone computes verdicts")

    state = drawing(250)
    box(state, 5, 180, 135, 45, "Idle / unconfigured")
    box(state, 175, 180, 120, 45, "Configured / idle")
    box(state, 340, 180, 125, 45, "Accepted / busy")
    arrow(state, 140, 202, 175, 202)
    arrow(state, 295, 202, 340, 202)
    label(state, 155, 235, "CONFIGURE", 7)
    label(state, 319, 235, "INSPECT", 7)
    box(state, 340, 75, 125, 55, "Completed\nResult cached")
    arrow(state, 402, 180, 402, 130)
    label(state, 397, 151, "Timer finishes", 8, "end")
    arrow(state, 340, 102, 235, 102)
    arrow(state, 235, 102, 235, 180)
    label(state, 272, 88, "Ready for next job", 8)
    box(state, 5, 65, 160, 65, "Same boot, link lost:\nowned timer continues;\nhistory retained")
    label(state, 235, 34, "CLOSE requires idle. Reboot discards RAM history and changes boot ID.")
    label(state, 235, 18, "Rejections never become product FAIL; duplicate requests never restart work.", 8)

    def sequence(rows, note):
        height = 95 + len(rows) * 35
        d = drawing(height)
        box(d, 15, height - 38, 125, 30, "Gateway controller")
        box(d, 330, height - 38, 125, 30, "ESP32 B")
        d.add(Line(78, 35, 78, height - 38, strokeColor=ink, strokeDashArray=[3, 3]))
        d.add(Line(392, 35, 392, height - 38, strokeColor=ink, strokeDashArray=[3, 3]))
        for i, (direction, text) in enumerate(rows):
            y = height - 65 - i * 35
            if direction == "right":
                arrow(d, 78, y, 392, y)
            elif direction == "left":
                arrow(d, 392, y, 78, y)
            label(d, 235, y + 7, text, 8)
        label(d, 235, 12, note, 8)
        return d

    normal = sequence([("right", "CONFIGURE: runtime duration, N, K; identified command"),
                       ("left", "RECEIVED / ACCEPTED / COMPLETED: settings and version"),
                       ("right", "INSPECT: unchanged job / part / boot / batch / run"),
                       ("left", "RECEIVED: message recorded"),
                       ("left", "ACCEPTED: settings frozen; timer starts"),
                       ("left", "COMPLETED: B-generated verdict and matching result")],
                      "Transport ACK or register-write success is not the inspection verdict.")
    duplicate = sequence([("right", "INSPECT job X: first valid admission"),
                          ("left", "ACCEPTED: execution counter increases once"),
                          ("right", "Same job X while busy: unchanged request"),
                          ("left", "Existing IN_PROGRESS: timer is not restarted"),
                          ("left", "COMPLETED: result cached"),
                          ("right", "Replay job X after completion"),
                          ("left", "Same cached result: execution counter unchanged")],
                         "Changed contents under the same ID are a conflict, not a new job.")
    reboot = sequence([("right", "INSPECT job X addressed to boot A"),
                       ("left", "ACCEPTED: owned work in RAM"),
                       ("none", "Physical EN reset: RAM history lost"),
                       ("left", "Fresh greeting: boot B differs from boot A"),
                       ("none", "Old job X stays UNRESOLVED; replay is fenced"),
                       ("right", "Explicit fresh run and CONFIGURE for boot B"),
                       ("right", "Fresh job Y"),
                       ("left", "Matching COMPLETED; duplicate count 1 -> 1; CLOSE")],
                      "Fresh readiness is recovery; lost old work is not silently reexecuted.")
    return {"architecture": architecture, "state-machine": state, "normal-sequence": normal,
            "duplicate-sequence": duplicate, "reboot-sequence": reboot}


def render_pdf(chapter, assets, destination):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="BodyReport", fontName="Times-Roman", fontSize=10.5,
                              leading=14, spaceAfter=6, alignment=TA_LEFT))
    for name, size in (("Title", 19), ("Heading1", 15), ("Heading2", 12)):
        styles[name].fontName = "Times-Bold"
        styles[name].fontSize = size
        styles[name].textColor = colors.black
        styles[name].keepWithNext = True
    cell = ParagraphStyle("ReportCell", parent=styles["BodyReport"], fontSize=8.3, leading=10, spaceAfter=0)
    figures = diagrams()

    def inline(text):
        value = html.escape(text)
        value = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m:
                       '<link href="' + html.escape(m[2] if m[2].startswith("http") else
                       "https://github.com/mariam-mhmaa/Networks_Project/blob/milestone2/inspection-migration/docs/" + m[2], quote=True) +
                       '">' + m[1] + '</link>', value)
        return value

    blocks, paragraph, rows = [], [], []

    def flush():
        if paragraph:
            blocks.append(Paragraph(inline(" ".join(paragraph)), styles["BodyReport"]))
            paragraph.clear()
        if rows:
            width = 6.3 * inch
            count = len(rows[0])
            # Give prose columns room while keeping the seven-column result
            # table legible inside portrait margins.
            weights = ([1.25, 1, .8, .85, .85, .85, .85] if count == 7 else
                       [1.1, 1, 1, 1.8] if count == 4 else [1] * count)
            widths = [width * weight / sum(weights) for weight in weights]
            data = [[Paragraph(inline(value), cell) for value in row] for row in rows]
            table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
            table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6edf4")),
                                       ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#d9d9d9")),
                                       ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                       ("TOPPADDING", (0, 0), (-1, -1), 5),
                                       ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
            blocks.extend((table, Spacer(1, 9)))
            rows.clear()

    for line in chapter.read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            if paragraph:
                flush()
            if not re.fullmatch(r"[| :\-]+", line):
                rows.append([value.strip() for value in line.strip("|").split("|")])
        elif line.startswith("#"):
            flush()
            level = len(line) - len(line.lstrip("#"))
            blocks.append(Paragraph(inline(line.lstrip("# ")), styles["Title" if level == 1 else "Heading1"]))
        elif line.startswith("!["):
            flush()
            match = re.match(r"!\[(.*?)\]\((.*?)\)", line)
            file = assets / Path(match[2]).name
            if file.suffix == ".svg":
                drawing = figures[file.stem]
                scale = .9 if file.stem == "reboot-sequence" else .94
                drawing.scale(scale, scale)
                drawing.width *= scale
                drawing.height *= scale
                exhibit = drawing
            else:
                from PIL import Image as PillowImage
                with PillowImage.open(file) as image:
                    width, height = image.size
                exhibit = Image(str(file), width=6.3 * inch, height=6.3 * inch * height / width)
            blocks.append(KeepTogether([exhibit, Paragraph(inline(match[1]), cell)]))
            blocks.append(Spacer(1, 8))
        elif not line.strip():
            flush()
        elif line.startswith("- "):
            flush()
            blocks.append(Paragraph(inline(line[2:]), styles["BodyReport"], bulletText="-"))
        else:
            paragraph.append(line.strip())
    flush()

    def footer(canvas, doc):
        canvas.setFont("Times-Roman", 9)
        canvas.drawString(inch, .55 * inch, "MCT431 - Inspection chapter - standalone evidence")
        canvas.drawRightString(7.5 * inch, .55 * inch, str(doc.page))
    destination.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(destination), pagesize=(8.5 * inch, 11 * inch),
                      leftMargin=inch, rightMargin=inch, topMargin=.7 * inch,
                      bottomMargin=.85 * inch, title="ESP32 B inspection subsystem").build(
                          blocks, onFirstPage=footer, onLaterPages=footer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--chapter", type=Path, required=True)
    parser.add_argument("--pdf", type=Path, required=True)
    args = parser.parse_args()
    args.assets.mkdir(parents=True, exist_ok=True)
    from reportlab.graphics import renderSVG
    for name, drawing in diagrams().items():
        renderSVG.drawToFile(drawing, str(args.assets / (name + ".svg")))
    sources = {"runs/analysis-physical-selected-02/latency.png": "latency.png",
               "runs/analysis-physical-all-02/completion.png": "all-attempts-completion.png",
               "logical-recovery.png": "logical-recovery.png",
               "per-job.csv": "per-job.csv", "per-run.csv": "per-run.csv",
               "runtime-resources.csv": "runtime-resources.csv"}
    for source, target in sources.items():
        shutil.copy2(args.evidence / source, args.assets / target)
    render_pdf(args.chapter, args.assets, args.pdf)
    print(str(args.pdf))


if __name__ == "__main__":
    main()
