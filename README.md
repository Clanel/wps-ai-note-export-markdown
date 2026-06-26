# WPS 笔记导出工具

将 WPS 笔记库中的笔记全量导出为本地 Markdown 文件（含图片）。

## 文件说明

| 文件 | 用途 |
|------|------|
| `wpsnote_mcp.py` | MCP 客户端：负责与 WPS 笔记 MCP 服务通信，获取笔记列表、内容、图片 |
| `xml2md.py` | XML→Markdown 转换器：将 WPS 笔记的 XML 格式内容转为标准 Markdown |
| `export_all.py` | 主入口：一键全量导出，支持筛选和自定义输出目录 |

## 快速使用

```bash
# 1. 全量导出（默认输出到 ~/Downloads/wpsnote/）
python export_all.py

# 2. 导出到指定目录
python export_all.py --out D:/我的备份/笔记

# 3. 只导出某日期之后修改的笔记
python export_all.py --since 2026-01-01

# 4. 先列出所有笔记看看
python export_all.py --list

# 5. 跳过图片（仅导出文字）
python export_all.py --skip-images
```

## 前置要求

- WPS 笔记桌面端正在运行（MCP 服务默认监听 127.0.0.1:18930）
- 连接信息自动从 `./mcp.json` 读取，无需手动配置
- `mcp.json`文件，请自行创建，并将连接信息（mcp token）填写到文件中，放在当前目录下，格式如下：

```json
{
  "mcpServers": {
    "wpsnote": {
      "transport": "streamable_http",
      "url": "http://127.0.0.1:18930/mcp",
      "headers": {
        "Authorization": "Bearer xxxxxxxxxxxxxxxxxxxx",
        "API_KEY": "xxxxxxxxxxxxxxxxxxxx"
      }
    }
  }
}
```

## 依赖

仅使用 Python 3 标准库，无需安装额外包。


## 效果图
![效果1](./assets/20260626_153954-1782459595665.png)
![效果2](./assets/20260626_153954-1782459643440.png)
