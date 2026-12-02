"""Discover, inspect, and safely stage licensed public GitHub resources."""
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
IMPORT_ROOT = (ROOT / "AgentWorkspace" / "imported").resolve()
MAX_ARCHIVE_BYTES = 35 * 1024 * 1024
MAX_EXTRACTED_BYTES = 80 * 1024 * 1024
MAX_FILES = 4000
PERMISSIVE_LICENSES = {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "mpl-2.0", "0bsd", "unlicense"}
SKIP_PARTS = {".git", ".github", "node_modules", ".next", "dist", "build", "coverage", ".venv", "venv", "vendor", "__pycache__"}
SKIP_NAMES = {".env", ".env.local", ".env.development", ".env.production", "credentials.json", "secrets.json", "id_rsa", "id_ed25519"}
_CLI_TOKEN = None


def _github_auth_header():
    """Read the user's existing GitHub CLI login without persisting or logging its token."""
    global _CLI_TOKEN
    if _CLI_TOKEN is not None:
        return {"Authorization": f"Bearer {_CLI_TOKEN}"} if _CLI_TOKEN else {}
    executable = "gh.exe" if os.name == "nt" else "gh"
    try:
        result = subprocess.run([executable, "auth", "token", "--hostname", "github.com"],
                                capture_output=True, text=True, timeout=8, shell=False,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _CLI_TOKEN = result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        _CLI_TOKEN = ""
    return {"Authorization": f"Bearer {_CLI_TOKEN}"} if _CLI_TOKEN else {}


def _api(url):
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "VanessaAssistant-PublicResourceCatalog/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
        **_github_auth_header(),
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        payload = response.read(MAX_ARCHIVE_BYTES + 1)
        if len(payload) > MAX_ARCHIVE_BYTES:
            raise ValueError("GitHub response exceeds the 35 MB safety limit.")
        return json.loads(payload.decode("utf-8"))


def _repo_id(owner, repo):
    for value in (owner, repo):
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value or "") or value in {".", ".."}:
            raise ValueError("Use a GitHub owner and repository name, not a URL.")
    return owner, repo


def search_public_repositories(query, topic="", limit=8):
    query = " ".join((query or "").split())[:180]
    topic = " ".join((topic or "").split())[:50]
    if not query:
        return {"error": "Enter a framework, feature, or skill topic to search."}
    terms = [query, "is:public", "archived:false"]
    if topic:
        terms.append(f"topic:{topic.replace(' ', '-')}")
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({
        "q": " ".join(terms), "sort": "stars", "order": "desc", "per_page": max(1, min(int(limit), 10))
    })
    try:
        data = _api(url)
        results = []
        for item in data.get("items", []):
            license_data = item.get("license") or {}
            results.append({
                "full_name": item.get("full_name"), "description": (item.get("description") or "")[:420],
                "url": item.get("html_url"), "stars": item.get("stargazers_count", 0),
                "updated_at": item.get("pushed_at"), "default_branch": item.get("default_branch"),
                "license": license_data.get("spdx_id", "NOASSERTION"),
                "license_id": license_data.get("key", ""), "topics": item.get("topics", [])[:12],
                "language": item.get("language"), "archived": item.get("archived", False),
            })
        return {"query": query, "count": len(results), "items": results,
                "note": "Stars and recency are discovery signals, not a code-quality or security guarantee. Inspect the license, README, dependency manifests, and maintenance before importing."}
    except Exception as exc:
        return {"error": f"Public GitHub search failed: {type(exc).__name__}: {exc}"}


