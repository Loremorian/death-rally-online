import datetime
import hashlib
import os
from pathlib import Path
import ssl
import subprocess
import tempfile


def server_context(directory, cert=None, key=None):
    if bool(cert) != bool(key):
        raise ValueError("Укажите и --cert, и --key.")
    if not cert:
        cert = directory / "identity.pem"
        if not cert.exists():
            with tempfile.TemporaryDirectory(dir=directory) as tmp:
                tmp = Path(tmp)
                if os.name == "nt":
                    from cryptography import x509
                    from cryptography.hazmat.primitives import hashes, serialization
                    from cryptography.hazmat.primitives.asymmetric import ec
                    secret = ec.generate_private_key(ec.SECP256R1())
                    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Death Rally")])
                    now = datetime.datetime.now(datetime.timezone.utc)
                    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                                   .public_key(secret.public_key()).serial_number(x509.random_serial_number())
                                   .not_valid_before(now-datetime.timedelta(days=1))
                                   .not_valid_after(now+datetime.timedelta(days=3650)).sign(secret, hashes.SHA256()))
                    pem = certificate.public_bytes(serialization.Encoding.PEM) + secret.private_bytes(
                        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                else:
                    subprocess.run(["openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:P-256",
                                    "-nodes","-days","3650","-subj","/CN=Death Rally","-keyout",str(tmp/"key"),
                                    "-out",str(tmp/"cert")], check=True, stdout=subprocess.DEVNULL)
                    pem = (tmp/"cert").read_bytes() + (tmp/"key").read_bytes()
                staging = tmp/"identity"
                staging.write_bytes(pem)
                staging.chmod(0o600)
                try:
                    os.link(staging, cert)
                except FileExistsError:
                    pass
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    pem = Path(cert).read_text("ascii").split("-----END CERTIFICATE-----", 1)[0] + "-----END CERTIFICATE-----"
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
    return context, fingerprint
