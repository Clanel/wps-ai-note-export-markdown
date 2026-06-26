#!/usr/bin/env python3
"""
wpsnote_mcp.py — WPS笔记 MCP Streamable HTTP 客户端

自动读取 ~/.workbuddy/mcp.json 中的连接配置，初始化会话，
提供 list_notes / read_note / get_note_outline / read_image 等接口。

用法（作为库导入）:
    from wpsnote_mcp import WpsNoteClient
    client = WpsNoteClient()
    notes = client.list_notes()
    content = client.read_note(note_id)
    image_b64 = client.read_image_data(note_id, block_id)

用法（独立运行）:
    python wpsnote_mcp.py               # 测试连接
    python wpsnote_mcp.py --list        # 列出所有笔记
    python wpsnote_mcp.py --note <id>   # 读取指定笔记
"""

import json
import os
import sys
import urllib.request
import urllib.error

# ── 配置文件（本地 mcp.json）─────────────────────────
DEFAULT_MCP_URL = "http://127.0.0.1:18930/mcp"
# 脚本所在目录下的 mcp.json
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp.json")


def _load_config():
    """读取目录下的本地 wpsnote 服务器配置

   从本脚本所在目录查找 mcp.json，若不存在则回退到默认值。"""
    if not os.path.exists(CONFIG_PATH):
        return DEFAULT_MCP_URL, None

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    server = cfg.get("mcpServers", {}).get("wpsnote", {})
    url = server.get("url", DEFAULT_MCP_URL)
    headers = server.get("headers", {})
    token = headers.get("Authorization", "").replace("Bearer ", "") or headers.get("API_KEY", "")
    return url, token


