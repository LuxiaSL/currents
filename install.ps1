# Currents installer for Windows: the node binary and the client into ~\.local\bin, no admin rights, no Rust.
#
# The command to run it: https://github.com/SauersML/currents#install
#
# Saved as a file: install.ps1 [-Tag TAG] [-From DIR]
#   -Tag TAG   install that release (default: the latest one; a prerelease only this way)
#   -From DIR  install from a directory holding the release files (CI's own build); no GitHub lookups. Its signature is
#              checked if it has one (release.sigstore.json); with -Tag it must be that release's
# Before anything is installed, the files' signature is checked: built by this repository's build.yml from that release's tag.
# Re-running upgrades in place, also what was installed when Currents was called islandmail: that name's commands go on
# working, and its folder is used where it is. macOS and Linux: install.sh.
param([string]$Tag = "", [string]$From = "")

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # Windows PowerShell's progress bar slows downloads many times over
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$Repo = $(if ($env:CURRENTS_REPO) { $env:CURRENTS_REPO } else { "SauersML/currents" })
$BinDir = Join-Path $HOME ".local\bin"
$ShareName = "currents"
if (-not (Test-Path (Join-Path $HOME ".local\share\currents")) -and (Test-Path (Join-Path $HOME ".local\share\islandmail"))) { $ShareName = "islandmail" }
$Share = Join-Path $HOME ".local\share\$ShareName"

function Die([string]$msg) { Write-Host "currents install: $msg" -ForegroundColor Red; throw "currents install: $msg" }
# A native command's exit code, its output dropped. Windows PowerShell turns native stderr into errors, which
# "Stop" would throw on, so this runs with "Continue".
function Quiet([string]$exe, [string[]]$rest) {
    $eap = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try { & $exe @rest *> $null } finally { $ErrorActionPreference = $eap }
    $LASTEXITCODE
}

# A release file, into $tmp.
function Get-ReleaseFile([string]$f) {
    if ($From) {
        if (-not (Test-Path (Join-Path $From $f))) { Die "$From has no $f" }
        Copy-Item (Join-Path $From $f) (Join-Path $tmp $f)
    } else {
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 300 "https://github.com/$Repo/releases/download/$Tag/$f" -OutFile (Join-Path $tmp $f)
    }
}

# A Python environment in $venv with what pip is told in $what (uv when present: much faster than venv + pip).
function New-Venv([string]$venv, [string[]]$what) {
    $noPackage = "could not get the Python package 'cryptography' from pypi.org. Behind a company proxy: set `$env:HTTPS_PROXY to it and run the same line again, or ask those who run the network for the address of its own package index (`$env:PIP_INDEX_URL, for uv `$env:UV_INDEX_URL)"
    $vpy = Join-Path $venv "Scripts\python.exe"
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        if (-not (Test-Path $vpy) -and (Quiet uv @("venv", "-q", $venv)) -ne 0) { Die "uv venv $venv failed" }
        if ((Quiet uv (@("pip", "install", "-q", "--python", $vpy) + $what)) -ne 0) { Die $noPackage }
    } else {
        if (-not (Test-Path $vpy)) {
            # python.exe may be the Microsoft Store stub, which runs nothing: try each candidate.
            $made = $false
            foreach ($cand in @(@("py", "-3"), @("python"), @("python3"))) {
                if (-not (Get-Command $cand[0] -ErrorAction SilentlyContinue)) { continue }
                $pargs = @($cand | Select-Object -Skip 1)
                if ((Quiet $cand[0] ($pargs + @("-c", "import sys; sys.exit(sys.version_info < (3, 9))"))) -ne 0) { continue }
                if ((Quiet $cand[0] ($pargs + @("-m", "venv", $venv))) -eq 0) { $made = $true; break }
            }
            if (-not $made) { Die "Currents needs Python 3.9 or newer, and there is none here. This installs it without admin rights: winget install --scope user Python.Python.3.12   (or take it from https://www.python.org). Then open a new PowerShell and run the same line again" }
        }
        if ((Quiet $vpy (@("-m", "pip", "install", "-q", "--disable-pip-version-check", "--cache-dir", (Join-Path $tmp "pip")) + $what)) -ne 0) { Die $noPackage }
    }
}

