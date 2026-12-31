"""Install the two Case Closed user hooks, preserving existing files and trust settings."""
import argparse
import datetime
import json
import os
import shutil
import sys
from pathlib import Path


def atomic_text(path, text):
    temp = path.with_suffix(path.suffix + ".stamped.tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--closing", choices=("Done.", "Fertig."), default="Done.")
    parser.add_argument("--backup-dir", type=Path, help="Where to save original configuration files")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("This installer is for Windows Codex Desktop")
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    home.mkdir(parents=True, exist_ok=True)
    backup = args.backup_dir or home / "backups" / ("stamped-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup.mkdir(parents=True, exist_ok=False)
    config = home / "hooks.json"
    agents = home / "AGENTS.md"
    closing_file = home / "stamped-settings.json"
    for path in (config, agents, closing_file):
        if path.exists():
            shutil.copy2(path, backup / path.name)
    data = json.loads(config.read_text(encoding="utf-8-sig")) if config.exists() else {"hooks": {}}
    hooks = data.setdefault("hooks", {})
    script = Path(__file__).resolve().with_name("stamped_hook.py")
    executable = Path(sys.executable).as_posix().replace("`", "``").replace("$", "`$")
    hook_path = script.as_posix().replace("`", "``").replace("$", "`$")
    command = f'& "{executable}" -I "{hook_path}"'
    for event in ("UserPromptSubmit", "Stop"):
        groups = hooks.setdefault(event, [])
        if not any(h.get("command") == command for g in groups for h in g.get("hooks", [])):
            groups.append({"hooks": [{"type": "command", "command": command, "timeout": 30}]})
    instruction = (f"When every requested task is completed and verified, end the final response with "
                   f"{args.closing} as its own plain final paragraph. Reserve this exact closing for "
                   "completed work. Open questions, blockers, failed checks, pending work or unanswered "
                   "approvals must end without it. The Case Closed Stop hook reads this closing paragraph.")
    original = agents.read_text(encoding="utf-8-sig") if agents.exists() else ""
    start = "<!-- stamped-completion -->"
    end = "<!-- /stamped-completion -->"
    if start in original and end in original:
        left, rest = original.split(start, 1)
        _, right = rest.split(end, 1)
        original = left.rstrip() + "\n\n" + right.lstrip()
    atomic_text(config, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    if f'"{args.closing}" alone as the last paragraph' not in original:
        atomic_text(agents, original.rstrip() + "\n\n" + start + "\n" + instruction + "\n" + end + "\n")
    atomic_text(closing_file, json.dumps({"closing": args.closing}) + "\n")
    print(f"Installed; originals in {backup}. Review and trust both hooks in Codex before use.")


if __name__ == "__main__":
    main()
