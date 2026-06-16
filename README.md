# chrome-bridge-mcp

把你**日常用的真实 Chrome** 通过一个 MCP 服务交给 LLM 客户端去操作。保留所有登录态、Cookie、扩展、GPU/WebGL 指纹 —— 不是 Selenium / Playwright，不是无头浏览器。

代码与 Chrome 扩展提取自 [GenericAgent](https://github.com/lsdefine/GenericAgent)（MIT）的 `TMWebDriver` / `simphtml` / `tmwd_cdp_bridge`，做了"产品化 + MCP 化"的最小裁剪。详细致谢见 [`NOTICE`](./NOTICE)。

## 它能做什么

5 个 MCP 工具：

| 工具 | 用途 |
| --- | --- |
| `list_tabs` | 列出当前 Chrome 标签页 |
| `web_scan` | 抓页面，输出 token 友好的简化 HTML / 文本 |
| `web_execute_js` | 在页面跑任意 JS（主路径）；自动 diff DOM、捕获瞬时文本 |
| `web_cdp` | 直接发一条 Chrome DevTools Protocol 命令 |
| `web_screenshot` | `Page.captureScreenshot`，可落盘 |

复杂动作（点击、上传、等条件、跨域 iframe、Closed Shadow DOM、autofill 解保护）全部教在 [`skills/chrome-bridge/SKILL.md`](./skills/chrome-bridge/SKILL.md) 里，**让 LLM 自己用 `web_execute_js` + CDP 写**。这是有意保持的"薄包装"姿态。

## 一分钟装上

```bash
pipx install chrome-bridge-mcp
chrome-bridge-mcp ensure-config           # 写 extension/config.js（带随机 TID）
chrome-bridge-mcp where-extension         # 打印扩展绝对路径
```

打开 `chrome://extensions` → 开发者模式 → "加载已解压的扩展程序" → 选上一步打印的目录。

打开任意 `http://` / `https://` 页面（不能是 `about:blank` 或 `chrome://`），右下角应出现绿色 `chrome-bridge: connected` 徽标。

## 接到 MCP 客户端

下面 5 段都是**直接复制可用**的配置片段。

### Claude Code

```bash
claude mcp add chrome-bridge -- chrome-bridge-mcp
```

或手工写入 `~/.claude/settings.json`：

```json
{
  "mcpServers": {
    "chrome-bridge": {
      "command": "chrome-bridge-mcp"
    }
  }
}
```

### claudecodeinternal（`~/.claude-internal`）

完全同上，把路径换成 `~/.claude-internal/settings.json`：

```json
{
  "mcpServers": {
    "chrome-bridge": {
      "command": "chrome-bridge-mcp"
    }
  }
}
```

### Codex / Cursor / Continue（通用 mcp.json）

写入它们各自的 `mcp.json`（Codex: `~/.codex/mcp.json`；Cursor: `~/.cursor/mcp.json`；Continue: 项目内 `.continue/config.json` 的 `mcpServers` 段）：

```json
{
  "mcpServers": {
    "chrome-bridge": {
      "command": "chrome-bridge-mcp",
      "args": []
    }
  }
}
```

### codebuddy（`~/.codebuddy`）

```json
{
  "mcpServers": {
    "chrome-bridge": {
      "command": "chrome-bridge-mcp"
    }
  }
}
```

如果你的 codebuddy 版本配置 schema 不一样，按上面的"command + args"通用形式改，或参考 codebuddy 文档把 stdio MCP server 注册成 `command = "chrome-bridge-mcp"`。

## 安装 Skill

让 LLM 知道**怎么用**这 5 个工具：

```bash
chrome-bridge-mcp install-skill --target ~/.claude/skills              # Claude Code
chrome-bridge-mcp install-skill --target ~/.claude-internal/skills      # claudecodeinternal
chrome-bridge-mcp install-skill --target ~/.codebuddy/skills            # codebuddy
```

Codex / Cursor / Continue 没有标准 skill 目录 —— 把 `skills/chrome-bridge/SKILL.md` 的内容贴到系统提示，或在对话里 `@` 这个文件即可。

## 验证

重启你的 MCP 客户端，然后说：

> 用 chrome-bridge 列出我浏览器现在的所有标签页。

应触发 `list_tabs`。后续可以试：

> 在第 1 个标签页里执行 `return document.title`。
> 给当前标签页全页截图保存到 `/tmp/x.png`。
> 把 https://github.com 这个标签页的所有 link 文案前 10 条列出来。

## 多客户端共享同一个浏览器会话

第一个起的 MCP 进程绑住 `127.0.0.1:18765` (WS) + `:18766` (HTTP)；后续启动的 MCP 进程会自动检测端口被占，降级成 HTTP 转发客户端 —— Claude Code 和 Cursor 同时配 `chrome-bridge`，两边能看到完全相同的 tabs。

如果你想让会话独立于任何 LLM 客户端长期存在：

```bash
chrome-bridge-daemon       # 前台跑；CTRL-C 退出
# 或后台
nohup chrome-bridge-daemon > ~/chrome-bridge.log 2>&1 &
```

## 端口冲突

```bash
CHROME_BRIDGE_PORT=19000 chrome-bridge-mcp
```

扩展默认连 `ws://127.0.0.1:18765`。如果你换了端口，需要修改 `chrome_bridge/extension/background.js` 里的 `WS_URL` 常量并在 `chrome://extensions` 重新加载扩展。

## 工具速查

```text
list_tabs()                                        → {tabs: [...], active_tab, count}
web_scan(tab_id?, text_only?, tabs_only?, max_chars?)
                                                   → {tabs, content, ...}
web_execute_js(script, tab_id?, no_monitor?)       → {js_return, diff, transients, newTabs, ...}
web_cdp(method, params?, tab_id?)                  → CDP raw response
web_screenshot(tab_id?, full_page?, image_format?, save_path?)
                                                   → {path, bytes} or {data: b64}
```

详细写法、CDP 模板、autofill / Shadow DOM / 跨域 iframe 等踩坑见 `skills/chrome-bridge/SKILL.md`。

## 反检测说明

继承 GA 默认姿态：扩展在 `document_start` 删 `navigator.webdriver`、屏蔽 `alert/confirm/prompt`、剥离响应头里的 `Content-Security-Policy`（用 `declarativeNetRequest`）。**这些都对你日常浏览器有副作用**：

- 你浏览的所有站点都不会再有 CSP 保护（被这个扩展拆掉了）；
- 页面调用 `alert/confirm/prompt` 不会真的弹（会变成右上角 toast）；
- `navigator.webdriver` 在所有 tab 都是 `undefined`。

如果你不想接受这套权衡，建议为 chrome-bridge **单开一个 Chrome profile** 装这个扩展，日常上网用别的 profile。

## 与 GenericAgent / agent-browser-cli 的关系

| | GenericAgent | agent-browser-cli | chrome-bridge-mcp |
| --- | --- | --- | --- |
| 形态 | 完整 Agent 框架 | Rust daemon + CLI | Python MCP server |
| 浏览器层 | TMWebDriver + simphtml + 扩展 | 同（Rust 重写 daemon） | **同（Python 原样）** |
| 高层 click/fill/snapshot | ❌ | ✅ | ❌（用户已选薄包装） |
| LLM 集成 | 自己的 Loop / 记忆 / Goal 模式 | 任意 CLI 工具调用 | 任意 MCP 客户端 |
| 装 | 全套 GA | npm / cargo | `pipx install` |

扩展协议字段一字不改，所以**三个项目的扩展可以互相替代**，daemon 也可以混跑（端口都默认 18765）。

## License

MIT。本项目大量代码来自 [GenericAgent](https://github.com/lsdefine/GenericAgent)（MIT），见 [`NOTICE`](./NOTICE)。
