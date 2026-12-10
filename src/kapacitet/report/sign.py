"""A digital signature inside a report's PDF (phase 3 of the report, section 5 of the review of
8-12-2026: "the DSO's brand, signature and seal in the PDF, PDF/A").

A kept report is sealed in the evidence chain by its hash (api/method.report_seals). This is the
other half: a signature that a PDF reader shows and checks on its own, without the evidence chain. It
is the PDF's own kind: a signature field and a signature dictionary with the filter Adobe.PPKLite and
the sub-filter ETSI.CAdES.detached, the PAdES baseline signature of ETSI EN 319 142-1 at level B-B, and
at level B-T where a time-stamping authority is set (KAPACITET_TSA_URL), and at level B-LT where the
validation data of both can be had. It is written as one more incremental update of the file, so the report above it is still the same bytes, and its PDF/A-2b
identification (report/pdfa.py) stays: the field's widget is printed, locked and of zero size, with an
empty appearance of its own.

The signature itself is a detached CMS SignedData over the byte range, SHA-256, written here in DER with
the standard library (cryptography signs; it has no builder for these attributes). Its signed attributes
are those EN 319 122-1 asks of a CAdES baseline signature: the content type, the message digest and
signing-certificate-v2 (RFC 5035: the signer's certificate by its hash, issuer and serial number), and no
signing time, which PAdES keeps in the dictionary's /M. At level B-T an RFC 3161 token over the signature
value is its unsigned signature-time-stamp attribute (kapacitet/tsa.py, the timestamp extra); where the
authority cannot be reached the signature stays B-B and the log says so. At level B-LT the same update
holds the document security store (DSS, ETSI EN 319 142-1): the certificates of the signer's and of the
authority's paths and, for each that is not a trust anchor, its revocation status as its issuer gives
it, an OCSP response or else a CRL, from the addresses its certificate names, each checked before it goes
in (a GOOD answer signed by the issuer or its responder; a CRL the issuer signed, current, that does not
list it). The store is written before the signature, so the signature covers it, as Acrobat does when it
embeds the revocation status at signing: a store added in a later revision is what the standard also
allows, but Edge's reader, the one Windows opens a PDF with, calls any revision after a signature a
change that breaks it (checked on 10 December 2026). The authority's certificate is learned before
signing from a first token over a random hash, and the real token must come with a certificate the store
holds. Where any of it cannot be had the store keeps what was had, the signature stays B-T and the log
names what is missing. The tests check the signature
with openssl, a separate implementation. The key and the certificate are the DSO's
(KAPACITET_REPORT_SIGN_KEY and KAPACITET_REPORT_SIGN_CERT, PEM, with KAPACITET_REPORT_SIGN_CHAIN for its
issuers), or the installation's own beside the seal key (report_signing_key.pem and
report_signing_cert.pem), never in a bundle, a manifest or the repository. `kapacitet seals report-cert
--name "<the DSO>"` makes a self-signed one: a reader then shows the file intact and the signer as not
trusted, which is what a self-signed certificate is.

Not done: B-LTA (an archive time stamp over the whole file, renewed before its algorithms age).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

TRANSPORT = None                # an httpx transport for the revocation requests (the tests' own)

CONTENTS_BYTES = 16384          # room for the CMS: a certificate chain of a few certificates, and a token, fit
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


# ------------------------------------------------------------------------------ the CMS, in DER

OID_DATA = "1.2.840.113549.1.7.1"
OID_SIGNED_DATA = "1.2.840.113549.1.7.2"
OID_CONTENT_TYPE = "1.2.840.113549.1.9.3"
OID_MESSAGE_DIGEST = "1.2.840.113549.1.9.4"
OID_SIGNING_TIME = "1.2.840.113549.1.9.5"
OID_SIGNING_CERTIFICATE_V2 = "1.2.840.113549.1.9.16.2.47"
OID_SIGNATURE_TIME_STAMP = "1.2.840.113549.1.9.16.2.14"
OID_SHA256 = "2.16.840.1.101.3.4.2.1"
OID_ECDSA_SHA256 = "1.2.840.10045.4.3.2"
OID_RSA_SHA256 = "1.2.840.113549.1.1.11"


def _tlv(tag: int, body: bytes) -> bytes:
    n = len(body)
    if n < 0x80:
        return bytes([tag, n]) + body
    size = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(size)]) + size + body


def _seq(*items: bytes) -> bytes:
    return _tlv(0x30, b"".join(items))


def _set(*items: bytes) -> bytes:
    """A SET OF in DER: its elements in the order of their encodings (X.690, 11.6)."""
    return _tlv(0x31, b"".join(sorted(items)))


def _oid(dotted: str) -> bytes:
    parts = [int(x) for x in dotted.split(".")]
    body = bytearray([40 * parts[0] + parts[1]])
    for p in parts[2:]:
        chunk = [p & 0x7F]
        p >>= 7
        while p:
            chunk.append(0x80 | (p & 0x7F))
            p >>= 7
        body.extend(reversed(chunk))
    return _tlv(0x06, bytes(body))


def _int(v: int) -> bytes:
    return _tlv(0x02, v.to_bytes(max(1, (v.bit_length() + 8) // 8), "big", signed=True))


def _octets(b: bytes) -> bytes:
    return _tlv(0x04, b)


def _attribute(oid: str, value: bytes) -> bytes:
    return _seq(_oid(oid), _set(value))


def _implicit(tag: int, element: bytes) -> bytes:
    """`element` (a SET or a SEQUENCE) with its universal tag replaced by the context tag `tag`."""
    return bytes([tag]) + element[1:]


def _signature_value(key, to_sign: bytes) -> tuple[bytes, bytes]:
    """The signature over `to_sign` and its algorithm identifier, for an EC or an RSA key."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

    if isinstance(key, ec.EllipticCurvePrivateKey):
        return key.sign(to_sign, ec.ECDSA(hashes.SHA256())), _seq(_oid(OID_ECDSA_SHA256))
    if isinstance(key, rsa.RSAPrivateKey):
        return key.sign(to_sign, padding.PKCS1v15(), hashes.SHA256()), _seq(_oid(OID_RSA_SHA256), b"\x05\x00")
    raise SignError(f"a report is signed with an EC or an RSA key, not {type(key).__name__}")


