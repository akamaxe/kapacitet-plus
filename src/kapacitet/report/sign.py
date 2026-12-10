"""A digital signature inside a report's PDF (phase 3 of the report, section 5 of the review of
8-12-2026: "the DSO's brand, signature and seal in the PDF, PDF/A").

A kept report is sealed in the evidence chain by its hash (api/method.report_seals). This is the
other half: a signature that a PDF reader shows and checks on its own, without the evidence chain. It
is the PDF's own kind: a signature field and a signature dictionary with the filter Adobe.PPKLite and
the sub-filter adbe.pkcs7.detached (ISO 32000-1, 12.8), the profile ETSI TS 102 778-2 calls PAdES
Basic. It is written as one more incremental update of the file, so the report above it is still the
same bytes, and its PDF/A-2b identification (report/pdfa.py) stays: the field's widget is printed,
locked and of zero size, with an empty appearance of its own.

The signature itself is a detached CMS (PKCS #7) over the byte range, SHA-256, made by
`cryptography`; the tests check it with openssl, a separate implementation. The key and the
certificate are the DSO's (KAPACITET_REPORT_SIGN_KEY and KAPACITET_REPORT_SIGN_CERT, PEM, with
KAPACITET_REPORT_SIGN_CHAIN for its issuers), or the installation's own beside the seal key
(report_signing_key.pem and report_signing_cert.pem), never in a bundle, a manifest or the repository.
`kapacitet seals report-cert --name "<the DSO>"` makes a self-signed one: a reader then shows the file
intact and the signer as not trusted, which is what a self-signed certificate is.

Not done: PAdES B-B (the ETSI.CAdES.detached sub-filter with the signing-certificate-v2 attribute;
cryptography's builder writes a signing time and no such attribute), a time stamp inside the
signature (the evidence chain holds an RFC 3161 token where KAPACITET_TSA_URL is set) and long-term
validation data.
"""

from __future__ import annotations

import datetime as dt
import os
import re
from dataclasses import dataclass
from pathlib import Path

CONTENTS_BYTES = 16384          # room for the CMS: a certificate chain of a few certificates fits
KEY_FILE = "report_signing_key.pem"
CERT_FILE = "report_signing_cert.pem"
_PLACE = b"/ByteRange [0 0000000000 0000000000 0000000000]"


class SignError(ValueError):
    """The report cannot be signed: no key, or not a file this module can update."""


@dataclass
class Signer:
    key: object
    cert: object
    chain: list
    source: str                 # "dso" (the environment's) or "installation"


def _dir() -> Path:
    from ..seals import key_dir

    return key_dir()


def paths() -> tuple[Path, Path, Path | None, str]:
    """The key, the certificate, the chain (or None) and where they come from."""
    key, cert = os.environ.get("KAPACITET_REPORT_SIGN_KEY"), os.environ.get("KAPACITET_REPORT_SIGN_CERT")
    if key and cert:
        chain = os.environ.get("KAPACITET_REPORT_SIGN_CHAIN")
        return Path(key), Path(cert), Path(chain) if chain else None, "dso"
    return _dir() / KEY_FILE, _dir() / CERT_FILE, None, "installation"


def signer() -> Signer | None:
    """The configured signer, or None where there is no key and certificate to sign with."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    key_path, cert_path, chain_path, source = paths()
    if not (key_path.is_file() and cert_path.is_file()):
        return None
    password = os.environ.get("KAPACITET_REPORT_SIGN_PASSWORD")
    key = serialization.load_pem_private_key(key_path.read_bytes(), password.encode() if password else None)
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    chain = x509.load_pem_x509_certificates(chain_path.read_bytes()) if chain_path and chain_path.is_file() else []
    return Signer(key, cert, chain, source)


def make_certificate(name: str, years: int = 3, replace: bool = False) -> tuple[Path, Path]:
    """A self-signed certificate for signing reports, with its key (ECDSA P-256), beside the seal key.
    The subject names the DSO and says it is self-signed; key usage: digital signature and
    non-repudiation; extended key usage: document signing (RFC 9336)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    from ..atomic import write_text_atomic
    from ..seals import _write_private

    key_path, cert_path = _dir() / KEY_FILE, _dir() / CERT_FILE
    if key_path.exists() and not replace:
        raise SignError(f"a report signing key exists already in {key_path.parent}: pass replace to make another")
    name = (name or "").strip() or "Kapacitet+ installation"
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{name} (report signing, self-signed)"[:64]),
                         x509.NameAttribute(NameOID.ORGANIZATION_NAME, name[:64])])
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=365 * years))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                         crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.ObjectIdentifier("1.3.6.1.5.5.7.3.36")]), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    if not _write_private(key_path, pem, replace=replace):
        raise SignError(f"another process made a report signing key in {key_path.parent} first")
    write_text_atomic(cert_path, cert.public_bytes(serialization.Encoding.PEM).decode("ascii"), encoding="ascii")
    return key_path, cert_path


