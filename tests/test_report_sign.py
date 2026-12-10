"""A digital signature inside a report's PDF (report/sign.py): an incremental update over the PDF/A
file, which openssl, a separate implementation, verifies over the byte range the file names."""
from __future__ import annotations

import datetime as dt
import io
import re
import shutil
import subprocess

import pytest

from kapacitet.report import pdfa, sign

reportlab = pytest.importorskip("reportlab")
OPENSSL = shutil.which("openssl")


def _pdf() -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, invariant=1)
    c.setTitle("Kapacitetsrapport")
    c.setAuthor("Kapacitet+")
    c.drawString(72, 720, "Kapacitet: 371 kW statisk, 538 kW timstudie")
    c.showPage()
    c.drawString(72, 720, "Sida 2")
    c.save()
    return pdfa.make(buf.getvalue(), "sv")


@pytest.fixture()
def signer(tmp_path, monkeypatch):
    monkeypatch.setenv("KAPACITET_SEAL_KEY_DIR", str(tmp_path / "keys"))
    monkeypatch.delenv("KAPACITET_REPORT_SIGN_KEY", raising=False)
    monkeypatch.delenv("KAPACITET_REPORT_SIGN_CERT", raising=False)
    from kapacitet import seals

    monkeypatch.setattr(seals, "key_dir", lambda: tmp_path / "keys")
    assert sign.signer() is None
    sign.make_certificate("Exempelnätet AB")
    s = sign.signer()
    assert s is not None and s.source == "installation"
    return s


def _openssl_verifies(sig: dict, tmp_path) -> bool:
    (tmp_path / "sig.der").write_bytes(sig["cms"])
    (tmp_path / "signed.bin").write_bytes(sig["signed"])
    r = subprocess.run([OPENSSL, "cms", "-verify", "-binary", "-inform", "DER", "-in", str(tmp_path / "sig.der"),
                        "-content", str(tmp_path / "signed.bin"), "-noverify", "-out", str(tmp_path / "out.bin")],
                       capture_output=True, text=True, timeout=60)
    return r.returncode == 0 and "Verification successful" in (r.stderr + r.stdout)


def test_the_signature_is_an_update_over_the_whole_file_and_keeps_the_pdfa_identification(signer):
    base = _pdf()
    when = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)
    out = sign.sign(base, "Förseglad i beviskedjan, post 7", when=when, location="Stockholm", s=signer)
    assert out.startswith(base)                       # the report above it is the same bytes
    sig = sign.signature_of(out)
    assert sig is not None and sig["covers_file"]
    assert b"/SubFilter /adbe.pkcs7.detached" in out and b"/Filter /Adobe.PPKLite" in out
    assert b"/M (D:20261210120000+00'00')" in out
    # the catalog's last definition keeps PDF/A's metadata and output intent, and names the form
    root = int(re.findall(rb"/Root (\d+) 0 R", out)[-1])
    catalog = re.findall(rb"(?<!\d)" + str(root).encode() + rb" 0 obj\s*(.*?)\s*endobj", out, re.S)[-1]
    assert b"/Metadata" in catalog and b"/OutputIntents" in catalog and b"/SigFlags 3" in catalog
    # the widget is printed and locked, of zero size, with an appearance of its own (PDF/A asks for one)
    assert b"/F 132" in out and b"/Rect [0 0 0 0]" in out and b"/AP << /N" in out
    # a non-ASCII reason is a UTF-16 text string
    assert b"<FEFF" in out
    assert sign.describe(signer)["self_signed"] is True


@pytest.mark.skipif(OPENSSL is None, reason="openssl is not on the PATH")
def test_openssl_verifies_the_signature_and_refuses_a_changed_byte(signer, tmp_path):
    out = sign.sign(_pdf(), "Report signed by the installation", s=signer)
    sig = sign.signature_of(out)
    assert _openssl_verifies(sig, tmp_path)
    # one byte of the report changed: the same signature no longer holds
    i = out.find(b"Sida 2")
    tampered = out[:i] + b"Sids" + out[i + 4:]
    assert not _openssl_verifies(sign.signature_of(tampered), tmp_path)


def test_a_signed_file_is_not_signed_again_and_no_key_is_said_as_such(signer, tmp_path, monkeypatch):
    out = sign.sign(_pdf(), "first", s=signer)
    with pytest.raises(sign.SignError, match="form already"):
        sign.sign(out, "second", s=signer)
    with pytest.raises(sign.SignError, match="exists already"):
        sign.make_certificate("Another")
    from kapacitet import seals

    monkeypatch.setattr(seals, "key_dir", lambda: tmp_path / "none")
    with pytest.raises(sign.SignError, match="no report signing key"):
        sign.sign(_pdf(), "x")
