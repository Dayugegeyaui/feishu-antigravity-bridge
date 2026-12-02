# Feishu ⇄ Antigravity Bridge

> 在国内网络环境下，用**飞书**远程指挥 Mac 上的 **Antigravity** 写代码。
> 带你自己的 API Key，走本机国内网络，不依赖机场代理链路。

<p align="center">
  <b>手机飞书发一句话 → Mac 上的 Antigravity 干活 → 进度实时回到飞书</b>
</p>

---

## 为什么做这个

Antigravity 很强，但它锁在桌面上。人在外面、在地铁上、在开会时，想让它改个 bug、跑个测试、查个报错，只能等回到电脑前。

已有的远程方案普遍有三个问题：

1. **依赖公网回调**：大部分桥接工具要你暴露公网地址，家用宽带做不到；
2. **网络环境割裂**：Antigravity 本身需要代理访问 Google，而飞书必须走国内直连，
   两者在同一台机器上会互相打架；
3. **没有过程反馈**：等五分钟只回来一句话，不知道它到底在干嘛。

这个项目就是解决这三件事：**长连接（不要公网）+ 双通道分流（各走各的）+ 实时进度卡片**。

## 特性

- **飞书长连接（WebSocket）**：不需要公网 IP、不需要内网穿透，家用 Mac 直接跑；
- **网络分流**：飞书全程国内直连（`NO_PROXY` + 空 ProxyHandler），
  Antigravity 访问 Google 时照常走你的代理，互不干扰；
- **实时进度**：飞书卡片原地刷新，能看到「读文件 → 改代码 → 跑测试」每一步；
- **多轮上下文**：同一个飞书会话保留 Antigravity 的 conversationId，可以连续追问；
- **命令控制**：`/new` 重开、`/status` 查看、`/help` 帮助。

## 效果

```
你：帮我把 auth.py 里的 token 过期判断改成提前 5 分钟刷新

🤖 Antigravity（卡片实时更新中）
- 💬 收到指令
- 📖 读文件 · auth.py
- 📝 改代码 · auth.py
- ⌨️ 执行命令 · pytest tests/test_auth.py
- 🧠 思考

✅ 已完成 · 32s
已把刷新阈值从 0 改为 300 秒，并补了边界测试，全部通过。
```

## 工作原理

```
       手机飞书
          │  ① 国内网络
          ▼
    飞书开放平台 ──② WebSocket 长连接（直连，不走代理）──┐
                                                        │
                                    ┌───────────────────▼────────────────────┐
                                    │   Bridge（本机常驻 Python 进程）        │
                                    │   • 会话映射 chat_id ↔ conversationId   │
                                    │   • 每会话串行队列                      │
                                    │   • 轮询步骤 → 更新飞书卡片             │
                                    └───────────────────┬────────────────────┘
                                                        │ ③ 127.0.0.1（强制直连）
                                                        ▼
                                          Antigravity language_server
                                          • agentapi 创建/继续会话
                                          • RPC 读取执行步骤
```

关键点：**桥接进程只连国内服务**，代理只被 Antigravity 自己用来访问 Google。

## 快速开始

### 1. 准备飞书应用

