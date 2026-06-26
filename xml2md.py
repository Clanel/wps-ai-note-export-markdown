#!/usr/bin/env python3
"""
xml2md.py — WPS 笔记 XML 转 Markdown 转换器

将 WPS 笔记的 XML block 内容转换为标准的 Markdown 格式，
支持标题、段落、列表（bullet/ordered/todo）、引用、代码块、
表格、图片、粗体/斜体、高亮、emoji、LaTeX 等标记。

用法:
    from xml2md import xml_to_markdown
    md = xml_to_markdown(xml_content, "笔记标题", "images/")
"""

import re
from xml.etree import ElementTree as ET


# ═══════════════════════════════════════════════════════════
#  核心入口
# ═══════════════════════════════════════════════════════════

def xml_to_markdown(xml_content, note_title="", images_dir="images"):
    """
    将 WPS 笔记的 XML 内容转换为 Markdown 字符串。

    参数:
        xml_content: 笔记的 XML 内容（各 block 间以空行分隔）
        note_title:  笔记标题（用于日志，暂未使用）
        images_dir:  图片目录相对路径（默认 "images"）

    返回:
        markdown 字符串
    """
    blocks = re.split(r'\n\n+', xml_content.strip())
    md_lines = []

    for block_xml in blocks:
        block_xml = block_xml.strip()
        if not block_xml:
            continue
        try:
            elem = ET.fromstring(block_xml)
            line = _process_block(elem, images_dir)
            if line:
                md_lines.append(line)
        except ET.ParseError:
            cleaned = re.sub(r'<[^>]+>', '', block_xml)
            if cleaned.strip():
                md_lines.append(cleaned.strip())

    return _assemble_layout(md_lines)


def xml_set_to_markdown(xml_blocks, images_dir="images"):
    """
    将一段拼接的 XML blocks 转换为 Markdown（不自动加段落空行）。

    用于表格、高亮块、分栏等嵌套结构内部。
    """
    lines = []
    for block in xml_blocks:
        if isinstance(block, str):
            try:
                elem = ET.fromstring(block)
                line = _process_block(elem, images_dir)
                if line:
                    lines.append(line)
            except ET.ParseError:
                cleaned = re.sub(r'<[^>]+>', '', block)
                if cleaned.strip():
                    lines.append(cleaned.strip())
        elif hasattr(block, 'tag'):  # Element 对象
            line = _process_block(block, images_dir)
            if line:
                lines.append(line)
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════
#  Block 处理
# ═══════════════════════════════════════════════════════════

def _process_block(elem, images_dir):
    """将单个 XML block 元素转为 Markdown 行"""
    tag = elem.tag
    attrs = elem.attrib

    if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        level = int(tag[1])
        list_type = attrs.get("listType", "")
        if list_type:
            return _list_line(elem, list_type, int(attrs.get("listLevel", "0")), attrs.get("checked", ""))
        return f"{'#' * level} {_inline_text(elem)}"

    if tag == "p":
        list_type = attrs.get("listType", "")
        text = _inline_text(elem)
        if not text.strip():
            return ""
        if list_type:
            return _list_line(elem, list_type, int(attrs.get("listLevel", "0")), attrs.get("checked", ""))
        return text

    if tag == "blockquote":
        text = _inline_text(elem)
        return "\n".join(f"> {line}" for line in text.split("\n"))

    if tag == "codeblock":
        lang = attrs.get("lang", "")
        text = _plain_text(elem)
        return f"```{lang}\n{text}\n```"

    if tag == "hr":
        return "---"

    if tag == "img":
        block_id = attrs.get("id", "")
        alt = attrs.get("alt", "")
        return f"![{alt}]({images_dir}/{block_id}.png)"

    if tag == "table":
        return _table_to_md(elem)

    if tag == "highlightBlock":
        lines = [_process_block(child, images_dir) for child in elem]
        lines = [l for l in lines if l]
        return "\n".join(f"> {l}" for l in lines) if lines else ""

    if tag == "columns":
        cols = []
        for col in elem.findall("column"):
            cl = [_process_block(ch, images_dir) for ch in col]
            cl = [l for l in cl if l]
            if cl:
                cols.append("\n".join(cl))
        sep = "\n\n---\n\n"
        return sep + sep.join(cols) + sep if cols else ""

    if tag in ("embed",):
        return f"[嵌入: {attrs.get('type', '未知')}]"

    if tag == "NoteAudioCard":
        return "[🎙 语音录音卡片]"

    if tag == "imageColumn":
        return "[🖼 图片分栏]"

    # 未知标签 —— 尝试提取文本
    text = _inline_text(elem)
    return text if text.strip() else ""


