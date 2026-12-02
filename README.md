# Feishu ⇄ Antigravity Bridge

> 在国内网络环境下，用**飞书**远程指挥 Mac 上的 **Antigravity** 写代码。
> 不需要公网 IP，不需要内网穿透，代理配置不影响飞书通路。

<p align="center">
  <b>手机飞书发一句话 → Mac 上的 Antigravity 干活 → 进度实时回到飞书</b>
</p>

---

## 为什么做这个

Antigravity 很强，但它锁在桌面上。人在外面、在地铁上、在开会时，
想让它改个 bug、跑个测试、查个报错，只能等回到电脑前。

已有的远程方案普遍有三个问题：

1. **依赖公网回调**：大部分桥接工具要你暴露公网地址，家用宽带做不到；
2. **网络环境割裂**：Antigravity 需要代理访问 Google，而飞书必须走国内直连，
   两者在同一台机器上会互相打架；
3. **没有过程反馈**：等五分钟只回来一句话，不知道它到底在干嘛。

这个项目就是解决这三件事：**长连接（不要公网）+ 双通道分流（各走各的）+ 实时进度卡片**。

## 特性

- **飞书长连接（WebSocket）**：不需要公网 IP、不需要内网穿透，家用 Mac 直接跑；
- **网络分流**：飞书全程国内直连，Antigravity 访问 Google 时照常走你的代理，互不干扰；
- **实时进度**：飞书卡片原地刷新，能看到「读文件 → 改代码 → 跑测试」每一步；
- **多轮上下文**：同一个飞书会话保留 Antigravity 的 conversationId，可以连续追问；
- **出错可读**：模型报错会翻译成人话，而不是一串 error_message；
- **自带自检**：一条命令查完配置、鉴权、网络、Antigravity、真实对话；
- **命令控制**：/new 重开、/status 查看、/help 帮助。

## 效果

### 执行中：进度实时刷新

![执行中](docs/screenshots/card-progress.png)

### 完成后：答复 + 执行摘要

![已完成](docs/screenshots/card-answer.png)

### 自检：一条命令查完全链路

![自检](docs/screenshots/doctor.png)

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

---

## 环境要求

| 项目 | 要求 |
| :--- | :--- |
| 操作系统 | macOS（Antigravity 桌面版所在机器） |
| Antigravity | 已安装、已启动、已登录，且能正常对话 |
| Python | 3.10 或更高 |
| 飞书 | 企业版（需要创建自建应用） |
| 网络 | 能访问 open.feishu.cn（国内直连即可） |

## 网络环境怎么配

这是最容易配置错的环节。先判断你属于哪种情况：

| 你的情况 | 需要做什么 |
| :--- | :--- |
| **中国大陆 + 系统代理**（Clash/mihomo 等） | 本项目已自动让飞书和 127.0.0.1 绕过代理，**无需额外配置** |
| **中国大陆 + TUN 模式** | ⚠️ TUN 接管全部流量，NO_PROXY 无效。需在 TUN 配置里把 feishu.cn 域名加入**直连规则** |
| **海外 / 能直连 Google** | 完全不需要代理，装完即用 |
| **企业内网** | 确认能出站访问 open.feishu.cn:443 与对应 WebSocket |

跑 `python3 -m bridge.doctor` 会直接告诉你当前网络属于哪种情况。

### 关于 TUN 的具体做法

如果必须用 TUN，在代理客户端里加规则让飞书走直连：

```yaml
# Clash / mihomo 示例
rules:
  - DOMAIN-SUFFIX,feishu.cn,DIRECT
  - DOMAIN-SUFFIX,larksuite.com,DIRECT
  - IP-CIDR,127.0.0.1/8,DIRECT
```

不加这条，飞书长连接会持续重连，表现为「机器人偶尔回、偶尔不回」。

---

## 快速开始

### 1. 准备飞书应用

