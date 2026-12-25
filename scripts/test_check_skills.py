"""Exercise the checker CLI against small Git repositories."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


CHECKER = Path(__file__).with_name("check_skills.py")


class MarkdownLinkChecks(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / "scripts").mkdir()
        shutil.copyfile(CHECKER, self.root / "scripts/check_skills.py")
        (self.root / "SOURCES.md").write_text("")
        subprocess.run(["git", "init", "--quiet", str(self.root)], check=True)

    def check(self, files, succeeds=True):
        for name, content in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        result = subprocess.run(
            [sys.executable, str(self.root / "scripts/check_skills.py")],
            text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0 if succeeds else 1, result.stderr)
        return result

    def test_relative_and_same_document_headings(self):
        self.check({
            "README.md": "[same](#local-heading) [other](docs/guide.md#setup)\n\n# Local heading\n",
            "docs/guide.md": "Setup\n=====\n",
        })

    def test_missing_and_renamed_heading_fail(self):
        self.check({"README.md": "# Before\n\n[section](#before)\n"})
        result = self.check({"README.md": "# After\n\n[section](#before)\n"}, succeeds=False)
        self.assertIn("README.md: missing Markdown anchor #before", result.stderr)

    def test_rendered_heading_text_and_unicode(self):
        self.check({
            "README.md": "[guide](guide.md#thisll-be-a-helpful-section-about-the-greek-letter-θ)\n"
                         "[formatting](guide.md#api-code-label--image)\n",
            "guide.md": "# This'll be a _Helpful_ Section About the Greek Letter Θ!\n"
                        "# **API** `Code` [Label](https://example.com) &amp; ![Image](image.png)\n",
            "image.png": "dummy",
        })

    def test_duplicates_and_existing_suffixes_remain_unique(self):
        self.check({
            "README.md": "# Setup\n# Setup-1\n# Setup\n# Setup\n\n"
                         "[one](#setup) [two](#setup-1) [three](#setup-2) [four](#setup-3)\n",
        })
        result = self.check({
            "README.md": "# Setup\n# Setup\n\n[missing](#setup-2)\n",
        }, succeeds=False)
        self.assertIn("missing Markdown anchor #setup-2", result.stderr)

    def test_percent_encoded_paths_and_fragments(self):
        self.check({
            "README.md": "[guide](docs/space%20name.md#caf%C3%A9)\n",
            "docs/space name.md": "# Café\n",
        })

    def test_explicit_anchors_and_heading_numbering(self):
        self.check({
            "README.md": '<a name="legacy"></a>\n<div id="custom"></div>\n'
                         '<a name="setup"></a>\n\n# Setup\n# Setup\n\n'
                         '[legacy](#legacy) [custom](#custom) [duplicate](#setup-1)\n',
        })

    def test_code_examples_and_frontmatter_do_not_declare_anchors(self):
        result = self.check({
            "README.md": '---\nname: hidden\n---\n\n'
                         '```md\n# Example\n<a id="fake"></a>\n```\n\n'
                         '[code](#example) [html](#fake) [metadata](#name-hidden)\n',
        }, succeeds=False)
        self.assertIn("missing Markdown anchor #example", result.stderr)
        self.assertIn("missing Markdown anchor #fake", result.stderr)
        self.assertIn("missing Markdown anchor #name-hidden", result.stderr)

    def test_existing_path_checks_and_ignored_link_types(self):
        self.check({
            "README.md": "[web](https://example.com/#anything) [root](/elsewhere.md#anything)\n"
                         "[asset](asset.txt#anything) [directory](docs/) [empty](#)\n",
            "asset.txt": "text",
            "docs/guide.md": "# Guide\n",
        })
        result = self.check({"README.md": "[missing](absent.md#heading)\n"}, succeeds=False)
        self.assertIn("missing link target absent.md#heading", result.stderr)

    def test_reference_links_are_checked(self):
        result = self.check({
            "README.md": "[guide][target]\n\n[target]: guide.md#missing\n",
            "guide.md": "# Existing\n",
        }, succeeds=False)
        self.assertIn("missing Markdown anchor guide.md#missing", result.stderr)

    def test_skill_rejects_same_file_anchor_jump_links(self):
        result = self.check({
            "SOURCES.md": "\n## demo\n",
            "skills/demo/SKILL.md": (
                "---\nname: demo\ndescription: Demo skill.\n---\n\n"
                "# Demo\n\nSee [details](#details) and [self](SKILL.md#details).\n\n"
                "## Details\n"
            ),
            "skills/demo/references/guide.md": (
                "# Guide\n\nJump to [step](#step).\n\n## Step\n"
            ),
        }, succeeds=False)
        self.assertIn("skills/demo/SKILL.md: same-file link #details", result.stderr)
        self.assertIn("skills/demo/SKILL.md: same-file link SKILL.md#details", result.stderr)
        self.assertIn("skills/demo/references/guide.md: same-file link #step", result.stderr)

    def test_skill_rejects_back_links_to_own_skill_md_but_allows_other_skills(self):
        self.check({
            "SOURCES.md": "\n## alpha\n\n## beta\n",
            "skills/alpha/SKILL.md": (
                "---\nname: alpha\ndescription: Alpha.\n---\n\n"
                "See [guide](references/guide.md).\n"
            ),
            "skills/alpha/references/guide.md": "Use [beta](../../beta/SKILL.md).\n",
            "skills/beta/SKILL.md": "---\nname: beta\ndescription: Beta.\n---\n\n# Beta\n",
        })
        result = self.check({
            "skills/alpha/references/guide.md": "See [main](../SKILL.md) and [top](../SKILL.md#alpha).\n",
            "skills/alpha/ADR.md": "Apply [rules](SKILL.md#alpha).\n",
            "skills/alpha/SKILL.md": "---\nname: alpha\ndescription: Alpha.\n---\n\n# Alpha\n",
        }, succeeds=False)
        self.assertIn("back-link to SKILL.md ../SKILL.md", result.stderr)
        self.assertIn("back-link to SKILL.md ../SKILL.md#alpha", result.stderr)
        self.assertIn("back-link to SKILL.md SKILL.md#alpha", result.stderr)

    def test_skill_rejects_duplicate_local_links_with_allowed_exceptions(self):
        self.check({
            "SOURCES.md": "\n## demo\n",
            "skills/demo/SKILL.md": (
                "---\nname: demo\ndescription: Demo.\n---\n\n"
                "Read [guide](references/guide.md), [part a](references/guide.md#part-a), "
                "[part b](references/guide.md#part-b), "
                "[monthly](references/report.html?view=monthly), "
                "[annual](references/report.html?view=annual), "
                "[ext 1](https://example.com), [ext 2](https://example.com), "
                "![img 1](references/pic.png), and ![img 2](references/pic.png).\n"
            ),
            "skills/demo/references/guide.md": "# Guide\n\n## Part A\n\n## Part B\n\n## Café\n",
            "skills/demo/references/report.html": "<p>ok</p>\n",
            "skills/demo/references/pic.png": "dummy",
        })
        result = self.check({
            "skills/demo/SKILL.md": (
                "---\nname: demo\ndescription: Demo.\n---\n\n"
                "Read [one](references/guide.md), [two](./references/guide.md), "
                "[cafe 1](references/guide.md#café), and [cafe 2](references/guide.md#caf%C3%A9).\n"
            ),
        }, succeeds=False)
        self.assertIn("duplicate link target ./references/guide.md", result.stderr)
        self.assertIn("duplicate link target references/guide.md#caf%C3%A9", result.stderr)

    def test_skill_missing_targets_and_symlink_loops_do_not_crash_or_double_report(self):
        loop = self.root / "skills/demo/references/loop.md"
        loop.parent.mkdir(parents=True, exist_ok=True)
        loop.symlink_to("loop.md")
        result = self.check({
            "SOURCES.md": "\n## demo\n",
            "skills/demo/SKILL.md": (
                "---\nname: demo\ndescription: Demo.\n---\n\n"
                "See [a](references/absent.md), [b](references/absent.md), "
                "and [loop](references/loop.md).\n"
            ),
        }, succeeds=False)
        self.assertIn("missing link target references/absent.md", result.stderr)
        self.assertIn("missing link target references/loop.md", result.stderr)
        self.assertNotIn("duplicate link target", result.stderr)

    def test_duplicate_and_same_file_rules_do_not_restrict_root_docs(self):
        self.check({
            "README.md": (
                "# Top\n\n[top](#top) [a](docs/guide.md) [b](docs/guide.md)\n"
            ),
            "docs/guide.md": "# Guide\n",
        })

    def test_coordinator_skill_token_budget(self):
        header = "---\nname: coordinator\ndescription: Coordinate work.\n---\n\n# Coordinator\n\n"
        self.check({
            "SOURCES.md": "\n## coordinator\n",
            "skills/coordinator/SKILL.md": header + ("x" * 1000) + "\n",
        })
        oversized = header + ("x" * (3800 * 4 + 40)) + "\n"
        result = self.check({
            "SOURCES.md": "\n## coordinator\n",
            "skills/coordinator/SKILL.md": oversized,
        }, succeeds=False)
        self.assertIn("skills/coordinator/SKILL.md: estimated", result.stderr)
        self.assertIn("exceeds 3800-token re-attach budget", result.stderr)

    def test_nested_skill_folders_are_rejected(self):
        demo = "---\nname: demo\ndescription: Demo.\n---\n\n# Demo\n"
        self.check({"SOURCES.md": "\n## demo\n", "skills/demo/SKILL.md": demo, "skills/demo/references/guide.md": "# Guide\n"})
        result = self.check({"skills/demo/child/SKILL.md": demo}, succeeds=False)
        self.assertIn("skills/demo/child/SKILL.md: nested skill", result.stderr)
        result = self.check({"skills/group/child/SKILL.md": demo}, succeeds=False)
        self.assertIn("skills/group/child/SKILL.md: nested skill", result.stderr)

    def test_source_entries_name_one_current_skill(self):
        demo = "---\nname: demo\ndescription: Demo.\n---\n\n# Demo\n"
        self.check({
            "SOURCES.md": "\n## demo\n\n## Host instructions and sync\n\n```md\n## example\n```\n",
            "skills/demo/SKILL.md": demo,
        })
        (self.root / "skills/old-demo").mkdir()  # Git leaves empty folders behind after a rename.
        result = self.check({"SOURCES.md": "\n## demo\n\n## old-demo\n\n## demo\n"}, succeeds=False)
        self.assertIn("SOURCES.md: entry 'old-demo' names no current skill", result.stderr)
        self.assertIn("SOURCES.md: duplicate entry 'demo'", result.stderr)

    def test_skill_layers_rejects_unclassified_and_unknown_skills(self):
        result = self.check({
            "SOURCES.md": "\n## core\n\n## tool\n",
            "skills/core/SKILL.md": "---\nname: core\ndescription: Core.\n---\n\n# Core\n",
            "skills/tool/SKILL.md": "---\nname: tool\ndescription: Tool.\n---\n\n# Tool\n",
            "scripts/skill_layers.json": (
                '{\n'
                '  "layers": {\n'
                '    "core": "foundation",\n'
                '    "ghost": "capability",\n'
                '    "bad": "invalid"\n'
                '  }\n'
                '}\n'
            ),
        }, succeeds=False)
        self.assertIn("skills/tool: missing layer in scripts/skill_layers.json", result.stderr)
        self.assertIn("scripts/skill_layers.json: unknown skill 'ghost'", result.stderr)
        self.assertIn("scripts/skill_layers.json: 'bad' has unknown layer 'invalid'", result.stderr)

    def test_skill_layers_enforces_downward_only_and_allowlist(self):
        base = {
            "SOURCES.md": "\n## base\n\n## cap\n\n## peer\n\n## flow\n",
            "skills/base/SKILL.md": "---\nname: base\ndescription: Base.\n---\n\n# Base\n",
            "skills/peer/SKILL.md": "---\nname: peer\ndescription: Peer.\n---\n\n# Peer\n",
            "skills/cap/SKILL.md": (
                "---\nname: cap\ndescription: Cap.\n---\n\n"
                "Uses [base](../base/SKILL.md) and [peer](../peer/SKILL.md).\n"
            ),
            "skills/flow/SKILL.md": (
                "---\nname: flow\ndescription: Flow.\n---\n\n"
                "Chains [cap](../cap/SKILL.md) and [base](../base/SKILL.md).\n"
            ),
            "skills/flow/references/internals.md": "# Internals\n",
            "scripts/skill_layers.json": (
                '{\n'
                '  "layers": {\n'
                '    "base": "foundation",\n'
                '    "cap": "capability",\n'
                '    "peer": "capability",\n'
                '    "flow": "workflow"\n'
                '  }\n'
                '}\n'
            ),
        }
        self.check(base)

        # Upward links from SKILL.md and references/*.md fail by default.
        result = self.check({
            "skills/base/SKILL.md": (
                "---\nname: base\ndescription: Base.\n---\n\n"
                "Leaks to [cap](../cap/SKILL.md).\n"
            ),
            "skills/cap/references/guide.md": "Leaks to [flow](../../flow/SKILL.md).\n",
        }, succeeds=False)
        self.assertIn(
            "skills/base/SKILL.md: upward dependency base (foundation) -> cap (capability)",
            result.stderr,
        )
        self.assertIn(
            "skills/cap/references/guide.md: upward dependency cap (capability) -> flow (workflow)",
            result.stderr,
        )

        # Exact entry points pass from both SKILL.md and a reference file.
        exact_allowlist = (
            '{\n'
            '  "layers": {\n'
            '    "base": "foundation",\n'
            '    "cap": "capability",\n'
            '    "peer": "capability",\n'
            '    "flow": "workflow"\n'
            '  },\n'
            '  "allowed_upward_links": [\n'
            '    {"from": "skills/base/SKILL.md", "to": "skills/cap/SKILL.md", "reason": "Test exception."},\n'
            '    {"from": "skills/cap/references/guide.md", "to": "skills/flow/SKILL.md", "reason": "Entry-boundary guardrail."}\n'
            '  ]\n'
            '}\n'
        )
        self.check({"scripts/skill_layers.json": exact_allowlist})

        # A second upward target between the same skill pair still fails (no skill-pair wildcard).
        result = self.check({
            "skills/cap/references/guide.md": (
                "Routes to [flow](../../flow/SKILL.md) and reads "
                "[internals](../../flow/references/internals.md).\n"
            ),
        }, succeeds=False)
        self.assertIn(
            "skills/cap/references/guide.md: upward dependency cap (capability) -> flow (workflow) "
            "via ../../flow/references/internals.md",
            result.stderr,
        )

        for target in ("references/internals.md", "references/SKILL.md"):
            with self.subTest(target=target):
                result = self.check({
                    f"skills/flow/{target}": "# Internals\n",
                    "skills/cap/references/guide.md": f"Reads [flow](../../flow/{target}).\n",
                    "scripts/skill_layers.json": exact_allowlist.replace(
                        "skills/flow/SKILL.md", f"skills/flow/{target}"
                    ),
                }, succeeds=False)
                self.assertIn("allowed_upward_links[1].to must be the exact skill entry point", result.stderr)
                self.assertIn(f"via ../../flow/{target}", result.stderr)

        # Stale, duplicate, non-upward, peer, unknown-skill, or reasonless allowlist entries fail.
        result = self.check({
            "skills/base/SKILL.md": "---\nname: base\ndescription: Base.\n---\n\n# Base\n",
            "skills/cap/references/guide.md": "Routes to [flow](../../flow/SKILL.md).\n",
            "scripts/skill_layers.json": (
                '{\n'
                '  "layers": {\n'
                '    "base": "foundation",\n'
                '    "cap": "capability",\n'
                '    "peer": "capability",\n'
                '    "flow": "workflow"\n'
                '  },\n'
                '  "allowed_upward_links": [\n'
                '    {"from": "skills/base/SKILL.md", "to": "skills/cap/SKILL.md", "reason": "Stale exception."},\n'
                '    {"from": "skills/cap/references/guide.md", "to": "skills/flow/SKILL.md", "reason": ""},\n'
                '    {"from": "skills/cap/references/guide.md", "to": "skills/flow/SKILL.md", "reason": "Duplicate."},\n'
                '    {"from": "skills/flow/SKILL.md", "to": "skills/cap/SKILL.md", "reason": "Downward."},\n'
                '    {"from": "skills/cap/SKILL.md", "to": "skills/peer/SKILL.md", "reason": "Same layer."},\n'
                '    {"from": "skills/cap/SKILL.md", "to": "skills/ghost/SKILL.md", "reason": "Unknown."},\n'
                '    {"from": "README.md", "to": "skills/flow/SKILL.md", "reason": "Bad path."}\n'
                '  ]\n'
                '}\n'
            ),
        }, succeeds=False)
        self.assertIn(
            "stale allowed_upward_links entry (skills/base/SKILL.md -> skills/cap/SKILL.md)",
            result.stderr,
        )
        self.assertIn("allowed_upward_links[1] needs a non-empty reason", result.stderr)
        self.assertIn("duplicate allowed_upward_links entry", result.stderr)
        self.assertIn("is not an upward link (flow is workflow, cap is capability)", result.stderr)
        self.assertIn("is not an upward link (cap is capability, peer is capability)", result.stderr)
        self.assertIn("allowed_upward_links[5] references an unknown skill", result.stderr)
        self.assertIn("allowed_upward_links[6] must use 'skills/<name>/...' paths", result.stderr)

    def test_skill_layers_rejects_malformed_manifests_and_symlinks(self):
        base = {
            "SOURCES.md": "\n## a\n\n## b\n",
            "skills/a/SKILL.md": "---\nname: a\ndescription: A.\n---\n\n# A\n",
            "skills/b/SKILL.md": "---\nname: b\ndescription: B.\n---\n\n# B\n",
        }
        # JSON null must fail rather than silently disabling layer checks.
        result = self.check({**base, "scripts/skill_layers.json": "null\n"}, succeeds=False)
        self.assertIn("scripts/skill_layers.json: expected a JSON object", result.stderr)

        # Invalid JSON fails cleanly without cascading schema errors.
        result = self.check({"scripts/skill_layers.json": "{bad json\n"}, succeeds=False)
        self.assertIn("scripts/skill_layers.json: invalid JSON", result.stderr)
        self.assertNotIn("'layers' must be an object", result.stderr)

        # Unhashable layer value, unknown top-level key, and non-list allowed_upward_links fail cleanly.
        result = self.check({
            "scripts/skill_layers.json": (
                '{"layers": {"a": ["foundation"], "b": "workflow"}, '
                '"allowed_upward_links": {}, "extra": 1}\n'
            ),
        }, succeeds=False)
        self.assertIn("scripts/skill_layers.json: unknown top-level key 'extra'", result.stderr)
        self.assertIn("'a' has unknown layer ['foundation']", result.stderr)
        self.assertIn("'allowed_upward_links' must be a list of pointer objects", result.stderr)

        # Symlinked upward target resolves to the higher skill and fails.
        link_path = self.root / "skills/a/references/alias.md"
        link_path.parent.mkdir(parents=True, exist_ok=True)
        link_path.symlink_to("../../b/SKILL.md")
        result = self.check({
            "skills/a/SKILL.md": (
                "---\nname: a\ndescription: A.\n---\n\nSee [alias](references/alias.md).\n"
            ),
            "scripts/skill_layers.json": '{"layers": {"a": "foundation", "b": "workflow"}}\n',
        }, succeeds=False)
        self.assertIn("upward dependency a (foundation) -> b (workflow)", result.stderr)

        # Broken symlink manifest fails rather than silently skipping layer checks.
        layers_path = self.root / "scripts/skill_layers.json"
        layers_path.unlink()
        layers_path.symlink_to("missing.json")
        result = self.check({"skills/a/SKILL.md": "---\nname: a\ndescription: A.\n---\n\n# A\n"}, succeeds=False)
        self.assertIn("scripts/skill_layers.json: expected a regular file", result.stderr)

    def test_repo_has_skill_layers_manifest(self):
        layers_file = Path(__file__).with_name("skill_layers.json")
        self.assertTrue(layers_file.is_file(), "Expected scripts/skill_layers.json in repository")


if __name__ == "__main__":
    unittest.main()