def cades(signed: bytes, s: Signer, timestamp: bool | None = None, got: dict | None = None) -> bytes:
    """A detached CAdES baseline signature over `signed` (CMS SignedData, DER): signed attributes content
    type, message digest and signing-certificate-v2, no signing time; with `timestamp` (by default where
    KAPACITET_TSA_URL is set) an RFC 3161 token over the signature value as its signature-time-stamp,
    which `got`, where given, receives as "token"."""
    from cryptography.hazmat.primitives import serialization

    der = s.cert.public_bytes(serialization.Encoding.DER)
    issuer = s.cert.issuer.public_bytes()
    serial = s.cert.serial_number
    sha256 = _seq(_oid(OID_SHA256))                        # RFC 5754: the parameters absent
    # ESSCertIDv2 (RFC 5035): the hash algorithm is SHA-256, its default, so it is left out; the issuer
    # as a GeneralName's directoryName ([4], explicit, as a Name is a CHOICE) with the serial number
    issuer_serial = _seq(_seq(_tlv(0xA4, issuer)), _int(serial))
    signing_certificate = _seq(_seq(_seq(_octets(hashlib.sha256(der).digest()), issuer_serial)))
    attrs = _set(_attribute(OID_CONTENT_TYPE, _oid(OID_DATA)),
                 _attribute(OID_MESSAGE_DIGEST, _octets(hashlib.sha256(signed).digest())),
                 _attribute(OID_SIGNING_CERTIFICATE_V2, signing_certificate))
    value, algorithm = _signature_value(s.key, attrs)      # over the attributes' SET OF, in DER
    unsigned = b""
    if timestamp if timestamp is not None else bool(os.environ.get("KAPACITET_TSA_URL")):
        from .. import tsa

        try:
            token = tsa.request(hashlib.sha256(value).digest())
            unsigned = _implicit(0xA1, _set(_attribute(OID_SIGNATURE_TIME_STAMP, token)))
            if got is not None:
                got["token"] = token
        except tsa.TimestampError as exc:
            log.warning("the report's signature has no time stamp (PAdES B-B, not B-T): %s", exc)
    signer_info = _seq(_int(1), _seq(issuer, _int(serial)), sha256, _implicit(0xA0, attrs), algorithm,
                       _octets(value), unsigned)
    certificates = [der] + [c.public_bytes(serialization.Encoding.DER) for c in s.chain]
    signed_data = _seq(_int(1), _set(sha256), _seq(_oid(OID_DATA)), _implicit(0xA0, _set(*certificates)),
                       _set(signer_info))
    return _seq(_oid(OID_SIGNED_DATA), _tlv(0xA0, signed_data))


