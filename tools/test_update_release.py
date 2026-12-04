from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

TOOL = Path(__file__).resolve().with_name("update_release.py")
SITE = TOOL.parent.parent
VERSION = "1.7.0.19"
ZIP_NAME = f"librephotos-{VERSION}-windows-x64.zip"

NOTES_ZH = """# Lumarcade 1.7.0.19

## 批量导出有了进度

导出多张照片时显示已完成数量和剩余数量。

- 支持一次导出整个相册。
- 导出完成后可以直接打开所在目录。

## 其他修复

- 修正了导出文件名中的序号。

## 上一版的内容一并包含

- 这条不应进入新版本内容。

## 安装包的一个环境限制

安装包说明不应进入改动列表。
"""

NOTES_EN = """# Lumarcade 1.7.0.19

## Progress for bulk export

Shows completed and remaining counts when exporting many photos.

- Export a whole album in one action.
- Open the destination folder when the export finishes.

## Other fixes

- Corrected sequence numbers in exported file names.

## Previous release contents are included

- This line must be skipped.
"""


class UpdateReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = Path(tempfile.mkdtemp(prefix="lumarcade-updater-"))
        shutil.copytree(SITE, self.temp / "site")
        self.site = self.temp / "site"
        self.release = self.temp / "release"
        self.release.mkdir()
        self.zip_path = self.release / ZIP_NAME
        with zipfile.ZipFile(self.zip_path, "w") as archive:
            archive.writestr(
                "librephotos/build_info.json",
                json.dumps({"version": VERSION, "git_hash": "abc1234", "files": []}),
            )
            archive.writestr("librephotos/librephotos.exe", b"not a real executable")
        self.digest = hashlib.sha256(self.zip_path.read_bytes()).hexdigest()
        (self.release / "SHA256SUMS").write_text(
            f"{self.digest}  {self.zip_path.name}\n", encoding="utf-8", newline="\n"
        )
        self.notes_zh = self.release / "notes-zh.md"
        self.notes_en = self.release / "notes-en.md"
        self.notes_zh.write_text(NOTES_ZH, encoding="utf-8", newline="\n")
        self.notes_en.write_text(NOTES_EN, encoding="utf-8", newline="\n")

    def tearDown(self) -> None:
        shutil.rmtree(self.temp, ignore_errors=True)

    def command(self, *extra: str) -> list[str]:
        return [
            sys.executable,
            str(TOOL),
            VERSION,
            "--notes-file",
            str(self.notes_zh),
            "--notes-en-file",
            str(self.notes_en),
            "--zip",
            str(self.zip_path),
            "--sha256sums",
            str(self.release / "SHA256SUMS"),
            "--completed-at",
            "2026-12-05 04:05",
            "--site-root",
            str(self.site),
            *extra,
        ]

    def run_tool(self, *extra: str, expected: int = 0) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            self.command(*extra),
            cwd=SITE,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            timeout=120,
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result

    def test_full_update_and_idempotence(self) -> None:
        first = self.run_tool()
        self.assertIn("1.7.0.19", first.stdout)
        data = json.loads((self.site / "data" / "releases.json").read_text(encoding="utf-8"))
        self.assertEqual(data["latest"], VERSION)
        self.assertEqual(data["releases"][0]["version"], VERSION)
        self.assertEqual(data["releases"][0]["bytes"], self.zip_path.stat().st_size)
        self.assertEqual(data["releases"][0]["sha256"], self.digest)
        self.assertEqual(len(data["releases"]), 19)

        for page in (self.site / "index.html", self.site / "en" / "index.html"):
            text = page.read_text(encoding="utf-8")
            self.assertIn(f'data-release="version">{VERSION}</span>', text)
            self.assertIn(ZIP_NAME, text)
            self.assertIn("2026-12-05 04:05", text)
            self.assertIn(self.digest, text)
            self.assertIn(
                "导出多张照片时显示已完成数量和剩余数量"
                if page.relative_to(self.site).as_posix() == "index.html"
                else "Shows completed and remaining counts when exporting many photos.",
                text,
            )
            self.assertNotIn("这条不应进入新版本内容", text)
            self.assertNotIn("安装包说明不应进入改动列表", text)

        for page in (self.site / "changelog.html", self.site / "en" / "changelog.html"):
            text = page.read_text(encoding="utf-8")
            self.assertIn(f'<!-- entry-start:{VERSION} -->', text)
            self.assertIn(f'id="v1-7-0-19"', text)
            self.assertIn(f'release-{VERSION}', text)
            self.assertEqual(text.count('<tr id="release-'), 19)
            self.assertEqual(text.count('class="tag tag-latest"'), 2)  # entry + table row
            self.assertNotIn("entry-start:1.7.0.18", text)

        second = self.run_tool("--check")
        self.assertIn("需要修改 0 个文件", second.stdout)

    def test_sha_mismatch_is_rejected(self) -> None:
        (self.release / "SHA256SUMS").write_text(f"{'0' * 64}  {ZIP_NAME}\n", encoding="utf-8")
        result = self.run_tool(expected=2)
        self.assertIn("SHA256 不匹配", result.stderr)
        data = json.loads((self.site / "data" / "releases.json").read_text(encoding="utf-8"))
        self.assertEqual(data["latest"], "1.7.0.18")

    def test_private_data_in_notes_is_rejected(self) -> None:
        self.notes_zh.write_text(
            NOTES_ZH.replace("支持一次导出整个相册。", "你的库里有 367 个视频。"),
            encoding="utf-8",
        )
        result = self.run_tool(expected=2)
        self.assertIn("真实库统计", result.stderr)

    def test_check_detects_drift(self) -> None:
        self.run_tool()
        index = self.site / "index.html"
        index.write_text(index.read_text(encoding="utf-8").replace("0.0 MiB", "999 MiB", 1), encoding="utf-8")
        result = self.run_tool("--check", expected=1)
        self.assertIn("需要修改", result.stdout)

    def test_missing_english_notes_links_to_chinese(self) -> None:
        command = self.command()
        index = command.index("--notes-en-file")
        del command[index:index + 2]
        result = subprocess.run(
            command,
            cwd=SITE,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        changelog_en = (self.site / "en" / "changelog.html").read_text(encoding="utf-8")
        self.assertNotIn(f'id="v1-7-0-19"', changelog_en)
        self.assertIn(f'href="../changelog.html#v1-7-0-19"', changelog_en)
        self.assertIn("Release notes for this version are currently available in Chinese.", (self.site / "en" / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