去 [飞书开放平台](https://open.feishu.cn/app) 创建**企业自建应用**，依次完成：

**① 凭证与基础信息** → 记下 App ID 和 App Secret。

**② 添加应用能力** → 开启**机器人**。

**③ 权限管理** → 开通以下 4 项（都是免审权限）：

| 权限码 | 名称 | 用途 |
| :--- | :--- | :--- |
| `im:message` | 获取与发送单聊、群组消息 | 发消息 |
| `im:message.p2p_msg:readonly` | **读取用户发给机器人的单聊消息** | **单聊收消息（最容易漏）** |
| `im:message.group_msg.include_bot:read` | 获取群组中用户和机器人发送的消息 | 群聊收消息 |
| `im:message:send_as_bot` | 以应用的身份发消息 | 回复 |

> ⚠️ **只开通群组那条，单聊会永远收不到消息**——飞书不报错，也不产生任何事件。

**④ 事件与回调 → 事件配置**

- 订阅方式选「**使用长连接接收事件**」；
- 添加事件 `im.message.receive_v1`（接收消息 v2.0）。

**⑤ 版本管理与发布 → 创建版本**

- 填写版本号；
- **可用范围**加上你自己（或全部成员）——**留空会导致谁都收不到消息**；
- 提交发布。

### 2. 安装

```bash
git clone https://github.com/Dayugegeyaui/feishu-antigravity-bridge.git
cd feishu-antigravity-bridge
bash scripts/install.sh
```

安装脚本会检查 Python 版本、装依赖、生成配置文件，最后跑一遍自检。

### 3. 填凭证

```bash
nano config/config.json
```

填入 app_id 和 app_secret；allowed_open_ids 建议填上你自己的 open_id。

### 4. 自检

```bash
python3 -m bridge.doctor
```

逐项检查：网络环境 → 配置 → 飞书鉴权 → 机器人状态 → Antigravity 连接 → 真实对话。
全绿再往下走。

### 5. 运行

```bash
python3 -m bridge        # 前台运行，方便看日志
```

看到「飞书长连接启动中…」就成功了。在飞书里找到你的机器人，发一句话试试。

### 6. 后台常驻（macOS）

```bash
bash scripts/service.sh install    # 安装并启动，开机自启
bash scripts/service.sh status     # 查看状态
bash scripts/service.sh restart    # 重启
bash scripts/service.sh uninstall  # 卸载
```

日志在 `~/.feishu-antigravity-bridge/bridge.err.log`。

---

## 配置说明

`config/config.json`：

| 字段 | 说明 |
| :--- | :--- |
| `feishu.app_id` / `app_secret` | 飞书应用凭证，也可用环境变量 FEISHU_APP_ID / FEISHU_APP_SECRET |
| `feishu.allowed_open_ids` | **强烈建议填写**，只允许这些 open_id 使用，留空则任何人可用 |
| `bridge.model` | 模型别名 flash_lite / flash / pro，或模型 ID（如 MODEL_PLACEHOLDER_M404） |
| `bridge.turbo` | 是否要求极速模式（自动执行、不弹确认），默认 true |
| `bridge.autonomous` | 是否追加「少问、直接干」约束（远程无人值守），默认 true |
| `bridge.progress_interval` | 进度刷新间隔（秒），默认 2 |
| `bridge.max_turn_wait` | 单轮最长等待（秒），默认 1800 |
| `bridge.log_level` | INFO / DEBUG，排查问题时用 DEBUG |

环境变量优先级高于配置文件，方便容器化部署。

### 让任务不再卡在「等待确认」

Antigravity 默认会在执行命令前弹确认。远程用飞书时，这会让你在手机上干等。

**解决方式：把权限预设切成「极速」。**

在 Antigravity 里：**设置 → Agent → 权限预设 → 极速（Turbo）**

权限预设的完整取值（接口实测）：

| 预设 | 行为 |
| :--- | :--- |
| `TURBO` | **全部自动执行，不打断** ← 远程推荐 |
| `AUTO` | 自动判断 |
| `REQUEST_REVIEW` | 每次请求审阅 |
| `VETTED` | 需审查 |
| `DEFAULT` / `NONE` | 默认 / 全禁 |

> ⚠️ 本工具**无法**通过接口修改这个设置（语言服务器未暴露可写接口），
> 只能在 Antigravity 界面里手动切换。发 `/turbo` 可以随时查看当前状态。

### 减少「模型反问」（远程无人值守）

即使开了极速模式，模型遇到信息不全时仍会主动提问，例如「你要用哪种语言？」。
你在手机上只能干等。

本工具默认会给每条指令追加一段约束（`bridge.autonomous`，默认开启）：

```
[远程执行模式]
你正通过飞书远程执行任务，用户不在电脑前，无法及时回答提问。请遵循：

1. 不要反问，自行做出合理选择。…在最终回复里说明你选了什么、为什么。
2. 不要请求确认。…直接做完。
3. 遇到信息不全时，采用最保守、最常见的方案，并在结尾列出你做的假设。
4. 只有当操作不可逆且会造成数据丢失时，才停下来提问。
```

**实测效果**：给「写个解析配置文件的函数」（故意不给语言）这种模糊指令，
加约束后模型直接写出实现 + 单测，没有反问。

**关掉它**：把 `bridge.autonomous` 设为 `false`，恢复原始提示词。

### 兜底：万一模型还是提问了

桥接会检测到 `ask_question` 步骤，把**问题和选项**渲染成卡片发到飞书：

- 卡片会列出：问题 + `1. 选项A` `2. 选项B`；
- 你**直接回复序号**（如 `2`）或**回复文字**即可；
- 发 `/status` 可查看是否有待确认问题。

> ⚠️ 已知限制：Antigravity 的确认回传走编辑器内部 IPC 通道，
> 第三方无法直接复用（实测 `HandleCascadeUserInteraction` 需要前置的 `RegisterInput`，
> 该接口未对外暴露）。极端情况下你可能仍需在 Antigravity 窗口点一下选项。



---

## 安全提示

**这个机器人等于你电脑的一个远程入口。**

- **务必配置 allowed_open_ids**，否则任何能加到这个机器人的人都能指挥你的 Mac；
- 飞书应用权限按最小必要原则开通；
- 不要把 config/config.json 提交到仓库（已在 .gitignore 中）；
- Antigravity 能执行终端命令，请自行评估风险，必要时在 Antigravity 侧限制命令权限。

---

## 常见问题

先跑自检，它会告诉你哪一环断了：

```bash
python3 -m bridge.doctor
```

### 群里 @ 机器人有反应，但单聊完全没反应

**这是权限粒度问题，不是会话坏了。**

飞书把「接收消息」事件的权限拆成了多条，事件 `im.message.receive_v1` 只需要其中**任意一条**，
但不同权限覆盖不同场景：

| 权限 | 覆盖 |
| :--- | :--- |
| 获取群组中用户和机器人发送的消息 | 群聊 |
| **读取用户发给机器人的单聊消息** `im:message.p2p_msg:readonly` | **单聊** |
| 获取群组中用户@机器人消息 | 群里的 @ |

**只开通群组那条，单聊就永远收不到事件**——飞书服务端根本不产生事件，
所以「事件日志检索」里也是空的，看起来像消息丢了。

**修复**：权限管理里加上 `im:message.p2p_msg:readonly`（免审权限），然后**发布新版本**。

**判断方法**：开发者后台 → 事件与回调 → 已添加事件那行点「查看其他权限」，
会列出这个事件认可的全部权限，看哪些是「已开通」哪些是「未开通」。

### 机器人收到了消息但完全不回复（事件根本没到）

按顺序确认：

1. **可用范围是空的** ← 最容易漏
   版本管理与发布 → 创建版本 → 可用范围。
   如果是「部分成员」但列表为空，**任何人都无法使用这个机器人**，
   用户发的消息连事件都不会产生。

2. **事件订阅方式不是「长连接」**
   事件与回调 → 事件配置 → 订阅方式，必须是 **使用长连接接收事件**。

3. **改了配置没发布版本**
   权限、事件、可用范围的任何改动，都要 **创建版本 → 发布** 才生效。

### 怎么确认飞书到底有没有推送事件

开发者后台 → 日志检索 → **事件日志检索**，时间范围设为今天。

- 有记录（哪怕失败）→ 飞书推了，问题在本机；
- **零记录** → 飞书压根没推，问题在权限/订阅/可用范围。

### 怎么获取自己的 open_id

方法一：把机器人拉进一个群，用管理员 API 查群主 ID。

方法二：临时把 allowed_open_ids 留空，给机器人发条消息，
然后看日志里的 sender_open_id（log_level 设为 DEBUG 更清楚）。

### 卡片显示「Google 拒绝了这个地区」

```
FAILED_PRECONDITION (code 400): User location is not supported for the API use.
```

这是 Antigravity 自己的问题，不是本工具的。常见原因：

- 代理出口 IP 被 Google 标记（**换一个节点通常立刻恢复**）；
- 代理没真正生效（bridge.doctor 的网络检查能看出来）；
- 账号地区被判定为不支持。

**判断**：Antigravity 客户端里直接对话也报同样错误，就与本工具无关。

### 飞书长连接反复重连

通常是被代理接管了。检查：

1. 是否开了 TUN 模式（TUN 无视 NO_PROXY），需要加 DOMAIN-SUFFIX,feishu.cn,DIRECT；
2. 公司网络是否限制了 WebSocket 出站。

### 能同时用多个飞书群吗

可以。每个 chat_id 有独立的会话映射和串行队列，互不干扰。

### 支持 Windows / Linux 吗

桥接服务本身是纯 Python，理论上跨平台。但 Antigravity 的本地接口
（~/.gemini/antigravity/daemon/hub_*.json 和 agentapi）目前按 macOS 路径写死，
其他平台需要调整 bridge/antigravity_client.py 里的常量。

### 会不会触发 Google 风控

正常使用不会。注意：

- 固定一个出口地区，不要在多个国家之间频繁切换；
- 不要把自动化脚本高频直连 Google（尤其别用国内 IP 直连）；
- 本项目只在**你发消息时**才调用 Antigravity，不会后台轮询模型。

---

## 路线图

- [x] 飞书长连接 + 实时进度卡片
- [x] 多轮上下文
- [x] 自检工具 + 服务托管脚本
- [ ] 钉钉 Stream 模式
- [ ] 企业微信
- [ ] Claude Code / Codex 适配器
- [ ] 目录级权限白名单
- [ ] 语音消息转文字

## 贡献

欢迎提 Issue 和 PR。遇到上面没覆盖的问题，
把 `python3 -m bridge.doctor` 的输出和日志一起贴上来，定位会快很多。

## 许可

MIT

---

**作者**：[X @Dayugegeyaui](https://x.com/Dayugegeyaui) ｜
如果这个项目帮你解决了问题，欢迎在 X 上 @ 我，或者点个 Star
