import os
from pathlib import Path


WORKDIR = Path(__file__).resolve().parent / "workdir"


def observe(workdesk: Path = WORKDIR) -> str:
    lines = [workdesk.name]

    def add_entries(directory: Path, prefix: str = "") -> None:
        entries = sorted(directory.iterdir(), key=lambda entry: (not entry.is_dir(), entry.name.casefold()))
        for index, entry in enumerate(entries):
            is_last = index == len(entries) - 1
            branch = "└── " if is_last else "├── "
            lines.append(f"{prefix}{branch}{entry.name}")
            if entry.is_dir() and not entry.is_symlink():
                child_prefix = prefix + ("    " if is_last else "│   ")
                add_entries(entry, child_prefix)

    add_entries(workdesk)
    return os.linesep.join(lines) + os.linesep
