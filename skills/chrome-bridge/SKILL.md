---
name: chrome-bridge
description: 通过 chrome-bridge-mcp 操作用户真实 Chrome —— 感知页面、执行 JS、调 CDP，保留登录态与 Cookie。不是 Selenium / Playwright。
---

# chrome-bridge

底层是一个 Chrome 扩展 + 本地 WebSocket 服务，把"在你日常浏览器里执行 JS / CDP"暴露成 5 个 MCP 工具。运行真实浏览器会话，因此能保留 Cookie / 登录态 / 扩展 / GPU 指纹，对应能避开很多无头浏览器会被识别的检测。

## 5 个工具的优先级

```
list_tabs       → 看一眼，决定操作哪个 tab，几乎免费
web_scan        → 看页面，输出简化 HTML / 文本，35k 字符上限
web_execute_js  → 主力。绝大多数操作都用它，写一段 JS / 或 JSON CDP 命令
web_cdp         → 逃生口。当 web_execute_js 的 isTrusted=false 限制挡路时用
web_screenshot  → 输出可视证据；优先 save_path 落盘，少回 base64
```

不要先 `web_scan` 再 `web_execute_js` 重复看页面 —— 知道选择器就直接 `web_execute_js`。`web_scan` 是"我不知道页面长什么样"时才用。

## web_execute_js 写法

JS 端跑在页面 MAIN world（和 `window.*`、jQuery、Vue 实例同一个上下文）。

- 最后一行是表达式 → 隐式 `return`：`return document.title` 和 `document.title` 等效。
- `await` 直接写：`return await fetch(url).then(r => r.text())`。
- 想拿元素：返回 `Element` 会被自动序列化为 `outerHTML`；`NodeList` / 数组同理。
- 想要长列表用 `Array.from(document.querySelectorAll(...)).slice(0, 50).map(el => ...)`，避免被截断。

碰到页面 CSP 拒绝 `eval` 时，扩展会自动改走 CDP `Runtime.evaluate` 兜底，调用方不用改写。

## JSON 命令通道（在 web_execute_js 里用 JSON 字符串调）

```js
// 单条 CDP
{"cmd":"cdp","method":"Page.bringToFront","params":{}}

// 一次 attach 多条 CDP，$N.path 引用上一条结果
{"cmd":"batch","commands":[
  {"cmd":"cdp","method":"DOM.getDocument","params":{"depth":1}},
  {"cmd":"cdp","method":"DOM.querySelector","params":{"nodeId":"$0.root.nodeId","selector":"input[type=file]"}},
  {"cmd":"cdp","method":"DOM.setFileInputFiles","params":{"nodeId":"$1.nodeId","files":["/abs/path"]}}
]}

// 读所有 cookie / 列 tabs / 切前台 / 控制内容设置
{"cmd":"cookies"}
{"cmd":"tabs"}
{"cmd":"tabs","method":"create","url":"https://example.com","active":true}
{"cmd":"tabs","method":"switch","tabId":1234}
{"cmd":"contentSettings","type":"automaticDownloads","setting":"allow","pattern":"https://*/*"}
```

## 常见操作模板

### 1. 点击按钮 / 链接（首选 JS 路径）

```js
const btn = document.querySelector('button[type=submit]');
btn.click();   // 受 isTrusted=false 限制时换下面 CDP 路径
return btn.textContent;
```

### 2. 受信任的鼠标点击（CDP 三事件序列）

页面有 hover 依赖（MUI Tooltip、Ant Design Dropdown）或检查 `event.isTrusted` 的按钮，用 web_cdp：

1. 先发一次 `Input.dispatchMouseEvent {type:"mouseMoved", x:0, y:0}` 预热（避开首次 attach 的 infobar 偏移）。
2. 拿元素中点：`web_execute_js return document.querySelector(sel).getBoundingClientRect()`，用 `(x + width/2, y + height/2)`。
3. `web_cdp Input.dispatchMouseEvent {type:"mouseMoved", x, y}` → 50ms → `mousePressed {button:"left", clickCount:1}` → 50ms → `mouseReleased {button:"left", clickCount:1}`。

### 3. 文件上传（DataTransfer，纯 JS，不依赖 CDP）

