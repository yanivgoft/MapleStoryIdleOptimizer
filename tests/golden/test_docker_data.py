#!/usr/bin/env python3
"""The API image must contain every data file the engine reads at run time (a missing COPY only shows up in the container, never in the tests).

Statically scans engine/, api/ and the three shared src/ modules for string literals that name a ``*.json`` file, resolves each name to the file in the repository and
checks it is either inside a directory the Dockerfile copies whole (engine/, api/) or listed in BOTH the Dockerfile's COPY lines and the .dockerignore allow-list.

    python3 tests/golden/test_docker_data.py        (also pytest-collectable)
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCAN = [ROOT / "engine", ROOT / "api"] + [ROOT / "src" / f for f in ("companion_kits.py", "companion_python_model.py", "status_timeline.py")]
IGNORED_NAMES = {"openapi.json"}                      # not a file (FastAPI route)
# only in comments / docs / the offline porting tools, never opened by the running API
NOT_RUNTIME = {"site_job_skill_impact_all.json", "hit.json"}


def source_files():
    for base in SCAN:
        if base.is_file():
            yield base
        else:
            for p in base.rglob("*.py"):
                if "tests" not in p.parts and "__pycache__" not in p.parts:
                    yield p


def json_names():
    out = {}
    for p in source_files():
        for line_no, line in enumerate(p.read_text().splitlines(), 1):
            code = line.split("#", 1)[0]
            for name in re.findall(r"""["']([\w\-./]*\.json)["']""", code):
                base = name.split("/")[-1]
                if base not in IGNORED_NAMES | NOT_RUNTIME:
                    out.setdefault(base, (p.relative_to(ROOT), line_no))
    return out


def find_in_repo(base):
    hits = [p for p in ROOT.rglob(base) if ".git" not in p.parts and "node_modules" not in p.parts and ".venv" not in p.parts]
    return hits


def test_every_runtime_json_is_in_the_image():
    docker = (ROOT / "api/Dockerfile").read_text()
    ignore = (ROOT / "api/Dockerfile.dockerignore").read_text().splitlines()
    allowed = {l[1:].strip() for l in ignore if l.startswith("!")}
    problems = []
    for base, (src, line) in sorted(json_names().items()):
        hits = [h for h in find_in_repo(base) if h.parts[len(ROOT.parts)] in ("engine", "data", "web", "src")]
        if not hits:
            problems.append(f"{base} (referenced at {src}:{line}) does not exist in the repository")
            continue
        for h in hits:
            rel = h.relative_to(ROOT).as_posix()
            if rel.startswith(("engine/", "api/")):
                continue                                   # copied whole
            if rel not in docker:
                problems.append(f"{rel} (read at {src}:{line}) is missing from api/Dockerfile COPY")
            if rel not in allowed:
                problems.append(f"{rel} (read at {src}:{line}) is missing from api/Dockerfile.dockerignore allow-list")
    assert not problems, "\n".join(problems)


def test_deploy_script_stages_every_dockerfile_web_json():
    """deploy/deploy_api.sh stages the build context by hand: every web/src/lib/*.json the Dockerfile COPYs must be copied there too (found by a dry run 2026-12-16)."""
    root = Path(__file__).resolve().parents[2]
    docker = (root / "api" / "Dockerfile").read_text()
    script = (root / "deploy" / "deploy_api.sh").read_text()
    names = set(re.findall(r"web/src/lib/([A-Za-z0-9_]+\.json)", docker))
    assert names, "the Dockerfile copies no web JSON?"
    missing = sorted(n for n in names if n not in script)
    assert not missing, f"deploy_api.sh does not stage {missing}"



def main():
    test_every_runtime_json_is_in_the_image()
    test_deploy_script_stages_every_dockerfile_web_json()
    print("ok: test_every_runtime_json_is_in_the_image\nok: test_deploy_script_stages_every_dockerfile_web_json\nOK: 2 checks")


if __name__ == "__main__":
    main()
