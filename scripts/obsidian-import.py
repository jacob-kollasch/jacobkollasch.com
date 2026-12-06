#!/usr/bin/env python3
"""Bring Obsidian notes into the Hugo site.

For each note it:
  1. adds Hugo front matter (title from the file name) if the note has none,
     and asks for an optional one-line description (press Enter to skip)
  2. renames the file to a URL-friendly slug ("Basic Device Setup.md" -> "basic-device-setup.md")
  3. shifts every heading down one level (# -> ##, ## -> ###, ...) so the
     page title stays the only H1; code blocks are left alone
  4. warns about Obsidian-only syntax ([[wikilinks]], ![[embeds]]) that Hugo won't render

Notes that already have front matter are only renamed, so running the
script twice never shifts headings twice.

Usage (from the repo root):
  # copy notes from your vault into a section, by note name
  # (searched in the "Cisco - Theory - Config - Verify" and "Labbing" folders)
  python3 scripts/obsidian-import.py config-verify "Basic Device Setup" ...

  # re-import notes you edited in Obsidian (keeps the site copy's front matter)
  python3 scripts/obsidian-import.py --update config-verify "Basic Device Setup"

  # list notes in those folders / search for the folders again
  python3 scripts/obsidian-import.py --list
  python3 scripts/obsidian-import.py --rescan

  # fix notes you already copied into content/ (in place)
  python3 scripts/obsidian-import.py --fix content/config-verify/*.md

Add --dry-run to see what would happen without changing anything.
"""
import argparse
import os
import re
import shutil
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CONTENT = REPO / "content"
FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^(#{1,5})(\s)")
WIKILINK = re.compile(r"(!?)\[\[([^\]]+)\]\]")

# Vault folders the script searches for notes, found automatically under $HOME.
VAULT_FOLDERS = ["Cisco - Theory - Config - Verify", "Labbing"]
CACHE = Path(__file__).resolve().parent / ".vault-folders"
SKIP_DIRS = {"node_modules", "snap", "go", "jacobkollasch.com"}


def find_vault_folders(refresh: bool = False) -> list[Path]:
    """Locate VAULT_FOLDERS under /mnt and $HOME (or $OBSIDIAN_VAULT) and cache the result."""
    if not refresh and CACHE.exists():
        cached = [Path(l) for l in CACHE.read_text().splitlines() if l.strip()]
        if cached and all(p.is_dir() for p in cached):
            return cached
    if os.environ.get("OBSIDIAN_VAULT"):
        roots = [Path(os.environ["OBSIDIAN_VAULT"]).expanduser()]
    else:
        roots = [r for r in (Path("/mnt"), Path.home()) if r.is_dir()]
    found = []
    for root in roots:
        print(f"Searching {root} for your vault folders (one-time)...", file=sys.stderr)
        for dirpath, dirnames, _ in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS]
            for d in dirnames:
                if d in VAULT_FOLDERS:
                    found.append(Path(dirpath) / d)
            dirnames[:] = [d for d in dirnames if d not in VAULT_FOLDERS]
        if found:
            break
    if not found:
        sys.exit("Couldn't find " + " or ".join(f"'{f}'" for f in VAULT_FOLDERS)
                 + " under " + " or ".join(map(str, roots))
                 + ". Set OBSIDIAN_VAULT to your vault path and try again.")
    CACHE.write_text("\n".join(str(p) for p in found) + "\n")
    return found


def find_note(name: str, folders: list[Path]) -> list[Path]:
    """Find notes matching NAME (exact file name first, then partial) in the vault folders."""
    wanted = name.lower().removesuffix(".md")
    notes = [p for f in folders for p in f.rglob("*.md")]
    exact = [p for p in notes if p.stem.lower() == wanted]
    if exact:
        return exact
    return [p for p in notes if wanted in p.stem.lower()]


def slugify(name: str) -> str:
    s = name.lower()
    s = re.sub(r"[&+]", " and ", s)
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def has_front_matter(text: str) -> bool:
    return text.startswith("---\n") or text.startswith("+++\n")


def shift_headings(text: str) -> str:
    out, in_code = [], False
    for line in text.splitlines(keepends=True):
        if FENCE.match(line):
            in_code = not in_code
        elif not in_code:
            line = HEADING.sub(lambda m: "#" + m.group(1) + m.group(2), line)
        out.append(line)
    return "".join(out)


def yaml_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def front_matter(title: str, description: str = "") -> str:
    fm = f"---\ntitle: {yaml_str(title)}\ndate: {date.today().isoformat()}\n"
    if description:
        fm += f"description: {yaml_str(description)}\n"
    return fm + "---\n\n"


def ask_description(title: str) -> str:
    """Ask for a one-line description. Enter skips; no prompt when not run in a terminal."""
    if not sys.stdin.isatty():
        return ""
    try:
        answer = input(f'Description for "{title}" (one line, Enter to skip): ')
    except EOFError:
        return ""
    return " ".join(answer.split())