def _trailer(data: bytes) -> tuple[int, int, int, int, bytes]:
    """(root, info, size, startxref, the /ID array) of the file's last trailer."""
    tail = data[data.rfind(b"trailer"):]
    m_root, m_info = re.search(rb"/Root (\d+) 0 R", tail), re.search(rb"/Info (\d+) 0 R", tail)
    m_size, m_start = re.search(rb"/Size (\d+)", tail), re.search(rb"startxref\s+(\d+)", tail)
    m_id = re.search(rb"/ID\s*(\[\s*<[0-9a-fA-F]+>\s*<[0-9a-fA-F]+>\s*\])", tail)
    if not (m_root and m_info and m_size and m_start and m_id):
        raise SignError("not a PDF with a classic trailer (/Root, /Info, /Size, /ID and startxref)")
    root, info_n, size, prev = (int(m.group(1)) for m in (m_root, m_info, m_size, m_start))
    return root, info_n, size, prev, m_id.group(1)


def _obj(data: bytes, n: int) -> bytes:
    """The last definition of object `n`."""
    found = list(re.finditer(rb"(?<!\d)" + str(n).encode() + rb" 0 obj\s*(.*?)\s*endobj", data, re.S))
    if not found:
        raise SignError(f"object {n} not found")
    return found[-1].group(1).strip()


def _update(data: bytes, objects: dict[int, bytes], size: int) -> bytes:
    """`data` with `objects` (number: body) as one incremental update, its xref and a trailer that names
    the one before it."""
    root, info_n, _, prev, file_id = _trailer(data)
    out = bytearray(data if data.endswith(b"\n") else data + b"\n")
    offsets = {}
    for n, body in objects.items():
        offsets[n] = len(out)
        out.extend(str(n).encode() + b" 0 obj\n" + body + b"\nendobj\n")
    xref_at = len(out)
    lines = [b"xref", b"0 1", b"0000000000 65535 f "]
    for n in sorted(offsets):
        lines += [str(n).encode() + b" 1", f"{offsets[n]:010d} 00000 n ".encode()]
    out.extend(b"\n".join(lines) + b"\n")
    out.extend(b"trailer\n<< /Size " + str(size).encode() + b" /Root " + str(root).encode() + b" 0 R /Info "
               + str(info_n).encode() + b" 0 R /ID " + file_id + b" /Prev " + str(prev).encode()
               + b" >>\nstartxref\n" + str(xref_at).encode() + b"\n%%EOF\n")
    return bytes(out)


