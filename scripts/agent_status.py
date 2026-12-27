"""Offline, read-only starting point for agents resuming this repository."""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    ".github/copilot-instructions.md",
    "docs/agent-handoff.md",
    "docs/agent-onboarding.md",
    "docs/templates/agent-handoff.md",
)


def git_observation(*args: str) -> tuple[bool, str]:
    try:
        result = subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10,
        )
    except subprocess.TimeoutExpired:
        return False, "unavailable (git command timed out after 10s)"
    except OSError:
        return False, "unavailable (git command could not start)"
    return (True, result.stdout.strip()) if result.returncode == 0 else (False, "unavailable")


def git(*args: str) -> str:
    return git_observation(*args)[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if required Git observations or shared handoff checks are unavailable")
    args = parser.parse_args()
    print("BuildSignals agent status (offline; no environment values or cloud calls)")
    observations = {
        "branch": git_observation("rev-parse", "--abbrev-ref", "HEAD"),
        "HEAD": git_observation("log", "-1", "--format=%h %s"),
        "upstream": git_observation("rev-parse", "--abbrev-ref", "@{upstream}"),
        "working tree": git_observation("status", "--short"),
        "recent commits": git_observation("log", "-5", "--oneline"),
    }
    branch, head, upstream, working_tree, commits = (
        observations[name][1]
        for name in ("branch", "HEAD", "upstream", "working tree", "recent commits")
    )
    print(f"Branch: {branch}")
    print(f"HEAD: {head}")
    print(f"Upstream: {upstream}")
    print("Working tree:\n" + (working_tree or "clean"))
    print("Recent commits:\n" + commits)
    # An absent upstream is normal for a local branch. Required observations
    # must remain explicit unknowns and must not pass a checked status report.
    problems = [
        f"{name}: Git observation unavailable"
        for name, (available, _) in observations.items()
        if name != "upstream" and not available
    ]
    for name in REQUIRED:
        exists = (ROOT / name).is_file()
        print(f"{'OK' if exists else 'MISSING'} {name}")
        if not exists:
            problems.append(name)
    for name in ("CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md"):
        path = ROOT / name
        if path.is_file():
            content = path.read_text(encoding="utf-8")
            if "AGENTS.md" not in content or "docs/agent-handoff.md" not in content:
                problems.append(f"{name}: missing shared instruction/handoff reference")
    print("Tools: " + ", ".join(
        f"{tool}={'available' if shutil.which(tool) else 'not found'}"
        for tool in ("python3", "node", "npm", "git", "gh", "aws", "vercel", "claude")
    ))
    print("Read docs/agent-handoff.md next. Production observations are dated, not live checks.")
    if args.check and problems:
        print("Handoff check failed: " + "; ".join(problems))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