def inspect_public_repository(owner, repo):
    owner, repo = _repo_id(owner, repo)
    try:
        info = _api(f"https://api.github.com/repos/{owner}/{repo}")
        if info.get("private"):
            return {"error": "This tool only inspects public repositories."}
        license_data = info.get("license") or {}
        branch = info.get("default_branch") or "main"
        tree_data = _api(f"https://api.github.com/repos/{owner}/{repo}/git/trees/{urllib.parse.quote(branch, safe='')}?recursive=1")
        paths = [entry.get("path", "") for entry in tree_data.get("tree", []) if entry.get("type") == "blob"]
        candidate_files = [path for path in paths if path.lower().endswith("/skill.md") or path.lower() == "skill.md"]
        manifests = [path for path in paths if PurePosixPath(path).name.lower() in {"package.json", "pyproject.toml", "requirements.txt", "vite.config.ts", "next.config.js", "next.config.ts", "astro.config.mjs", "composer.json"}]
        candidate_dirs = sorted({str(PurePosixPath(path).parent) for path in paths if re.search(r"(^|/)(template|templates|starter|starters|example|examples)(/|$)", path, re.I)})
        license_id = license_data.get("spdx_id", "NOASSERTION")
        default_readme = next((name for name in paths if name.lower() == "readme.md"), None)
        readme = ""
        if default_readme:
            try:
                doc = _api(f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(default_readme)}?ref={urllib.parse.quote(branch)}")
                import base64
                readme = base64.b64decode(doc.get("content", "")).decode("utf-8", "replace")[:9000]
            except Exception:
                readme = ""
        return {
            "full_name": info.get("full_name"), "description": info.get("description"),
            "url": info.get("html_url"), "default_branch": branch, "updated_at": info.get("pushed_at"),
            "stars": info.get("stargazers_count", 0), "license": license_id,
            "permissive_license_allowed_for_import": license_id.lower() in PERMISSIVE_LICENSES,
            "topics": info.get("topics", []), "languages": info.get("language"),
            "tree_truncated": tree_data.get("truncated", False), "skill_files": candidate_files[:60],
            "template_or_example_directories": candidate_dirs[:60], "manifests": manifests[:80],
            "readme_excerpt": readme,
            "import_requirements": "Import is allowed only for an explicitly approved permissive license (MIT, Apache-2.0, BSD, ISC, MPL-2.0, 0BSD, or Unlicense). Copyleft and unlicensed repositories can be inspected but not staged by this tool.",
        }
    except Exception as exc:
        return {"error": f"Repository inspection failed: {type(exc).__name__}: {exc}"}


