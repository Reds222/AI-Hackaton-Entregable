import http.client
from contextlib import closing
import ipaddress
import re
import socket
import ssl
from datetime import UTC, datetime
from pathlib import PurePosixPath
from urllib.parse import urljoin, urlsplit

from .contracts import FileEntry
from .inputs import classify, exclusion
from .readers import ReadContext, ingest
from .storage import atom, digest, identifier, inside, write_json

LINK = re.compile(r"https://[^\s<>\]”]+", re.I)
CONTEXT = re.compile(
    r"\b(?:data(?:set|bases?)?|code|repository|accession|software|records)\b", re.I
)
DENY = re.compile(
    r"retract|correction|errat|corrigendum|commentary|reanalys|replication[-_ ]study", re.I
)
SUPPORTED = {".csv", ".tsv", ".xlsx", ".xls", ".rda", ".rds", ".rdata", ".pdf", ".py", ".r"}


def public_target(raw):
    url = urlsplit(raw)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.password
        or url.port not in {None, 443}
        or url.query
        or DENY.search(url.path)
    ):
        raise ValueError("URL is outside direct public scientific resource policy")
    if PurePosixPath(url.path).suffix.lower() not in SUPPORTED:
        raise ValueError("URL does not point to a supported resource")
    choices = socket.getaddrinfo(url.hostname, 443, type=socket.SOCK_STREAM)
    addresses = [ipaddress.ip_address(entry[4][0]) for entry in choices]
    if not addresses or any(not ip.is_global or ip.is_multicast for ip in addresses):
        raise ValueError("private, local or special-use address")
    return url, addresses[0]


class PinnedTLS(http.client.HTTPSConnection):
    def __init__(self, host, ip):
        super().__init__(host, timeout=10, context=ssl.create_default_context())
        self.ip = str(ip)

    def connect(self):
        raw = socket.create_connection((self.ip, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def fetch(url, limit):
    chain = []
    for hop in range(3):
        target, address = public_target(url)
        chain.append(url)
        with closing(PinnedTLS(target.hostname, address)) as connection:
            connection.request(
                "GET",
                target.path or "/",
                headers={
                    "User-Agent": "PaperAudit/0.1",
                    "Accept-Encoding": "identity",
                },
            )
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308} and hop < 2:
                redirect = response.getheader("Location")
                if not redirect:
                    raise ValueError("redirect has no location")
                url = urljoin(url, redirect)
                continue
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            if response.getheader("Content-Type", "").lower().startswith("text/html"):
                raise ValueError("received HTML instead of a scientific resource")
            declared = response.getheader("Content-Length")
            if declared and int(declared) > limit:
                raise ValueError("resource exceeds download budget")
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError("resource exceeds download budget")
            return data, chain
    raise ValueError("too many redirects")


def acquire(paper, manifest, evidence, directory, settings):
    primary_ids = {f.file_id for f in manifest.files if f.path == manifest.primary and f.allowed}
    seen = set()
    ledger = []
    diagnostics = []
    remaining = min(settings.max_total_bytes, 16 * 1024**2)
    for source in tuple(evidence):
        context = getattr(source.location, "section", "") or ""
        if (
            source.file_id not in primary_ids
            or source.limitations
            or context in {"references", "bibliography"}
            or not CONTEXT.search(source.content)
            or DENY.search(source.content)
        ):
            continue
        for match in LINK.finditer(source.content):
            url = match[0].rstrip(".,;:)")
            if url in seen or len(ledger) >= 5:
                continue
            suffix = PurePosixPath(urlsplit(url).path).suffix.lower()
            if suffix not in SUPPORTED or remaining <= 0:
                continue
            seen.add(url)
            record = {
                "url": url,
                "citation": source.evidence_id,
                "retrieved_at": datetime.now(UTC).isoformat(),
                "status": "failed",
            }
            ledger.append(record)
            try:
                data, chain = fetch(url, min(remaining, settings.max_file_bytes))
                remaining -= len(data)
                sha = digest(data)
                path = f"public/{sha}{suffix}"
                staging = inside(directory, path)
                atom(staging, data)
                if exclusion(PurePosixPath(urlsplit(url).path)):
                    raise ValueError("resource name matches an excluded source type")
                source_file = FileEntry(
                    file_id=identifier("f", [manifest.paper_id, path, sha]),
                    path=path,
                    size=len(data),
                    sha256=sha,
                    kind=classify(staging),
                    provenance=f"Public resource cited by {source.evidence_id}",
                    data_class="unknown",
                    allowed=True,
                    state="pending",
                )
                source_manifest = manifest.model_copy(update={"files": [source_file], "issues": []})
                downloaded, _ = ingest(ReadContext(directory, source_manifest, settings, directory))
                if not source_file.allowed or source_file.state != "read":
                    staging.unlink(missing_ok=True)
                    raise ValueError("downloaded file was excluded or unreadable")
                record.update(status="read", sha256=sha, path=path, redirect_chain=chain)
                manifest.files.append(source_file)
                diagnostics.extend(source_manifest.issues)
                # Downloaded file evidence is catalogued. Scientific execution still needs a
                # documented input binding and enough methodological context.
                record["evidence_ids"] = [item.evidence_id for item in downloaded]
                evidence.extend(downloaded)
            except (ValueError, OSError, http.client.HTTPException) as error:
                record["reason"] = str(error)[:250]
                diagnostics.append(
                    f"Public acquisition failed for citation {source.evidence_id}: {type(error).__name__}"
                )
    write_json(directory / "acquisition.json", ledger)
    diagnostics.append(
        f"Public acquisition: {sum(r['status'] == 'read' for r in ledger)}/{len(ledger)} resources read."
    )
    return diagnostics
