"""Verify the installed LDAP client against a disposable, loopback-only OpenLDAP server."""

import secrets
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from coyote_api.infra.integrations.ldap import LdapManager


@pytest.fixture(scope="module")
def directory(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[tuple[Path, dict[str, int], str]]:
    """Create a private CA, test account and database, then listen on two local ports."""
    root = tmp_path_factory.mktemp("directory")
    cert = root / "directory.pem"
    key = root / "directory.key"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    db = root / "db"
    db.mkdir()
    config = root / "slapd.conf"
    config.write_text(
        "include /etc/ldap/schema/core.schema\n"
        "modulepath /usr/lib/ldap\nmoduleload back_mdb\n"
        f"pidfile {root}/pid\nargsfile {root}/args\n"
        f"TLSCertificateFile {cert}\nTLSCertificateKeyFile {key}\n"
        f'database mdb\nsuffix "dc=example"\ndirectory {db}\n'
        "access to attrs=userPassword by anonymous auth by * none\n"
        "access to * by * read\n",
        encoding="utf-8",
    )
    password = secrets.token_urlsafe(24)
    subprocess.run(
        ["slapadd", "-f", str(config)],
        input="dn: dc=example\nobjectClass: organization\nobjectClass: dcObject\n"
        "dc: example\no: Example\n\ndn: cn=operator,dc=example\nobjectClass: person\n"
        f"cn: operator\nsn: Example\nuserPassword: {password}\n",
        text=True,
        check=True,
        capture_output=True,
    )
    with socket.socket() as plain, socket.socket() as encrypted:
        plain.bind(("127.0.0.1", 0))
        encrypted.bind(("127.0.0.1", 0))
        ports = {"ldap": plain.getsockname()[1], "ldaps": encrypted.getsockname()[1]}
    listeners = " ".join(f"{scheme}://127.0.0.1:{port}" for scheme, port in ports.items())
    with subprocess.Popen(["slapd", "-f", str(config), "-h", listeners, "-d", "stats"]) as server:
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and server.poll() is None:
                try:
                    with socket.create_connection(("127.0.0.1", ports["ldap"]), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                pytest.fail("Disposable directory failed to start")
            yield cert, ports, password
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()


@pytest.mark.parametrize("scheme", ["ldap", "ldaps"])
def test_directory_trust_and_authentication(directory, scheme):
    """Verify valid, invalid and unknown identities plus rejection of an untrusted issuer."""
    cert, ports, password = directory
    settings = {
        "LDAP_HOST": f"{scheme}://localhost:{ports[scheme]}",
        "LDAP_USE_TLS": True,
        "LDAP_VERIFY_CERT": True,
    }
    client = LdapManager()
    client.init_from_config({**settings, "LDAP_CA_CERTS_FILE": str(cert)})
    assert client.authenticate("operator", password, "dc=example", "cn")
    assert not client.authenticate("operator", password + "x", "dc=example", "cn")
    assert not client.authenticate("unknown", password, "dc=example", "cn")
    client.init_from_config(settings)
    assert not client.authenticate("operator", password, "dc=example", "cn")
    client.init_from_config(
        {
            **settings,
            "LDAP_HOST": f"{scheme}://127.0.0.1:{ports[scheme]}",
            "LDAP_CA_CERTS_FILE": str(cert),
        }
    )
    assert not client.authenticate("operator", password, "dc=example", "cn")