def import_public_resource(owner, repo, subpath="", destination="", approved=False):
    """Download one vetted public repo subtree into AgentWorkspace/imported."""
    if not approved:
        return {"needs_confirmation": True, "description": "download public repository files into the assistant workspace"}
    owner, repo = _repo_id(owner, repo)
    subpath = (subpath or "").replace("\\", "/").strip("/")
    if subpath and any(part in {"", ".", ".."} for part in subpath.split("/")):
        raise ValueError("Repository subpath must be a normal repository-relative path.")
    try:
        metadata = _api(f"https://api.github.com/repos/{owner}/{repo}")
        if metadata.get("private") or metadata.get("archived"):
            return {"error": "Only active public repositories can be imported."}
        lic = (metadata.get("license") or {}).get("spdx_id", "NOASSERTION")
        if lic.lower() not in PERMISSIVE_LICENSES:
            return {"error": f"Import refused: repository license is {lic}. Inspect it manually; only listed permissive licenses are staged."}
        branch = metadata.get("default_branch") or "main"
        archive_url = f"https://api.github.com/repos/{owner}/{repo}/zipball/{urllib.parse.quote(branch, safe='')}"
        request = urllib.request.Request(archive_url, headers={
            "Accept": "application/vnd.github+json", "User-Agent": "VanessaAssistant-PublicResourceCatalog/1.0",
            "X-GitHub-Api-Version": "2022-11-28", **_github_auth_header(),
        })
        with urllib.request.urlopen(request, timeout=40) as response:
            archive_bytes = response.read(MAX_ARCHIVE_BYTES + 1)
        if len(archive_bytes) > MAX_ARCHIVE_BYTES:
            return {"error": "Repository archive exceeds the 35 MB download limit."}
        subpath_norm = str(PurePosixPath(subpath)) if subpath else ""
        dest_name = destination or f"{owner}__{repo}" + (f"__{subpath_norm.replace('/', '__')}" if subpath_norm else "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", dest_name) or dest_name in {".", ".."}:
            return {"error": "Destination must be a simple folder name."}
        target = (IMPORT_ROOT / dest_name).resolve()
        if target != IMPORT_ROOT and IMPORT_ROOT not in target.parents:
            raise PermissionError("Import destination escaped the approved resource folder.")
        if target.exists():
            return {"error": f"Destination already exists: {target}. Choose a new folder name; existing imports are never overwritten."}
        written, total_bytes, skipped = [], 0, 0
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            members = archive.infolist()
            if len(members) > MAX_FILES * 3:
                return {"error": "Repository archive has too many entries."}
            prefix = members[0].filename.split("/", 1)[0] + "/" if members else ""
            subparts = PurePosixPath(subpath_norm).parts if subpath_norm else ()
            eligible = []
            for entry in members:
                if entry.is_dir() or not entry.filename.startswith(prefix):
                    continue
                rel = PurePosixPath(entry.filename[len(prefix):])
                if not rel.parts or (subparts and tuple(rel.parts[:len(subparts)]) != subparts):
                    continue
                relparts = rel.parts[len(subparts):] if subparts and len(rel.parts) > len(subparts) else rel.parts
                if not relparts or any(part.lower() in SKIP_PARTS for part in relparts):
                    continue
                name = relparts[-1].lower()
                if name in SKIP_NAMES or name.startswith(".env.") or "credential" in name or "secret" in name:
                    continue
                mode = entry.external_attr >> 16
                if mode & 0o170000 == 0o120000:
                    continue
                eligible.append(entry)
            if len(eligible) > MAX_FILES or sum(item.file_size for item in eligible) > MAX_EXTRACTED_BYTES:
                return {"error": "Repository subtree exceeds the file-count or extracted-size limit; narrow the subpath."}
            target.mkdir(parents=True, exist_ok=False)
            for entry in members:
                if entry.is_dir() or not entry.filename.startswith(prefix):
                    continue
                rel = PurePosixPath(entry.filename[len(prefix):])
                if not rel.parts or (subparts and tuple(rel.parts[:len(subparts)]) != subparts):
                    continue
                if subparts:
                    rel = PurePosixPath(*rel.parts[len(subparts):]) if len(rel.parts) > len(subparts) else PurePosixPath(rel.name)
                if not rel.parts or any(part in {"", ".", ".."} or part.lower() in SKIP_PARTS for part in rel.parts):
                    skipped += 1
                    continue
                if rel.name.lower() in SKIP_NAMES or rel.name.lower().startswith(".env.") or "credential" in rel.name.lower() or "secret" in rel.name.lower():
                    skipped += 1
                    continue
                mode = entry.external_attr >> 16
                if mode & 0o170000 == 0o120000:
                    skipped += 1
                    continue
                if len(written) >= MAX_FILES or total_bytes + entry.file_size > MAX_EXTRACTED_BYTES:
                    return {"error": "Repository subtree exceeds the file-count or extracted-size limit; narrow the subpath."}
                destination_path = (target / Path(*rel.parts)).resolve()
                if target not in destination_path.parents:
                    skipped += 1
                    continue
                destination_path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as source, destination_path.open("wb") as output:
                    remaining = min(entry.file_size, MAX_EXTRACTED_BYTES - total_bytes)
                    while remaining:
                        block = source.read(min(1024 * 1024, remaining))
                        if not block:
                            break
                        output.write(block)
                        remaining -= len(block)
                        total_bytes += len(block)
                written.append(str(destination_path.relative_to(IMPORT_ROOT)))
        provenance = {
            "source": f"https://github.com/{owner}/{repo}", "ref": branch,
            "subpath": subpath_norm, "license": lic,
            "license_file": "",
            "imported_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "security_note": "Review source and lifecycle scripts before running. This importer excludes common secret files and never executes downloaded content.",
        }
        if not any(Path(name).name.lower() in {"license", "license.txt", "copying"} for name in written):
            import base64
            license_text = ""
            license_source = ""
            try:
                license_doc = _api(f"https://api.github.com/repos/{owner}/{repo}/license")
                if license_doc.get("encoding") == "base64":
                    license_text = base64.b64decode(license_doc.get("content", "")).decode("utf-8", "replace")
                    license_source = license_doc.get("html_url", "")
            except Exception:
                pass
            if not license_text:
                for candidate in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"):
                    raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{urllib.parse.quote(branch, safe='')}/{candidate}"
                    try:
                        request = urllib.request.Request(raw_url, headers={"User-Agent": "VanessaAssistant-PublicResourceCatalog/1.0"})
                        with urllib.request.urlopen(request, timeout=15) as response:
                            license_text = response.read(150001).decode("utf-8", "replace")
                            if len(license_text) <= 150000:
                                license_source = raw_url
                                break
                            license_text = ""
                    except Exception:
                        continue
            if license_text:
                (target / "REPOSITORY-LICENSE.txt").write_text(license_text, encoding="utf-8")
                provenance["license_file"] = license_source
        (target / "SOURCE.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
        return {"imported": True, "destination": str(target), "license": lic,
                "files_written": len(written), "bytes_written": total_bytes, "files_skipped": skipped,
                "sample_paths": written[:30], "source_url": provenance["source"], "ref": branch,
                "next_step": "Inspect the staged README, license, and manifests; do not run dependency installation or setup scripts before explicit approval."}
    except (urllib.error.URLError, TimeoutError, zipfile.BadZipFile) as exc:
        return {"error": f"Public repository download failed: {type(exc).__name__}: {exc}"}
