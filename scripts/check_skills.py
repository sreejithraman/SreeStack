"""Check required skill fields, flat skill folders, source entries, local Markdown targets, skill link hygiene, and skill layers.

Markdown fragments support ATX/Setext headings and explicit HTML id/name
anchors. Generated anchors use rendered inline text (including image alt text),
lowercase Unicode letters/numbers/marks, retain underscores and hyphens, remove
punctuation/symbols, replace spaces with hyphens, and suffix duplicates with -1,
-2, etc. Custom anchors do not affect heading numbering. Code examples and YAML
frontmatter do not declare anchors. Fragments on non-Markdown files are unchecked.
For Markdown files inside skills/<name>/, parsed local hyperlinks (excluding
images, external URLs, and root-relative paths) also reject same-file links,
back-links to the skill's own SKILL.md, and duplicate link targets in one file
(distinct section anchors or query strings into the same target are allowed).
GitHub's heading rules:
https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax#section-links
"""

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
from urllib.parse import unquote, urlsplit

try:
    from markdown_it import MarkdownIt
    import yaml
except ImportError as error:
    sys.exit(f"{error}. Run: python3 scripts/check.py")


class RenderedHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.anchors = set()

    def handle_data(self, data):
        self.text.append(data)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.anchors.add(attrs["id"])
        if tag == "a" and attrs.get("name"):
            self.anchors.add(attrs["name"])
        if tag == "img":
            self.text.append(attrs.get("alt", ""))


def markdown_anchors(tokens, markdown):
    html = RenderedHTML()
    html.feed(markdown.renderer.render(tokens, markdown.options, {}))
    headings = set()
    for index, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        heading = RenderedHTML()
        heading.feed(markdown.renderer.renderInline(
            tokens[index + 1].children or [], markdown.options, {},
        ))
        text = "".join(heading.text).lower()
        slug = "".join(character for character in text if character in " _-"
                       or unicodedata.category(character)[0] in "LNM").replace(" ", "-")
        anchor = slug
        suffix = 0
        while anchor in headings:
            suffix += 1
            anchor = f"{slug}-{suffix}"
        headings.add(anchor)
    return headings | html.anchors


ROOT = Path(__file__).resolve().parents[1]
# Skills that must stay safely under Claude Code's ~5,000-token per-skill post-compaction re-attach cap.
SKILL_TOKEN_BUDGETS = {
    "coordinator": 3800,
}
LAYER_RANK = {
    "foundation": 0,
    "capability": 1,
    "workflow": 2,
}
LAYERS_FILE = ROOT / "scripts/skill_layers.json"
errors = []
files = [ROOT / p for p in subprocess.check_output(
    ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
    cwd=ROOT, text=True,
).splitlines()]
files = [path for path in files if path.is_file()]
sources = (ROOT / "SOURCES.md").read_text()
skills = sorted({ROOT / "skills" / p.relative_to(ROOT).parts[1]
                 for p in files if p.relative_to(ROOT).parts[0] == "skills"})
for path in files:
    parts = path.relative_to(ROOT).parts
    if parts[0] == "skills" and len(parts) > 3 and path.name == "SKILL.md":
        errors.append(f"{path.relative_to(ROOT)}: nested skill; keep every skill directly under skills/")
for folder in skills:
    if not folder.is_dir():
        errors.append(f"skills/{folder.name}: expected a skill folder")
        continue
    skill = folder / "SKILL.md"
    if not skill.is_file():
        errors.append(f"skills/{folder.name}: missing SKILL.md")
        continue
    text = skill.read_text()
    budget = SKILL_TOKEN_BUDGETS.get(folder.name)
    if budget is not None:
        estimated_tokens = len(text) / 4
        if estimated_tokens > budget:
            errors.append(
                f"{skill.relative_to(ROOT)}: estimated {estimated_tokens:.0f} tokens ({len(text)} chars / 4) "
                f"exceeds {budget}-token re-attach budget; move detail into code or references/"
            )
    source_name = folder.name
    frontmatter = re.match(r"\A---\n(.*?)\n---(?:\n|$)", text, re.S)
    if not frontmatter:
        errors.append(f"{skill.relative_to(ROOT)}: missing frontmatter")
    else:
        try:
            metadata = yaml.safe_load(frontmatter[1])
        except yaml.YAMLError as error:
            errors.append(f"{skill.relative_to(ROOT)}: invalid YAML: {error}")
            continue
        for field in ("name", "description"):
            value = metadata.get(field) if isinstance(metadata, dict) else None
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{skill.relative_to(ROOT)}: missing or empty {field}")
        name = metadata.get("name") if isinstance(metadata, dict) else None
        if isinstance(name, str) and name.strip():
            source_name = name.strip()
            if source_name != folder.name:
                errors.append(
                    f"{skill.relative_to(ROOT)}: name {source_name!r} "
                    f"does not match folder {folder.name!r}"
                )
        agent_file = folder / "agents" / "openai.yaml"
        try:
            agent_settings = yaml.safe_load(agent_file.read_text()) if agent_file.is_file() else {}
        except yaml.YAMLError as error:
            errors.append(f"{agent_file.relative_to(ROOT)}: invalid YAML: {error}")
            continue
        policy = agent_settings.get("policy", {}) if isinstance(agent_settings, dict) else {}
        claude_manual = isinstance(metadata, dict) and metadata.get("disable-model-invocation") is True
        codex_manual = isinstance(policy, dict) and policy.get("allow_implicit_invocation") is False
        if claude_manual != codex_manual:
            errors.append(f"skills/{folder.name}: invocation policy differs between SKILL.md and agents/openai.yaml")
    if f"\n## {source_name}\n" not in sources:
        errors.append(
            f"skills/{folder.name}: missing SOURCES.md entry for {source_name}"
        )