class WpsNoteClient:
    """WPS笔记 MCP 客户端，封装会话管理 + 工具调用"""

    def __init__(self, url=None, token=None):
        cfg_url, cfg_token = _load_config()
        self.url = url or cfg_url
        self.token = token or cfg_token
        self.session_id = None
        self._req_id = 0

    # ── 底层通信 ────────────────────────────────────────

    def _next_id(self):
        self._req_id += 1
        return self._req_id

    def _send(self, payload, accept="application/json, text/event-stream"):
        """发送 MCP JSON-RPC 请求，返回解析后的响应"""
        data = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": accept,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
            headers["API_KEY"] = self.token
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id

        req = urllib.request.Request(self.url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                sid = resp.headers.get("Mcp-Session-Id")
                if sid:
                    self.session_id = sid

                body = resp.read().decode("utf-8")

                # MCP Streamable HTTP 可能返回 SSE 格式
                if body.startswith("event:") or "data:" in body:
                    for line in body.split("\n"):
                        line = line.strip()
                        if line.startswith("data:"):
                            try:
                                return json.loads(line[5:].strip())
                            except json.JSONDecodeError:
                                continue
                    return None
                else:
                    if not body.strip():
                        return None  # JSON-RPC 通知没有返回体，直接返回
                    return json.loads(body)

        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8") if e.fp else ""
            print(f"[MCP] HTTP {e.code}: {err_body[:300]}", file=sys.stderr)
            return None
        except Exception as e:
            print(f"[MCP] 请求失败: {e}", file=sys.stderr)
            return None

    # ── 会话管理 ────────────────────────────────────────

    def connect(self):
        """初始化会话（需在使用工具前调用一次）"""
        payload = {
            "jsonrpc": "2.0",
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {"roots": {"listChanged": True}, "sampling": {}},
                "clientInfo": {"name": "wpsnote-exporter", "version": "2.0.0"},
            },
            "id": self._next_id(),
        }
        resp = self._send(payload)
        if resp and "result" in resp:
            # 发送 initialized 通知（MCP 规范：无返回体，直接忽略异常）
            try:
                self._send(
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    accept="application/json, text/event-stream",
                )
            except Exception:
                pass
            return True
        return False

    # ── 工具调用 ────────────────────────────────────────

    def _call_tool(self, name, args=None):
        """调用 MCP 工具的通用方法"""
        payload = {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": name, "arguments": args or {}},
            "id": self._next_id(),
        }
        resp = self._send(payload)
        if resp and "result" in resp:
            return resp["result"]
        return None

    # ── 业务接口 ────────────────────────────────────────

    def list_notes(self, limit=200, sort="update_time", direction="desc"):
        """列出所有笔记，返回笔记列表"""
        result = self._call_tool("list_notes", {
            "limit": limit, "sort": sort, "direction": direction,
        })
        if not result:
            return []
        for item in result.get("content", []):
            if item.get("type") == "text":
                try:
                    data = json.loads(item["text"])
                    return data.get("data", {}).get("notes", [])
                except (json.JSONDecodeError, TypeError):
                    continue
        return []

    def get_note_info(self, note_id):
        """获取单篇笔记元信息"""
        result = self._call_tool("get_note_info", {"note_id": note_id})
        if not result:
            return None
        for item in result.get("content", []):
            if item.get("type") == "text":
                try:
                    return json.loads(item["text"]).get("data", {})
                except json.JSONDecodeError:
                    continue
        return None

    def read_note(self, note_id):
        """读取笔记全文（XML），返回 (title, xml_content)"""
        result = self._call_tool("read_note", {"note_id": note_id, "block_limit": 500})
        if not result:
            return None, ""

        title = ""
        content_parts = []
        truncation = False

        for item in result.get("content", []):
            if item.get("type") == "text":
                try:
                    data = json.loads(item["text"])
                    d = data.get("data", {}) if "data" in data else data
                    title = d.get("title", title) or title
                    content_parts.append(d.get("content", ""))
                    if d.get("truncated") or d.get("pagination", {}).get("has_more"):
                        truncation = True
                except json.JSONDecodeError:
                    content_parts.append(item.get("text", ""))

        content = "\n".join(content_parts)

        # 如果内容被截断，自动续读
        if truncation and "pagination" in str(result):
            next_offset = None
            for item in result.get("content", []):
                if item.get("type") == "text":
                    try:
                        d = json.loads(item["text"])
                        pag = d.get("data", {}).get("pagination", {})
                        if pag.get("has_more"):
                            next_offset = pag.get("next_offset")
                    except json.JSONDecodeError:
                        continue
            while next_offset is not None:
                extra = self._call_tool("read_note", {
                    "note_id": note_id, "offset": next_offset, "block_limit": 200,
                })
                if not extra:
                    break
                next_offset = None
                for item in extra.get("content", []):
                    if item.get("type") == "text":
                        try:
                            d = json.loads(item["text"])
                            content += d.get("data", {}).get("content", "")
                            pag = d.get("data", {}).get("pagination", {})
                            if pag.get("has_more"):
                                next_offset = pag.get("next_offset")
                            else:
                                next_offset = None
                        except json.JSONDecodeError:
                            continue

        return title, content

    def get_note_outline(self, note_id):
        """获取笔记大纲，返回 outline 数据"""
        result = self._call_tool("get_note_outline", {"note_id": note_id})
        if not result:
            return []
        for item in result.get("content", []):
            if item.get("type") == "text":
                try:
                    data = json.loads(item["text"])
                    return data.get("data", {}).get("blocks", [])
                except json.JSONDecodeError:
                    continue
        return []

    def get_image_blocks(self, note_id):
        """获取笔记中所有图片 block"""
        blocks = self.get_note_outline(note_id)
        return [b for b in blocks if b.get("type") == "image"]

    def read_image_data(self, note_id, block_id):
        """读取图片数据，返回 (base64_str, mime_type) 或 (None, None)"""
        result = self._call_tool("read_image", {"note_id": note_id, "block_id": block_id})
        if not result:
            return None, None
        for item in result.get("content", []):
            if item.get("type") == "image":
                return item.get("data", ""), item.get("mimeType", "image/png")
            if item.get("type") == "text":
                try:
                    data = json.loads(item["text"])
                    b64 = data.get("data", {}).get("base64", "")
                    if b64:
                        return b64, data.get("data", {}).get("mimeType", "image/png")
                except (json.JSONDecodeError, TypeError, AttributeError):
                    continue
        return None, None


# ── 独立运行入口 ─────────────────────────────────────
if __name__ == "__main__":
    client = WpsNoteClient()

    if not client.connect():
        print("❌ 无法连接 WPS 笔记 MCP 服务")
        sys.exit(1)

    if len(sys.argv) == 1:
        print("✅ 已连接 MCP 服务")
        print("用法:")
        print("  python wpsnote_mcp.py --list        列出所有笔记")
        print("  python wpsnote_mcp.py --note <id>   读取指定笔记")
        sys.exit(0)

    if "--list" in sys.argv:
        notes = client.list_notes()
        print(f"共 {len(notes)} 篇笔记:\n")
        for n in notes:
            print(f"  [{n['note_id']}] {n['title']}")
            print(f"      更新: {n.get('update_time_display', '')}")

    if "--note" in sys.argv:
        idx = sys.argv.index("--note")
        if idx + 1 < len(sys.argv):
            nid = sys.argv[idx + 1]
            title, content = client.read_note(nid)
            print(f"标题: {title}")
            print(f"内容:\n{content[:2000]}{'...' if len(content) > 2000 else ''}")
