"""A digital signature inside a report's PDF (report/sign.py): an incremental update over the PDF/A
file, which openssl, a separate implementation, verifies over the byte range the file names. It is a
PAdES baseline signature: B-B (the ETSI.CAdES.detached sub-filter, signing-certificate-v2 and no
signing time in the CMS), and B-T with an RFC 3161 token from the tests' own fake authority."""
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
    assert b"/SubFilter /ETSI.CAdES.detached" in out and b"/Filter /Adobe.PPKLite" in out
    assert sig["sub_filter"] == "ETSI.CAdES.detached" and sig["level"] == "B-B"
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


@pytest.mark.skipif(OPENSSL is None, reason="openssl is not on the PATH")
def test_the_cms_carries_what_a_cades_baseline_signature_asks_and_no_signing_time(signer, tmp_path):
    """EN 319 122-1 as PAdES uses it: content type, message digest and signing-certificate-v2 signed (the
    certificate by its SHA-256, issuer and serial), the signing time in the dictionary's /M only."""
    import hashlib

    from cryptography.hazmat.primitives import serialization

    sig = sign.signature_of(sign.sign(_pdf(), "Report signed by the installation", s=signer))
    (tmp_path / "sig.der").write_bytes(sig["cms"])
    printed = subprocess.run([OPENSSL, "cms", "-cmsout", "-print", "-inform", "DER", "-in", str(tmp_path / "sig.der")],
                             capture_output=True, text=True, timeout=60).stdout
    assert "contentType" in printed and "messageDigest" in printed
    assert "signingCertificateV2" in printed and "signingTime" not in printed
    assert re.search(r"unsignedAttrs:\s*<ABSENT>", printed)          # no time stamp without an authority: B-B
    assert re.search(r"cont \[ 4 \]", printed)                         # the issuer as a directoryName
    cert_hash = hashlib.sha256(signer.cert.public_bytes(serialization.Encoding.DER)).digest()
    assert sign._octets(cert_hash) in sig["cms"]                      # the certificate, by its hash
    assert _openssl_verifies(sig, tmp_path)


def test_with_a_time_stamping_authority_the_signature_is_b_t(signer, tmp_path, monkeypatch):
    """With KAPACITET_TSA_URL set, the signature carries an RFC 3161 token over its own value (the
    signature-time-stamp attribute), which verifies against the authority's certificate; an authority
    that cannot be reached leaves a B-B signature."""
    pytest.importorskip("rfc3161ng", reason="the timestamp extra: pip install -e \".[timestamp]\"")
    import hashlib

    from pyasn1.codec.der import decoder
    from pyasn1_modules import rfc5652
    from test_seal_timestamps import GEN_TIME, TSA_URL, FakeTSA

    from kapacitet import tsa

    fake = FakeTSA()
    monkeypatch.setenv(tsa.ENV_URL, TSA_URL)
    monkeypatch.setattr(tsa, "TRANSPORT", fake.transport())
    out = sign.sign(_pdf(), "Sealed, entry 7", s=signer)
    sig = sign.signature_of(out)
    assert sig["level"] == "B-T" and len(fake.requests) == 1
    info, _ = decoder.decode(sig["cms"], asn1Spec=rfc5652.ContentInfo())
    signed_data, _ = decoder.decode(info["content"], asn1Spec=rfc5652.SignedData())
    signer_info = signed_data["signerInfos"][0]
    (stamp,) = [a for a in signer_info["unsignedAttrs"] if str(a["attrType"]) == sign.OID_SIGNATURE_TIME_STAMP]
    token = bytes(stamp["attrValues"][0])
    value = bytes(signer_info["signature"])
    assert tsa.verify(token, hashlib.sha256(value).digest(), fake.cert_pem) == GEN_TIME
    if OPENSSL:
        assert _openssl_verifies(sig, tmp_path)                      # the token is unsigned: the signature holds
    down = FakeTSA(down=True)
    monkeypatch.setattr(tsa, "TRANSPORT", down.transport())
    assert sign.signature_of(sign.sign(_pdf(), "Sealed, entry 8", s=signer))["level"] == "B-B"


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
