# 安装详解（按客户端）

更细的接入指南。如果只是想跑起来看一眼，直接读 [`README.md`](../README.md)。

## 0. 通用前置

```bash
pipx install chrome-bridge-mcp
chrome-bridge-mcp ensure-config
chrome-bridge-mcp where-extension
```

打开打印出的目录的绝对路径 → `chrome://extensions` → 开发者模式 → 加载已解压的扩展程序。

打开任意 http(s) 网页（不能是 `about:blank`），看到右下角绿色徽标即扩展正常上线。

`pipx` 也可换成 `uv tool install chrome-bridge-mcp`、`pip install --user chrome-bridge-mcp` 或在 venv 里 `pip install`，只要保证 `chrome-bridge-mcp` 命令在客户端进程的 PATH 上就行。

## 1. Claude Code

### 用 CLI 注册（推荐）

```bash
claude mcp add chrome-bridge -- chrome-bridge-mcp
```

这条命令会写到 `~/.claude.json` 或当前项目的 `.claude/settings.json`，取决于你的 Claude Code 版本与作用域。

### 手工配置

`~/.claude/settings.json`：

```json
{
  "mcpServers": {
    "chrome-bridge": {
      "command": "chrome-bridge-mcp"
    }
  }
}
```

### 安装 Skill

```bash
chrome-bridge-mcp install-skill --target ~/.claude/skills
```

重启 Claude Code，让它在新会话里读到 `chrome-bridge` skill。

## 2. claudecodeinternal（`~/.claude-internal`）

形态和 Claude Code 一致，路径换成 `~/.claude-internal`：

```json
{
  "mcpServers": {
    "chrome-bridge": {
      "command": "chrome-bridge-mcp"
    }
  }
}
```

```bash
chrome-bridge-mcp install-skill --target ~/.claude-internal/skills
```

## 3. Codex

`~/.codex/mcp.json`（或者 Codex 版本对应的配置位置）：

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

Codex 没有标准 skill 文件夹。把 `skills/chrome-bridge/SKILL.md` 的内容贴到 Codex 的系统提示，或在每次会话开头 `@` 一下让它读这个文件。

## 4. Cursor / Continue

Cursor: `~/.cursor/mcp.json`；Continue: 项目内 `.continue/config.json` 的 `mcpServers` 段。

```json
{
  "mcpServers": {
    "chrome-bridge": {
      "command": "chrome-bridge-mcp"
    }
  }
}
```

把 `skills/chrome-bridge/SKILL.md` 当 prompt 引用。

## 5. codebuddy（`~/.codebuddy`）

```json
{
  "mcpServers": {
    "chrome-bridge": {
      "command": "chrome-bridge-mcp"
    }
  }
}
```

```bash
chrome-bridge-mcp install-skill --target ~/.codebuddy/skills
```

如果你的 codebuddy 版本配置文件结构不同，把上面这段改写成 codebuddy 文档里"添加 stdio MCP server"的对应字段即可，关键就是 `command = "chrome-bridge-mcp"`。

## 6. 常驻 daemon（可选）

让浏览器会话存活在 LLM 客户端进程之外：

```bash
nohup chrome-bridge-daemon > ~/chrome-bridge.log 2>&1 &
```

之后每个 MCP 客户端启动时检测到 18766 端口已占用，自动降级成 HTTP 转发，所有客户端共享同一份 Chrome 会话。

## 7. 自检

```bash
# 看扩展和 daemon 是否对齐了端口
ss -ltnp | grep -E '1876[56]'   # Linux；macOS 用 lsof -iTCP -sTCP:LISTEN -nP | grep 1876

# 触发一次工具调用，验证 MCP 链路
chrome-bridge-mcp ensure-config
```

如果 LLM 调用 `list_tabs` 一直报 "no Chrome tab is connected"：

1. 确认你打开了一个真实网页（不是 `about:blank` / `chrome://`）；
2. 在 `chrome://extensions` 里点扩展的"重新加载"；
3. 看 `chrome://extensions` 上扩展的"service worker"链接里 console 是否有 `[chrome-bridge]` 开头的日志；
4. 跑 `chrome-bridge-daemon` 在终端里，看是否打印 `tabs update: {...}`。
