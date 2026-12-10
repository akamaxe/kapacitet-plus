"""PDF/A-2b's metadata and colour for a report (phase 3 of the report, section 5.6 of the review of
8-12-2026: "PDF/A, the format for archiving: it suits a municipal company that files its cases").

ReportLab writes the fonts embedded and no encryption, which PDF/A asks for, but neither the XMP
metadata nor the output intent. They are added here as an incremental update of the file ReportLab
wrote, which PDF/A allows: an sRGB ICC profile (made by Pillow's littleCMS, nothing downloaded), an
output intent naming it, an XMP packet that says PDF/A-2 conformance B and repeats the information
dictionary's title, author, subject, keywords, tool, producer and dates in its own terms, and the
catalog again with both. Every byte is fixed by the report, so the same report is still the same file.

Validated with veraPDF 1.30.4 on 10 December 2026: every kind of report passes as PDF/A-2b (the
project's in Swedish and English, a request's record, a study's run, one with a DSO's letterhead and
one signed inside, report/sign.py), once ReportLab's streams got an end of line before `endstream`
(report/pdf.py, rule 6.1.7.1-2). tests/test_report_pdfa.py checks that rule everywhere and runs
veraPDF itself where KAPACITET_VERAPDF names its command. Which PDF/A part a DSO's archive asks for is
still to be confirmed with the DSO.
"""

from __future__ import annotations

import re
import struct
from datetime import datetime, timezone
from xml.sax.saxutils import escape

# PDFDocEncoding's characters 0x80-0xA0 (ISO 32000-1, D.2); the rest of the high half is Latin-1
_PDFDOC = {0x80: "•", 0x81: "†", 0x82: "‡", 0x83: "…", 0x84: "—", 0x85: "–", 0x86: "ƒ", 0x87: "⁄", 0x88: "‹",
           0x89: "›", 0x8A: "−", 0x8B: "‰", 0x8C: "„", 0x8D: "“", 0x8E: "”", 0x8F: "‘", 0x90: "’", 0x91: "‚",
           0x92: "™", 0x93: "ﬁ", 0x94: "ﬂ", 0x95: "Ł", 0x96: "Œ", 0x97: "Š", 0x98: "Ÿ", 0x99: "Ž", 0x9A: "ı",
           0x9B: "ł", 0x9C: "œ", 0x9D: "š", 0x9E: "ž", 0xA0: "€"}
_STRING = re.compile(rb"/(\w+)\s*\(((?:\\.|[^\\)])*)\)", re.S)


def _unescape(raw: bytes) -> bytes:
    out = bytearray()
    i = 0
    simple = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
    while i < len(raw):
        c = raw[i]
        if c == 0x5C and i + 1 < len(raw):                    # a backslash
            nxt = raw[i + 1]
            if 0x30 <= nxt <= 0x37:
                j = i + 1
                while j < len(raw) and j < i + 4 and 0x30 <= raw[j] <= 0x37:
                    j += 1
                out.append(int(raw[i + 1:j], 8) & 0xFF)
                i = j
                continue
            out.append(simple.get(nxt, nxt))
            i += 2
            continue
        out.append(c)
        i += 1
    return bytes(out)


def pdf_text(raw: bytes) -> str:
    """A PDF literal string's text: UTF-16BE with its byte order mark, or PDFDocEncoding."""
    data = _unescape(raw)
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be")
    return "".join(_PDFDOC.get(b, chr(b)) for b in data)


def _xmp_date(pdf_date: str) -> str:
    """D:YYYYMMDDHHmmSS+HH'mm' as XMP writes it, YYYY-MM-DDTHH:mm:SS+HH:mm."""
    m = re.match(r"D:(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)(\d\d)(Z|[+-]\d\d'\d\d'?)?", pdf_date)
    if not m:
        return datetime(2000, 1, 1, tzinfo=timezone.utc).isoformat()
    y, mo, d, h, mi, s, tz = m.groups()
    zone = "+00:00" if not tz or tz == "Z" else f"{tz[:3]}:{tz[4:6]}"
    return f"{y}-{mo}-{d}T{h}:{mi}:{s}{zone}"


def srgb_profile() -> bytes:
    """An sRGB ICC profile from Pillow's littleCMS, with its header's date fixed and its id left
    zero (not computed), so that it is the same bytes every time; version 4.2, which PDF/A-2 names."""
    from PIL import ImageCms

    data = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    data[8:12] = bytes([0x04, 0x20, 0x00, 0x00])
    data[24:36] = struct.pack(">6H", 2000, 1, 1, 0, 0, 0)
    data[84:100] = bytes(16)
    return bytes(data)