def sign(data: bytes, reason: str, when: dt.datetime | None = None, location: str = "",
         contact: str = "", s: Signer | None = None, timestamp: bool | None = None,
         report: dict | None = None) -> bytes:
    """`data` (a report PDF, after report/pdfa.make) with an invisible signature field on its first page
    and the signature over the whole file but its own /Contents, as an incremental update: PAdES B-B,
    or B-T with a time stamp (`timestamp`; by default where KAPACITET_TSA_URL is set), and B-LT where the
    validation data of the signer's and the authority's certificates can be had (a further update, the
    DSS). `report`, where given, is filled with the level reached and what kept it lower."""
    s = s if s is not None else signer()
    if s is None:
        raise SignError("no report signing key: set KAPACITET_REPORT_SIGN_KEY and _CERT, or run "
                        "`kapacitet seals report-cert --name \"<the DSO>\"`")
    when = when or dt.datetime.now(dt.timezone.utc)
    root, _, size, _, _ = _trailer(data)

    def obj(n: int) -> bytes:
        return _obj(data, n)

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
    sig = (b"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /ETSI.CAdES.detached " + _PLACE
           + b" /Contents <" + b"0" * (2 * CONTENTS_BYTES) + b"> /M " + _date(when)
           + b" /Name " + _text(_cn(s.cert)) + b" /Reason " + _text(reason)
           + (b" /Location " + _text(location) if location else b"")
           + (b" /ContactInfo " + _text(contact) if contact else b"") + b" >>")
    widget = (b"<< /Type /Annot /Subtype /Widget /FT /Sig /T (Report signature) /Rect [0 0 0 0] /F 132 /V "
              + str(n_sig).encode() + b" 0 R /P " + str(page_n).encode() + b" 0 R /AP << /N "
              + str(n_ap).encode() + b" 0 R >> >>")
    appearance = b"<< /Type /XObject /Subtype /Form /BBox [0 0 0 0] /Length 0 >>\nstream\n\nendstream"
    stamping = timestamp if timestamp is not None else bool(os.environ.get("KAPACITET_TSA_URL"))
    objects = {n_sig: sig, n_widget: widget, n_ap: appearance,
               page_n: page[:-2].rstrip() + b" /Annots [ " + str(n_widget).encode() + b" 0 R ]\n>>"}
    catalog_end = b" /AcroForm << /Fields [ " + str(n_widget).encode() + b" 0 R ] /SigFlags 3 >>"
    next_n, held, missing = size + 3, None, []
    if stamping:
        # B-LT: the validation data of the signer's path and of the authority's, in a store the signature
        # covers; the authority's certificate learned from a first token over a random hash
        from .. import tsa

        try:
            first = tsa.request(hashlib.sha256(b"kapacitet: the authority's certificate " + os.urandom(16)).digest())
        except tsa.TimestampError as exc:
            first, missing = None, [f"the time-stamping authority did not answer ({exc})"]
        if first is not None:
            certs, crls, ocsps, missing = validation_data(s, first)
            store, dss_n = _dss_objects(next_n, certs, crls, ocsps)
            objects.update(store)
            catalog_end += b" /DSS " + str(dss_n).encode() + b" 0 R"
            next_n, held = dss_n + 1, set(certs)
    objects[root] = catalog[:-2].rstrip() + catalog_end + b"\n>>"
    out = bytearray(_update(data, objects, next_n))
    # the byte range: everything but the hex string of /Contents, its angle brackets included
    at = out.find(_PLACE, len(data))
    lt = out.find(b"/Contents <", at) + len(b"/Contents ")
    gt = out.find(b">", lt)
    ranges = b"/ByteRange [0 %d %d %d]" % (lt, gt + 1, len(out) - (gt + 1))
    if len(ranges) > len(_PLACE):
        raise SignError("the file is too large for the byte range's room")
    out[at:at + len(_PLACE)] = ranges.ljust(len(_PLACE), b" ")
    signed = bytes(out[:lt]) + bytes(out[gt + 1:])
    got: dict = {}
    cms = cades(signed, s, timestamp, got)
    hexed = cms.hex().upper().encode("ascii")
    if len(hexed) > 2 * CONTENTS_BYTES:
        raise SignError(f"the signature takes {len(cms)} bytes, more than the {CONTENTS_BYTES} kept for it")
    out[lt + 1:gt] = hexed.ljust(2 * CONTENTS_BYTES, b"0")
    token = got.get("token")
    if token is None:
        level, missing = "B-B", ["no time stamp"]
    else:
        from cryptography.hazmat.primitives import serialization

        # the real token's certificates must be those the store holds (an authority that changed its key
        # between the two tokens leaves the signature B-T)
        for cert in token_certificates(token):
            if held is not None and cert.public_bytes(serialization.Encoding.DER) not in held:
                missing.append(f"the authority signed with {cert.subject.rfc4514_string()}, which the store does not hold")
        if held is None and not missing:
            missing.append("no document security store")
        level = "B-T" if missing else "B-LT"
        if missing:
            log.warning("the report's signature is PAdES B-T, not B-LT: %s", "; ".join(missing))
    if report is not None:
        report.update(level=level, missing=missing)
    return bytes(out)


# ------------------------------------------------------------------------------ B-LT: the validation data

def _children(der: bytes) -> list[bytes]:
    """The elements inside the constructed DER element `der`, each whole (its header and its content)."""
    def header(b: bytes, i: int) -> tuple[int, int]:
        first = b[i + 1]
        if first < 0x80:
            return 2, first
        n = first & 0x7F
        return 2 + n, int.from_bytes(b[i + 2:i + 2 + n], "big")

    h, n = header(der, 0)
    body, out, i = der[h:h + n], [], 0
    while i < len(body):
        hh, nn = header(body, i)
        out.append(body[i:i + hh + nn])
        i += hh + nn
    return out


