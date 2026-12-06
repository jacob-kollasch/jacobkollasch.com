# Scripts

## obsidian-import.py

Turns Obsidian notes into Hugo pages. Run it from the repo root
(`~/jacobkollasch.com`). Needs only Python 3, which ships with Pop!_OS.

Quick help in the terminal (syntax, options and examples):

```bash
python3 scripts/obsidian-import.py -h
```

Running it with no arguments shows the same help.

### What it does to each note

1. **Front matter**: adds `title` (taken from the file name) and today's `date`
   if the note doesn't already have front matter.
2. **File name**: renames to a URL-friendly slug.
   `Basic Device Setup.md` becomes `basic-device-setup.md` and the page URL is
   `/config-verify/basic-device-setup/`.
3. **Headings**: moves every heading down one level (`#` to `##`, `##` to `###`, ...)
   so the page title is the only top-level heading. Lines inside code blocks
   are left alone, so `#` comments in configs are safe.
4. **Warnings**: lists any `[[wikilinks]]` and `![[embeds]]`. Hugo can't render
   these, so fix them by hand (see below).

A note that already has front matter is only renamed, never shifted again,
so running the script twice on the same file is safe.

### Import from the vault by note name (copies; your vault is untouched)

```bash
python3 scripts/obsidian-import.py <section> "<note name>" [more notes...]
```

`<section>` is a folder under `content/`: `config-verify`, `theory` or `labs`.

The script looks for the note inside your vault's **Cisco - Theory - Config - Verify**
and **Labbing** folders (including subfolders). You don't need the full path or
the `.md`, and case doesn't matter. A partial name works if only one note matches.

```bash
python3 scripts/obsidian-import.py config-verify "Basic Device Setup"
python3 scripts/obsidian-import.py labs "OSPF Lab"
python3 scripts/obsidian-import.py theory "ospf" "eigrp"
```

A full path to a file still works too.

#### Finding the vault folders

- The first run searches `/mnt` (where the NFS share with your vault is mounted), then your home folder, for those two folders and remembers
  where they are in `scripts/.vault-folders` (not committed to git).
- `--list` shows the folders it found and every note in them.
- `--rescan` searches again, for example after you move your vault.
- If the search can't find them, point it at your vault:
  `OBSIDIAN_VAULT=~/path/to/vault python3 scripts/obsidian-import.py --rescan`
- To search other folder names, edit `VAULT_FOLDERS` near the top of the script.

### Update a page after editing the note in Obsidian

By default the script skips a note whose page already exists on the site, so it
never overwrites anything by accident. Add `--update` to replace the page with
the newer vault version:

```bash
python3 scripts/obsidian-import.py --update config-verify "Basic Device Setup"
```

The page's existing front matter (title, date, any `description` you added) is
kept (if it has no description yet, the script offers to add one); only the body is replaced with the vault content, with headings shifted
as usual. Anything you edited by hand in the site copy's body, such as fixed
wikilinks, is replaced, so fix those in the vault note instead if you can.
Use `--dry-run` with it to check first.

### Fix notes already copied into `content/` (in place)

```bash
python3 scripts/obsidian-import.py --fix "content/config-verify/Basic Device Setup.md"
python3 scripts/obsidian-import.py --fix content/theory/*.md
```

### Preview first

Add `--dry-run` to either form to see what would change without touching files.

```bash
python3 scripts/obsidian-import.py --dry-run config-verify "Basic Device Setup"
```

### After running it

- **Wikilinks**: change `[[Basic Device Security]]` to a normal link using the
  page's new slug: `[Basic Device Security](/config-verify/basic-device-security/)`.
- **Images**: put the note in its own folder with the image next to it
  (`content/labs/ospf-lab/index.md` + `topology.png`) and change
  `![[topology.png]]` to `![Topology](topology.png)`.
- **Description (optional)**: the script asks for a one-line description when
  it imports a new note (press Enter to skip). It shows under the page's title
  in the home page's recent and pinned lists, and in search results and link
  previews. To add or change one later, edit the `description: ...` line in the
  front matter.
- Check it with `hugo server`, then commit and push.
