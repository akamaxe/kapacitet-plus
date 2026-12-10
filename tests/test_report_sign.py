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
    # two requests: a first token, over a random hash, names the authority's certificate for the store
    assert sig["level"] == "B-T" and len(fake.requests) == 2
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


def _ca_and_signer(tmp_path, ocsp_url="http://ca.invalid/ocsp", crl_url="http://ca.invalid/root.crl"):
    """A root CA of the test's own and a report signing certificate it issued, which names an OCSP
    responder and a CRL distribution point."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import AuthorityInformationAccessOID, NameOID

    now = dt.datetime.now(dt.timezone.utc)
    root_key = ec.generate_private_key(ec.SECP256R1())
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test CA")])
    root = (x509.CertificateBuilder().subject_name(root_name).issuer_name(root_name).public_key(root_key.public_key())
            .serial_number(1).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=30))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .sign(root_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Exempelnätet AB, report signing")]))
            .issuer_name(root_name).public_key(key.public_key()).serial_number(4711)
            .not_valid_before(now - dt.timedelta(hours=1)).not_valid_after(now + dt.timedelta(days=10))
            .add_extension(x509.AuthorityInformationAccess([x509.AccessDescription(
                AuthorityInformationAccessOID.OCSP, x509.UniformResourceIdentifier(ocsp_url))]), critical=False)
            .add_extension(x509.CRLDistributionPoints([x509.DistributionPoint(
                [x509.UniformResourceIdentifier(crl_url)], None, None, None)]), critical=False)
            .sign(root_key, hashes.SHA256()))
    return root_key, root, sign.Signer(key, cert, [root], "dso")


def _ca_transport(root_key, root, signer, ocsp_ok=True, crl_ok=True, revoked=False):
    import httpx
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.x509 import ocsp

    now = dt.datetime.now(dt.timezone.utc)
    asked = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if request.url.path == "/ocsp":
            if not ocsp_ok:
                return httpx.Response(500)
            req = ocsp.load_der_ocsp_request(request.content)
            assert req.serial_number == signer.cert.serial_number
            resp = (ocsp.OCSPResponseBuilder()
                    .add_response(cert=signer.cert, issuer=root, algorithm=hashes.SHA1(), cert_status=ocsp.OCSPCertStatus.GOOD,
                                  this_update=now - dt.timedelta(minutes=5), next_update=now + dt.timedelta(days=1),
                                  revocation_time=None, revocation_reason=None)
                    .responder_id(ocsp.OCSPResponderEncoding.HASH, root).sign(root_key, hashes.SHA256()))
            return httpx.Response(200, content=resp.public_bytes(serialization.Encoding.DER))
        if request.url.path == "/root.crl" and crl_ok:
            builder = (x509.CertificateRevocationListBuilder().issuer_name(root.subject)
                       .last_update(now - dt.timedelta(hours=1)).next_update(now + dt.timedelta(days=1)))
            if revoked:
                builder = builder.add_revoked_certificate(x509.RevokedCertificateBuilder()
                                                          .serial_number(signer.cert.serial_number)
                                                          .revocation_date(now - dt.timedelta(minutes=30)).build())
            return httpx.Response(200, content=builder.sign(root_key, hashes.SHA256()).public_bytes(serialization.Encoding.DER))
        return httpx.Response(404)

    return httpx.MockTransport(handle), asked


def test_with_the_validation_data_the_signature_is_b_lt(tmp_path, monkeypatch):
    """A certificate issued by a CA: its OCSP answer (or else its CRL) goes into the document security
    store with the certificates of both paths, in the signature's own revision, so the signature covers
    it (a later revision is what Edge's reader calls a change that breaks the signature); without any
    revocation status the store keeps the certificates and the signature stays B-T."""
    pytest.importorskip("rfc3161ng", reason="the timestamp extra: pip install -e \".[timestamp]\"")
    from test_seal_timestamps import TSA_URL, FakeTSA

    from kapacitet import tsa

    root_key, root, signer = _ca_and_signer(tmp_path)
    fake = FakeTSA()
    monkeypatch.setenv(tsa.ENV_URL, TSA_URL)
    monkeypatch.setattr(tsa, "TRANSPORT", fake.transport())

    transport, asked = _ca_transport(root_key, root, signer)
    monkeypatch.setattr(sign, "TRANSPORT", transport)
    rep: dict = {}
    base = _pdf()
    out = sign.sign(base, "Sealed, entry 9", s=signer, report=rep)
    assert rep == {"level": "B-LT", "missing": []} and asked == ["http://ca.invalid/ocsp"]
    sig = sign.signature_of(out)
    assert sig["covers_file"] and sig["level"] == "B-T"                     # the CMS: B-T; the store makes it B-LT
    assert sig["dss"] == {"Certs": 3, "CRLs": 0, "OCSPs": 1}               # the signer, the CA and the authority
    assert b"/Type /DSS" in sig["signed"]                                    # covered by the signature
    assert out.count(b"%%EOF") == base.count(b"%%EOF") + 1                   # in its one revision, nothing after
    if OPENSSL:
        assert _openssl_verifies(sig, tmp_path)

    # the responder down: the CA's CRL instead
    transport, asked = _ca_transport(root_key, root, signer, ocsp_ok=False)
    monkeypatch.setattr(sign, "TRANSPORT", transport)
    rep = {}
    sig = sign.signature_of(sign.sign(_pdf(), "Sealed, entry 10", s=signer, report=rep))
    assert rep["level"] == "B-LT" and sig["dss"] == {"Certs": 3, "CRLs": 1, "OCSPs": 0}

    # neither, or a CRL that lists it: B-T, the certificates kept, and the log says what is missing
    for kwargs in ({"ocsp_ok": False, "crl_ok": False}, {"ocsp_ok": False, "revoked": True}):
        transport, _ = _ca_transport(root_key, root, signer, **kwargs)
        monkeypatch.setattr(sign, "TRANSPORT", transport)
        rep = {}
        sig = sign.signature_of(sign.sign(_pdf(), "Sealed, entry 11", s=signer, report=rep))
        assert rep["level"] == "B-T" and rep["missing"] == ["no revocation status for CN=Exempelnätet AB\\, report signing"]
        assert sig["covers_file"] and sig["dss"] == {"Certs": 3, "CRLs": 0, "OCSPs": 0}
