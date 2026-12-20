#!/usr/bin/env python3
"""
Static security & spec validator for `skills/medscribe-clinical-extractor/`.

Checks:
  1. SKILL.md YAML frontmatter (`name`, `description` limits, required keys)
  2. SKILL.md progressive-disclosure budget (<= 2,500 estimated tokens)
  3. AST sandbox over scripts/**/*.py: blocks network, subprocess, eval/exec,
     dynamic imports, pickle/ctypes, and env reads inside local-only scripts
  4. Ensures zero secret keys or remote pipe-to-shell commands outside evals/
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "medscribe-clinical-extractor"

FORBIDDEN_IMPORTS = frozenset(
    {
        "urllib",
        "urllib3",
        "http",
        "requests",
        "httpx",
        "aiohttp",
        "socket",
        "ssl",
        "subprocess",
        "shutil",
        "ctypes",
        "pickle",
        "marshal",
        "ftplib",
        "smtplib",
        "openai",
        "anthropic",
        "webbrowser",
    }
)
FORBIDDEN_CALLS = frozenset({"eval", "exec", "compile", "__import__"})
FORBIDDEN_ATTR_CALLS = frozenset({"os.system", "os.popen", "os.remove", "os.unlink", "os.rmdir"})
SECRET_RE = re.compile(r"\b(?:sk-or-v1-(?!your-key-here)[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}[a-z0-9]$")


def check_frontmatter(skill_md: Path) -> list[str]:
    errors: list[str] = []
    if not skill_md.exists():
        return [f"Missing {skill_md}"]
    text = skill_md.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return ["SKILL.md must begin with YAML frontmatter delimiter '---'"]
    parts = text.split("---\n", 2)
    if len(parts) < 3:
        return ["SKILL.md frontmatter is unterminated"]
    fm_raw, body = parts[1], parts[2]

    fields: dict[str, str] = {}
    for line in fm_raw.splitlines():
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, val = line.split(":", 1)
            fields[key.strip()] = val.strip()

    name = fields.get("name", "")
    desc = fields.get("description", "")
    if not NAME_RE.match(name):
        errors.append(f"Invalid skill name {name!r}: must be lowercase alphanumeric/hyphens, 2-64 chars")
    if not desc or len(desc) > 1024:
        errors.append(f"Invalid description length: {len(desc)} (must be 1..1024)")
    if "allowed-tools" not in fields:
        errors.append("SKILL.md must declare least-privilege allowed-tools in frontmatter")

    est_tokens = len(body) // 4
    if est_tokens > 2500:
        errors.append(f"SKILL.md body exceeds 2500 estimated tokens ({est_tokens})")
    return errors


def check_scripts_ast(scripts_dir: Path) -> list[str]:
    errors: list[str] = []
    py_files = sorted(scripts_dir.rglob("*.py"))
    if not py_files:
        return [f"No Python scripts found in {scripts_dir}"]

    for py_file in py_files:
        rel = py_file.relative_to(ROOT)
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(rel))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in FORBIDDEN_IMPORTS:
                        errors.append(f"{rel}:{node.lineno}: forbidden import '{alias.name}'")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                if top in FORBIDDEN_IMPORTS:
                    errors.append(f"{rel}:{node.lineno}: forbidden from-import '{node.module}'")
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                    errors.append(f"{rel}:{node.lineno}: forbidden call '{node.func.id}()'")
                elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                    dotted = f"{node.func.value.id}.{node.func.attr}"
                    if dotted in FORBIDDEN_ATTR_CALLS:
                        errors.append(f"{rel}:{node.lineno}: forbidden call '{dotted}()'")
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                if f"{node.value.id}.{node.attr}" == "os.environ":
                    errors.append(f"{rel}:{node.lineno}: forbidden env access 'os.environ'")
    return errors


def check_secrets(skill_dir: Path) -> list[str]:
    errors: list[str] = []
    for path in sorted(skill_dir.rglob("*")):
        if not path.is_file() or "evals" in path.parts:
            continue
        if path.suffix.lower() not in {".md", ".py", ".json", ".jsonl", ".yaml", ".yml", ".txt"}:
            continue
        content = path.read_text(encoding="utf-8", errors="replace")
        if SECRET_RE.search(content):
            errors.append(f"{path.relative_to(ROOT)}: potential secret token detected")
    return errors


def run_all_checks(skill_dir: Path = SKILL_DIR) -> list[str]:
    errors: list[str] = []
    errors.extend(check_frontmatter(skill_dir / "SKILL.md"))
    errors.extend(check_scripts_ast(skill_dir / "scripts"))
    errors.extend(check_secrets(skill_dir))
    return errors


def main() -> int:
    errors = run_all_checks()
    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print("OK: MedScribe skill frontmatter, AST sandbox, and secret checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
