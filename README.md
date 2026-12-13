# FakaBot · Telegram eSIM 发卡机器人

用 Telegram 卖 eSIM 流量套餐的一整套东西：买家在 bot 里选套餐、付 USDT、收款后自动或人工发卡；
你在网页面板里管商品、卡密池、订单、退款、优惠券、客服。

**Python 3.12 · aiogram 3 · aiohttp · SQLite（WAL）· Docker**
当前版本 `1.0.0` · 14 套测试 / 170+ 断言 · 界面规范门禁 0 error 0 warn

---

## 它解决什么

自己做 eSIM 生意，真实的坑不在"能不能下单"，而在这些地方：

- 付款了却没人发货，或者两个人抢到最后一张卡；
- 卡密池见底了还在卖，买家付钱拿到空；
- 一笔链上转账被两个订单核销；
- 订单过期了库存还锁着；
- 客户有问题只能加你私人微信。

FakaBot 把这几件事都做成了默认行为，不是可选项。

## 功能一览

| 模块 | 能力 |
|---|---|
| **购买链路** | 分类 → 套餐 → 规格 → 数量 → 优惠券 → USDT 支付 → 到货通知；主菜单可自定义 |
| **支付** | BEpusdt / EPUSDT 网关，8 条网络（BEP20 / TRC20 / ERC20 / Arbitrum / Polygon / Aptos / Plasma / USDC-Polygon）**勾选哪条就只显示哪条**；付款页直接给收款二维码 |
| **发货** | 按商品选「人工」或「自动」；自动发货从卡密池取卡，下单即预留（防超卖），过期自动回池 |
| **库存** | 卡密池导入/作废/删除、售罄自动下架 + 补货自动上架、低库存预警、到货提醒订阅 |
| **订单** | 手动作业（确认收款 / 发货 / 改状态 / 备注）、**退款（卡密作废或回池可选）**、CSV 导出、分页、买家「再来一单」 |
| **营销** | 优惠券（折扣 / 立减、门槛、限商品、限量、每人次数、过期退券） |
| **售后** | 工单（补发 / 退款 / 其他）状态流转 + 通知买家 |
| **客服** | 双向消息中转：买家发文字/截图 → 转发给你 → 你 reply 就回给本人；还有 FAQ、客服时段、面板会话箱 |
| **内容** | 商品图集（封面 + 多图）、长介绍、规格（7 天 / 15 天 / 30 天各自独立价格与卡密池）、排序、**所有对外文案可在面板改** |
| **运维** | `/healthz` + docker healthcheck、一键热备份与下载、日志保留、**5 分钟自动检查更新**、`/version` |

## 界面

管理面板按 `ui-interaction-spec v2.4.1` 的 console-shell 契约做的：桌面是横向胶囊导航 + 液态玻璃面板，
手机是底部 4 格标签栏 + 玻璃抽屉；浅色/深色可切；表格在窄屏自动转卡片。

不联网也能看全套界面——本地渲染 20 个页面成静态快照：

```bash
cd qqfakabot
python snapshot_ui.py          # 输出到 _ui_snapshot/，直接双击 html 就能看
```

## 快速开始（Docker，约 5 分钟）

```bash
git clone https://github.com/qingqiu66/qqfakabot.git
cd qqfakabot
./install.sh            # 一问一答填完就装上：生成 .env → 构建 → 启动 → 健康检查
```

`install.sh` 会依次：查 Docker 与 compose → 交互式问 `BOT_TOKEN` / `ADMIN_TG_ID` / 网关参数并生成 `.env`（权限 600）
→ 写构建版本 → `docker compose up -d --build` → 等 `/healthz` 通过 → 问你要不要装「每 5 分钟自动更新」的定时任务
→ 打印面板地址和下一步。

| 场景 | 命令 |
|---|---|
| 非交互（沿用已有 `.env`） | `./install.sh --yes` |
| 不装自动更新 | `./install.sh --no-cron` |
| 老文档里的入口 | `./deploy.sh`（等同于 `./install.sh`） |
| **卸载**（保留数据） | `./uninstall.sh` |
| **卸载 + 删数据** | `./uninstall.sh --purge` |