```js
const f = new File([new Blob(['hello'])], 'note.txt', {type:'text/plain'});
const dt = new DataTransfer(); dt.items.add(f);
const input = document.querySelector('input[type=file]');
input.files = dt.files;
input.dispatchEvent(new Event('input', {bubbles:true}));
input.dispatchEvent(new Event('change', {bubbles:true}));
```

二进制文件读 base64 → `Uint8Array.from(atob(b64), c=>c.charCodeAt(0))` 喂给 `new Blob`。

### 4. 等条件（替代 setTimeout 轮询）

```js
const t0 = Date.now();
while (Date.now() - t0 < 8000) {
  if (document.body.innerText.includes('完成')) return 'done';
  await new Promise(r => setTimeout(r, 200));
}
return 'timeout';
```

### 5. 读 / 写表单值（绕开 React/Vue 受控组件）

```js
const i = document.querySelector('#email');
const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
setter.call(i, 'a@b.c');
i.dispatchEvent(new Event('input', {bubbles:true}));
i.dispatchEvent(new Event('change', {bubbles:true}));
```

### 6. 截 PDF / 整页截图

整页：`web_screenshot full_page=true save_path=/tmp/full.png`。
PDF：`web_cdp Page.printToPDF {paperWidth:8.27, paperHeight:11.69, printBackground:true}` 返回 base64，自己落盘。

### 7. 抓接口请求（Network domain）

```js
{"cmd":"batch","commands":[
  {"cmd":"cdp","method":"Network.enable","params":{}},
  {"cmd":"cdp","method":"Page.reload","params":{}}
]}
```

注意：扩展每次 `cdp` / `batch` 调用结束就 `detach`，长期监听需要在同一个 batch 里一次跑完，或者用 `web_execute_js` 注入 `MutationObserver` / `XMLHttpRequest.prototype` 钩子在页面侧自己抓。

### 8. autofill 解保护

页面 input 的 `value` 显示 ⚠️autofill-protected 时：

```
1) web_cdp Page.bringToFront            // Chrome 仅在前台释放
2) web_cdp Input.dispatchMouseEvent {type:"mousePressed", x, y}
3) 等 500ms
4) web_execute_js 补 input/change 事件 + 点击登录
```

## 跨域 iframe / 关闭式 Shadow DOM

跨域 iframe 不能用 `Target.attachToTarget`（扩展权限禁），必须：

```js
{"cmd":"batch","commands":[
  {"cmd":"cdp","method":"Page.getFrameTree","params":{}},
  {"cmd":"cdp","method":"Page.createIsolatedWorld","params":{"frameId":"<拿到的 frameId>"}},
  {"cmd":"cdp","method":"Runtime.evaluate","params":{"expression":"document.title","contextId":"$1.executionContextId","returnByValue":true}}
]}
```

闭合 Shadow DOM：`DOM.getDocument {depth:-1, pierce:true}` 一次拿完整树，`backendNodeId` 比 `nodeId` 更稳定。

## 端口与多客户端共存

- 默认 WS 18765 / HTTP 18766。可在启动前设环境变量 `CHROME_BRIDGE_PORT=19000` 整体改。
- 第一个起的 MCP 进程绑住端口当 master；后续 MCP 进程会自动检测、降级成 HTTP 转发客户端，**多个 LLM 客户端可以共享同一个浏览器会话**。
- 想让会话长期常驻：`chrome-bridge-daemon`（pip 装好后的另一个命令）。

## 已知坑

- 首次 `chrome.debugger.attach` 会出现"正在受自动化控制"infobar，约 20px 高，导致页面坐标整体下移；测量元素坐标必须发生在 attach 已完成之后（扩展会自动 detach，再次 CDP 调用前发一次 `Input.dispatchMouseEvent {type:"mouseMoved",x:0,y:0}` 预热）。
- 后台 tab 的 `setTimeout` 被 Chrome intensive throttling 延迟到 ≥1 分钟；轮询要么自己写 while-await-sleep，要么 `Page.bringToFront` 切前台。
- `JS 点击新窗 / target=_blank` 经常被 Chrome popup blocker 拦：换 CDP 鼠标点击。
- 如果 `web_scan` 返回 "no Chrome tab is connected"：扩展只在 `http(s)://` 页面注入，`about:blank` / `chrome://` / `chrome-extension://` 都不会上报。打开任意普通网址即可。
