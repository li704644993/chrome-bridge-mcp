# Patterns（操作模板速查）

`SKILL.md` 是给 LLM 看的"上下文 + 模板"。这份是给人看的、按场景索引的速查表，写得更细。

## 双通道理解

```
LLM
 └─ web_execute_js(JS)
     └─ ws → background.js
         ├─ chrome.scripting.executeScript({world:'MAIN'})       ← 主路径
         └─ chrome.debugger Runtime.evaluate                     ← CSP 兜底（自动）

LLM
 └─ web_cdp(method, params)
     └─ ws → background.js
         └─ chrome.debugger.attach + sendCommand + detach        ← 一次性
```

`web_execute_js` 的 `script` 参数如果是 JSON 字符串而且首层 `cmd` 命中
`cookies / tabs / cdp / batch / management / contentSettings` 之一，
扩展会绕过 JS 注入直接路由到对应分支 —— `web_cdp` 只是"帮你拼好 JSON"的薄糖。

## 几个最常用的 batch 模板

### 文件上传（比纯 JS 路径更稳，能处理 React/Vue 受控组件）

```json
{"cmd":"batch","commands":[
  {"cmd":"cdp","method":"DOM.getDocument","params":{"depth":1}},
  {"cmd":"cdp","method":"DOM.querySelector","params":{"nodeId":"$0.root.nodeId","selector":"input[type=file]"}},
  {"cmd":"cdp","method":"DOM.setFileInputFiles","params":{"nodeId":"$1.nodeId","files":["/abs/path/to.pdf"]}}
]}
```

注意：`DOM.setFileInputFiles` 的 `nodeId` 跨调用会失效，所以必须在同一个 batch 里取 nodeId → 设置文件。

### 跨域 iframe 内执行 JS

```json
{"cmd":"batch","commands":[
  {"cmd":"cdp","method":"Page.getFrameTree","params":{}},
  {"cmd":"cdp","method":"Page.createIsolatedWorld","params":{"frameId":"<拿到的 frameId>"}},
  {"cmd":"cdp","method":"Runtime.evaluate","params":{"expression":"document.title","contextId":"$1.executionContextId","returnByValue":true}}
]}
```

`frameId` 不能用 `$0.frameTree.childFrames[0].frame.id` 这种长路径直接引用 —— `$N.path` 解析器只支持简单点号。要么先单独发 `Page.getFrameTree`，从结果里挑出 `frameId` 字符串、再发上面的 batch；要么把 expression 写在 main world 用 `document.querySelector('iframe').contentWindow.postMessage(...)` 中转。

### 受信任的鼠标三事件点击

```json
{"cmd":"batch","commands":[
  {"cmd":"cdp","method":"Input.dispatchMouseEvent","params":{"type":"mouseMoved","x":420,"y":380}},
  {"cmd":"cdp","method":"Input.dispatchMouseEvent","params":{"type":"mousePressed","x":420,"y":380,"button":"left","clickCount":1}},
  {"cmd":"cdp","method":"Input.dispatchMouseEvent","params":{"type":"mouseReleased","x":420,"y":380,"button":"left","clickCount":1}}
]}
```

⚠️ 首次 `chrome.debugger.attach` 之后页面顶部会出现 ~20px 高的"正在受自动化控制"infobar，导致 `getBoundingClientRect()` 返回的坐标整体下移。**测量元素坐标必须在 attach 已完成之后**。简单做法：发任意一条 CDP 命令（比如 `Page.bringToFront`）触发一次 attach，再去测量坐标。

## isTrusted 限制清单

下面这些场景 JS 路径会被拒，必须走 CDP：

- 文件上传：JS `input.files = ...` 在某些后端校验严格的站点不生效；
- 第三方支付按钮、银行登录"按住按钮验证"；
- 部分 `target=_blank` 链接（被 popup blocker 拦），用 CDP 鼠标点击；
- autofill 字段的真实 value（Chrome 仅在前台、且收到真鼠标事件后释放）。

## Network 抓接口请求

最简流程：

```json
{"cmd":"batch","commands":[
  {"cmd":"cdp","method":"Network.enable","params":{}},
  {"cmd":"cdp","method":"Page.reload","params":{}}
]}
```

但 chrome-bridge 默认 `cdp` / `batch` 调用结束就 `detach`，所以监听只在这一次 batch 内有效。如果想"持续抓 30 秒"：

- 用 `web_execute_js` 注入一段页面侧的钩子，比如包裹 `XMLHttpRequest.prototype.open` 或 `window.fetch`，把请求落到 `window.__cb_log`；
- 然后再 `web_execute_js` 读 `return JSON.stringify(window.__cb_log)`。

## DOM 简化（simphtml）背后做的事

`web_scan` 的 `content` 字段不是 `document.body.outerHTML`。它做了：

- 跳过 `script/style/noscript/meta/link` 等无意义节点；
- 把 `input.value`、`select.value`、`checked` 这些只在 DOM property 里的状态显式 setAttribute 成属性；
- 同源 iframe + Shadow DOM 递归内联；
- `getBoundingClientRect + elementFromPoint` 判定可见性 / 覆盖关系，弹窗或被盖住的兄弟整个删掉；
- 450ms `MutationObserver`-lite 抓"瞬时文本"作为 `transients`；
- 操作 JS 前后各取一次简化 HTML 做 diff，回 `DOM 变化量 + 最大变化片段`。

如果你的目标是"看完整 outerHTML / 所有隐藏元素"，**不要用 web_scan** —— 直接 `web_execute_js return document.documentElement.outerHTML`。

## 关闭式 Shadow DOM

`querySelector` 不能跨 Shadow 边界写组合选择器。要么：

```js
return document.querySelector('host-tag').shadowRoot.querySelector('button').outerHTML;
```

要么走 CDP：

```json
{"cmd":"cdp","method":"DOM.getDocument","params":{"depth":-1,"pierce":true}}
```

`pierce:true` 会穿透所有 Shadow（含 closed）。

## 自检常用一行

```js
return {
  ua: navigator.userAgent,
  webdriver: navigator.webdriver,
  href: location.href,
  cookieKeys: document.cookie.split(';').map(c=>c.split('=')[0].trim()).slice(0,5),
  hasJQuery: typeof jQuery !== 'undefined'
};
```

放在 `web_execute_js` 里跑一遍，能快速确认页面环境是否符合预期。