不想装 Docker 就手动来：`cp .env.production.example .env` → 改配置 → `docker compose up -d --build`。

然后在 Telegram 给 bot 发 `/start`，找它要管理面板链接：

```
你 → /admin
bot → 🛠️ 管理后台
      专属链接（到 12-14 12:30 前有效）：http://<你的地址>:8899/admin/login?token=...
```

打开链接输入面板密码。**默认 `123456`，登录后第一件事是在「设置 → 访问密码」里改掉。**
链接同一时间只有一条：再发一次 `/admin`，上一条立刻作废；24 小时后也会自动失效。

> 面板和支付回调共用 8899 端口：`/admin` 是面板，`/epusdt/notify` 是网关回调，`/healthz` 是健康检查。

## 配置

全部走 `.env`，但**几乎都能在面板里改**（面板改的值覆盖 `.env`，即时生效）：

| 变量 | 面板里在哪改 | 生效 |
|---|---|---|
| `BOT_TOKEN` | 环境 | 改完需重启 |
| `ADMIN_TG_ID` | 环境 | 立即 |
| `ADMIN_PASSWORD` | 设置 → 访问密码 | 立即 |
| `EPUSDT_URL` / `EPUSDT_AUTH_TOKEN` | 支付 | 立即 |
| `NOTIFY_URL` | 支付 | 立即 |
| `HTTP_HOST` / `HTTP_PORT` | 环境 | 改完需重启（端口还要同步改 docker 映射） |
| `PROXY_URL` | 环境 | 改完需重启 |
| `UPDATE_CHECK_MINUTES` | 环境 | 下一轮 |
| `DB_PATH` | — | 只能改 `.env` |

「环境」页有 **保存并重启**：保存后进程退出，靠 docker 的 `restart: unless-stopped` 拉起来（约 2 秒）。

完整生产清单见 [`DEPLOY.md`](DEPLOY.md)。

## 发货链路（这是核心）

```
下单 ──► 预留库存（自动商品锁卡密条目 / 人工商品加 reserved）
          │
   ┌──────┴───────┐
   │              │
 已付款         超时未付 ──► 转 expired，库存/优惠券自动还回去
   │
   ├─ 自动发货：从池里取预留的卡密 → 标记 sold → 推给买家
   │            池空了 → 停在「已付款」+ 立刻提醒你补货
   │
   └─ 人工发货：面板填内容 → 转已发货 → 通知买家
```

- **下单即预留**，所以不会超卖；
- **超时自动释放**，所以库存不会被僵尸订单占死；
- **退款默认把卡密作废（void）、不回池**——已经发给买家的码再卖一次是事故；
- **同一笔链上交易只能核销一个订单**，数据库唯一索引 + 应用层双保险。

## 运维

| 需求 | 做法 |
|---|---|
| 看健不健康 | `GET /healthz` → `{"ok":true,"version":"1.0.0",...}`，容器挂了 docker 会标 unhealthy |
| 备份 | 面板「设置 → 数据备份」一键热备份（不停容器、不锁库）+ 下载；按份数自动滚动 |
| 日志 | 管理日志按天数自动清理（默认 90 天） |
| 更新 | 面板「版本与更新」能看到当前/远端版本、手动检查；宿主机跑 `./autoupdate.sh --install-cron` 后每 5 分钟自动拉代码重建 |
| 版本 | bot 里发 `/version`（普通用户只看版本号，管理员多看到 commit / 构建时间 / 运行时长） |

更新细节与回滚：[`DEPLOY.md`](DEPLOY.md)。

## 测试

全部是可直接运行的脚本，不联网、不需要真 bot：

