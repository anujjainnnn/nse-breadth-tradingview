"""Export TradingView Pine Scripts and guide into TXT and Word (.docx) files."""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
EXPORT_DIR = ROOT / "exports"


def build_docx(sections: list[tuple[str, str]], output_path: Path) -> None:
    paras: list[str] = []
    for text, style in sections:
        for line in text.splitlines():
            esc = escape(line) if line else ""
            if style == "Title":
                paras.append(
                    '<w:p><w:pPr><w:spacing w:after="160"/></w:pPr>'
                    f'<w:r><w:rPr><w:b/><w:sz w:val="32"/></w:rPr><w:t xml:space="preserve">{esc}</w:t></w:r></w:p>'
                )
            elif style == "Heading1":
                paras.append(
                    '<w:p><w:pPr><w:spacing w:before="240" w:after="120"/></w:pPr>'
                    f'<w:r><w:rPr><w:b/><w:sz w:val="26"/><w:color w:val="1F4E79"/></w:rPr>'
                    f'<w:t xml:space="preserve">{esc}</w:t></w:r></w:p>'
                )
            elif style == "Code":
                paras.append(
                    '<w:p><w:pPr><w:spacing w:after="20"/></w:pPr>'
                    '<w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="18"/></w:rPr>'
                    f'<w:t xml:space="preserve">{esc}</w:t></w:r></w:p>'
                )
            else:
                paras.append(
                    '<w:p><w:pPr><w:spacing w:after="80"/></w:pPr>'
                    f'<w:r><w:rPr><w:sz w:val="22"/></w:rPr><w:t xml:space="preserve">{esc}</w:t></w:r></w:p>'
                )

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(paras)}<w:sectPr/></w:body>'
        "</w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )

    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", doc_xml)


def main() -> None:
    EXPORT_DIR.mkdir(exist_ok=True)

    intraday = (ROOT / "pinescript" / "NSE_Breadth_Intraday_Thematic.pine").read_text(encoding="utf-8")
    eod = (ROOT / "pinescript" / "NSE_Breadth_EOD_All_Indices.pine").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    py_script = (ROOT / "scripts" / "generate_breadth.py").read_text(encoding="utf-8")
    yml = (ROOT / ".github" / "workflows" / "update_breadth.yml").read_text(encoding="utf-8")
    reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8")

    (EXPORT_DIR / "1_Intraday_PineScript.txt").write_text(intraday, encoding="utf-8")
    (EXPORT_DIR / "2_EOD_All_Indices_PineScript.txt").write_text(eod, encoding="utf-8")

    bundle = (
        "====================================================================\n"
        "NSE MARKET BREADTH FOR TRADINGVIEW - COMPLETE GUIDE & ALL CODE\n"
        "====================================================================\n\n"
        f"{readme}\n\n"
        "====================================================================\n"
        "PART 1: LIVE INTRADAY PINE SCRIPT (Copy-paste into TradingView Pine Editor)\n"
        "====================================================================\n"
        f"{intraday}\n\n"
        "====================================================================\n"
        "PART 2: DAILY EOD PINE SCRIPT (Pine Seeds - Copy-paste into TradingView)\n"
        "====================================================================\n"
        f"{eod}\n\n"
        "====================================================================\n"
        "PART 3: PYTHON GENERATOR (scripts/generate_breadth.py)\n"
        "====================================================================\n"
        f"{py_script}\n\n"
        "====================================================================\n"
        "PART 4: GITHUB ACTIONS WORKFLOW (.github/workflows/update_breadth.yml)\n"
        "====================================================================\n"
        f"{yml}\n\n"
        "====================================================================\n"
        "PART 5: REQUIREMENTS (requirements.txt)\n"
        "====================================================================\n"
        f"{reqs}\n"
    )
    (EXPORT_DIR / "3_Complete_Guide_And_Scripts.txt").write_text(bundle, encoding="utf-8")

    sections = [
        ("NSE Market Breadth Indicators for TradingView (Hybrid Setup)", "Title"),
        ("Quick Guide & Setup Instructions", "Heading1"),
        (readme, "Body"),
        ("1. Live Intraday Pine Script (Copy-paste into TradingView Pine Editor)", "Heading1"),
        (intraday, "Code"),
        ("2. Daily EOD All-Stocks & Indices Pine Script (Pine Seeds)", "Heading1"),
        (eod, "Code"),
        ("3. Python EOD Breadth Generator (scripts/generate_breadth.py)", "Heading1"),
        (py_script, "Code"),
        ("4. GitHub Actions Daily Auto-Update (.github/workflows/update_breadth.yml)", "Heading1"),
        (yml, "Code"),
    ]
    docx_path = EXPORT_DIR / "NSE_Breadth_TradingView_Complete_Package.docx"
    build_docx(sections, docx_path)
    print("Created:", [p.name for p in sorted(EXPORT_DIR.iterdir())])


if __name__ == "__main__":
    main()
