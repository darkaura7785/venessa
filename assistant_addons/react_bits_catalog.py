"""On-demand metadata and official registry lookup for free React Bits components.

Component source is fetched only when a user project explicitly installs a chosen
registry item. This local catalog stores metadata and file names, never code.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from assistant_addons.public_resources import ROOT, _api

OWNER, REPO, BRANCH = "DavidHDev", "react-bits", "main"
BASE = "https://reactbits.dev/r/"
DOCS = "https://reactbits.dev/get-started/installation"
LICENSE_URL = "https://github.com/DavidHDev/react-bits/blob/main/LICENSE.md"
CACHE = ROOT / "AgentWorkspace" / "imported" / "react-bits-component-catalog.json"
VARIANTS = {"TS-CSS", "TS-TW", "JS-CSS", "JS-TW"}
_memory_cache = None


def _get_json(url, max_bytes=150_000):
    request = urllib.request.Request(url, headers={
        "User-Agent": "VanessaAssistant-ReactBitsCatalog/1.0",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        raw = response.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("React Bits registry response exceeded the 150 KB safety limit.")
    return json.loads(raw.decode("utf-8"))


def _registry_id(path):
    match = re.fullmatch(r"public/r/([A-Za-z0-9_-]+-(?:TS|JS)-(?:CSS|TW))\.json", path)
    return match.group(1) if match else None


def _metadata(registry):
    return {
        "id": registry.get("name", ""),
        "title": registry.get("title", ""),
        "description": str(registry.get("description", ""))[:1200],
        "dependencies": registry.get("dependencies", [])[:50],
        "registryDependencies": registry.get("registryDependencies", [])[:30],
        "files": [item.get("path", "") for item in registry.get("files", []) if isinstance(item, dict)][:50],
    }


def _catalog():
    global _memory_cache
    if _memory_cache is not None:
        return _memory_cache
    try:
        if CACHE.is_file():
            stored = json.loads(CACHE.read_text(encoding="utf-8"))
            if stored.get("source") == f"https://github.com/{OWNER}/{REPO}" and stored.get("components"):
                _memory_cache = stored
                return stored
    except (OSError, json.JSONDecodeError):
        pass

    repo = _api(f"https://api.github.com/repos/{OWNER}/{REPO}")
    if repo.get("private") or repo.get("archived"):
        raise RuntimeError("React Bits is not an active public repository.")
    tree = _api(f"https://api.github.com/repos/{OWNER}/{REPO}/git/trees/{BRANCH}?recursive=1")
    if tree.get("truncated"):
        raise RuntimeError("Could not fully enumerate React Bits registry entries.")
    ids = sorted({component_id for item in tree.get("tree", [])
                  if item.get("type") == "blob" and (component_id := _registry_id(item.get("path", "")))})
    if not ids or len(ids) > 2000 or sum(cid.endswith("-TS-CSS") for cid in ids) > 500:
        raise RuntimeError("React Bits registry list was empty or exceeded its expected size.")

    # Fetch one metadata record per component (TS/CSS flavor); retain only descriptive
    # fields and path names. The other flavors are listed if present in the repository.
    components, failed = [], []
    with ThreadPoolExecutor(max_workers=10, thread_name_prefix="ReactBitsCatalog") as pool:
        future_to_id = {pool.submit(_get_json, BASE + urllib.parse.quote(cid, safe="-") + ".json"): cid
                        for cid in ids if cid.endswith("-TS-CSS")}
        for future in as_completed(future_to_id):
            cid = future_to_id[future]
            try:
                item = _metadata(future.result())
                if item["id"]:
                    components.append(item)
            except Exception:
                failed.append(cid)
    variants = {}
    for cid in ids:
        component, flavor = cid.rsplit("-", 2)[0], "-".join(cid.rsplit("-", 2)[1:])
        variants.setdefault(component, []).append(flavor)
    for item in components:
        item["variants"] = sorted(variants.get(item["id"].rsplit("-", 2)[0], []))
    result = {
        "source": f"https://github.com/{OWNER}/{REPO}", "branch": BRANCH,
        "commit": tree.get("sha", ""), "license_url": LICENSE_URL,
        "license_summary": "MIT with Commons Clause: component use within an application is allowed; do not sell, sublicense, or redistribute the component pack as a standalone product.",
        "registry_docs": "https://reactbits.dev/get-started/mcp",
        "components": sorted(components, key=lambda item: item["title"].lower()),
        "metadata_fetch_failures": failed,
    }
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    _memory_cache = result
    return result


def search_react_bits_components(query, limit=8, variant="TS-CSS"):
    """Search the public free component catalog; this does not download component code."""
    if variant not in VARIANTS:
        return {"error": f"variant must be one of {', '.join(sorted(VARIANTS))}."}
    terms = [word for word in re.findall(r"[a-z0-9+#.-]+", (query or "").lower()) if len(word) > 1]
    if not terms:
        return {"error": "Enter a UI need or component name to search."}
    try:
        catalog = _catalog()
    except Exception as exc:
        return {"error": f"React Bits catalog lookup failed: {type(exc).__name__}: {exc}"}
    ranked = []
    for item in catalog["components"]:
        text = f"{item['title']} {item['id']} {item['description']}".lower()
        score = sum(4 if term in item["title"].lower() else 3 if term in item["id"].lower() else 1
                    for term in terms if term in text)
        if score and variant in item.get("variants", []):
            ranked.append((score, item))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["title"].lower()))
    return {
        "query": query, "count": len(ranked),
        "items": [{key: item.get(key) for key in ("id", "title", "description", "dependencies", "registryDependencies", "variants")}
                  for _, item in ranked[:max(1, min(int(limit), 12))]],
        "license_url": catalog["license_url"], "registry_docs": catalog["registry_docs"],
        "note": "Free registry catalog only. Inspect first, match the target project's JS/TS and CSS/Tailwind stack, and install into the user's app only after approval. Never use paid Pro templates, blocks, or Agent Kit.",
    }


def inspect_react_bits_component(component, variant="TS-CSS"):
    """Inspect one official registry item, returning install metadata but not its source code."""
    component = (component or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", component):
        return {"error": "Use an exact React Bits component registry name."}
    if variant not in VARIANTS:
        return {"error": f"variant must be one of {', '.join(sorted(VARIANTS))}."}
    if component.endswith(tuple("-" + value for value in VARIANTS)):
        component = component.rsplit("-", 2)[0]
    registry_id = f"{component}-{variant}"
    try:
        registry = _get_json(BASE + urllib.parse.quote(registry_id, safe="-") + ".json")
    except Exception as exc:
        return {"error": f"Could not inspect free registry item {registry_id}: {type(exc).__name__}: {exc}"}
    if registry.get("name") != registry_id or not isinstance(registry.get("files"), list):
        return {"error": "Registry response did not match the requested free component."}
    item = _metadata(registry)
    return {
        **item, "variant": variant, "registry_url": BASE + registry_id + ".json",
        "install_command": f"npx shadcn@latest add @react-bits/{registry_id}",
        "license_url": LICENSE_URL, "license_summary": "MIT with Commons Clause; using within the user's app is allowed, standalone redistribution/resale is not.",
        "docs_url": DOCS,
        "note": "Inspection excludes file contents. Before running the install command, confirm the project's framework, package manager, components.json registry setup, and explicit approval.",
    }