def describe(s: Signer | None = None) -> dict | None:
    """Who signs, as the API and the CLI say it: the certificate's subject, issuer, validity and SHA-256
    fingerprint, whether it is self-signed and where it comes from. None without a signer."""
    from cryptography.hazmat.primitives import hashes

    s = s if s is not None else signer()
    if s is None:
        return None
    c = s.cert
    return {"subject": c.subject.rfc4514_string(), "issuer": c.issuer.rfc4514_string(),
            "self_signed": c.subject == c.issuer, "source": s.source,
            "not_before": c.not_valid_before_utc.isoformat(), "not_after": c.not_valid_after_utc.isoformat(),
            "sha256": c.fingerprint(hashes.SHA256()).hex()}


def _text(s: str) -> bytes:
    """A PDF text string: a literal one for printable ASCII, UTF-16BE with its byte order mark in hex
    for anything else."""
    if all(32 <= ord(ch) < 127 for ch in s):
        return b"(" + s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("ascii") + b")"
    return b"<FEFF" + s.encode("utf-16-be").hex().upper().encode("ascii") + b">"


def _date(when: dt.datetime) -> bytes:
    when = when.astimezone(dt.timezone.utc)
    return b"(D:" + when.strftime("%Y%m%d%H%M%S").encode() + b"+00'00')"


def _cn(cert) -> str:
    from cryptography.x509.oid import NameOID

    names = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    return str(names[0].value) if names else cert.subject.rfc4514_string()


