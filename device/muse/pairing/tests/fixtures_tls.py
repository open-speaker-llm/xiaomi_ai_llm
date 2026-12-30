from datetime import datetime, timedelta, timezone
from pathlib import Path as P

import certifi
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives import serialization as s
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

now = datetime.now(timezone.utc)


def issue(cn, ca=None):
    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    b = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name if ca is None else ca[0].subject)
        .public_key(k.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=ca is None, path_length=None), critical=True)
    )
    if ca is not None:
        b = b.add_extension(
            x509.SubjectAlternativeName([x509.DNSName(cn)]), critical=False
        ).add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
    return b.sign(k if ca is None else ca[1], hashes.SHA256()), k


test = issue("offline test only")
for name in ["pairing.test", "wrong.test"]:
    cert, k = issue(name, test)
    P(name + ".pem").write_bytes(
        cert.public_bytes(s.Encoding.PEM)
        + k.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption())
    )
P("offline-ca.pem").write_bytes(
    P(certifi.where()).read_bytes() + b"\n" + test[0].public_bytes(s.Encoding.PEM)
)