$CheckRelease = @'
"""Was this release really built by the repository's own build.yml, from the release's tag?

    python check_release.py --repo OWNER/NAME [--tag TAG] DIR FILE...

DIR holds the release's files and release.sigstore.json, the signature that build.yml publishes with them (a Sigstore
bundle of GitHub's build attestation). Prints one line: who built it, or why not. Exit code 0 only if every FILE is right.
Without --tag, any release's tag will do, and the line names it.

install.sh and install.ps1 carry a copy of this file, so that there is nothing more to download and trust:
change it here, then run python3 .github/embed_check.py. It needs Python 3.9 and `cryptography`, as the client does, and no
network. The steps are those of Sigstore's client specification for a bundle with an entry in the Rekor log
(https://github.com/sigstore/architecture-docs/blob/main/client-spec.md); tests/release_signature.py changes each part.
"""
import argparse
import base64
import calendar
import datetime
import hashlib
import json
import os
import re
import struct
import sys

BUNDLE = "release.sigstore.json"
WORKFLOW = ".github/workflows/build.yml"
# GitHub's fixed numbers of a repository and its owner: they stay when a name changes, and nobody else gets them.
IDS = {"SauersML/currents": ("1427634154", "123714540")}

# Sigstore's public instance, from https://github.com/sigstore/root-signing/blob/main/targets/trusted_root.json: its two
# certificates, the key of the log of certificates and the key of the log of signatures (Rekor).
ROOTS = {
    "root": (
        "MIIB9zCCAXygAwIBAgIUALZNAPFdxHPwjeDloDwyYChAO/4wCgYIKoZIzj0EAwMwKjEVMBMGA1UEChMMc2lnc3RvcmUuZGV2"
        "MREwDwYDVQQDEwhzaWdzdG9yZTAeFw0yMTEwMDcxMzU2NTlaFw0zMTEwMDUxMzU2NThaMCoxFTATBgNVBAoTDHNpZ3N0b3Jl"
        "LmRldjERMA8GA1UEAxMIc2lnc3RvcmUwdjAQBgcqhkjOPQIBBgUrgQQAIgNiAAT7XeFT4rb3PQGwS4IajtLk3/OlnpgangaB"
        "clYpsYBr5i+4ynB07ceb3LP0OIOZdxexX69c5iVuyJRQ+Hz05yi+UF3uBWAlHpiS5sh0+H2GHE7SXrk1EC5m1Tr19L9gg92j"
        "YzBhMA4GA1UdDwEB/wQEAwIBBjAPBgNVHRMBAf8EBTADAQH/MB0GA1UdDgQWBBRYwB5fkUWlZql6zJChkyLQKsXF+jAfBgNV"
        "HSMEGDAWgBRYwB5fkUWlZql6zJChkyLQKsXF+jAKBggqhkjOPQQDAwNpADBmAjEAj1nHeXZp+13NWBNa+EDsDP8G1WWg1tCM"
        "WP/WHPqpaVo0jhsweNFZgSs0eE7wYI4qAjEA2WB9ot98sIkoF3vZYdd3/VtWB5b9TNMea7Ix/stJ5TfcLLeABLE4BNJOsQ4v"
        "nBHJ"),
    "issuer": (
        "MIICGjCCAaGgAwIBAgIUALnViVfnU0brJasmRkHrn/UnfaQwCgYIKoZIzj0EAwMwKjEVMBMGA1UEChMMc2lnc3RvcmUuZGV2"
        "MREwDwYDVQQDEwhzaWdzdG9yZTAeFw0yMjA0MTMyMDA2MTVaFw0zMTEwMDUxMzU2NThaMDcxFTATBgNVBAoTDHNpZ3N0b3Jl"
        "LmRldjEeMBwGA1UEAxMVc2lnc3RvcmUtaW50ZXJtZWRpYXRlMHYwEAYHKoZIzj0CAQYFK4EEACIDYgAE8RVS/ysH+NOvuDZy"
        "PIZtilgUF9NlarYpAd9HP1vBBH1U5CV77LSS7s0ZiH4nE7Hv7ptS6LvvR/STk798LVgMzLlJ4HeIfF3tHSaexLcYpSASr1kS"
        "0N/RgBJz/9jWCiXno3sweTAOBgNVHQ8BAf8EBAMCAQYwEwYDVR0lBAwwCgYIKwYBBQUHAwMwEgYDVR0TAQH/BAgwBgEB/wIB"
        "ADAdBgNVHQ4EFgQU39Ppz1YkEZb5qNjpKFWixi4YZD8wHwYDVR0jBBgwFoAUWMAeX5FFpWapesyQoZMi0CrFxfowCgYIKoZI"
        "zj0EAwMDZwAwZAIwPCsQK4DYiZYDPIaDi5HFKnfxXx6ASSVmERfsynYBiX2X6SJRnZU84/9DZdnFvvxmAjBOt6QpBlc4J/0D"
        "xvkTCqpclvziL6BCCPnjdlIB3Pu3BxsPmygUY7Ii2zbdCdliiow="),
    "certificate_log": (
        "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEiPSlFi0CmFTfEjCUqF9HuCEcYXNKAaYalIJmBZ8yyezPjTqhxrKBpMnaocVt"
        "LJBI1eM3uXnQzQGAJdJ4gs9Fyw=="),
    "log": (
        "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE2G2Y+2tabdTV5BcGiBIx0a9fAFwrkBbmLSGtks4L3qX6yYY0zufBnhC8Ur/i"
        "y55GhWP/9A/bY2LhC30M9+RYtw=="),
    "log_name": "rekor.sigstore.dev",
}

