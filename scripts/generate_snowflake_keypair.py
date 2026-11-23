"""Generate the RSA key pair used by the Snowflake service user.

  python scripts/generate_snowflake_keypair.py

Writes secrets/rsa_key.p8 (private, git-ignored) and prints the public key to paste
into snowflake/01_setup.sql (RSA_PUBLIC_KEY = '...').
"""
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

SECRETS = Path(__file__).resolve().parent.parent / "secrets"


def main() -> None:
    SECRETS.mkdir(exist_ok=True)
    private_path = SECRETS / "rsa_key.p8"
    if private_path.exists():
        raise SystemExit(f"{private_path} already exists — delete it first if you really want a new key.")

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_path.write_bytes(key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ))
    public_pem = key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    body = "".join(line for line in public_pem.splitlines() if "-----" not in line)
    print(f"Private key written to {private_path}\n")
    print("Paste this into 01_setup.sql as RSA_PUBLIC_KEY:\n")
    print(body)


if __name__ == "__main__":
    main()
