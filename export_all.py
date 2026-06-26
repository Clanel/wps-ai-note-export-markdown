#!/usr/bin/env python3
"""
export_all.py — WPS 笔记全量导出工具

将 WPS 笔记库中的所有笔记，按修改日期导出为本地 Markdown 文件（含图片）。

用法:
    python export_all.py                          # 默认导出到 ~/Downloads/wpsnote/
    python export_all.py --out D:/backup/mynotes  # 指定输出目录
    python export_all.py --since 2026-06-01       # 只导出 6月1日之后修改的笔记
    python export_all.py --list                   # 只列出笔记，不导出
"""

import argparse
import base64
import json
import os
import re
import sys

from wpsnote_mcp import WpsNoteClient
from xml2md import xml_to_markdown


# ═══════════════════════════════════════════════════════════
#  工具函数
# ═══════════════════════════════════════════════════════════

def extract_date(iso_str):
    """从 ISO 8601 时间戳提取 YYYY-MM-DD"""
    m = re.match(r"(\d{4}-\d{2}-\d{2})", iso_str or "")
    return m.group(1) if m else "unknown"


def sanitize_filename(name):
    """清理文件名中的非法字符"""
    return re.sub(r'[<>:"/\\|?*]', "_", name).strip()


def parse_cli():
    parser = argparse.ArgumentParser(
        description="WPS 笔记 → Markdown 导出工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例:
  python export_all.py                              # 默认导出
  python export_all.py --out /tmp/my_notes --since 2026-01-01
  python export_all.py --list                       # 仅列出
        """,
    )
    parser.add_argument("--out", default=os.path.join(os.path.expanduser("~"), "Downloads", "wpsnote"),
                        help="输出目录（默认 ~/Downloads/wpsnote）")
    parser.add_argument("--since", help="只导出在该日期（YYYY-MM-DD）之后修改的笔记")
    parser.add_argument("--list", action="store_true", help="只列出笔记列表，不导出")
    parser.add_argument("--skip-images", action="store_true", help="跳过图片导出")
    return parser.parse_args()


# ═══════════════════════════════════════════════════════════
#  导出核心
# ═══════════════════════════════════════════════════════════

def export_all(client, output_dir, since_date=None, skip_images=False):
    """全量导出

    返回: (md_files_count, image_files_count)
    """
    os.makedirs(output_dir, exist_ok=True)
    images_dir = os.path.join(output_dir, "images")
    os.makedirs(images_dir, exist_ok=True)

    # ── 1. 列出笔记 ──────────────────────────────────
    print("📋 正在获取笔记列表...")
    notes = client.list_notes(limit=500)
    print(f"   找到 {len(notes)} 篇笔记")

    if since_date:
        notes = [n for n in notes if (n.get("update_time_display") or "").startswith(since_date) or
                 n.get("update_time_display", "") >= since_date]
        print(f"   筛选后 {len(notes)} 篇")

    if not notes:
        print("⚠️  没有需要导出的笔记")
        return 0, 0

    # ── 2. 逐篇读取并转换 ────────────────────────────
    md_count = 0
    for idx, note in enumerate(notes, 1):
        note_id = note["note_id"]
        title = note["title"]
        update_time = note.get("update_time_display", "")
        date = extract_date(update_time)
        safe = sanitize_filename(title)
        filename = f"{date}_{safe}.md" if date != "unknown" else f"{safe}.md"
        filepath = os.path.join(output_dir, filename)

        print(f"\n[{idx}/{len(notes)}] {title}  ({update_time})")
        print(f"   正在读取内容...")

        _, xml_content = client.read_note(note_id)
        if not xml_content:
            print(f"   ⚠️  内容为空，跳过")
            continue

        # XML → Markdown 转换
        md = xml_to_markdown(xml_content, title, "images")

        # 添加 YAML 元信息头
        header = (
            "---\n"
            f"title: \"{title}\"\n"
            f"note_id: \"{note_id}\"\n"
            f"update_time: \"{update_time}\"\n"
            "source: WPS笔记\n"
            "---\n\n"
        )
        md = header + md

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(md)
        md_count += 1
        print(f"   ✅ 导出: {filename}")

        # ── 3. 图片下载 ──────────────────────────────
        if not skip_images:
            img_blocks = client.get_image_blocks(note_id)
            if img_blocks:
                print(f"   正在下载 {len(img_blocks)} 张图片...")
                for blk in img_blocks:
                    bid = blk.get("id", "")
                    b64, mime = client.read_image_data(note_id, bid)
                    if b64:
                        if "png" in mime:
                            ext = "png"
                        elif "jpg" in mime or "jpeg" in mime:
                            ext = "jpg"
                        elif "gif" in mime:
                            ext = "gif"
                        elif "webp" in mime:
                            ext = "webp"
                        else:
                            ext = "png"
                        img_path = os.path.join(images_dir, f"{bid}.{ext}")
                        img_bytes = base64.b64decode(b64)
                        with open(img_path, "wb") as f:
                            f.write(img_bytes)
                        print(f"      ✅ {bid}.{ext} ({len(img_bytes)} bytes)")

                        # 如果格式不是 png，修正 md 中的引用
                        if ext != "png":
                            _fix_image_ref(filepath, bid, ext)
                    else:
                        print(f"      ⚠️  {bid} 获取失败")

    return md_count


def _fix_image_ref(md_path, block_id, new_ext):
    """修正 MD 中图片引用的扩展名"""
    with open(md_path, "r", encoding="utf-8") as f:
        content = f.read()
    content = content.replace(f"images/{block_id}.png", f"images/{block_id}.{new_ext}")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(content)


# ═══════════════════════════════════════════════════════════
#  主入口
# ═══════════════════════════════════════════════════════════

def main():
    args = parse_cli()

    client = WpsNoteClient()
    if not client.connect():
        print("❌ 无法连接 WPS 笔记 MCP 服务，请确保 WPS 笔记正在运行")
        sys.exit(1)

    if args.list:
        notes = client.list_notes(limit=500)
        print(f"\n📚 共 {len(notes)} 篇笔记:\n")
        for n in notes:
            update = n.get("update_time_display", "")
            ctime = n.get("create_time_display", "")
            title = n["title"]
            note_id = n["note_id"]
            print(f"  [{note_id}] {title}")
            print(f"      创建: {ctime}  |  更新: {update}")
        return

    print(f"\n🚀 开始导出 WPS 笔记 → {args.out}")
    if args.since:
        print(f"   仅导出 {args.since} 之后修改的笔记")

    count = export_all(client, args.out, since_date=args.since, skip_images=args.skip_images)

    print(f"\n{'='*50}")
    print(f"✅ 导出完成！共 {count} 篇笔记")
    print(f"📁 输出目录: {args.out}")
    print(f"{'='*50}")


if __name__ == "__main__":
    main()
