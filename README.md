# FakaBot

**Telegram eSIM 发卡机器人** —— 买家在 bot 里选套餐、付 USDT、自动或人工发卡；你在网页面板里管商品、卡密、订单、退款、优惠券和客服。

![version](https://img.shields.io/badge/version-1.0.0-blue)
![python](https://img.shields.io/badge/python-3.12-3776AB)
![docker](https://img.shields.io/badge/docker-compose-2496ED)
![license](https://img.shields.io/badge/license-MIT-green)

- 支付：BEpusdt / EPUSDT 网关，8 条链（BEP20 / TRC20 / ERC20 / Arbitrum / Polygon / Aptos / Plasma / USDC-Polygon）
- 发货：按商品选择「人工」或「自动从卡密池取卡」，下单即预留，不会超卖
- 面板：19 个页面，桌面胶囊导航 + 手机底部标签栏，浅色/深色
- 部署：`./install.sh` 一次性装好，`./update.sh` 一键更新，`autoupdate.sh` 每 5 分钟自动跟随仓库

> 上线前请先读 [`SECURITY.md`](SECURITY.md)：有 3 件事不做，钱就有直接风险。

---

## 目录

- [它解决什么](#它解决什么)
- [功能](#功能)
- [工作原理](#工作原理)
- [安装](#安装)
  - [方式零：直接拉镜像（不 clone 源码）](#方式零直接拉镜像不-clone-源码)
  - [方式一：Docker 一键安装（推荐）](#方式一docker-一键安装推荐)
  - [方式二：手动 Docker](#方式二手动-docker)
  - [方式三：本地跑源码（开发）](#方式三本地跑源码开发)
- [第一次使用](#第一次使用)
- [配置](#配置)
- [反向代理与 HTTPS](#反向代理与-https)
- [日常运维](#日常运维)
- [数据安全](#数据安全)
- [上线检查清单](#上线检查清单)
- [开发](#开发)
- [常见问题](#常见问题)
- [文档](#文档)
- [许可证](#许可证)

---

## 它解决什么

自己卖 eSIM，真实的坑不在"能不能下单"，而在这几件事：

- 付款了没人发货，或者两个人抢到最后一张卡；
- 卡密池见底了还在卖，买家付钱拿到空；
- 一笔链上转账被两个订单核销；
- 订单过期了库存还锁着；
- 客户有问题只能加你私人微信。

这些在 FakaBot 里都是**默认行为**，不是需要你记得去开的选项。

## 功能

| 模块 | 能力 |
|---|---|
| **购买链路** | 国家/地区 → 套餐 → 规格 → 数量 → 优惠券 → USDT 支付 → 到货通知；主菜单与全部文案可自定义 |
| **支付** | 网关下单 / 回调验签 / **金额核对** / 交易号唯一；8 条网络**勾选哪条就只显示哪条**；付款页直接给收款二维码 |
| **发货** | 按商品选人工或自动；自动发货从卡密池取卡，下单即预留（防超卖），过期自动回池 |
| **库存** | 卡密池导入 / 作废 / 删除、售罄自动下架 + 补货自动上架、低库存预警、到货提醒订阅 |
| **订单** | 手动确认收款 / 发货 / 改状态 / 备注、**退款（卡密作废或回池可选）**、CSV 导出、分页、买家「再来一单」 |
| **商品** | 图集（封面 + 多图）、长介绍、**规格（7 天 / 15 天 / 30 天各自独立价格与卡密池）**、排序、上下架 |
| **营销** | 优惠券（折扣 / 立减、门槛、限商品、限量、每人次数、过期退券） |
| **售后** | 工单（补发 / 退款 / 其他）状态流转 + 通知买家 |
| **客服** | 双向消息中转：买家发文字/截图 → 转发给你 → 你 reply 就回给本人；FAQ、客服时段、面板会话箱 |
| **运维** | `/healthz` + docker healthcheck、一键热备份与下载、日志保留、自动检查更新、`/version` |

## 工作原理

```
买家 ── Telegram ──►  bot（aiogram 长轮询）
                       │
   下单 ──► 预留库存 ──┼──► USDT 支付 ──► 网关回调 ──► 验签 + 金额核对
                       │                                  │
                       │                       ┌──────────┴──────────┐
                       │                    自动发货                人工发货
                       │                  （卡密池取卡）          （面板填内容）
                       └──────────────► 通知买家 + 通知管理员 ◄──────┘
你的浏览器 ── HTTPS ──► 管理面板（同一个进程，端口 8899）
```

一个 Python 进程同时跑：Telegram 长轮询、支付回调、管理面板、后台任务（订单过期 / 日志清理 / 版本检查）。
数据全在 SQLite（WAL 模式），一个 `data/` 目录搬走就是完整备份。

## 安装

### 环境要求

| 项 | 要求 |
|---|---|
| 系统 | Linux（Debian/Ubuntu 推荐）、macOS；Windows 建议用 WSL |
| Docker | 20.10+ 且带 compose 插件 |
| 资源 | 1 核 1G 起，推荐 1 核 2G |
| 网络 | 服务器要能访问 Telegram（大陆机器配代理）；网关要能回调到你的公网地址 |

### 方式零：直接拉镜像（不 clone 源码）

每个 `v*` 标签会自动构建并推到 GitHub Container Registry：

```bash
mkdir fakabot && cd fakabot
curl -fsSLO https://raw.githubusercontent.com/qingqiu66/qqfakabot/master/docker-compose.ghcr.yml
mv docker-compose.ghcr.yml docker-compose.yml
curl -fsSL https://raw.githubusercontent.com/qingqiu66/qqfakabot/master/.env.production.example -o .env
vim .env                              # 填 BOT_TOKEN / ADMIN_TG_ID / 网关
sudo mkdir -p data && sudo chown -R 10001:10001 data
docker compose up -d
```

| 镜像标签 | 含义 |
|---|---|
| `ghcr.io/qingqiu66/qqfakabot:latest` | 最新正式版 |
| `ghcr.io/qingqiu66/qqfakabot:1.0.0` | 固定版本（生产建议钉住） |
| `ghcr.io/qingqiu66/qqfakabot:1.0` | 小版本线 |
| `ghcr.io/qingqiu66/qqfakabot:edge` | master 最新构建，可能不稳 |
| `ghcr.io/qingqiu66/qqfakabot:sha-xxxxxxx` | 某个提交 |

想换版本不用改文件：`FAKABOT_IMAGE=ghcr.io/qingqiu66/qqfakabot:1.0.0 docker compose up -d`。
默认构建平台是 `linux/amd64`；ARM（树莓派 / ARM VPS）在 Actions 里手动触发时把平台改成 `linux/amd64,linux/arm64`。

### 方式一：Docker 一键安装（推荐）

```bash
git clone https://github.com/qingqiu66/qqfakabot.git
cd qqfakabot
chmod +x install.sh
./install.sh
```

脚本会一条龙做完：

1. 检查 Docker 与 compose 插件；
2. 交互式问你要 `BOT_TOKEN`、`ADMIN_TG_ID`、面板密码、网关地址等，生成 `.env`（权限 600）；
3. 写入构建版本、把 `data/` 归属交给容器用户（容器以非 root UID 10001 运行）；
4. `docker compose up -d --build`；
5. 轮询 `/healthz`，失败会直接打印最后 40 行日志；
6. 问你要不要装「每 5 分钟自动更新」的定时任务；
7. 打印面板地址和下一步。

| 场景 | 命令 |
|---|---|
| 非交互（沿用已有 `.env`） | `./install.sh --yes` |
| 不装自动更新 | `./install.sh --no-cron` |
| 想卸载 | `./uninstall.sh`（保留数据）/ `./uninstall.sh --purge`（连数据一起删） |

### 方式二：手动 Docker

```bash
git clone https://github.com/qingqiu66/qqfakabot.git
cd qqfakabot
cp .env.production.example .env
vim .env                       # 至少填 BOT_TOKEN / ADMIN_TG_ID / ADMIN_PASSWORD
sudo mkdir -p data && sudo chown -R 10001:10001 data
docker compose up -d --build
docker compose logs -f
```

看到 `🤖 FakaBot 已启动（long polling）` 就成了。

### 方式三：本地跑源码（开发）

```bash
python3.12 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.production.example .env
# .env 里把 HTTP_HOST 改成 127.0.0.1、PROXY_URL 按需、PAYMENT_ENABLED=0 先跑通流程
python main.py
```

`PAYMENT_ENABLED=0` 时不会真去网关下单，适合本地调界面和下单流程；
想联调支付就跑 `python mock_epusdt.py`（本地假网关，监听 8080）。

## 第一次使用

### 1. 拿管理面板链接

在 Telegram 给 bot 发 `/admin`：

```
你 → /admin
bot → 🛠️ 管理后台
      专属链接（到 12-14 12:30 前有效）：http://<你的地址>:8899/admin/login?token=...
      ⚠️ 这个链接同一时间只有一条：再发一次 /admin，上面这条立刻失效。
```

打开链接 → 输入面板密码。

- 链接**同一时间只有一条**，重发即作废旧链接，24 小时自动过期；
- 默认密码 `123456` —— **登录后第一件事去「设置 → 访问密码」改掉**；
- 链接失效页会告诉你是过期了还是被新链接取代了。

### 2. 按顺序配一遍

| 顺序 | 去哪 | 做什么 |
|---|---|---|
| 1 | 设置 → 访问密码 | 改掉默认密码 |
| 2 | 环境 | 确认管理员 Telegram ID 是你自己（对外地址会自动识别，不用管） |
| 3 | 支付 | 填网关地址 + 对接令牌，点「连通性测试」 |
| 4 | 商品 | 建商品（可上传封面图、写长介绍）。**装好是彻底空白：没有分类、没有商品、没有卡密**，第一个分类会在你建商品时顺手建好 |
| 5 | 商品 → 卡密池 | 自动发货的商品在这里导入卡密（一行一条，自动去重） |
| 6 | 支付 | 勾选你要收的网络（没勾的买家看不到） |
| 7 | 文案 | 改欢迎语、帮助、客服话术（可选） |
| 8 | 客服 | 配客服时段、FAQ、外部客服链接（可选） |

### 3. 自己下第一单

用另一个 Telegram 账号（或让朋友）走一遍：选套餐 → 下单 → 付款 → 看是否自动发货。
金额可以设成 0.1 USDT 先试。

## 配置

两种改法：`.env`（重启生效，适合首次部署）和**面板**（存数据库，覆盖 `.env`，即时生效）。

| 变量 | 面板里在哪改 | 生效 |
|---|---|---|
| `BOT_TOKEN` | 设置 → 环境 | 需重启（面板有「保存并重启」） |
| `ADMIN_TG_ID` | 设置 → 环境 | 立即 |
| `ADMIN_PASSWORD` | 设置 → 访问密码 | 立即 |
| `ADMIN_BASE_URL` | 自动识别，不用管 | 想钉死再在「设置 → 环境 → 对外地址」填 |
| `EPUSDT_URL` / `EPUSDT_AUTH_TOKEN` | 支付 | 立即 |
| `NOTIFY_URL` | 支付 | 立即 |
| `HTTP_HOST` / `HTTP_PORT` | 设置 → 环境 | 需重启（端口还要同步改 docker 映射） |
| `PROXY_URL` | 设置 → 环境 | 需重启 |
| `UPDATE_CHECK_MINUTES` | 设置 → 环境 | 下一轮 |
| `DB_PATH` | — | 只能改 `.env` 后重启 |

> **对外地址自动识别，不用配**：启动时探一次公网 IP；你用什么地址打开过面板，就记住那个地址
> （换域名也自动跟上）。只有识别错了才需要去「设置 → 环境 → 对外地址」手动钉死。

「保存并重启」= 进程退出，由 compose 的 `restart: unless-stopped` 拉起来（约 2 秒）。
直接 `python main.py` 跑的话需要你自己再拉一次。

完整生产清单见 [`DEPLOY.md`](DEPLOY.md)。

## 反向代理与 HTTPS

**不要把 8899 直接暴露公网。** 仓库带了现成的 nginx 配置：[`nginx/fakabot.conf`](nginx/fakabot.conf)。

```bash
sudo apt install -y nginx apache2-utils
sudo htpasswd -c /etc/nginx/.htpasswd faka          # 面板再加一道 Basic Auth
sudo cp nginx/fakabot.conf /etc/nginx/conf.d/       # 改域名与证书路径
sudo nginx -t && sudo systemctl reload nginx
```

它做了四件事：

| 位置 | 配置 |
|---|---|
| `/admin` | HTTP Basic Auth + 限速 120r/m（面板密码之外再一道门） |
| `/epusdt/notify` | 单独限速 60r/m，**不挂 Basic**（网关不会带认证头） |
| `/healthz` | 只允许 127.0.0.1 |
| `/static` `/uploads` | 公开 + 7 天长缓存 |

另外还有 TLS 1.2/1.3 + HSTS、`client_max_body_size 10m`（nginx 默认 1m，5MB 商品图会被 413）、
`X-Forwarded-Proto` 转发（**会话 cookie 靠它决定加不加 `Secure`**）。

## 日常运维

```bash
docker compose ps                    # 状态，healthy 才算正常
docker compose logs -f --tail=100    # 看日志
./update.sh                          # 拉代码 → 备份 → 重建 → 重启
./autoupdate.sh --install-cron       # 装定时任务，之后每 5 分钟自动跟随仓库
```

| 需求 | 做法 |
|---|---|
| 健康检查 | `curl http://127.0.0.1:8899/healthz` → `{"ok":true,"version":"1.0.0"}`；容器 unhealthy 时 docker 会标出来 |
| 备份 | 面板「设置 → 数据备份」一键热备（不停容器、不锁库）+ 下载；按份数自动滚动，权限 600 |
| 恢复 | 停容器 → 用备份文件覆盖 `data/fakabot.db` → 起容器 |
| 日志 | 管理日志按天数自动清理（默认 90 天，面板可改） |
| 版本 | bot 里 `/version`；面板「设置 → 版本与更新」看当前/远端版本、手动检查、排队更新 |
| 改配置 | 面板「设置 → 环境」/「支付」，不用登服务器 |

**升级提示**：容器以非 root（UID 10001）运行，老部署升级时先 `sudo chown -R 10001:10001 data`（`update.sh` 现在也会做）。

## 数据安全

**业务数据只有一处：`data/` 目录。** 数据库、上传的商品图、备份都在里面。

| 脚本 | 对 `data/` 做什么 |
|---|---|
| `update.sh` | **只备份，不删除**：停容器 → 复制一份到 `data/backups/update-<时间>`（保留最近 5 份）→ 拉代码 → 重建镜像 → 起容器 |
| `autoupdate.sh` | 只是定时调 `update.sh`，同样不删 |
| `install.sh` | 已有 `.env` 就沿用；`mkdir -p data` + 改归属，**不删任何东西** |
| `uninstall.sh` | 默认**保留** `data/` 和 `.env`；只有 `--purge` 才删，而且要二次确认 |

几个硬性保证：

- `docker-compose.yml` 里 `data` 是 **bind mount**（`./data:/app/data`），不是匿名卷 —— `docker compose down` 不会带走数据；
- 全部脚本里没有 `down -v`，没有 `rm -rf data`（`uninstall.sh --purge` 除外）；
- `data/` 在 `.gitignore` 和 `.dockerignore` 里，`git pull` 和 `docker build` 都碰不到它。

回滚到更新前的状态：

```bash
docker compose down
rm -rf data && mv data/backups/update-20261213-161500 data   # 换成你要回的那份
git checkout <旧 commit> && docker compose up -d --build
```

手动备份/恢复走面板「设置 → 数据备份」，比 `cp` 更安全（热备、不锁库）。

## 上线检查清单

- [ ] `EPUSDT_AUTH_TOKEN` 已配好，且和网关侧一致（为空时所有回调会被拒绝）
- [ ] 面板走 HTTPS，反代带了 `X-Forwarded-Proto`
- [ ] 默认密码已改，管理员 ID 是自己
- [ ] `NOTIFY_URL` 是公网地址，网关能访问到（面板「支付 → 连通性测试」能过）
- [ ] `/admin` 给的链接能打开（识别错了就去「设置 → 环境 → 对外地址」手动填）
- [ ] `docker compose ps` 显示 `Up (healthy)`
- [ ] 收单网络勾选正确（没勾的买家看不到）
- [ ] 自动发货商品的卡密池不为空，低库存预警线设好
- [ ] 备份跑过一次，确认能下载
- [ ] 用一个真实小额订单跑通「下单 → 付款 → 发货 → 通知」

## 开发

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.production.example .env      # PAYMENT_ENABLED=0 时不接网关，先跑通流程
python main.py
```

本地联调支付：另开一个终端跑 `python mock_epusdt.py`（本地假网关，监听 8080），
`.env` 里 `EPUSDT_URL=http://127.0.0.1:8080`、`EPUSDT_AUTH_TOKEN=123234` 即可走完整链路。

改完代码至少过一遍：

```bash
python -m compileall -q .                 # 语法
python snapshot_ui.py                     # 界面快照能生成（19 个页面）
bash -n *.sh                              # shell 语法
pip-audit -r requirements.txt             # 依赖漏洞
docker build -t fakabot:dev .             # 镜像能构建
```

界面改动要过规范门禁（`ui-interaction-spec` v2.4.1）：

```bash
python snapshot_ui.py                                             # 渲染 19 个页面到 _ui_snapshot/
node <ui-interaction-spec>/scripts/check-ui-spec.mjs _ui_snapshot  # 26 个文件，0 error / 0 warn
```

依赖是锁死版本的，升级时：改 `requirements.txt` → `docker compose up -d --build` → 跑测试 → `pip-audit -r requirements.txt`。

### 目录结构

```
├── main.py            # 入口：长轮询 + HTTP 服务 + 后台任务
├── handlers.py        # 买家侧所有交互（命令 / 回调 / 文本分派）
├── admin_web.py       # 管理面板（19 个页面）
├── db.py              # 建表 / 迁移 / 数据层
├── runtime.py         # 运行时配置（面板改的存库，覆盖 .env）
├── epusdt.py          # 网关对接（下单 / 验签 / 探针）
├── admin_auth.py      # 登录链接 / 会话 / 密码 / 失败限流
├── media.py payqr.py  # 图片上传、收款二维码
├── version.py updater.py  service.py  # 版本、更新检查、重启
├── workers.py         # 订单过期 / 每日维护
├── static/            # 设计系统（tokens / liquid / rail / console）
├── nginx/             # 反向代理示例
├── SECURITY.md MANUAL.md DEPLOY.md UI.md
└── install.sh uninstall.sh update.sh autoupdate.sh
```

## 常见问题

**面板打不开 / 502**
`docker compose ps` 看容器在不在；`docker compose logs --tail=50` 看有没有 Traceback；
nginx 示例里 `/admin` 挂了 Basic Auth，浏览器会先弹框 —— 那是正常的。

**面板能打开，但链接提示「链接无效」**
链接一次性语义：再发一次 `/admin`，旧链接立刻作废；超过 24 小时也会失效。

**付了钱但订单还是待支付**
1. 网关能不能访问到 `NOTIFY_URL`（公网、HTTPS、不是 localhost）；
2. 网关的 `AUTH_TOKEN` 和面板「支付」页里的是否一致（不一致 → 回调验签失败，日志里有 `回调验签失败`）；
3. 回调回来但金额对不上 → 日志有 `回调金额异常`，管理员会收到告警，需要去链上核对后手工确认。

**容器起不来，日志里是 `attempt to write a readonly database`**
非 root 容器的权限问题：`sudo chown -R 10001:10001 data` 后 `docker compose up -d --build`。

**时间差 8 小时**
容器时区固定为 `Asia/Shanghai`（Dockerfile 里装了 tzdata）。
想换时区：在 `.env` 里加 `TZ=你的时区`，`docker compose up -d` 重启。

**商品图上传报错**
只收真图片（看文件头，不看后缀），jpg / png / webp，单张 ≤5MB；
走 nginx 时反代要允许 `client_max_body_size 10m`。

**自动更新没生效**
`crontab -l | grep autoupdate` 看定时任务在不在；仓库根目录的 `autoupdate.log` 看日志；
没装的跑 `./autoupdate.sh --install-cron`。

## 文档

| 文档 | 内容 |
|---|---|
| [`SECURITY.md`](SECURITY.md) | **上线前必读**：安全清单、已内置防护、已知边界 |
| [`DEPLOY.md`](DEPLOY.md) | 生产配置、更新流程、回滚、从旧版本升级 |
| [`MANUAL.md`](MANUAL.md) | 每个功能的实现细节、字段、行为约定 |
| [`UI.md`](UI.md) | 界面规范的落地说明与验收数据 |
| [`CHANGELOG.md`](CHANGELOG.md) | 版本变更记录 |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | 怎么参与开发、提 PR 的规矩 |
| [`nginx/fakabot.conf`](nginx/fakabot.conf) | 反向代理示例 |

## 参与

- 想改代码：先看 [`CONTRIBUTING.md`](CONTRIBUTING.md)，按里面的自检清单过一遍再提 PR；
- 遇到 bug：开 issue 时带上 `/version` 的 commit 和日志（记得先删 token）；
- 安全问题：走 GitHub 私有漏洞报告，别开 public issue；
- 想要新功能：先说清场景（一天多少单、卡在哪），比说"加个 XX"有用得多。

## 已知边界

- **单实例**：限流、消息指针在进程内存里；横向扩展要先换 Postgres + Redis。
- **支付只接了 USDT 网关**：没有支付宝/微信（需要商户资质）。
- **没有余额钱包**：不做充值、不做分销返利。
- **界面是中文**：没有 i18n。

## 许可证

[MIT](LICENSE) —— 随便用、随便改、可以商用，保留版权声明即可。

想换成更强的约束（比如不允许别人拿去做闭源 SaaS），把 `LICENSE` 换成
[AGPL-3.0](https://www.gnu.org/licenses/agpl-3.0.txt) 并改掉本节的链接就行，代码不用动。