def xmp(info: dict[str, str], lang: str) -> bytes:
    """The XMP packet: PDF/A-2b, and the information dictionary's entries in XMP's terms."""
    def li(v: str) -> str:
        return escape(v)

    created = _xmp_date(info.get("CreationDate", ""))
    modified = _xmp_date(info.get("ModDate", info.get("CreationDate", "")))
    parts = [
        '<rdf:Description rdf:about="" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/">'
        "<pdfaid:part>2</pdfaid:part><pdfaid:conformance>B</pdfaid:conformance></rdf:Description>",
        '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:format>application/pdf</dc:format>'
        f'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{li(info.get("Title", ""))}</rdf:li></rdf:Alt></dc:title>'
        f'<dc:creator><rdf:Seq><rdf:li>{li(info.get("Author", ""))}</rdf:li></rdf:Seq></dc:creator>'
        f'<dc:description><rdf:Alt><rdf:li xml:lang="x-default">{li(info.get("Subject", ""))}</rdf:li></rdf:Alt></dc:description>'
        f'<dc:language><rdf:Bag><rdf:li>{li(lang)}</rdf:li></rdf:Bag></dc:language>'
        "</rdf:Description>",
        '<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/">'
        f'<xmp:CreatorTool>{li(info.get("Creator", ""))}</xmp:CreatorTool>'
        f"<xmp:CreateDate>{created}</xmp:CreateDate><xmp:ModifyDate>{modified}</xmp:ModifyDate>"
        f"<xmp:MetadataDate>{modified}</xmp:MetadataDate></rdf:Description>",
        '<rdf:Description rdf:about="" xmlns:pdf="http://ns.adobe.com/pdf/1.3/">'
        f'<pdf:Producer>{li(info.get("Producer", ""))}</pdf:Producer>'
        f'<pdf:Keywords>{li(info.get("Keywords", ""))}</pdf:Keywords></rdf:Description>',
    ]
    body = ('<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
            '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            + "".join(parts) + "</rdf:RDF></x:xmpmeta>\n" + " " * 512 + '\n<?xpacket end="w"?>')
    return body.encode("utf-8")


class NotAReportLabFile(ValueError):
    """The bytes are not the classic, uncompressed-structure PDF ReportLab writes."""


def make(data: bytes, lang: str) -> bytes:
    """`data` (a PDF ReportLab wrote) with PDF/A-2b's metadata and output intent added as an
    incremental update."""
    tail = data[data.rfind(b"trailer"):]
    m_root, m_info = re.search(rb"/Root (\d+) 0 R", tail), re.search(rb"/Info (\d+) 0 R", tail)
    m_size, m_start = re.search(rb"/Size (\d+)", tail), re.search(rb"startxref\s+(\d+)", tail)
    m_id = re.search(rb"/ID\s*(\[\s*<[0-9a-fA-F]+>\s*<[0-9a-fA-F]+>\s*\])", tail)
    if not (m_root and m_info and m_size and m_start and m_id):
        raise NotAReportLabFile("no classic trailer with /Root, /Info, /Size, /ID and startxref")
    root, info_n, size, prev = (int(m.group(1)) for m in (m_root, m_info, m_size, m_start))

    def obj(n: int) -> bytes:
        """The object's latest definition: an update defines it again further on."""
        found = list(re.finditer(rb"(?<!\d)" + str(n).encode() + rb" 0 obj\s*(.*?)\s*endobj", data, re.S))
        if not found:
            raise NotAReportLabFile(f"object {n} not found")
        return found[-1].group(1)

    catalog = obj(root).strip()
    if not (catalog.startswith(b"<<") and catalog.endswith(b">>")) or b"/Type /Catalog" not in catalog:
        raise NotAReportLabFile("the root is not a plain catalog dictionary")
    if b"/OutputIntents" in catalog or b"/Metadata" in catalog:
        return data                                            # done already
    info = {k.decode(): pdf_text(v) for k, v in _STRING.findall(obj(info_n))}
    icc = srgb_profile()
    meta = xmp(info, "sv-SE" if lang == "sv" else "en-GB")
    n_icc, n_intent, n_meta = size, size + 1, size + 2
    out = bytearray(data if data.endswith(b"\n") else data + b"\n")
    offsets: dict[int, int] = {}

    def add(n: int, body: bytes) -> None:
        offsets[n] = len(out)
        out.extend(str(n).encode() + b" 0 obj\n" + body + b"\nendobj\n")

    add(n_icc, b"<< /N 3 /Length " + str(len(icc)).encode() + b" >>\nstream\n" + icc + b"\nendstream")
    add(n_intent, b"<< /Type /OutputIntent /S /GTS_PDFA1 /OutputConditionIdentifier (sRGB IEC61966-2.1) "
                  b"/Info (sRGB IEC61966-2.1) /DestOutputProfile " + str(n_icc).encode() + b" 0 R >>")
    add(n_meta, b"<< /Type /Metadata /Subtype /XML /Length " + str(len(meta)).encode() + b" >>\nstream\n" + meta
        + b"\nendstream")
    add(root, catalog[:-2].rstrip() + b" /OutputIntents [ " + str(n_intent).encode() + b" 0 R ] /Metadata "
        + str(n_meta).encode() + b" 0 R\n>>")
    xref_at = len(out)
    lines = [b"xref", b"0 1", b"0000000000 65535 f ", str(root).encode() + b" 1",
             f"{offsets[root]:010d} 00000 n ".encode(), str(size).encode() + b" 3"]
    lines += [f"{offsets[n]:010d} 00000 n ".encode() for n in (n_icc, n_intent, n_meta)]
    out.extend(b"\n".join(lines) + b"\n")
    out.extend(b"trailer\n<< /Size " + str(size + 3).encode() + b" /Root " + str(root).encode() + b" 0 R /Info "
               + str(info_n).encode() + b" 0 R /ID " + m_id.group(1) + b" /Prev " + str(prev).encode()
               + b" >>\nstartxref\n" + str(xref_at).encode() + b"\n%%EOF\n")
    return bytes(out)
