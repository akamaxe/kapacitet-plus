"""The report's PDF files as PDF/A-2b (report/pdfa.py, report/pdf.py, report/sign.py).

veraPDF, the validator the PDF/A community maintains, passed every kind of report on 10 December 2026
(version 1.30.4: the project's report in Swedish and English, a request's record, a study's run, a
report with a DSO's letterhead and a signed one) once ReportLab's streams got their end of line. The
first test checks that rule without the validator, so it runs everywhere; the second runs veraPDF itself
where KAPACITET_VERAPDF names its command (verapdf or verapdf.bat), and is skipped elsewhere.
"""
from __future__ import annotations

import os
import re
import subprocess

import pytest

from kapacitet.report import build, pdf

pytestmark = pytest.mark.skipif(not pdf.available(), reason="ReportLab is not installed (the report extra)")


def _record() -> bytes:
    from test_report_records import RECORD

    return build.request_pdf(RECORD, "sv")


def test_every_stream_ends_with_an_end_of_line_outside_its_length():
    """ISO 19005-2, 6.1.7.1: `stream` is followed by CR LF or LF, `endstream` is preceded by an end of
    line, and /Length counts the bytes between them (veraPDF's rule 6.1.7.1-2, which ReportLab's own
    streams broke)."""
    data = _record()
    streams = list(re.finditer(rb"(\d+) 0 obj\s*<<(.*?)>>\s*stream(\r\n|\n)", data, re.S))
    assert len(streams) >= 5
    for m in streams:
        length = re.search(rb"/Length (\d+)", m.group(2))
        if length is None:
            continue
        end = m.end() + int(length.group(1))
        assert data[end:end + 11] in (b"\nendstream\n", b"\nendstream\r") or data[end:end + 12].startswith(b"\r\nendstream"), \
            (m.group(1), data[end:end + 12])


VERAPDF = os.environ.get("KAPACITET_VERAPDF")


@pytest.mark.skipif(not VERAPDF, reason="KAPACITET_VERAPDF does not name veraPDF's command")
def test_verapdf_passes_a_record_as_pdf_a_2b(tmp_path):
    path = tmp_path / "record.pdf"
    path.write_bytes(_record())
    env = dict(os.environ)
    if env.get("JAVA_HOME"):                    # veraPDF's script runs the java it finds on the PATH
        env["PATH"] = os.path.join(env["JAVA_HOME"], "bin") + os.pathsep + env.get("PATH", "")
    r = subprocess.run([VERAPDF, "--flavour", "2b", "--format", "text", str(path)], capture_output=True, text=True,
                       timeout=300, shell=VERAPDF.lower().endswith(".bat"), env=env)
    assert r.stdout.strip().startswith("PASS"), r.stdout + r.stderr
