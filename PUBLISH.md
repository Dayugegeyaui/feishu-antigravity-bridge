# 发布清单

## 1. 注册 GitHub（需要你本人操作）

自动化浏览器被 GitHub 的 **DataDome 机器人防护**拦截了，注册页直接返回验证页。
GitHub 注册还涉及图形验证码和邮箱验证码，这两步必须人工完成。

### 步骤（约 3 分钟）

1. 打开 <https://github.com/signup>
2. 邮箱填 **6email@gmail.com**，设置密码（建议 16 位以上，存到密码管理器）
3. 用户名建议：**Dayugegeyaui**（和你 X 账号一致，便于互相引流）
4. 完成拼图验证码
5. 去邮箱收 6 位验证码，填入
6. 跳过个性化问卷（直接选 free 计划）

> 用户名一旦确定不能改（改会丢旧链接），建议就用 X 同名。

## 2. 创建仓库

登录后打开 <https://github.com/new>：

| 字段 | 填什么 |
| :--- | :--- |
| Repository name | `feishu-antigravity-bridge` |
| Description | `用飞书远程指挥本机 Antigravity 写代码（长连接 + 实时进度卡片）` |
| Visibility | **Public** |
| Initialize | **什么都不要勾**（README / .gitignore / license 都不要） |

仓库建好后把地址告诉我，或者直接执行下面的命令。

## 3. 推送（一条命令）

```bash
cd ~/Desktop/project/feishu-antigravity-bridge

# 换成你的仓库地址
git remote add origin https://github.com/Dayugegeyaui/feishu-antigravity-bridge.git

git branch -M main
git push -u origin main
```

推送时会要求输入凭据。GitHub 已不支持密码推送，用 **Personal Access Token**：

1. <https://github.com/settings/tokens> → Generate new token (classic)
2. 勾选 `repo` 权限，有效期 90 天
3. 复制 token（只显示一次），推送时当密码粘贴

或者用 SSH（更省事，不用每次输 token）：

```bash
ssh-keygen -t ed25519 -C "6email@gmail.com"    # 一路回车
pbcopy < ~/.ssh/id_ed25519.pub
# 粘贴到 https://github.com/settings/keys → New SSH key

git remote set-url origin git@github.com:Dayugegeyaui/feishu-antigravity-bridge.git
git push -u origin main
```

## 4. 仓库设置（发布后优化）

进入仓库 **Settings**：

- **About** → Description 同上，Website 填你的 X：`https://x.com/Dayugegeyaui`
- **About** → Topics 加：`feishu` `lark` `antigravity` `ai-agent` `remote-control` `mcp`
- **Features** → 勾上 Issues

## 5. 发布 Release（可选但推荐）

```bash
cd ~/Desktop/project/feishu-antigravity-bridge
git tag -a v0.1.0 -m "首个可用版本：飞书长连接 + 实时进度卡片"
git push origin v0.1.0
```

然后在 GitHub 上 **Releases → Draft a new release** → 选 `v0.1.0` → 发布。

## 6. 发 X 引流

推荐文案：

```
做了个东西：用飞书远程指挥本机的 Antigravity 写代码。

· 不需要公网 IP，长连接直接跑在家用 Mac 上
· 飞书走国内直连，Antigravity 照常走代理，互不干扰
· 进度实时刷在飞书卡片上：读文件 / 改代码 / 跑测试 每一步都看得见

踩了两个很隐蔽的坑，都写进 README 了：
1. 飞书的「单聊消息」权限和「群消息」权限是分开的，只开群的那条，单聊永远收不到事件
2. 可用范围为空时，机器人谁都用不了，而且飞书不报错

开源地址：https://github.com/Dayugegeyaui/feishu-antigravity-bridge
```

配图用 `docs/screenshots/card-progress.png` 和 `card-answer.png`。

## 待办

- [ ] 注册 GitHub 账号
- [ ] 创建公开仓库
- [ ] 推送代码
- [ ] 配置 About / Topics
- [ ] 发布 v0.1.0
- [ ] 发 X
