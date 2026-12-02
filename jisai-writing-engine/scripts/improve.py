#!/usr/bin/env python3
"""
Writing Style Skill — Rule File Recovery

只负责规则文件的可恢复备份与回滚。差异归因、提案分级和规则写入由
主智能体按 maintenance/guide.md 完成，本脚本不调用模型、不生成提案、不自动合并规则。

目标从文件系统发现，principles 是 writing-principles.md，anti-patterns 是 anti-patterns.md，其余目标名即 genres/ 下的文体卡名
（如 paper、proposal 或自定义文体）。新增文体不需要修改本脚本。

用法:
    python scripts/improve.py backup [--target principles|<文体代码>]
    python scripts/improve.py rollback --target principles|<文体代码>
    python scripts/improve.py backup --target paper --dry-run
    python scripts/improve.py rollback --target paper --dry-run
    python scripts/improve.py targets
"""

import argparse
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


SKILL_ROOT = Path(__file__).resolve().parent.parent
GENRES_DIR = SKILL_ROOT / "genres"
DATA_DIR = Path(os.environ.get("WRITING_ENGINE_DATA_DIR", str(Path.home() / ".jisai-writing-engine-data")))
BACKUP_DIR = DATA_DIR / "backups"


def discover_targets() -> dict[str, Path]:
    """SKILL.md、写作观、禁忌清单加每张文体卡，目标列表从磁盘发现。"""
    targets = {
        "skill": SKILL_ROOT / "SKILL.md",
        "principles": SKILL_ROOT / "writing-principles.md",
        "anti-patterns": SKILL_ROOT / "anti-patterns.md",
    }
    if GENRES_DIR.is_dir():
        for card in sorted(GENRES_DIR.glob("*.md")):
            targets[card.stem] = card
    return targets


TARGET_FILES = discover_targets()


def resolve_target(target_key: str) -> Path:
    return TARGET_FILES[target_key]


def backup_stem(target: Path) -> str:
    """文体卡按卡名区分备份文件。"""
    return target.stem


def make_backup(target: Path, *, prefix: str = "", dry_run: bool = False) -> Path | None:
    if not target.exists():
        print(f"跳过：{target.name} 不存在")
        return None

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    label = f"{prefix}-" if prefix else ""
    destination = BACKUP_DIR / f"{backup_stem(target)}-{label}{timestamp}.md"

    if dry_run:
        print(f"[dry-run] 备份 {target} -> {destination}")
        return destination

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target, destination)
    print(f"已备份：{target.name} -> {destination}")
    return destination


def backup_command(args) -> None:
    keys = [args.target] if args.target else list(TARGET_FILES)
    created = 0
    for key in keys:
        if make_backup(resolve_target(key), dry_run=args.dry_run) is not None:
            created += 1
    if created == 0:
        raise SystemExit(1)


def latest_regular_backup(target: Path) -> Path | None:
    if not BACKUP_DIR.exists():
        return None
    candidates = [
        path
        for path in BACKUP_DIR.glob(f"{backup_stem(target)}-*.md")
        if "-pre-rollback-" not in path.name
    ]
    return max(candidates, key=lambda path: path.name) if candidates else None


def rollback_command(args) -> None:
    target = resolve_target(args.target)
    backup = latest_regular_backup(target)
    if backup is None:
        print(f"没有找到 {target.name} 的可用备份")
        raise SystemExit(1)

    if args.dry_run:
        print(f"[dry-run] 回滚 {target} <- {backup}")
        return

    if target.exists():
        make_backup(target, prefix="pre-rollback")

    shutil.copy2(backup, target)
    print(f"已回滚：{target.name} <- {backup.name}")


def targets_command(args) -> None:
    for key, path in TARGET_FILES.items():
        state = "存在" if path.exists() else "缺失"
        print(f"{key:12} {state}  {path.relative_to(SKILL_ROOT)}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Writing Style Skill — rule file backup and rollback",
    )
    subparsers = parser.add_subparsers(dest="action", required=True)
    target_choices = list(TARGET_FILES)

    backup_parser = subparsers.add_parser("backup", help="备份一个或全部现有规则文件")
    backup_parser.add_argument("--target", choices=target_choices, help="省略时备份全部现有规则文件")
    backup_parser.add_argument("--dry-run", action="store_true", help="只显示目标，不写文件")
    backup_parser.set_defaults(handler=backup_command)

    rollback_parser = subparsers.add_parser("rollback", help="回滚一个规则文件到最近备份")
    rollback_parser.add_argument("--target", choices=target_choices, required=True, help="必须明确指定目标")
    rollback_parser.add_argument("--dry-run", action="store_true", help="只显示目标，不写文件")
    rollback_parser.set_defaults(handler=rollback_command)

    targets_parser = subparsers.add_parser("targets", help="列出发现到的可备份目标")
    targets_parser.set_defaults(handler=targets_command)

    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