def _list_line(elem, list_type, level, checked=""):
    """生成列表行"""
    text = _inline_text(elem)
    indent = "  " * level
    if list_type == "ordered":
        return f"{indent}1. {text}"
    elif list_type == "todo":
        ck = "x" if checked == "true" else " "
        return f"{indent}- [{ck}] {text}"
    else:  # bullet
        return f"{indent}- {text}"


# ═══════════════════════════════════════════════════════════
#  行内文本解析
# ═══════════════════════════════════════════════════════════

def _inline_text(elem):
    """提取元素的完整行内 Markdown 文本"""
    parts = []
    if elem.text:
        parts.append(elem.text)
    for child in elem:
        parts.append(_handle_inline_child(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)


def _handle_inline_child(child):
    """处理单个行内子元素"""
    tag = child.tag
    inner = child.text or ""

    if tag == "strong":
        inner += _deeper_inline(child)
        return f"**{inner}**"
    if tag == "em":
        inner += _deeper_inline(child)
        return f"*{inner}*"
    if tag == "s":
        return f"~~{inner}~~"
    if tag == "u":
        return f"<u>{inner}</u>"
    if tag == "a":
        href = child.get("href", "")
        return f"[{inner}]({href})"
    if tag == "emoji":
        return child.get("value", "")
    if tag == "latex":
        return f"$${child.get('formula', '')}$$"
    if tag == "br":
        return "\n"
    if tag == "span":
        hl = child.get("fontHighlightColor", "")
        inner += _deeper_inline(child)
        return f"=={inner}==" if hl else inner
    # 未知标签 —— 取纯文本
    return inner + _deeper_inline(child)


def _deeper_inline(elem):
    """递归下一级行内文本"""
    parts = []
    for child in elem:
        parts.append(_handle_inline_child(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)


def _plain_text(elem):
    """获取纯文本（忽略所有标记）"""
    text = elem.text or ""
    for child in elem:
        text += _plain_text(child)
        if child.tail:
            text += child.tail
    return text


# ═══════════════════════════════════════════════════════════
#  表格处理
# ═══════════════════════════════════════════════════════════

def _table_to_md(table_elem):
    """将 XML <table> 转为 Markdown 表格"""
    rows = table_elem.findall("tr")
    if not rows:
        return ""

    md_rows = []
    for i, row in enumerate(rows):
        cells = [_inline_text(td).strip() for td in row.findall("td")]
        md_rows.append("| " + " | ".join(cells) + " |")
        if i == 0:
            md_rows.append("| " + " | ".join(["---"] * len(cells)) + " |")
    return "\n".join(md_rows)


# ═══════════════════════════════════════════════════════════
#  排版组装
# ═══════════════════════════════════════════════════════════

def _assemble_layout(md_lines):
    """将 Markdown 行组合为最终文本，自动处理列表/标题之间的间距"""
    result = []
    prev_list = False
    prev_heading = False

    for line in md_lines:
        is_list = line.startswith(("- ", "  - ", "1. ", "  1. ", "- [", "  - ["))
        is_heading = line.startswith("#")
        is_code = line.startswith("```")
        is_hr = line == "---"

        if prev_list and not is_list:
            result.append("")
        elif is_heading and not prev_heading and result:
            result.append("")
        elif not is_list and not prev_list and result and not is_heading and not is_hr and not is_code:
            result.append("")
        elif is_hr:
            result.append("")
            result.append(line)
            result.append("")
            prev_list = False
            prev_heading = False
            continue

        result.append(line)
        prev_list = is_list
        prev_heading = is_heading

    return "\n".join(result)
