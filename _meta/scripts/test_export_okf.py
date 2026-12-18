#!/usr/bin/env python3

from __future__ import annotations

import hashlib
import json
import zipfile
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, Path(__file__).resolve().parent.as_posix())

import export_okf


class OkfExportTest(unittest.TestCase):
    def test_exports_portable_bundle_with_provenance_and_standard_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "raw").mkdir()
            (root / "wiki/sources").mkdir(parents=True)
            (root / "wiki/concepts").mkdir(parents=True)
            (root / "wiki/projects").mkdir(parents=True)
            (root / "wiki/derived").mkdir(parents=True)
            (root / "raw/paper.pdf").write_bytes(b"paper")
            (root / "AGENTS.md").write_text(
                "# Schema\n\nUse inline examples such as `[[wiki-links]]` without turning them into graph edges.\n",
                encoding="utf-8",
            )
            (root / "wiki/INDEX.md").write_text("# Index\n", encoding="utf-8")
            (root / "wiki/LOG.md").write_text(
                "# Wiki Log\n\n## [2026-01-02T10:00:00] compile | Refreshed source pages\n",
                encoding="utf-8",
            )
            (root / "wiki/sources/source-a.md").write_text(
                "---\n"
                'title: "Source A"\n'
                'note_type: "source"\n'
                'source_id: "source-a"\n'
                'source_status: "compiled"\n'
                'lead_author: "Ada Lovelace"\n'
                'okf_verified_by: "human:researcher"\n'
                'okf_verified_at: "2026-01-02T10:00:00Z"\n'
                "sources:\n"
                '  - "raw/paper.pdf"\n'
                "tags:\n"
                '  - "research/source"\n'
                "---\n\n"
                "# Source A\n\n## TL;DR\n\nA compact account of the source.\n",
                encoding="utf-8",
            )
            (root / "wiki/concepts/concept-a.md").write_text(
                "---\n"
                'title: "Concept A"\n'
                'note_type: "concept"\n'
                "sources:\n"
                '  - "raw/paper.pdf"\n'
                "---\n\n"
                "# Concept A\n\n## Definition\n\nConcept A is grounded in [[Source A]].\n",
                encoding="utf-8",
            )
            (root / "wiki/projects/project-a.md").write_text(
                "---\n"
                'title: "Project A"\n'
                'note_type: "project"\n'
                'project_id: "project-a"\n'
                'project_status: "active"\n'
                "snapshot_date: 2099-01-01\n"
                "sources:\n"
                '  - "[[Concept A]]"\n'
                "---\n\n"
                "# Project A\n\n## Project Thesis\n\nA current research project.\n",
                encoding="utf-8",
            )
            (root / "wiki/derived/answer.md").write_text(
                "---\n"
                'title: "Answer A"\n'
                "context_files:\n"
                '  - "wiki/concepts/concept-a.md"\n'
                "---\n\n"
                "# Answer A\n\n## Answer\n\nA durable synthesis of [[Concept A]].\n",
                encoding="utf-8",
            )

            result = export_okf.export_okf(root)

            self.assertTrue(result["conformance"]["valid"])
            self.assertEqual(result["conformance"]["warnings"], [])
            self.assertEqual(result["documents"], 5)
            self.assertTrue((root / "output/research-wiki-okf.zip").is_file())

            root_index = (root / "output/okf/index.md").read_text(encoding="utf-8")
            self.assertIn('okf_version: "0.2"', root_index)
            self.assertIn("[Projects](projects/)", root_index)
            self.assertTrue((root / "output/okf/concepts/index.md").is_file())

            source = (root / "output/okf/sources/source-a.md").read_text(encoding="utf-8")
            self.assertIn('type: "Research Source"', source)
            self.assertIn('generated: {"by":"process:research-wiki-compiler"', source)
            self.assertIn('verified: {"by":"human:researcher","at":"2026-01-02T10:00:00Z"}', source)
            self.assertIn('"author":"human:ada-lovelace"', source)
            self.assertIn('resource: "../../../raw/paper.pdf"', source)

            concept = (root / "output/okf/concepts/concept-a.md").read_text(encoding="utf-8")
            self.assertIn('"resource":"/sources/source-a.md"', concept)
            self.assertIn("[Source A](/sources/source-a.md)", concept)
            schema = (root / "output/okf/system/schema.md").read_text(encoding="utf-8")
            self.assertIn("`[[wiki-links]]`", schema)
            self.assertNotIn("/unresolved/wiki-links.md", schema)

            project = (root / "output/okf/projects/project-a.md").read_text(encoding="utf-8")
            self.assertIn('stale_after: "2099-04-01T00:00:00Z"', project)
            derived = (root / "output/okf/derived/answer.md").read_text(encoding="utf-8")
            self.assertIn('status: "draft"', derived)
            self.assertIn('"resource":"/concepts/concept-a.md"', derived)

            manifest = json.loads((root / "output/okf/manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["summary"]["documents"], 5)
            self.assertEqual(manifest["summary"]["trust"]["human_reviewed"], 1)
            self.assertEqual(manifest["summary"]["trust"]["unverified"], 4)
            self.assertIn(
                {"source": "concepts/concept-a", "target": "sources/source-a", "kind": "source"},
                manifest["relationships"],
            )
            self.assertIn(
                {"source": "concepts/concept-a", "target": "sources/source-a", "kind": "link"},
                manifest["relationships"],
            )


    def test_external_reference_closure_is_portable_and_preserves_originals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root, external = base / "workspace", base / "工程 outputs"
            (root / "_meta").mkdir(parents=True)
            (root / "wiki/projects").mkdir(parents=True)
            (external / "first").mkdir(parents=True)
            (external / "second").mkdir()
            (external / "assets").mkdir()
            (external / "capture").mkdir()
            (root / "_meta/config.json").write_text(json.dumps({"wiki_dir": "wiki", "okf_external_roots": {"helix": str(external)}}))
            (root / "AGENTS.md").write_text("# Schema\n", encoding="utf-8")
            report_a, report_b = external / "first/report.md", external / "second/report.md"
            image = external / "assets/图片 space.png"
            provenance = external / "assets/evidence.json"
            source_code = external / "assets/model.cxx"
            html_capture = external / "capture/page.html"
            image.write_bytes(b"image-bytes")
            provenance.write_text('{"value": 42}\n')
            source_code.write_text("int main() {}\n")
            (external / "assets/not-linked.bin").write_bytes(b"must-not-be-copied")
            (base / "outside.md").write_text("# Outside allowed roots\n")
            report_a.write_text(
                '---\ntitle: "First report"\nsources:\n  - "../assets/evidence.json"\n---\n\n'
                '# First report\n\n[Next](../second/report.md#Section-A)\n'
                '![Image](<../assets/图片 space.png>)\n[Capture](../capture/page.html#ID-UPPER)\n'
                '[Folder](../capture/)\n[Missing](missing.md)\n[Outside](../../outside.md)\n'
                '[Web](https://example.org/paper#Case-Sensitive)\n'
                f'`[Code link]({external / "assets/not-linked.bin"})`\n'
                f'```markdown\n[Code block]({external / "assets/not-linked.bin"})\n```\n',
                encoding="utf-8",
            )
            report_b.write_text("# Second report\n\n## Section-A\n\n[First](../first/report.md)\n", encoding="utf-8")
            html_capture.write_text(
                f'<html><img src="../assets/图片%20space.png"><a href="{report_b}#Case-ID">Report</a>'
                '<link href="missing-capture.css"><a href="https://example.org/">Web</a></html>',
                encoding="utf-8",
            )
            native = root / "wiki/projects/project.md"
            native.write_text(
                '---\ntitle: "Project"\nnote_type: "project"\nsources:\n'
                f'  - {json.dumps(str(report_a), ensure_ascii=False)}\n'
                f'  - {json.dumps(str(source_code), ensure_ascii=False)}\n---\n\n'
                f'# Project\n\n[First](<{report_a}#Exact-Anchor> "Report title")\n'
                f'[File URL](<{report_b.as_uri()}#URL-Anchor>)\n'
                f'Literal `{external / "assets/not-linked.bin"}`.\n',
                encoding="utf-8",
            )
            before = {path: path.read_bytes() for path in [native, *external.rglob("*")] if path.is_file()}

            result = export_okf.export_okf(root)
            bundle = root / "output/okf"
            external_bundle = bundle / "sources/external/helix"
            self.assertTrue(result["conformance"]["valid"])
            self.assertEqual(result["external_resources"]["files"], 6)
            self.assertEqual(result["external_resources"]["directory_indexes"], 1)
            self.assertEqual(result["external_resources"]["unresolved_document_references"], 2)
            self.assertEqual(result["external_resources"]["unresolved_capture_references"], 1)
            self.assertEqual(before, {path: path.read_bytes() for path in before})
            self.assertFalse((external_bundle / "assets/not-linked.bin").exists())
            self.assertEqual((external_bundle / "assets/model.cxx").read_bytes(), source_code.read_bytes())
            self.assertEqual((external_bundle / "assets/图片 space.png").read_bytes(), image.read_bytes())
            self.assertNotEqual((external_bundle / "first/report.md").read_text(), (external_bundle / "second/report.md").read_text())
            project_text = (bundle / "projects/project.md").read_text(encoding="utf-8")
            self.assertIn('[First](../sources/external/helix/first/report.md#Exact-Anchor "Report title")', project_text)
            self.assertIn('[File URL](../sources/external/helix/second/report.md#URL-Anchor)', project_text)
            self.assertIn('"resource":"../sources/external/helix/first/report.md"', project_text)
            self.assertIn('"resource":"../sources/external/helix/assets/model.cxx"', project_text)
            first = (external_bundle / "first/report.md").read_text(encoding="utf-8")
            self.assertIn('type: "External Research Document"', first)
            self.assertIn('"resource":"../assets/evidence.json"', first)
            self.assertIn('[Next](../second/report.md#Section-A)', first)
            self.assertIn('[Web](https://example.org/paper#Case-Sensitive)', first)
            self.assertIn(f'`[Code link]({external / "assets/not-linked.bin"})`', first)
            html_text = (external_bundle / "capture/page.html").read_text(encoding="utf-8")
            self.assertIn('href="../second/report.md#Case-ID"', html_text)
            self.assertIn('href="missing-capture.css"', html_text)
            self.assertIn('href="https://example.org/"', html_text)
            self.assertTrue((external_bundle / "capture/_bundle-index.md").is_file())
            inventory = result["manifest"]["external_resources"]["files"]
            for entry in inventory:
                self.assertEqual(entry["export_sha256"], hashlib.sha256((bundle / entry["path"]).read_bytes()).hexdigest())
                if entry["kind"] == "file":
                    original = external / entry["source_relative_path"]
                    self.assertEqual(entry["source_sha256"], hashlib.sha256(original.read_bytes()).hexdigest())
                    self.assertTrue(entry["references"])
            with zipfile.ZipFile(root / "output/research-wiki-okf.zip") as archive:
                relocated = base / "relocated"
                archive.extractall(relocated)
            relocated_bundle = relocated / "research-wiki-okf"
            for markdown in relocated_bundle.rglob("*.md"):
                for target in export_okf.markdown_links(markdown.read_text(encoding="utf-8")):
                    if target.startswith(("https:", "#")) or target in {"missing.md", "../../outside.md"}:
                        continue
                    path_part = export_okf.unquote(target.split("#", 1)[0])
                    resolved = (markdown.parent / path_part).resolve()
                    self.assertTrue(resolved.is_relative_to(relocated_bundle.resolve()), (markdown, target))
                    self.assertTrue(resolved.exists(), (markdown, target))
            # Repeated export and the HTML export's future regeneration entry point
            # use the persisted configuration, so the attachment inventory remains.
            again = export_okf.export_okf(root)
            self.assertEqual(again["external_resources"], result["external_resources"])
            self.assertEqual(before, {path: path.read_bytes() for path in before})

    def test_external_bundle_is_opt_in_and_invalid_roots_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "wiki-root"
            (root / "wiki/projects").mkdir(parents=True)
            external = base / "report.md"
            external.write_text("# External\n")
            (root / "wiki/projects/a.md").write_text(f"# A\n\n[External]({external})\n")
            result = export_okf.export_okf(root)
            self.assertEqual(result["external_resources"]["files"], 0)
            self.assertIn(str(external), (root / "output/okf/projects/a.md").read_text())
            self.assertFalse((root / "output/okf/sources/external").exists())
            with self.assertRaises(ValueError):
                export_okf.external_roots({"okf_external_roots": {"../../escape": str(base)}})
            with self.assertRaises(ValueError):
                export_okf.external_roots({"okf_external_roots": {"helix": "relative/path"}})

    def test_validator_rejects_non_reserved_markdown_without_type(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp)
            (bundle / "index.md").write_text(
                '---\nokf_version: "0.2"\n---\n\n# Bundle\n',
                encoding="utf-8",
            )
            (bundle / "log.md").write_text(
                "# Log\n\n## 2026-01-01\n* **Creation**: Initialized.\n",
                encoding="utf-8",
            )
            (bundle / "bad.md").write_text("# Missing frontmatter\n", encoding="utf-8")

            result = export_okf.validate_okf_bundle(
                bundle,
                now=datetime(2026, 1, 2, tzinfo=timezone.utc),
            )

            self.assertFalse(result["valid"])
            self.assertIn("Missing YAML frontmatter.", [item["message"] for item in result["errors"]])


if __name__ == "__main__":
    unittest.main()