# The releases from before release.sigstore.json was published: the SHA-256 of each one's SHA256SUMS. Each was checked on
# 2026-12-25 with gh attestation verify: built by build.yml from its tag (up to v0.4.4 as SauersML/islandmail).
OLD = {
    "v0.5.2": "8251cb8e231d0d9be0a5d3902310a823b31fc7e83f524377aba3956a23da0d96",
    "v0.5.1": "0a5e846084666026f5e722407b659ed5a152bfdaf7b3768e968d0f51555601df",
    "v0.5.0": "56c5b7cb8c6592abcb69e18539420298d9da7c4b57fb689a631d003b439b0162",
    "v0.4.4": "45cfaa7ec107af5b50602f6f371dd134927fa9936c6d89bcb39ecf8defb47de9",
    "v0.4.3": "2a1351be9de7712c8961feff309549872872b036cc89cc9f5a754cd6d7c30440",
    "v0.4.2": "d42ce97fa854b915f6a68995507c2934cd9ab38b5cd4c91cbe10973c15d58428",
    "v0.4.1": "4a64166d95dc904d9f005de00e3bc4079156605549d0a4d379362867771eb76a",
    "v0.4.0": "fc570b32674247b5cd049046e2c56fe9a54bacd773723602fe69ddf4b29c3818",
    "v0.3.0": "e88d521dd1615e05087b6b0e8972b6a60f2d3cff843b1822a6915dad6d87855a",
    "v0.2.5": "709fd3a346cc75e4cb66cf4f755d36814265c1a933a3657064cde76819f78373",
    "v0.2.4": "17449c0501bbd7ea5aec53da02659373c41a7c04fa7588f2ca2fe6575841a479",
    "v0.2.3": "8a9fdb15d5f936eefc4b8a02779601b7d4771e6a537b661e5461ad7f38df8433",
    "v0.2.2": "42f7cea5438f3e15aec0913f4c6ecbce340053899f120589e3c069aef1e5acce",
    "v0.2.1": "21f7761fd0b066f0c69cb29677429568f98bd2a2cd304a9172291e0a632f49ff",
    "v0.2.0": "f8c80046a998d134488df4d7948b5d2911fe43cc8f7e5ca373666ec94da9cacb",
    "v0.1.1": "a067dd4ec60f698b876714cd8128b08258ceb3ef80b49a2ae3f74bc4bbde1951",
    "v0.1.0": "7b56169ad514e89ff1a24626608d26b561b5d1651c1d342d955de5d9487fce8a",
}


class Refused(Exception):
    pass


def need(ok, why):
    if not ok:
        raise Refused(why)


def b64(text):
    return base64.b64decode(text, validate=True)


def sha256(data):
    return hashlib.sha256(data).digest()