def token_certificates(token: bytes) -> list:
    """The certificates an RFC 3161 token carries: those of its SignedData (ContentInfo, [0], SignedData,
    its [0] certificates), as cryptography's."""
    from cryptography import x509

    signed_data = _children(_children(token)[1])[0]
    certs = next((e for e in _children(signed_data) if e[0] == 0xA0), None)
    return [x509.load_der_x509_certificate(c) for c in _children(certs) if c[0] == 0x30] if certs else []


def _self_signed(cert) -> bool:
    if cert.subject != cert.issuer:
        return False
    try:
        cert.verify_directly_issued_by(cert)
        return True
    except Exception:  # noqa: BLE001 - another key, or an algorithm cryptography does not check: not an anchor
        return False


def _issuer_of(cert, pool: list):
    """The certificate in `pool` that issued `cert` (its subject and its signature), or None."""
    for c in pool:
        if c.subject == cert.issuer and c is not cert:
            try:
                cert.verify_directly_issued_by(c)
                return c
            except Exception:  # noqa: BLE001 - the same name on another key
                continue
    return None


def _verify(public_key, signature: bytes, data: bytes, algorithm) -> None:
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

    if isinstance(public_key, rsa.RSAPublicKey):
        public_key.verify(signature, data, padding.PKCS1v15(), algorithm)
    elif isinstance(public_key, ec.EllipticCurvePublicKey):
        public_key.verify(signature, data, ec.ECDSA(algorithm))
    else:
        raise SignError(f"a responder's key of type {type(public_key).__name__} is not checked here")


def revocation(cert, issuer, now: dt.datetime | None = None) -> tuple[str, bytes] | None:
    """The revocation status of `cert` as its issuer gives it: ("ocsp", the response) from the OCSP
    responder its certificate names, or else ("crl", the CRL) from its CRL distribution point; each only
    once checked (a successful, GOOD answer for this serial number, signed by the issuer or by a responder
    the issuer certified; a CRL the issuer signed, current, that does not list it). None where neither
    can be had."""
    import httpx
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.x509 import ocsp
    from cryptography.x509.oid import AuthorityInformationAccessOID, ExtensionOID

    now = now or dt.datetime.now(dt.timezone.utc)

    def urls(oid, pick) -> list[str]:
        try:
            return [u for u in pick(cert.extensions.get_extension_for_oid(oid).value)
                    if isinstance(u, str) and u.startswith(("http://", "https://"))]
        except x509.ExtensionNotFound:
            return []

    responders = urls(ExtensionOID.AUTHORITY_INFORMATION_ACCESS, lambda aia: [
        d.access_location.value for d in aia if d.access_method == AuthorityInformationAccessOID.OCSP])
    points = urls(ExtensionOID.CRL_DISTRIBUTION_POINTS, lambda dps: [
        n.value for dp in dps for n in (dp.full_name or []) if isinstance(n, x509.UniformResourceIdentifier)])
    with httpx.Client(transport=TRANSPORT, timeout=15.0, follow_redirects=False) as client:
        for url in responders:
            request = ocsp.OCSPRequestBuilder().add_certificate(cert, issuer, hashes.SHA1()).build()
            try:
                r = client.post(url, content=request.public_bytes(serialization.Encoding.DER),
                                headers={"Content-Type": "application/ocsp-request"})
                resp = ocsp.load_der_ocsp_response(r.content) if r.status_code == 200 else None
            except (httpx.HTTPError, ValueError) as exc:
                log.info("no OCSP answer from %s: %s", url, type(exc).__name__)
                continue
            if (resp is None or resp.response_status != ocsp.OCSPResponseStatus.SUCCESSFUL
                    or resp.serial_number != cert.serial_number or resp.certificate_status != ocsp.OCSPCertStatus.GOOD):
                continue
            for key in [issuer] + [c for c in resp.certificates if _issuer_of(c, [issuer]) is issuer]:
                try:
                    _verify(key.public_key(), resp.signature, resp.tbs_response_bytes, resp.signature_hash_algorithm)
                    return "ocsp", r.content
                except Exception:  # noqa: BLE001 - not this key
                    continue
        for url in points:
            try:
                r = client.get(url)
                crl = x509.load_der_x509_crl(r.content) if r.status_code == 200 else None
            except (httpx.HTTPError, ValueError) as exc:
                log.info("no CRL from %s: %s", url, type(exc).__name__)
                continue
            if (crl is not None and crl.issuer == issuer.subject and crl.is_signature_valid(issuer.public_key())
                    and crl.last_update_utc <= now and (crl.next_update_utc is None or now <= crl.next_update_utc)
                    and crl.get_revoked_certificate_by_serial_number(cert.serial_number) is None):
                return "crl", r.content
    return None


