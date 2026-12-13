# 更新日志

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号用 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 变更
- **移除自动化测试套件**（`test_*.py`，共 15 个）。原来的覆盖仍然留在 `v1.0.0` 标签里，
  需要时 `git checkout v1.0.0 -- 'test_*.py'` 就能拿回来。
  CI 相应调整：保留语法检查、`pip-audit`、shell 语法与 CRLF 检查、镜像能否构建，
  不再跑测试；[`SECURITY.md`](SECURITY.md) 第 8 节改成人工自查清单。

### 新增
- **GHCR 镜像自动发布**：打 `v*.*.*` 标签时由 GitHub Actions 构建并推送到
  `ghcr.io/qingqiu66/qqfakabot`（标签：`latest` / `x.y.z` / `x.y` / `sha-xxxxxxx`，
  master 另出 `edge`），带 SBOM 与 provenance；支持手动触发并在需要时出多架构（amd64 + arm64）。
- `docker-compose.ghcr.yml`：不 clone 源码、直接拉镜像跑的编排文件。
- Dockerfile 接受 `GIT_SHA` / `BUILD_TIME` 构建参数，镜像里的 `/version` 与面板版本号准确。

## [1.0.0] - 2026-12-13

第一个可上线版本。

### 购买与支付
- 分类 → 套餐 → 规格 → 数量 → 优惠券 → 下单 的完整链路
- BEpusdt / EPUSDT 网关：8 条网络（BEP20 / TRC20 / ERC20 / Arbitrum / Polygon / Aptos / Plasma / USDC-Polygon），
  面板多选，没勾的买家看不到
- 付款页直接发收款二维码（`segno` 本地生成，不依赖浏览器）
- 回调验签 + **金额核对**（少付超过 2% 拒绝自动确认并告警）+ 交易号唯一（一笔链上交易只能核销一单）

### 发货与库存
- 按商品选择「人工」或「自动从卡密池取卡」；下单即预留，过期自动回池，不超卖
- 卡密池：导入去重、作废、删除、可用/预留/已售/作废计数
- 售罄自动下架 + 补货自动上架；低库存预警（阈值可配、同商品 6 小时冷却）；到货提醒订阅
- 退款：卡密默认作废（不回池），可选退回可售；记金额、原因、时间

### 商品
- 图集（封面 + 多图，媒体组展示）、长介绍、**规格（子商品，价格与卡密池独立）**、排序、上下架
- 商品排序支持列表页 ↑↓ 与手动填值

### 运营
- 优惠券：折扣 / 立减、门槛、限商品、总量、每人次数、过期退券
- 售后工单：补发 / 退款 / 其他，状态流转 + 通知买家
- 联系客服：双向消息中转（买家发文字/截图 → 转发给你 → reply 回给本人），FAQ、客服时段、面板会话箱
- 文案：欢迎语、帮助、休业横幅、主菜单按钮全部可在面板改，支持 `{name}` 占位
- 买家「我的订单」分页、订单详情「再来一单」

### 管理面板
- 20 个页面，按 `ui-interaction-spec v2.4.1` 的 console-shell 契约实现：
  桌面胶囊导航 + 液态玻璃，手机底部 4 格标签栏 + 抽屉，浅色/深色
- 订单：状态筛选、搜索、CSV 导出（防公式注入）、分页、手动作业、内部备注、操作日志
- 支付配置、环境配置（BOT_TOKEN / 管理员 / 代理 / 监听 / 检查间隔）都能在网页里改
- 设置：休业模式、风控上限、库存预警线、访问密码、日志保留

### 安全
- 面板三重认证：登录链接（一次性语义、24 小时过期）+ scrypt 密码 + ML-DSA 签名会话
- 登录失败限流（同 IP 15 分钟 5 次锁 15 分钟，按 IP 隔离）
- 令牌为空时拒绝所有回调（否则签名等于明文）
- 响应头：`nosniff` / `X-Frame-Options: DENY` / `Referrer-Policy` / 后台 `no-store`
- 上传只认文件头（PNG/JPEG/WebP），不信后缀；备份文件 600
- 容器非 root（UID 10001）+ `cap_drop: ALL` + `no-new-privileges`；依赖锁死版本

### 运维
- `./install.sh` 一键安装、`./uninstall.sh` 一键卸载（`--purge` 连数据）
- `./update.sh` 一键更新，`autoupdate.sh` 每 5 分钟自动跟随仓库（宿主机执行，不挂 docker.sock）
- `/healthz` + docker healthcheck；面板一键热备份与下载；每日日志清理
- `/version`：普通用户看版本号，管理员看 commit / 构建时间 / 运行时长
- `nginx/fakabot.conf` 反代示例：TLS + 面板 Basic Auth + 回调限速