def signed(key, signature, data, why):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    need(isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, ec.SECP256R1), why + " (another kind of key)")
    try:
        key.verify(signature, data, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise Refused(why) from None


def log_time(entry, body, key, key_id):
    """When the log took the entry: the log's signature over the entry with its time (the inclusion promise)."""
    at = int(entry["integratedTime"])
    promise = {"body": base64.b64encode(body).decode(), "integratedTime": at, "logID": key_id.hex(), "logIndex": int(entry["logIndex"])}
    signed(key, b64(entry["inclusionPromise"]["signedEntryTimestamp"]),
           json.dumps(promise, sort_keys=True, separators=(",", ":")).encode(), "the log did not sign its entry's time")
    return datetime.datetime.fromtimestamp(at, datetime.timezone.utc)


def in_log(entry, body, key, key_id, name):
    """The entry is in the log: the path from it to the root of the log's tree (RFC 6962), and the log's signature on that root."""
    proof = entry["inclusionProof"]
    index, size, path = int(proof["logIndex"]), int(proof["treeSize"]), [b64(h) for h in proof["hashes"]]
    need(0 <= index < size and all(len(h) == 32 for h in path), "its place in the log is impossible")
    inner = (index ^ (size - 1)).bit_length()
    need(len(path) == inner + bin(index >> inner).count("1"), "its path in the log has the wrong length")
    node = sha256(b"\0" + body)
    for i, other in enumerate(path):
        node = sha256(b"\1" + (node + other if i < inner and not index >> i & 1 else other + node))
    need(node == b64(proof["rootHash"]), "it is not in the log")
    # The signed state of the log: name, size and root, an empty line, then signatures "- NAME BASE64" (with a long dash).
    note = proof["checkpoint"]["envelope"]
    need(note.count("\n\n") == 1, "the log's state can't be read")
    text, signatures = note.split("\n\n")
    lines = text.split("\n")
    need(len(lines) >= 3 and lines[0].startswith(name + " - "), "the log's state is another log's")
    need(lines[1] == str(size) and b64(lines[2]) == node, "the log's state is not the one of this entry")
    mine = [s for n, s in re.findall("^\u2014 (\\S+) (\\S+)$", signatures, re.M) if n == name and b64(s)[:4] == key_id[:4]]
    need(len(mine) == 1, "the log did not sign its state")
    signed(key, b64(mine[0])[4:], (text + "\n").encode(), "the log did not sign its state")


def certificate_logged(cert, issuer, key, key_id):
    """The certificate is in the public log of certificates: that log's signed promise inside it (RFC 6962, 3.2)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.x509.certificate_transparency import LogEntryType, Version
    why = "its certificate is not in the log of certificates"
    try:
        promises = list(cert.extensions.get_extension_for_class(x509.PrecertificateSignedCertificateTimestamps).value)
    except x509.ExtensionNotFound:
        raise Refused(why) from None
    need(len(promises) == 1, why)
    p = promises[0]
    need(p.log_id == key_id and p.version == Version.v1 and p.entry_type == LogEntryType.PRE_CERTIFICATE
         and isinstance(p.signature_hash_algorithm, hashes.SHA256), why)
    ms = calendar.timegm(p.timestamp.timetuple()) * 1000 + p.timestamp.microsecond // 1000
    of = sha256(issuer.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))
    tbs = cert.tbs_precertificate_bytes
    signed(key, p.signature, struct.pack("!BBQH", 0, 0, ms, 1) + of + struct.pack("!I", len(tbs))[1:] + tbs
           + struct.pack("!H", len(p.extension_bytes)) + p.extension_bytes, why)


def certificate_right(cert, issuer, root, at):
    """The certificate comes from Sigstore, was valid when the log took the entry, and is one for signing programs."""
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature
    from cryptography.x509.oid import ExtendedKeyUsageOID, ExtensionOID
    for c, by in ((root, root), (issuer, root), (cert, issuer)):
        try:
            c.verify_directly_issued_by(by)
        except (InvalidSignature, ValueError, TypeError):
            raise Refused("its certificate is not from Sigstore") from None
        need(c.not_valid_before_utc <= at <= c.not_valid_after_utc, "its certificate was not valid when it was signed")
    known = (ExtensionOID.KEY_USAGE, ExtensionOID.EXTENDED_KEY_USAGE, ExtensionOID.SUBJECT_ALTERNATIVE_NAME, ExtensionOID.BASIC_CONSTRAINTS)
    need(all(e.oid in known for e in cert.extensions if e.critical), "its certificate asks for something unknown")
    try:
        use = cert.extensions.get_extension_for_class(x509.KeyUsage).value
        purpose = list(cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value)
    except x509.ExtensionNotFound:
        raise Refused("its certificate is not one for signing programs") from None
    ca = [e.value.ca for e in cert.extensions if e.oid == ExtensionOID.BASIC_CONSTRAINTS]
    need(use.digital_signature and not use.key_cert_sign and purpose == [ExtendedKeyUsageOID.CODE_SIGNING] and not any(ca),
         "its certificate is not one for signing programs")


def built_by(cert, repo, tag):
    """The build that got the certificate, as GitHub told Sigstore (https://github.com/sigstore/fulcio/blob/main/docs/oid-info.md)."""
    from cryptography import x509

    def said(number):
        oid = x509.ObjectIdentifier("1.3.6.1.4.1.57264.1.%d" % number)
        try:
            der = cert.extensions.get_extension_for_oid(oid).value.value
        except x509.ExtensionNotFound:
            raise Refused("its certificate doesn't say who built it") from None
        n, start = der[1], 2   # a DER UTF8String
        if n == 0x81:
            n, start = der[2], 3
        need(der[0] == 0x0c and (n < 0x80 or start == 3) and len(der) == start + n, "its certificate doesn't say who built it")
        return der[start:].decode()

    home = "https://github.com/" + repo
    need(said(8) == "https://token.actions.githubusercontent.com", "it was not signed by a build on GitHub")
    need(said(12) == home, "it was built by %s, not by %s" % (said(12), home))
    if repo in IDS:
        need((said(15), said(17)) == IDS[repo], "it was built by another repository with the name " + repo)
    ref = said(14)
    m = re.fullmatch("refs/tags/(v[0-9][0-9A-Za-z.+-]*)", ref)
    need(m, "it was built from %s, which is not a release's tag" % ref)
    need(tag in (None, m.group(1)), "its signature is for %s, not for %s" % (m.group(1), tag))
    signer = "%s/%s@%s" % (home, WORKFLOW, ref)
    names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    uris = [n.value for n in names if isinstance(n, x509.UniformResourceIdentifier)]
    need(len(list(names)) == 1 and uris == [signer] and said(9) == signer and said(18) == signer,
         "it was built by %s, not by %s" % (", ".join(uris) or "something without an address", signer))
    need(said(11) == "github-hosted", "it was not built on one of GitHub's own computers")
    return m.group(1)


def check_bundle(bundle, digests, repo, tag, roots=None):
    """The tag that `bundle` proves for these files ({name: SHA-256 in hex}); Refused if it proves none, or not `tag`."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    roots = roots or ROOTS
    need(bundle["mediaType"] in ("application/vnd.dev.sigstore.bundle.v0.3+json", "application/vnd.dev.sigstore.bundle+json;version=0.3"),
         "its signature is of a kind this check doesn't know")
    material, envelope = bundle["verificationMaterial"], bundle["dsseEnvelope"]
    cert_der = b64(material["certificate"]["rawBytes"])
    cert = x509.load_der_x509_certificate(cert_der)
    root, issuer = (x509.load_der_x509_certificate(b64(roots[k])) for k in ("root", "issuer"))
    entries = material.get("tlogEntries") or []
    need(len(entries) == 1, "it has no entry in the public log of signatures" if not entries else "it has more than one log entry")
    entry = entries[0]
    need(entry["kindVersion"] == {"kind": "dsse", "version": "0.0.1"}, "its log entry is of a kind this check doesn't know")

    # The log: it signed the entry with its time, and the entry is in it.
    log_key, log_id = serialization.load_der_public_key(b64(roots["log"])), sha256(b64(roots["log"]))
    need(b64(entry["logId"]["keyId"]) == log_id, "its log entry is from another log")
    body = b64(entry["canonicalizedBody"])
    at = log_time(entry, body, log_key, log_id)
    in_log(entry, body, log_key, log_id, roots["log_name"])

    # The certificate: from Sigstore, valid at that time, in the log of certificates, and given to the right build.
    certificate_right(cert, issuer, root, at)
    ct = b64(roots["certificate_log"])
    certificate_logged(cert, issuer, serialization.load_der_public_key(ct), sha256(ct))
    tag = built_by(cert, repo, tag)

    # The signature: made with the certificate's key over what is stated, and the log's entry is about this very signature.
    need(len(envelope["signatures"]) == 1, "it doesn't have exactly one signature")
    signature, kind, stated = envelope["signatures"][0]["sig"], envelope["payloadType"], b64(envelope["payload"])
    need(kind == "application/vnd.in-toto+json", "what it states is of a kind this check doesn't know")
    signed(cert.public_key(), b64(signature), b"DSSEv1 %d %s %d %s" % (len(kind), kind.encode(), len(stated), stated),
           "what it states was changed after it was signed")
    logged = json.loads(body)
    pem = cert.public_bytes(serialization.Encoding.PEM)
    need((logged["kind"], logged["apiVersion"]) == ("dsse", "0.0.1")
         and logged["spec"]["payloadHash"] == {"algorithm": "sha256", "value": sha256(stated).hex()}
         and [(b64(s["signature"]), b64(s["verifier"])) for s in logged["spec"]["signatures"]] == [(b64(signature), pem)],
         "its log entry is about another signature")

    # What is stated: these files, by name and content.
    statement = json.loads(stated)
    need((statement["_type"], statement["predicateType"]) == ("https://in-toto.io/Statement/v1", "https://slsa.dev/provenance/v1"),
         "what it states is of a kind this check doesn't know")
    names = [s["name"] for s in statement["subject"]]
    need(len(names) == len(set(names)), "it names a file twice")
    right = {s["name"]: s["digest"]["sha256"] for s in statement["subject"]}
    need(digests, "there is no file to check")
    for name, digest in digests.items():
        need(name in right, "%s is not among the files that were signed" % name)
        need(digest == right[name], "%s is not the file that was signed" % name)
    return tag


def check_old(folder, digests, tag):
    """A release from before the bundles: its SHA256SUMS is the one known here, and the files are those it lists."""
    with open(os.path.join(folder, "SHA256SUMS"), "rb") as f:
        sums = f.read()
    need(sha256(sums).hex() == OLD[tag], "its SHA256SUMS is not the one %s was published with" % tag)
    right = {}
    for line in sums.decode().splitlines():
        digest, name = line.split(None, 1)
        right[name.lstrip("*")] = digest
    for name, digest in digests.items():
        need(name == "SHA256SUMS" or right.get(name) == digest, "%s is not the file %s was published with" % (name, tag))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--tag")
    ap.add_argument("folder")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    try:
        digests = {}
        for name in a.files:
            with open(os.path.join(a.folder, name), "rb") as f:
                digests[name] = sha256(f.read()).hex()
        path = os.path.join(a.folder, BUNDLE)
        if not os.path.exists(path) and a.repo in IDS and a.tag in OLD:
            check_old(a.folder, digests, a.tag)
            print("%s is from before releases came with a signature file; its files are the ones it was published with" % a.tag)
            return 0
        need(os.path.exists(path), "it has no signature (%s)" % BUNDLE)
        with open(path, "rb") as f:
            bundle = json.load(f)
        print("signature is right: built by %s from %s" % (a.repo, check_bundle(bundle, digests, a.repo, a.tag)))
        return 0
    except Refused as e:
        print(e)
    except Exception as e:   # whatever is odd about the file: not proven, so refused
        print("its signature can't be checked (%s: %s)" % (type(e).__name__, " ".join(str(e).split())[:200]))
    return 1


if __name__ == "__main__":
    sys.exit(main())

'@

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("currents-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    if ($From) {
        Write-Host "Installing currents (x86_64-windows) from $From"
    } else {
        if (-not $Tag) {
            # The latest release's tag: where its page redirects. Invoke-WebRequest keeps that address in another place in
            # each PowerShell.
            $latest = "https://github.com/$Repo/releases/latest"
            try {
                $ask = [Net.WebRequest]::Create($latest)
                $ask.Method = "HEAD"
                $ask.Timeout = 20000
                $answer = $ask.GetResponse()
                $Tag = $answer.ResponseUri.Segments[-1]
                $answer.Close()
            } catch { Write-Host "$_" }
            if ($Tag -notmatch '^v[0-9]') { Die "could not find the newest release at ${latest}: try again later, or give its version with -Tag" }
        }
        Write-Host "Installing currents $Tag (x86_64-windows)"
    }

    # Every file against SHA256SUMS: finds a broken download.
    Get-ReleaseFile "SHA256SUMS"
    $sums = @{}
    foreach ($line in Get-Content (Join-Path $tmp "SHA256SUMS")) {
        $parts = $line -split '\s+\*?', 2
        if ($parts.Count -eq 2) { $sums[$parts[1].Trim()] = $parts[0].ToLower() }
    }
    # A release from before the new name (-Tag v0.4.4, to go back) has its files under the old one.
    $was = "currents"
    if (-not $sums.ContainsKey("currents-node-x86_64-windows.exe") -and $sums.ContainsKey("islandmail-node-x86_64-windows.exe")) { $was = "islandmail" }
    $NodeAsset = "$was-node-x86_64-windows.exe"  # Windows on Arm runs it under x64 emulation
    $pi = "pi-$was.ts"  # Pi's extension, in the releases that ship it
    $Files = @($NodeAsset, "$was.py", "requirements.txt")
    if ($sums.ContainsKey($pi)) { $Files += $pi }
    foreach ($f in $Files) {
        Get-ReleaseFile $f
        if (-not $sums.ContainsKey($f)) { Die "SHA256SUMS has no line for $f" }
        $got = (Get-FileHash -Algorithm SHA256 (Join-Path $tmp $f)).Hash.ToLower()
        if ($got -ne $sums[$f]) { Die "checksum mismatch for ${f}: refusing to install" }
    }
    Write-Host "  checksums match SHA256SUMS"

    # Then their signature: finds files that somebody else put there. Until it is right, nothing outside $tmp is touched.
    $bundle = Join-Path $tmp "release.sigstore.json"
    if (-not $From) {
        try {
            Invoke-WebRequest -UseBasicParsing -TimeoutSec 60 "https://github.com/$Repo/releases/download/$Tag/release.sigstore.json" -OutFile $bundle
        } catch {
            # Not there (404): the check says what that means, for a release from before there was one, or for a newer one.
            $code = $(if ($_.Exception.Response) { [int]$_.Exception.Response.StatusCode } else { 0 })
            if (Test-Path $bundle) { Remove-Item -Force $bundle }
            if ($code -ne 404) { Die "could not download the signature of ${Tag}: try again later. Nothing was changed. ($($_.Exception.Message))" }
        }
    } elseif (Test-Path (Join-Path $From "release.sigstore.json")) {
        Copy-Item (Join-Path $From "release.sigstore.json") $bundle
    }
    if ($From -and -not (Test-Path $bundle) -and -not $Tag) {
        Write-Host "  not checked who built them: $From has no release.sigstore.json"
    } else {
        # With the client's own environment where there is one, else with one that goes away again.
        $script = Join-Path $tmp "check_release.py"
        [IO.File]::WriteAllText($script, $CheckRelease)
        $checker = Join-Path $Share "venv\Scripts\python.exe"
        if (-not (Test-Path $checker) -or (Quiet $checker @("-I", "-B", "-c", "import cryptography, sys; sys.exit(int(cryptography.__version__.split('.')[0]) < 42)")) -ne 0) {
            New-Venv (Join-Path $tmp "venv") @("cryptography>=42")
            $checker = Join-Path $tmp "venv\Scripts\python.exe"
        }
        $ask = @("-I", "-B", $script, "--repo", $Repo)
        if ($Tag) { $ask += @("--tag", $Tag) }
        $eap = $ErrorActionPreference; $ErrorActionPreference = "Continue"
        try { $said = (& $checker @ask $tmp SHA256SUMS @Files 2>$null | Out-String).Trim(); $right = $LASTEXITCODE -eq 0 } finally { $ErrorActionPreference = $eap }
        if (-not $said) { $right = $false; $said = "the check of its signature did not run" }
        if (-not $right) { Die "$(if ($Tag) { $Tag } else { $From }) is not installed: $said. Nothing was changed" }
        Write-Host "  $said"
    }

    New-Item -ItemType Directory -Force -Path $BinDir, $Share | Out-Null
    # A running exe cannot be overwritten but can be renamed: move the old one aside first.
    $node = Join-Path $BinDir "currents-node.exe"
    $oldNode = Join-Path $BinDir "islandmail-node.exe"  # the old command stays, as another name of this one
    foreach ($exe in $node, $oldNode) {
        if (Test-Path "$exe.old") { Remove-Item -Force "$exe.old" -ErrorAction SilentlyContinue }
        if (Test-Path $exe) { Move-Item -Force $exe "$exe.old" }
    }
    Copy-Item (Join-Path $tmp $NodeAsset) $node
    Copy-Item $node $oldNode
    Copy-Item (Join-Path $tmp "requirements.txt") $Share -Force
    Copy-Item (Join-Path $tmp "$was.py") (Join-Path $Share "currents.py") -Force
    if ($sums.ContainsKey($pi)) { Copy-Item (Join-Path $tmp $pi) $Share -Force }
    # Hooks and scripts of an install under the old name run this path.
    $oldClient = Join-Path $Share "islandmail.py"
    if (Test-Path $oldClient) { Copy-Item (Join-Path $tmp "$was.py") $oldClient -Force }

    # The client's private Python environment.
    New-Venv (Join-Path $Share "venv") @("-r", (Join-Path $Share "requirements.txt"))

    # It finds its folder by itself: cmd reads this file in the system's old code page, which garbles an accent in the home's name.
    $wrapper = "@echo off`r`nrem Currents client, installed by install.ps1: its own Python environment, the node binary beside it on PATH.`r`n" +
        "set `"PATH=%~dp0;%PATH%`"`r`nfor %%I in (`"%~dp0..\share\$ShareName`") do set `"CURRENTS_SHARE=%%~fI`"`r`n" +
        "`"%CURRENTS_SHARE%\venv\Scripts\python.exe`" `"%CURRENTS_SHARE%\currents.py`" %*`r`n"
    [IO.File]::WriteAllText((Join-Path $BinDir "currents.cmd"), $wrapper)
    $oldCmd = Join-Path $BinDir "islandmail.cmd"
    if ((Test-Path $oldCmd) -and -not (Select-String -Quiet -SimpleMatch "installed by install.ps1" $oldCmd)) {
        Write-Host "note: $oldCmd is not the installer's, so it stays as it is"
    } else {
        [IO.File]::WriteAllText($oldCmd, "@rem The old name of currents, installed by install.ps1.`r`n@`"%~dp0currents.cmd`" %*`r`n")
    }

    & $node --version
    if ($LASTEXITCODE -ne 0) { Die "the installed currents-node does not run" }
    if ((Quiet (Join-Path $BinDir "currents.cmd") @("--help")) -ne 0) { Die "the installed currents client does not run" }

    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not (($userPath -split ';') -contains $BinDir)) {
        [Environment]::SetEnvironmentVariable("Path", ($(if ($userPath) { "$userPath;" } else { "" }) + $BinDir), "User")
        Write-Host "added $BinDir to your user PATH (new terminals)"
    }
    if (-not (($env:Path -split ';') -contains $BinDir)) { $env:Path = "$BinDir;$env:Path" }

    Write-Host ""
    $nodes = @(Get-Process -Name currents-node, islandmail-node -ErrorAction SilentlyContinue)
    if ($nodes.Count -gt 0) {
        # An upgrade: a running node goes on with the program it was started with. A command is printed only for the
        # only node, by its process number, so that it never stops one it does not start again.
        Write-Host "Installed currents-node and currents in $BinDir. A running node keeps its old version until you restart it."
        Write-Host ""
        Write-Host "Coming from v0.1? Don't restart yet, read this first:"
        Write-Host "  https://github.com/$Repo/blob/main/docs/upgrade-before-2027-01-15.md"
        Write-Host ""
        $id = $nodes[0].Id
        $line = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty CommandLine
        if ($nodes.Count -gt 1) {
            Write-Host "You have $($nodes.Count) nodes running. Restart each one the way you started it."
        } elseif ("$line" -match ' run "?([A-Za-z]:\\[^"]+?)"?\s*$') {
            $config = $Matches[1].Replace("'", "''")
            Write-Host "To restart it:"
            Write-Host "  Stop-Process -Id $id; Start-Sleep 3"
            Write-Host "  Start-Process -WindowStyle Hidden `"$BinDir\currents-node.exe`" 'run `"$config`"'"
        } else {
            Write-Host "Restart it the way you started it."
        }
    } else {
        Write-Host "Installed currents-node and currents in $BinDir. Next, one of these:"
        Write-Host ""
        Write-Host "  currents join im1...    with the invite line you were sent"
        Write-Host "  currents start NAME     without one: you're the first, and NAME is your agent's name"
    }
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