def validation_data(s: Signer, token: bytes) -> tuple[list[bytes], list[bytes], list[bytes], list[str]]:
    """The certificates, CRLs and OCSP responses that validate the signer's certificate and the time-stamp
    token's, for the DSS, and what could not be had (empty: PAdES B-LT). A self-signed certificate is a
    trust anchor and needs no revocation status."""
    from cryptography.hazmat.primitives import serialization

    stamped = token_certificates(token)
    pool = [s.cert, *s.chain, *stamped]
    certs, crls, ocsps, missing, seen = [], [], [], [], set()
    for cert in pool:
        der = cert.public_bytes(serialization.Encoding.DER)
        if der in seen:
            continue
        seen.add(der)
        certs.append(der)
        if _self_signed(cert):
            continue
        name = cert.subject.rfc4514_string()
        issuer = _issuer_of(cert, pool)
        if issuer is None:
            missing.append(f"the issuer of {name} is not in the signature")
            continue
        status = revocation(cert, issuer)
        if status is None:
            missing.append(f"no revocation status for {name}")
        else:
            (crls if status[0] == "crl" else ocsps).append(status[1])
    return certs, crls, ocsps, missing


def _dss_objects(first: int, certs: list[bytes], crls: list[bytes], ocsps: list[bytes]) -> tuple[dict[int, bytes], int]:
    """The objects of a document security store (ISO 32000-2, 12.8.4.3; ETSI EN 319 142-1), numbered from
    `first`: each certificate, CRL and OCSP response a stream, then the store itself, whose number is
    returned with them (the catalog names it)."""
    objects: dict[int, bytes] = {}
    refs: dict[bytes, list[int]] = {b"Certs": [], b"CRLs": [], b"OCSPs": []}
    n = first
    for key, blobs in ((b"Certs", certs), (b"CRLs", crls), (b"OCSPs", ocsps)):
        for blob in blobs:
            objects[n] = b"<< /Length " + str(len(blob)).encode() + b" >>\nstream\n" + blob + b"\nendstream"
            refs[key].append(n)
            n += 1
    objects[n] = (b"<< /Type /DSS" + b"".join(b" /" + k + b" [ " + b" ".join(b"%d 0 R" % r for r in v) + b" ]"
                                                for k, v in refs.items() if v) + b" >>")
    return objects, n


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
    signature's own hex string (its document security store included), the CMS (DER),
    the bytes it signs, the sub-filter, the level its CMS shows (B-B, or B-T with a time stamp) and what the
    store holds ({"Certs", "CRLs", "OCSPs"}: counts; None without one). None where there is no signature."""
    found = list(re.finditer(rb"/ByteRange \[0 (\d+) (\d+) (\d+)\s*\]\s*/Contents <([0-9A-Fa-f]+)>", data))
    if not found:
        return None
    m = found[-1]
    a, b, c = (int(m.group(i)) for i in (1, 2, 3))
    cms = _der(bytes.fromhex(m.group(4).decode("ascii")))
    covers = data[a:a + 1] == b"<" and data[b - 1:b] == b">" and b + c == len(data) and m.start(4) == a + 1
    sub = re.findall(rb"/SubFilter /([A-Za-z0-9.]+)", data[:a])
    # the level, by what the CMS carries: a signature-time-stamp attribute is B-T, signing-certificate-v2
    # without it B-B (the identifiers' DER is not met elsewhere in a signature)
    level = ("B-T" if _oid(OID_SIGNATURE_TIME_STAMP) in cms else
             "B-B" if _oid(OID_SIGNING_CERTIFICATE_V2) in cms else None)
    stores = list(re.finditer(rb"/Type /DSS(.*?)>>", data, re.S))
    store = stores[-1] if stores else None
    counts = {k: len(re.findall(rb"\d+ 0 R", m2.group(1))) if (m2 := re.search(rb"/" + k.encode() + rb" \[(.*?)\]",
                                                                               store.group(1), re.S)) else 0
              for k in ("Certs", "CRLs", "OCSPs")} if store else None
    return {"byte_range": [0, a, b, c], "covers_file": bool(covers), "cms": cms,
            "signed": data[:a] + data[b:b + c], "sub_filter": sub[-1].decode("ascii") if sub else None,
            "level": level, "dss": counts}
