#!/usr/bin/env python3
"""Update the static Lumarcade site from one verified Windows release.

The script is deliberately limited to the website repository. It reads the
release ZIP and public release notes, verifies the build metadata, archive
size, SHA256 and SHA256SUMS entry, then updates both language versions,
the release data file and both changelog tables.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

BEIJING = timezone(timedelta(hours=8))
REPO_URL = "https://github.com/YuQueMAX/Lumarcade"
SITE_ROOT = Path(__file__).resolve().parent.parent
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")
TAG_RE = re.compile(r"\b1\.\d+\.\d+\.\d{2}\b")
SKIP_SECTION_WORDS = (
    "上一版的内容一并包含",
    "安装包的一个环境限制",
    "升级说明",
    "注意事项",
    "路线图",
)
UNSAFE_PATTERNS = (
    (re.compile(r"\b[A-Za-z]:\\"), "本地绝对路径"),
    (re.compile(r"(?i)(?:/Users/|/home/|\\\\Users\\)"), "本地用户路径"),
    (re.compile(r"\b(?:10|127)\.\d{1,3}\.\d{1,3}\.\d{1,3}\b"), "内网 IP"),
    (re.compile(r"\b192\.168\.\d{1,3}\.\d{1,3}\b"), "内网 IP"),
    (re.compile(r"\b172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b"), "内网 IP"),
    (re.compile(r"(?i)(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16})"), "令牌或密钥"),
    (re.compile(r"你的(?:库|图库)[^\n]{0,20}\d+"), "真实库统计"),
    (re.compile(r"\d+\s*(?:张|个)\s*(?:照片|视频|人脸|文件|相册|用户)"), "真实库统计"),
    (re.compile(r"本机实测|真实库|与安装前一致|核对过|验证过"), "实测或核对内容"),
)


def eprint(*args: Any) -> None:
    print(*args, file=sys.stderr)


def normalize_version(value: str) -> str:
    value = value.strip()
    if not VERSION_RE.match(value):
        raise ValueError(f"版本号必须是四段数字，例如 1.7.0.19：{value!r}")
    parts = value.split(".")
    parts[-1] = f"{int(parts[-1]):02d}"
    return ".".join(parts)


def version_key(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


def release_tag(version: str) -> str:
    return version.replace(".", "-")


def asset_url(version: str, name: str) -> str:
    return f"{REPO_URL}/releases/download/{version}/{name}"


def zip_url(version: str) -> str:
    return asset_url(version, f"librephotos-{version}-windows-x64.zip")


def sha_url(version: str) -> str:
    return asset_url(version, "SHA256SUMS")


def human_size(size: int) -> str:
    return f"{size / 1048576:.1f} MiB"


def read_notes(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"说明文件不是 UTF-8 编码：{path}") from exc
    if not text.strip():
        raise ValueError(f"说明文件为空：{path}")
    for line_number, line in enumerate(text.splitlines(), 1):
        for pattern, label in UNSAFE_PATTERNS:
            if pattern.search(line):
                raise ValueError(f"说明文件可能包含{label}（第 {line_number} 行）：{line[:100]}")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_notes(text: str, version: str, english: bool = False) -> dict[str, Any]:
    title = f"Lumarcade {version}"
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph
        if current is not None and paragraph:
            value = " ".join(part.strip() for part in paragraph if part.strip())
            if value:
                current["paragraphs"].append(value)
        paragraph = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line == "---":
            flush_paragraph()
            continue
        if line.startswith("# "):
            flush_paragraph()
            candidate = line[2:].strip()
            if "Lumarcade" not in candidate:
                title = candidate
            continue
        if line.startswith("## "):
            flush_paragraph()
            heading = line[3:].strip()
            if any(word in heading for word in SKIP_SECTION_WORDS):
                current = None
            else:
                current = {"heading": heading, "paragraphs": [], "bullets": []}
                sections.append(current)
            continue
        if current is None:
            continue
        bullet = re.match(r"^[-*]\s+(.*\S)$", line)
        if bullet:
            flush_paragraph()
            current["bullets"].append(bullet.group(1))
        elif line.startswith(">"):
            continue
        else:
            paragraph.append(line)
    flush_paragraph()

    sections = [s for s in sections if s["paragraphs"] or s["bullets"]]
    if not sections:
        raise ValueError("说明文件里没有可发布的改动段落")
    title = sections[0]["heading"] or title
    all_bullets: list[str] = []
    separator = ": " if english else "："
    for section in sections:
        for value in section["bullets"]:
            if len(sections) > 1 and section["heading"] != title:
                all_bullets.append(f"{section['heading']}{separator}{value}")
            else:
                all_bullets.append(value)
    first_paragraph = next((s["paragraphs"][0] for s in sections if s["paragraphs"]), "")
    lede = first_paragraph or (all_bullets[0] if all_bullets else title)
    highlights = all_bullets[:3] or [lede]
    return {"title": title, "lede": lede, "highlights": highlights}


def markdown_inline(value: str) -> str:
    text = html.escape(value, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return text


def escape_inline(value: str) -> str:
    return html.escape(value, quote=False)


def set_attribute(tag: str, name: str, value: str) -> str:
    escaped = html.escape(value, quote=True)
    pattern = re.compile(rf"(\s{re.escape(name)}=)(?:\"[^\"]*\"|'[^']*')", re.I)
    if pattern.search(tag):
        return pattern.sub(rf'\1"{escaped}"', tag, count=1)
    return tag[:-1].rstrip() + f' {name}="{escaped}">'


def element_pattern(attribute: str) -> re.Pattern[str]:
    return re.compile(
        rf'(<(?P<tag>[a-zA-Z][a-zA-Z0-9-]*)\b(?=[^>]*\bdata-release="{re.escape(attribute)}")[^>]*>)'
        r"(?P<body>.*?)"
        r"(</(?P=tag)>)",
        re.S,
    )


def replace_elements(document: str, attribute: str, body: str, path: Path) -> str:
    pattern = element_pattern(attribute)
    updated, count = pattern.subn(lambda m: m.group(1) + body + m.group(4), document)
    if count == 0:
        raise ValueError(f"{path} 缺少 data-release=\"{attribute}\" 标记")
    return updated


def replace_zip_links(document: str, version: str, path: Path) -> str:
    pattern = re.compile(r'<a\b(?=[^>]*\bdata-release="zip")[^>]*>', re.I)
    updated, count = pattern.subn(lambda m: set_attribute(m.group(0), "href", zip_url(version)), document)
    if count == 0:
        raise ValueError(f"{path} 缺少 data-release=\"zip\" 下载链接")
    return updated


def replace_copy_button(document: str, digest: str, path: Path) -> str:
    pattern = re.compile(r'<button\b(?=[^>]*\bdata-release-copy="sha256")[^>]*>', re.I)
    updated, count = pattern.subn(lambda m: set_attribute(m.group(0), "data-copy", digest), document)
    if count == 0:
        raise ValueError(f"{path} 缺少 data-release-copy=\"sha256\" 按钮")
    return updated


def update_download_page(document: str, info: dict[str, Any], path: Path, english: bool) -> str:
    version = info["version"]
    suffix = "en" if english else "zh"
    document = replace_elements(document, "version", version, path)
    document = replace_elements(document, "size-human", human_size(info["bytes"]), path)
    document = replace_elements(document, "bytes", f"{info['bytes']:,}", path)
    document = replace_elements(document, "completed-at", info["completed_at"], path)
    document = replace_elements(document, "sha256", info["sha256"], path)
    document = replace_elements(document, "lede", escape_inline(info[f"lede_{suffix}"]), path)
    highlights = "".join(
        f"\n        <li>{escape_inline(item)}</li>" for item in info[f"highlights_{suffix}"]
    )
    document = replace_elements(document, "highlights", highlights + "\n      ", path)
    document = replace_zip_links(document, version, path)
    document = replace_copy_button(document, info["sha256"], path)
    return document


def entry_html(info: dict[str, Any], english: bool) -> str:
    version = info["version"]
    latest = "Latest" if english else "最新"
    if english:
        title = info["title_en"]
        lede = info["lede_en"]
        bullets = info["highlights_en"]
        tag = f'<span class="tag tag-latest">{latest}</span>'
        comment = f"      <!-- entry-start:{version} -->"
    else:
        title = info["title_zh"]
        lede = info["lede_zh"]
        bullets = info["highlights_zh"]
        tag = f'<span class="tag tag-latest">{latest}</span>'
        comment = f"      <!-- entry-start:{version} -->"
    items = "\n".join(f"          <li>{escape_inline(item)}</li>" for item in bullets)
    lede_html = f'        <p class="log-lede">{escape_inline(lede)}</p>\n' if lede else ""
    return (
        f"""{comment}
      <li class="log-item" id="v{release_tag(version)}">
        <div class="log-meta"><span class="ver">{version}</span>{tag}</div>
        <h2>{escape_inline(title)}</h2>
{lede_html}        <ul>
{items}
        </ul>
      </li>
      <!-- entry-end:{version} -->"""
    )


def update_changelog(document: str, info: dict[str, Any], english: bool) -> str:
    version = info["version"]
    marker = re.compile(
        rf"^[ \t]*<!-- entry-start:{re.escape(version)} -->.*?^[ \t]*<!-- entry-end:{re.escape(version)} -->",
        re.S | re.M,
    )
    existing = bool(re.search(rf'\bid="v{re.escape(release_tag(version))}"', document))
    if marker.search(document):
        document = marker.sub(lambda _: entry_html(info, english), document, count=1)
    elif not existing:
        document = re.sub(
            r'<span class="tag tag-latest">(?:最新|Latest)</span>',
            "",
            document,
        )
        insertion = re.search(r'(<ol class="log">[ \t]*\n)', document)
        if not insertion:
            raise ValueError("更新日志缺少 <ol class=\"log\">")
        document = document[: insertion.end()] + entry_html(info, english) + "\n" + document[insertion.end():]
    return document


def table_html(data: dict[str, Any], english: bool, has_anchor: bool) -> str:
    latest = data["latest"]
    rows: list[str] = []
    for item in data["releases"]:
        version = item["version"]
        latest_class = ' class="is-latest"' if version == latest else ""
        summary = item.get("summary_en" if english else "summary_zh") or (
            "See the Chinese release notes" if english else "查看更新日志"
        )
        when = item["completed_at"]
        size = human_size(int(item["bytes"]))
        if has_anchor:
            version_cell = f'<a href="#v{release_tag(version)}">{version}</a>'
        elif english:
            version_cell = f'<a href="../changelog.html#v{release_tag(version)}">{version}</a>'
        else:
            version_cell = version
        if version == latest:
            version_cell += f' <span class="tag tag-latest">{"Latest" if english else "最新"}</span>'
        rows.append(
            f'          <tr id="release-{version}"{latest_class}>\n'
            f"            <td>{version_cell}</td>\n"
            f'            <td><time datetime="{when.replace(" ", "T")}:00+08:00">{when}</time></td>\n'
            f"            <td>{size}</td>\n"
            f"            <td>{escape_inline(summary)}</td>\n"
            f'            <td><span class="rel-links"><a href="{zip_url(version)}">ZIP</a>'
            f'<a href="{sha_url(version)}">SHA256</a></span></td>\n'
            f"          </tr>"
        )
    if english:
        head = (
            "        <table class=\"release-table\">\n"
            "          <thead>\n"
            "            <tr><th scope=\"col\">Version</th><th scope=\"col\">Completed (Beijing time)</th>"
            "<th scope=\"col\">Size</th><th scope=\"col\">Highlights</th><th scope=\"col\">Download</th></tr>\n"
            "          </thead>\n          <tbody>"
        )
    else:
        head = (
            "        <table class=\"release-table\">\n"
            "          <thead>\n"
            "            <tr><th scope=\"col\">版本</th><th scope=\"col\">完成时间（北京时间）</th>"
            "<th scope=\"col\">大小</th><th scope=\"col\">要点</th><th scope=\"col\">下载</th></tr>\n"
            "          </thead>\n          <tbody>"
        )
    label = "Release overview, scroll horizontally" if english else "版本一览，可横向滚动"
    return (
        f'      <div class="table-scroll" tabindex="0" role="region" aria-label="{label}">\n'
        + head + "\n" + "\n".join(rows) + "\n          </tbody>\n        </table>"
    )


def update_table(document: str, data: dict[str, Any], english: bool, has_anchor: bool) -> str:
    pattern = re.compile(
        r"(?P<start>[ \t]*<!-- releases-table:start -->).*?(?P<end>[ \t]*<!-- releases-table:end -->)",
        re.S,
    )
    if not pattern.search(document):
        raise ValueError("更新日志缺少 releases-table 开始/结束标记")
    body = table_html(data, english, has_anchor)
    return pattern.sub(lambda m: m.group("start") + "\n" + body + "\n" + m.group("end"), document, count=1)


def update_sitemap(document: str, completed_at: str) -> str:
    day = completed_at.split(" ", 1)[0]
    return re.sub(r"<lastmod>[^<]+</lastmod>", f"<lastmod>{day}</lastmod>", document)


def verify_release(args: argparse.Namespace) -> dict[str, Any]:
    version = normalize_version(args.version)
    release_dir = Path(args.release_dir).resolve() if args.release_dir else (SITE_ROOT.parent / "发布" / version)
    zip_path = Path(args.zip_path).resolve() if args.zip_path else release_dir / f"librephotos-{version}-windows-x64.zip"
    sums_path = Path(args.sha256sums).resolve() if args.sha256sums else release_dir / "SHA256SUMS"
    if not zip_path.is_file():
        raise ValueError(f"找不到 ZIP：{zip_path}")
    if zip_path.name != f"librephotos-{version}-windows-x64.zip":
        raise ValueError(f"ZIP 文件名不符合发布约定：{zip_path.name}")
    if not sums_path.is_file():
        raise ValueError(f"找不到 SHA256SUMS：{sums_path}")

    digest = hashlib.sha256()
    with zip_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    actual_sha = digest.hexdigest()
    size = zip_path.stat().st_size

    expected_sha = None
    for line in sums_path.read_text(encoding="utf-8-sig").splitlines():
        match = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if match and Path(match.group(2)).name == zip_path.name:
            expected_sha = match.group(1).lower()
            break
    if not expected_sha:
        raise ValueError(f"SHA256SUMS 中没有 {zip_path.name} 的记录")
    if expected_sha != actual_sha:
        raise ValueError(f"SHA256 不匹配：文件 {actual_sha}，清单 {expected_sha}")

    with zipfile.ZipFile(zip_path) as archive:
        try:
            build_info = json.loads(archive.read("librephotos/build_info.json").decode("utf-8-sig"))
        except KeyError as exc:
            raise ValueError("ZIP 缺少 librephotos/build_info.json") from exc
    if str(build_info.get("version", "")) != version:
        raise ValueError(f"build_info.json 版本 {build_info.get('version')!r} 与目标 {version} 不一致")

    if args.completed_at:
        try:
            completed = datetime.strptime(args.completed_at.strip(), "%Y-%m-%d %H:%M")
        except ValueError as exc:
            raise ValueError("--completed-at 格式必须是 YYYY-MM-DD HH:MM") from exc
        completed_at = completed.strftime("%Y-%m-%d %H:%M")
    else:
        completed_at = datetime.fromtimestamp(zip_path.stat().st_mtime, BEIJING).strftime("%Y-%m-%d %H:%M")

    notes_zh = parse_notes(read_notes(Path(args.notes_file)), version)
    notes_en = (
        parse_notes(read_notes(Path(args.notes_en_file)), version, english=True)
        if args.notes_en_file
        else None
    )
    return {
        "version": version,
        "completed_at": completed_at,
        "bytes": size,
        "sha256": actual_sha,
        "notes_zh": notes_zh,
        "notes_en": notes_en,
    }


def build_info(args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    verified = verify_release(args)
    version = verified["version"]
    data_path = Path(args.site_root).resolve() / "data" / "releases.json"
    data = json.loads(data_path.read_text(encoding="utf-8"))
    if not isinstance(data.get("releases"), list):
        raise ValueError("releases.json 结构不正确")
    existing = next((r for r in data["releases"] if r.get("version") == version), None)
    is_new = existing is None
    if is_new and data["releases"] and version_key(version) <= version_key(data["latest"]):
        raise ValueError(f"新版本 {version} 必须高于当前最新版 {data['latest']}")

    zh = verified["notes_zh"]
    en = verified["notes_en"]
    info: dict[str, Any] = {
        "version": version,
        "completed_at": verified["completed_at"],
        "bytes": verified["bytes"],
        "sha256": verified["sha256"],
        "title_zh": zh["title"],
        "lede_zh": args.lede_zh or zh["lede"],
        "highlights_zh": zh["highlights"],
        "title_en": en["title"] if en else f"Lumarcade {version}",
        "lede_en": args.lede_en or (en["lede"] if en else "Release notes for this version are currently available in Chinese."),
        "highlights_en": en["highlights"] if en else ["See the Chinese release notes for details."],
        "notes_en": en is not None,
    }
    if existing is None:
        summary_zh = args.summary_zh or zh["title"]
        summary_en = args.summary_en or (en["title"] if en else "Chinese release notes")
        entry = {
            "version": version,
            "completed_at": info["completed_at"],
            "bytes": info["bytes"],
            "sha256": info["sha256"],
            "summary_zh": summary_zh,
            "summary_en": summary_en,
            "lede_zh": info["lede_zh"],
            "lede_en": info["lede_en"],
            "highlights_zh": info["highlights_zh"],
            "highlights_en": info["highlights_en"],
        }
        data["releases"].insert(0, entry)
    else:
        existing["completed_at"] = info["completed_at"]
        existing["bytes"] = info["bytes"]
        existing["sha256"] = info["sha256"]
        if args.summary_zh:
            existing["summary_zh"] = args.summary_zh
        if args.summary_en:
            existing["summary_en"] = args.summary_en
        if args.lede_zh:
            existing["lede_zh"] = args.lede_zh
        if args.lede_en:
            existing["lede_en"] = args.lede_en
        info.update(
            title_zh=existing.get("summary_zh", info["title_zh"]),
            lede_zh=existing.get("lede_zh", info["lede_zh"]),
            highlights_zh=existing.get("highlights_zh", info["highlights_zh"]),
            title_en=existing.get("summary_en", info["title_en"]),
            lede_en=existing.get("lede_en", info["lede_en"]),
            highlights_en=existing.get("highlights_en", info["highlights_en"]),
        )
    data["latest"] = version
    data["releases"].sort(key=lambda item: version_key(item["version"]), reverse=True)
    return info, data, ["new" if is_new else "existing"]


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def write_text(path: Path, value: str) -> None:
    path.write_text(value, encoding="utf-8", newline="\n")


def collect_changes(args: argparse.Namespace) -> tuple[dict[str, str], dict[str, Any]]:
    site = Path(args.site_root).resolve()
    info, data, _ = build_info(args)
    changes: dict[str, str] = {}
    data_path = site / "data" / "releases.json"
    changes[str(data_path)] = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    for relative, english in (("index.html", False), ("en/index.html", True)):
        path = site / relative
        changes[str(path)] = update_download_page(read_text(path), info, path, english)
    for relative, english in (("changelog.html", False), ("en/changelog.html", True)):
        path = site / relative
        document = read_text(path)
        if english and not info.get("notes_en"):
            has_anchor = bool(re.search(rf'\bid="v{re.escape(release_tag(info["version"]))}"', document))
        else:
            has_anchor = True
            document = update_changelog(document, info, english)
        document = update_table(document, data, english, has_anchor)
        changes[str(path)] = document
    sitemap = site / "sitemap.xml"
    if sitemap.exists():
        changes[str(sitemap)] = update_sitemap(read_text(sitemap), info["completed_at"])
    return changes, data


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="用一条命令同步 Lumarcade 官网的版本信息")
    parser.add_argument("version", help="版本号，例如 1.7.0.19（末段会自动补零）")
    parser.add_argument("--notes-file", required=True, help="已脱敏的中文公开说明 Markdown")
    parser.add_argument("--notes-en-file", help="已脱敏的英文公开说明 Markdown；缺省时不生成英文条目，表格改为链接中文日志")
    parser.add_argument("--release-dir", help="发布目录；默认取站点同级 发布/<版本>")
    parser.add_argument("--zip", dest="zip_path", help="发布 ZIP 路径；默认按发布约定在发布目录中查找")
    parser.add_argument("--sha256sums", help="SHA256SUMS 路径；默认取发布目录中的同名文件")
    parser.add_argument("--completed-at", help="覆盖完成时间，格式 YYYY-MM-DD HH:MM；默认取 ZIP 修改时间")
    parser.add_argument("--summary-zh", help="更新一览中的中文要点")
    parser.add_argument("--summary-en", help="更新一览中的英文要点")
    parser.add_argument("--lede-zh", help="首页下载区的中文导语")
    parser.add_argument("--lede-en", help="首页下载区的英文导语")
    parser.add_argument("--site-root", default=str(SITE_ROOT), help=argparse.SUPPRESS)
    parser.add_argument("--dry-run", action="store_true", help="只显示将要修改的文件")
    parser.add_argument("--check", action="store_true", help="不写入；若有任何文件不一致则返回 1")
    args = parser.parse_args(argv)

    try:
        changes, data = collect_changes(args)
    except (ValueError, OSError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
        eprint(f"错误：{exc}")
        return 2

    stale = []
    for name, content in changes.items():
        path = Path(name)
        current = read_text(path) if path.exists() else ""
        if current != content:
            stale.append(path)
    mode = "检查" if args.check else ("预演" if args.dry_run else "更新")
    print(f"{mode} {data['latest']}：需要修改 {len(stale)} 个文件")
    for path in stale:
        print(f"  - {path}")
    if args.check:
        return 1 if stale else 0
    if args.dry_run:
        return 0
    for name, content in changes.items():
        path = Path(name)
        if not path.exists() or read_text(path) != content:
            write_text(path, content)
    print("完成。未上传任何 Release 资产。\n下一步：python tools/update_release.py --check … 然后用 git diff 核对并提交。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