```bash
cd qqfakabot
python test_delivery.py     # 预留防超卖 / 过期释放 / 卡密池 / 缺货转人工 / 风控
python test_refund.py       # 退款 / 回调幂等 / 登录限流
python test_media_qr.py     # 图片上传 / 二维码 / 交易号唯一 / 库存预警
python test_text.py         # 文案自定义
python test_support.py      # 客服双向转发 / FAQ / 限流
python test_update.py       # 版本检查 / 更新排队（假 GitHub 接口）
python test_ops.py          # 健康检查 / 备份 / 日志清理 / 分页 / 再来一单
python test_variants.py     # 规格子商品 / 图集 / 排序
python test_shop_ops.py     # 优惠券 / 到货提醒 / 售罄下架 / 工单
python test_admin_ops.py    # 面板作业 / 支付配置 / 回调验签
python test_env.py          # 环境页（token / 管理员 / 代理 / 监听 / 重启）+ 安装脚本
python test_admin.py test_pages.py test_pay_flow.py
```

界面改动还要过规范门禁：

```bash
python snapshot_ui.py
node <ui-interaction-spec>/scripts/check-ui-spec.mjs _ui_snapshot
```

## 目录结构

```
├── main.py         # 入口：长轮询 + HTTP 服务
├── handlers.py     # 买家侧所有交互
├── admin_web.py    # 管理面板（19 个页面）
├── db.py           # 建表 / 迁移 / 数据层
├── runtime.py      # 运行时配置（面板改的存库，即时生效）
├── updater.py      # 版本检查 + 更新请求
├── static/         # 设计系统（tokens / liquid / rail / console）
├── test_*.py       # 15 套测试
├── MANUAL.md       # 实现细节手册
├── SECURITY.md     # 上线安全清单
├── DEPLOY.md       # 生产部署与更新
├── nginx/          # 反向代理示例（TLS + Basic Auth + 限速）
├── docker-compose.yml / Dockerfile / requirements.txt
└── install.sh / uninstall.sh / update.sh / autoupdate.sh
```

代码全部在仓库根目录，clone 下来就能 `python main.py`，或者 `./install.sh` 一键装成容器。

更细的模块说明见 [`MANUAL.md`](MANUAL.md)。

## 安全

上线前请过一遍 [`SECURITY.md`](SECURITY.md)。三条最关键的：

1. **配好 `EPUSDT_AUTH_TOKEN`** —— 为空时签名等于明文，任何人都能伪造「已支付」；代码会硬性拒掉所有回调，但别指望它替你兜底；
2. **面板走 HTTPS** —— 会话 cookie 在检测到 `X-Forwarded-Proto: https` 时才加 `Secure`，反代记得带这个头；
3. **改掉默认密码** `123456`，并把「环境」页的管理员 ID 填成自己的。

已内置：链接+密码+ML-DSA 会话三重认证、登录失败限流、回调验签与**金额核对**、交易号唯一、
上传只认文件头、全参数化 SQL、XSS 转义、`nosniff`/`X-Frame-Options`/`no-store` 响应头、
CSV 公式注入转义、公开 `/healthz` 不泄露 commit、备份文件 600、
容器**非 root（UID 10001）+ `cap_drop: ALL`**、依赖锁死版本（`pip-audit` 无已知漏洞）。

反向代理照 [`nginx/fakabot.conf`](nginx/fakabot.conf) 配就行：TLS + 面板 Basic Auth + 回调限速 + 上传体积。

## 已知边界

- **单实例**：SQLite + 进程内状态（限流、消息指针）。要横向扩展得先换 Postgres 和 Redis。
- **支付只接了 USDT 网关**：没有支付宝/微信（需要商户资质）。
- **没有余额钱包**：不做充值、不做分销返利。
- **没有多语言**：界面与文案是中文。

## 文档

| 文档 | 内容 |
|---|---|
| [`SECURITY.md`](SECURITY.md) | **上线前必读**：安全清单、已内置防护、已知边界 |
| [`MANUAL.md`](MANUAL.md) | 每个功能的实现细节、字段、行为约定 |
| [`DEPLOY.md`](DEPLOY.md) | 生产配置、更新流程、自动更新、回滚 |
| [`UI.md`](UI.md) | 界面规范的落地说明与验收数据 |
| [`nginx/fakabot.conf`](nginx/fakabot.conf) | 反向代理示例：TLS + 面板 Basic Auth + 回调限速 |

## 许可证

仓库暂未附带开源许可证。公开前请先选定（MIT / AGPL-3.0 / 商业授权）并添加 `LICENSE` 文件。