去 [飞书开放平台](https://open.feishu.cn/app) 创建**企业自建应用**：

1. **凭证与基础信息** → 记下 `App ID` 和 `App Secret`；
2. **添加应用能力** → 开启**机器人**；
3. **权限管理** → 开通：
   - `im:message`（接收消息）
   - `im:message:send_as_bot`（发送消息）
   - `im:message:update`（更新卡片）
4. **事件与回调** → 订阅方式选「**使用长连接接收事件**」，
   添加事件 `im.message.receive_v1`；
5. **版本管理与发布** → 创建版本并发布（企业内可用即可）。

### 2. 安装

```bash
git clone https://github.com/<your-name>/feishu-antigravity-bridge.git
cd feishu-antigravity-bridge
pip install -r requirements.txt

cp config/config.example.json config/config.json
# 填入 app_id / app_secret
```

### 3. 自检

装完先跑一遍，它会逐项检查配置、飞书鉴权、Antigravity 连接，并做一次真实对话：

```bash
python3 -m bridge.doctor
```

全绿再往下走。

### 4. 运行

```bash
python3 -m bridge        # 前台运行，方便看日志
```

看到 `飞书长连接启动中…` 就成功了。在飞书里找到你的机器人，发一句话试试。

### 5. 后台常驻（macOS）

```bash
bash scripts/service.sh install    # 安装并启动，开机自启
bash scripts/service.sh status     # 查看状态
bash scripts/service.sh restart    # 重启
bash scripts/service.sh uninstall  # 卸载
```

日志在 `~/.feishu-antigravity-bridge/bridge.err.log`。

### 6. 跑测试

```bash
python3 -m unittest discover -s tests -v
```

## 配置说明

| 字段 | 说明 |
| :--- | :--- |
| `feishu.app_id` / `app_secret` | 飞书应用凭证 |
| `feishu.allowed_open_ids` | **强烈建议填写**，只允许你自己使用，留空则任何人可用 |
| `bridge.model` | Antigravity 模型别名：`flash_lite` / `flash` / `pro`，也可填模型 ID（如 `MODEL_PLACEHOLDER_M404`） |
| `bridge.progress_interval` | 进度刷新间隔（秒），默认 2 |
| `bridge.max_turn_wait` | 单轮最长等待（秒），默认 1800 |
| `bridge.workspace` | 预留字段（当前版本 Antigravity 不接受外部指定工作目录） |

## 前置要求

- macOS（Antigravity 桌面版所在机器）；
- Antigravity 正在运行（桥接通过它本地的 `agentapi` 和 RPC 工作）；
- Python 3.10+；
- 这台机器能访问飞书（国内直连即可）。

## 安全提示

- **务必配置 `allowed_open_ids`**。这个机器人等于你电脑的一个远程入口；
- 飞书应用权限按最小必要原则开通；
- 不要把 `config/config.json` 提交到仓库（已在 `.gitignore` 中）。

## 路线图

- [x] 飞书长连接 + 实时进度卡片
- [x] 多轮上下文
- [ ] 钉钉 Stream 模式
- [ ] 企业微信
- [ ] Claude Code / Codex 适配器
- [ ] 目录级权限白名单（限制可操作的目录）
- [ ] 语音消息转文字

## 常见问题

先跑一遍自检，它会告诉你哪一环断了：

```bash
python3 -m bridge.doctor
```

### 群里 @ 机器人有反应，但单聊完全没反应（最隐蔽的坑）

**这是权限粒度问题，不是会话坏了。**

飞书把「接收消息」事件的权限拆成了多个，事件 `im.message.receive_v1` 只需要其中**任意一个**，
但不同权限覆盖不同场景：

| 权限 | 覆盖 |
| :--- | :--- |
| 获取群组中用户和机器人发送的消息 | 群聊 |
| **读取用户发给机器人的单聊消息** `im:message.p2p_msg:readonly` | **单聊** |
| 获取群组中用户@机器人消息 | 群里的 @ |

**只开通群组那条，单聊就永远收不到事件**——飞书服务端根本不产生事件，
所以「事件日志检索」里也是空的，看起来像消息丢了。

→ 修复：权限管理里加上 `im:message.p2p_msg:readonly`（免审权限），然后**发布新版本**。

判断方法：开发者后台 → 事件与回调 → 已添加事件那行点「查看其他权限」，
会列出这个事件认可的全部权限，看哪些是「已开通」哪些是「未开通」。

### 机器人收到了消息但完全不回复（事件根本没到）

这是最常见的坑，**99% 是飞书后台配置问题**。按顺序确认：

1. **可用范围是空的** ← 最容易漏
   打开开发者后台 → 版本管理与发布 → 创建版本 → **可用范围**。
   如果这里是「部分成员」但成员列表为空，**任何人都无法使用这个机器人**，
   用户发的消息连事件都不会产生。
   → 修复：把你自己（或「全部成员」）加进去，然后发布新版本。

2. **事件订阅方式不是「长连接」**
   事件与回调 → 事件配置 → 订阅方式，必须选 **使用长连接接收事件**，
   并且已添加事件里有 `im.message.receive_v1`。

3. **改了配置没发布版本**
   任何权限/事件/可用范围的改动，都要 **创建版本 → 发布** 才生效。

### 群里 @ 机器人有反应，但单聊没反应

说明应用配置完全正常，**是那个单聊会话坏了**（通常是应用发布前创建的旧会话）。

→ 修复：删掉和机器人的单聊，从**工作台**或**搜索框**重新进入机器人，再发消息。

### 怎么确认飞书到底有没有推送事件

开发者后台 → 日志检索 → **事件日志检索**，把时间范围设成今天。
- 有记录（哪怕失败）→ 飞书推了，问题在本机
- **零记录** → 飞书压根没推，问题在配置或会话

### 卡片显示「Google 拒绝了这个地区」

这是 Antigravity 自己的问题，不是本工具的：

```
FAILED_PRECONDITION (code 400): User location is not supported for the API use.
```

Google 的 Cloud AI Companion 按地区判定，常见原因：代理没生效、出口 IP 被标记、
或账号地区被判定为不支持。确认 Antigravity 客户端里直接对话也报同样错误，
就说明与本工具无关。

### 其他

**Q：能同时用多个飞书群吗？**
可以，每个 `chat_id` 有独立的会话映射和串行队列。

**Q：飞书连不上代理有问题？**
本项目对 `open.feishu.cn` 和 `127.0.0.1` 强制直连（空 ProxyHandler + NO_PROXY），
即使你开了全局代理也不受影响。但如果你用了 TUN 模式，TUN 会接管一切，绕不开。

## 许可

MIT

---

**作者**：[X](https://x.com/your-handle) ｜ 如果这个项目帮你解决了问题，欢迎在 X 上 @ 我，或者点个 Star ⭐