def add_description(fm: str, description: str) -> str:
    """Insert a description line just before the closing --- of a YAML front matter block."""
    head, sep, tail = fm.rstrip("\n").rpartition("\n---")
    if not sep:
        return fm
    return f"{head}\ndescription: {yaml_str(description)}{sep}{tail}\n\n"


DESC_LINE = re.compile(r"^description:", re.M)


def split_front_matter(text: str) -> tuple[str, str]:
    """Return (front matter block incl. delimiters and trailing blank line, body)."""
    if not has_front_matter(text):
        return "", text
    delim = text[:3]
    end = text.find("\n" + delim, 3)
    if end == -1:
        return "", text
    end = text.find("\n", end + 1)
    end = len(text) if end == -1 else end + 1
    return text[:end].rstrip("\n") + "\n\n", text[end:].lstrip("\n")


def process(src: Path, dest_dir: Path, copy: bool, dry: bool, update: bool = False) -> None:
    if src.name == "_index.md":
        return
    title = src.stem
    dest = dest_dir / (slugify(title) + ".md")
    text = src.read_text(encoding="utf-8")

    if has_front_matter(text):
        new = text
        action = "rename only (already has front matter)"
    else:
        updating = update and dest.exists() and dest.resolve() != src.resolve()
        desc = "" if (dry or updating) else ask_description(title)
        new = front_matter(title, desc) + shift_headings(text).lstrip("\n")
        action = "front matter + headings"

    if dest.exists() and dest.resolve() != src.resolve():
        if not update:
            print(f"SKIP  {src.name}: {dest.relative_to(REPO)} already exists"
                  " (use --update to replace it with the vault version)", file=sys.stderr)
            return
        # Keep the site copy's front matter (title, date, description you added)
        # and replace only the body with the newer vault content.
        old_fm, _ = split_front_matter(dest.read_text(encoding="utf-8"))
        if old_fm and old_fm.startswith("---") and not DESC_LINE.search(old_fm) and not dry:
            # Page has no description yet: offer to add one.
            desc = ask_description(title)
            if desc:
                old_fm = add_description(old_fm, desc)
        if old_fm:
            _, new_body = split_front_matter(new)
            new = old_fm + new_body
        action = "update: body from vault, front matter kept"

    print(f"{'DRY ' if dry else ''}{src.name} -> {dest.relative_to(REPO)}  [{action}]")
    for bang, target in WIKILINK.findall(new):
        kind = "embed" if bang else "wikilink"
        print(f"      fix by hand: {kind} [[{target}]]")

    if dry:
        return
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest.write_text(new, encoding="utf-8")
    if not copy and src.resolve() != dest.resolve():
        src.unlink()


def main() -> None:
    desc, _, examples = __doc__.partition("Usage (from the repo root):")
    p = argparse.ArgumentParser(
        prog="python3 scripts/obsidian-import.py",
        description=desc.strip(),
        epilog="examples (run from the repo root):" + examples.rstrip()
               + "\n\nsections: " + ", ".join(sorted(d.name for d in CONTENT.iterdir() if d.is_dir()))
               + "\nfull guide: scripts/README.md",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--fix", action="store_true", help="fix notes already inside content/ in place")
    p.add_argument("--dry-run", action="store_true", help="show what would change without touching any files")
    p.add_argument("--update", action="store_true",
                   help="replace pages already on the site with the vault version (keeps their front matter)")
    p.add_argument("--rescan", action="store_true", help="search for the vault folders again")
    p.add_argument("--list", action="store_true", help="list the notes in your vault folders")
    p.add_argument("args", nargs="*", metavar="SECTION NOTE",
                   help="section folder, then one or more note names (or files with --fix)")
    if len(sys.argv) == 1:
        p.print_help()
        return
    a = p.parse_args()

    if a.list or a.rescan:
        folders = find_vault_folders(refresh=a.rescan)
        for f in folders:
            print(f"{f}")
            if a.list:
                for n in sorted(f.rglob("*.md")):
                    print(f"    {n.relative_to(f)}")
        if not a.args:
            return
    if not a.args:
        p.error("give a section and at least one note name")

    if a.fix:
        for f in map(Path, a.args):
            process(f, f.resolve().parent, copy=False, dry=a.dry_run)
        return

    section, *files = a.args
    dest_dir = CONTENT / section
    if not dest_dir.is_dir():
        sys.exit(f"No section folder content/{section}. Pick one of: "
                 + ", ".join(d.name for d in CONTENT.iterdir() if d.is_dir()))
    if not files:
        sys.exit("Give at least one note to import.")
    folders = None
    for name in files:
        path = Path(name).expanduser()
        if not path.is_file():
            folders = folders or find_vault_folders()
            matches = find_note(name, folders)
            if not matches:
                print(f"SKIP  no note matching '{name}' in your vault folders (try --list)", file=sys.stderr)
                continue
            if len(matches) > 1:
                print(f"SKIP  '{name}' matches more than one note, be more specific:", file=sys.stderr)
                for m in matches:
                    print(f"        {m}", file=sys.stderr)
                continue
            path = matches[0]
        process(path, dest_dir, copy=True, dry=a.dry_run, update=a.update)


if __name__ == "__main__":
    main()