skill_layers = {}
allowed_upward_links = {}
if LAYERS_FILE.is_file():
    parsed = False
    try:
        layer_config = json.loads(LAYERS_FILE.read_text())
        parsed = True
    except json.JSONDecodeError as error:
        errors.append(f"scripts/skill_layers.json: invalid JSON: {error}")
    if parsed and not isinstance(layer_config, dict):
        errors.append("scripts/skill_layers.json: expected a JSON object")
    elif parsed:
        for key in sorted(set(layer_config) - {"layers", "allowed_upward_links"}):
            errors.append(f"scripts/skill_layers.json: unknown top-level key {key!r}")
        raw_layers = layer_config.get("layers")
        if not isinstance(raw_layers, dict):
            errors.append("scripts/skill_layers.json: 'layers' must be an object mapping skill names to layers")
            raw_layers = {}
        skill_names = {folder.name for folder in skills}
        for name, layer in sorted(raw_layers.items()):
            if not isinstance(layer, str) or layer not in LAYER_RANK:
                errors.append(
                    f"scripts/skill_layers.json: {name!r} has unknown layer {layer!r} "
                    f"(expected one of {', '.join(LAYER_RANK)})"
                )
                continue
            if name not in skill_names:
                errors.append(f"scripts/skill_layers.json: unknown skill {name!r}")
                continue
            skill_layers[name] = layer
        for name in sorted(skill_names - set(raw_layers)):
            errors.append(
                f"skills/{name}: missing layer in scripts/skill_layers.json "
                f"(classify as foundation, capability, or workflow)"
            )
        raw_allowed = layer_config.get("allowed_upward_links", [])
        if not isinstance(raw_allowed, list):
            errors.append("scripts/skill_layers.json: 'allowed_upward_links' must be a list of pointer objects")
            raw_allowed = []
        for index, entry in enumerate(raw_allowed):
            if not isinstance(entry, dict):
                errors.append(f"scripts/skill_layers.json: allowed_upward_links[{index}] must be an object")
                continue
            src_rel = entry.get("from")
            dst_rel = entry.get("to")
            reason = entry.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                errors.append(f"scripts/skill_layers.json: allowed_upward_links[{index}] needs a non-empty reason")
            if not isinstance(src_rel, str) or not isinstance(dst_rel, str) or not src_rel or not dst_rel:
                errors.append(
                    f"scripts/skill_layers.json: allowed_upward_links[{index}] needs non-empty 'from' and 'to' paths"
                )
                continue
            src_parts = Path(src_rel).parts
            dst_parts = Path(dst_rel).parts
            if (
                len(src_parts) < 3 or src_parts[0] != "skills"
                or len(dst_parts) < 3 or dst_parts[0] != "skills"
            ):
                errors.append(
                    f"scripts/skill_layers.json: allowed_upward_links[{index}] must use 'skills/<name>/...' paths"
                )
                continue
            src_skill, dst_skill = src_parts[1], dst_parts[1]
            if src_skill not in skill_layers or dst_skill not in skill_layers:
                errors.append(
                    f"scripts/skill_layers.json: allowed_upward_links[{index}] references an unknown skill"
                )
                continue
            if dst_rel != f"skills/{dst_skill}/SKILL.md":
                errors.append(
                    f"scripts/skill_layers.json: allowed_upward_links[{index}].to must be "
                    f"the exact skill entry point skills/{dst_skill}/SKILL.md"
                )
                continue
            if LAYER_RANK[skill_layers[dst_skill]] <= LAYER_RANK[skill_layers[src_skill]]:
                errors.append(
                    f"scripts/skill_layers.json: allowed_upward_links[{index}] ({src_rel} -> {dst_rel}) "
                    f"is not an upward link ({src_skill} is {skill_layers[src_skill]}, "
                    f"{dst_skill} is {skill_layers[dst_skill]})"
                )
                continue
            pointer = (src_rel, dst_rel)
            if pointer in allowed_upward_links:
                errors.append(
                    f"scripts/skill_layers.json: duplicate allowed_upward_links entry ({src_rel} -> {dst_rel})"
                )
                continue
            allowed_upward_links[pointer] = reason