def sign(data: bytes, reason: str, when: dt.datetime | None = None, location: str = "",
         contact: str = "", s: Signer | None = None) -> bytes:
    """`data` (a report PDF, after report/pdfa.make) with an invisible signature field on its first page
    and the signature over the whole file but its own /Contents, as an incremental update."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.serialization import pkcs7

    s = s if s is not None else signer()
    if s is None:
        raise SignError("no report signing key: set KAPACITET_REPORT_SIGN_KEY and _CERT, or run "
                        "`kapacitet seals report-cert --name \"<the DSO>\"`")
    when = when or dt.datetime.now(dt.timezone.utc)
    tail = data[data.rfind(b"trailer"):]
    m_root, m_info = re.search(rb"/Root (\d+) 0 R", tail), re.search(rb"/Info (\d+) 0 R", tail)
    m_size, m_start = re.search(rb"/Size (\d+)", tail), re.search(rb"startxref\s+(\d+)", tail)
    m_id = re.search(rb"/ID\s*(\[\s*<[0-9a-fA-F]+>\s*<[0-9a-fA-F]+>\s*\])", tail)
    if not (m_root and m_info and m_size and m_start and m_id):
        raise SignError("not a PDF with a classic trailer (/Root, /Info, /Size, /ID and startxref)")
    root, info_n, size, prev = (int(m.group(1)) for m in (m_root, m_info, m_size, m_start))

    def obj(n: int) -> bytes:
        found = list(re.finditer(rb"(?<!\d)" + str(n).encode() + rb" 0 obj\s*(.*?)\s*endobj", data, re.S))
        if not found:
            raise SignError(f"object {n} not found")
        return found[-1].group(1).strip()

    catalog = obj(root)
    if b"/AcroForm" in catalog:
        raise SignError("the file has a form already; this module signs reports, which have none")
    m_pages = re.search(rb"/Pages (\d+) 0 R", catalog)
    kids = re.search(rb"/Kids\s*\[\s*(\d+) 0 R", obj(int(m_pages.group(1)))) if m_pages else None
    if not kids:
        raise SignError("no first page found")
    page_n = int(kids.group(1))
    page = obj(page_n)
    if not (page.startswith(b"<<") and page.endswith(b">>")) or b"/Annots" in page:
        raise SignError("the first page is not a plain dictionary without annotations")
    n_sig, n_widget, n_ap = size, size + 1, size + 2
    sig = (b"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached " + _PLACE
           + b" /Contents <" + b"0" * (2 * CONTENTS_BYTES) + b"> /M " + _date(when)
           + b" /Name " + _text(_cn(s.cert)) + b" /Reason " + _text(reason)
           + (b" /Location " + _text(location) if location else b"")
           + (b" /ContactInfo " + _text(contact) if contact else b"") + b" >>")
    widget = (b"<< /Type /Annot /Subtype /Widget /FT /Sig /T (Report signature) /Rect [0 0 0 0] /F 132 /V "
              + str(n_sig).encode() + b" 0 R /P " + str(page_n).encode() + b" 0 R /AP << /N "
              + str(n_ap).encode() + b" 0 R >> >>")
    appearance = b"<< /Type /XObject /Subtype /Form /BBox [0 0 0 0] /Length 0 >>\nstream\n\nendstream"
    out = bytearray(data if data.endswith(b"\n") else data + b"\n")
    offsets: dict[int, int] = {}

    def add(n: int, body: bytes) -> None:
        offsets[n] = len(out)
        out.extend(str(n).encode() + b" 0 obj\n" + body + b"\nendobj\n")

    add(n_sig, sig)
    add(n_widget, widget)
    add(n_ap, appearance)
    add(page_n, page[:-2].rstrip() + b" /Annots [ " + str(n_widget).encode() + b" 0 R ]\n>>")
    add(root, catalog[:-2].rstrip() + b" /AcroForm << /Fields [ " + str(n_widget).encode()
        + b" 0 R ] /SigFlags 3 >>\n>>")
    xref_at = len(out)
    lines = [b"xref", b"0 1", b"0000000000 65535 f "]
    for n in sorted(offsets):
        lines += [str(n).encode() + b" 1", f"{offsets[n]:010d} 00000 n ".encode()]
    out.extend(b"\n".join(lines) + b"\n")
    out.extend(b"trailer\n<< /Size " + str(size + 3).encode() + b" /Root " + str(root).encode() + b" 0 R /Info "
               + str(info_n).encode() + b" 0 R /ID " + m_id.group(1) + b" /Prev " + str(prev).encode()
               + b" >>\nstartxref\n" + str(xref_at).encode() + b"\n%%EOF\n")
    # the byte range: everything but the hex string of /Contents, its angle brackets included
    at = out.find(_PLACE, offsets[n_sig])
    lt = out.find(b"/Contents <", at) + len(b"/Contents ")
    gt = out.find(b">", lt)
    ranges = b"/ByteRange [0 %d %d %d]" % (lt, gt + 1, len(out) - (gt + 1))
    if len(ranges) > len(_PLACE):
        raise SignError("the file is too large for the byte range's room")
    out[at:at + len(_PLACE)] = ranges.ljust(len(_PLACE), b" ")
    signed = bytes(out[:lt]) + bytes(out[gt + 1:])
    builder = pkcs7.PKCS7SignatureBuilder().set_data(signed).add_signer(s.cert, s.key, hashes.SHA256())
    for c in s.chain:
        builder = builder.add_certificate(c)
    cms = builder.sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature,
                                                    pkcs7.PKCS7Options.Binary, pkcs7.PKCS7Options.NoCapabilities])
    hexed = cms.hex().upper().encode("ascii")
    if len(hexed) > 2 * CONTENTS_BYTES:
        raise SignError(f"the signature takes {len(cms)} bytes, more than the {CONTENTS_BYTES} kept for it")
    out[lt + 1:gt] = hexed.ljust(2 * CONTENTS_BYTES, b"0")
    return bytes(out)


def _der(blob: bytes) -> bytes:
    """The DER element at the start of `blob`, cut at the length its header gives (the hex string of
    /Contents is padded with zeros, and a DER element may end in a zero byte of its own)."""
    if len(blob) < 2:
        return b""
    first = blob[1]
    if first < 0x80:
        return blob[:2 + first]
    n = first & 0x7F
    return blob[:2 + n + int.from_bytes(blob[2:2 + n], "big")]


def signature_of(data: bytes) -> dict | None:
    """The last signature in a PDF: its byte range, whether that covers the whole file but the
    signature's own hex string, the CMS (DER) and the bytes it signs. None where there is none."""
    found = list(re.finditer(rb"/ByteRange \[0 (\d+) (\d+) (\d+)\s*\]\s*/Contents <([0-9A-Fa-f]+)>", data))
    if not found:
        return None
    m = found[-1]
    a, b, c = (int(m.group(i)) for i in (1, 2, 3))
    cms = _der(bytes.fromhex(m.group(4).decode("ascii")))
    covers = data[a:a + 1] == b"<" and data[b - 1:b] == b">" and b + c == len(data) and m.start(4) == a + 1
    return {"byte_range": [0, a, b, c], "covers_file": bool(covers), "cms": cms,
            "signed": data[:a] + data[b:b + c]}