elif LAYERS_FILE.exists() or LAYERS_FILE.is_symlink():
    errors.append("scripts/skill_layers.json: expected a regular file")

root_resolved = ROOT.resolve()
skills_root = (ROOT / "skills").resolve()
seen_upward_links = set()

markdown = MarkdownIt().enable("strikethrough")
documents = {}


def document(path):
    path = path.resolve()
    if path not in documents:
        text = re.sub(r"\A---\n.*?\n---(?:\n|$)", "", path.read_text(), count=1, flags=re.S)
        tokens = markdown.parse(text)
        documents[path] = (tokens, markdown_anchors(tokens, markdown))
    return documents[path]


source_entries = set()
source_tokens, _ = document(ROOT / "SOURCES.md")
for index, token in enumerate(source_tokens):
    entry = source_tokens[index + 1].content if token.type == "heading_open" and token.tag == "h2" else ""
    if not re.fullmatch(r"[a-z0-9-]+", entry):  # Repo-wide records have prose titles.
        continue
    if entry in source_entries:
        errors.append(f"SOURCES.md: duplicate entry {entry!r}")
    elif ROOT / "skills" / entry not in skills:
        errors.append(f"SOURCES.md: entry {entry!r} names no current skill; rename or remove it")
    source_entries.add(entry)

for path in files:
    if path.suffix.lower() != ".md":
        continue
    rel = path.relative_to(ROOT)
    in_skill = len(rel.parts) >= 3 and rel.parts[0] == "skills"
    here = path.resolve() if in_skill else None
    skill_md = (ROOT / "skills" / rel.parts[1] / "SKILL.md").resolve() if in_skill else None
    tokens, _ = document(path)
    targets = []
    for token in tokens:
        for child in token.children or []:
            if child.type == "link_open":
                targets.append(("link", child.attrGet("href")))
            elif child.type == "image":
                targets.append(("image", child.attrGet("src")))
    seen_links = set()
    for kind, target in targets:
        if target is None:
            continue
        link = urlsplit(target)
        if link.scheme or link.netloc or link.path.startswith("/"):
            continue
        destination = path.parent / unquote(link.path) if link.path else path
        if not destination.exists():
            errors.append(f"{rel}: missing link target {target}")
            continue
        if link.fragment and destination.is_file() and destination.suffix.lower() == ".md":
            _, anchors = document(destination)
            if unquote(link.fragment) not in anchors:
                errors.append(f"{rel}: missing Markdown anchor {target}")
        if in_skill and kind == "link":
            resolved = destination.resolve()
            key = (resolved, unquote(link.query), unquote(link.fragment))
            if resolved == here:
                errors.append(f"{rel}: same-file link {target}")
            elif resolved == skill_md:
                errors.append(f"{rel}: back-link to SKILL.md {target}")
            elif key in seen_links:
                errors.append(f"{rel}: duplicate link target {target}")
            else:
                seen_links.add(key)
            try:
                dst_rel = resolved.relative_to(skills_root)
            except ValueError:
                dst_rel = None
            if dst_rel is not None and len(dst_rel.parts) >= 1:
                src_skill = rel.parts[1]
                dst_skill = dst_rel.parts[0]
                if (
                    dst_skill != src_skill
                    and src_skill in skill_layers
                    and dst_skill in skill_layers
                    and LAYER_RANK[skill_layers[dst_skill]] > LAYER_RANK[skill_layers[src_skill]]
                ):
                    pointer = (rel.as_posix(), resolved.relative_to(root_resolved).as_posix())
                    if pointer in allowed_upward_links:
                        seen_upward_links.add(pointer)
                    else:
                        errors.append(
                            f"{rel}: upward dependency {src_skill} ({skill_layers[src_skill]}) -> "
                            f"{dst_skill} ({skill_layers[dst_skill]}) via {target}; "
                            "keep dependencies downward-only or allowlist an exact entry-boundary pointer in scripts/skill_layers.json"
                        )

for src_rel, dst_rel in sorted(set(allowed_upward_links) - seen_upward_links):
    errors.append(
        f"scripts/skill_layers.json: stale allowed_upward_links entry ({src_rel} -> {dst_rel}) "
        "(no matching upward link found)"
    )

if errors:
    print("\n".join(errors), file=sys.stderr)
    sys.exit(1)
if LAYERS_FILE.is_file():
    print(f"Checked {len(skills)} skills, local Markdown paths/anchors, skill link hygiene, and skill layers.")
else:
    print(f"Checked {len(skills)} skills, local Markdown paths/anchors, and skill link hygiene.")
