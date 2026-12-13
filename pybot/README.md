# FakaBot — Telegram eSIM 发卡机器人（Python 版）

对标 `@eSIMfakabot` / `umfaka_core` 的 eSIM 发卡机器人，**Python + aiogram 3.x + SQLite** 实现。

## 当前已完成功能

- `/start` 主菜单、`/shop` 商品目录、`/orders` 我的订单、`/admin` 管理面板、`/help` 帮助
- 国家/地区分类 → 套餐列表 → 套餐详情 → 购买 → 数量调整 → 确认下单（订单落库）
- USDT 支付：BEpusdt / EPUSDT 网关下单、回调验签、到账转 paid、买家+管理员双通知
- **发货方式按商品可选**：人工发货（面板手动发）或自动发货（付款即从卡密池取卡）
- **管理后台手动发货**：填发货内容（激活码/二维码链接/说明）→ 转已发货 → 可选 Telegram 通知买家
- **管理后台改支付配置**：网关地址、对接令牌、交易网络、计价法币/汇率、回调地址、单次有效期，改完即时生效
- **优惠券**（折扣/立减、门槛、商品限定、总量与每人次数、过期退券）
- **到货提醒 + 售罄自动下架 / 补货自动上架**
- **售后工单**（补发 / 退款 / 其他，状态流转 + 通知买家）
- SQLite 建表 + 自动迁移补列（老库不重建）+ 首次运行写入示例套餐
- 订单状态机：pending / paid / delivered / expired / refunded / cancelled；超时自动关闭并释放库存

## 管理后台

`/admin` 链接 token（DB，短随机串）+ 访问密码（scrypt）双因子；会话短 token + ML-DSA 签名存 DB。

| 页面 | 能干什么 |
|---|---|
| 概览 | 用户/商品/订单/收入、今日数据、14 天趋势、**待发货清单（一键去发货）**、库存预警 |
| 商品 | 新增/编辑/上下架/删除、分类管理、**快速补货**、**发货方式（人工 / 自动）**、**售罄自动下架**、**发货模板**、自动商品的**卡密池** |
| 卡密池 | 一行一条导入卡密、去重、可用/已预留/已售/作废计数、清空未售出、删除单条 |
| 优惠券 | 折扣（%）/ 立减（USD）、最低金额、限定商品、总量与每人次数、有效期、停用/删除 |
| 订单 | 状态筛选（带计数）、搜索、CSV 导出、**售后工单待处理数** |
| 售后工单 | 按状态筛选、看原因、改状态、写处理备注（会通知买家） |
| 订单详情 | **手动发货**、**手动确认收款**（线下转账对账）、改状态、内部备注、重发通知、支付流水、该单操作日志、删除 |
| 支付 | 网关地址 / 对接令牌（脱敏展示）/ **交易网络多选（勾选的才出现在 bot 支付键盘）** / 法币+汇率 / 回调地址 / 跳转地址 / 订单有效期 / **连通性测试** |
| 用户 | 搜索、消费统计、订单列表、**封禁/解封** |
| 设置 | 休业模式、**风控（待付单上限）**、访问密码、系统信息、**操作日志（最近 30 条）** |

## 发货方式：人工 / 自动，按商品开关

每个商品独立选择（`products.delivery_mode`），下单时把当时的方式快照进订单，事后改商品不影响老订单。

| | 人工发货（默认） | 自动发货 |
|---|---|---|
| 库存来源 | `products.stock`（减去已预留） | **卡密池**（`inventory_items`，一行一条） |
| 下单 | 预留 `stock`（`reserved += qty`），过期/取消自动还回 | 原子预留 N 条卡密（状态 `reserved`） |
| 付款确认 | 停在「待发货」，等你在面板点发货 | **立刻发卡**：卡密转 `sold`、订单转已发货、买家收到通知 |
| 卡密不足 | — | 订单保持「待发货」+ 记日志 + 提醒你补货，人工补发 |
| 库存显示 | `stock - reserved` | 卡密池 `available` 数（`stock` 列是派生缓存） |

配套的护栏：

- **超卖**：下单在同一个事务里预留，第二个人抢最后一张会被告知「手慢了」；
- **过期**：后台 worker 每 60 秒把超过 `order_expire_minutes` 的待付单关掉、释放预留、通知买家；
- **刷单**：每人最多 3 张待付单 / 每小时 8 张（面板「设置 → 风控」可改）；
- 自动商品不能手动补库存（库存只来自卡密池），面板会把你引到卡密池页面。

## 优惠券

下单页有「🎟 用优惠券」，买家发券码即可；金额在**建单事务里**核销，不会出现"用了券没扣次数"。

| 规则 | 说明 |
|---|---|
| 类型 | 折扣（%）或立减（USD），立减不会把订单减成 0 |
| 门槛 | 最低订单金额，不够会提示 |
| 范围 | 全站 或 指定商品 |
| 次数 | 总可用次数（0 = 不限）+ 每人次数 |
| 有效期 | N 天后失效，面板显示「过期 / 已用完 / 停用」 |
| 退券 | 订单**过期 / 取消 / 退款**自动把券还回去（`used_count` 减 1，删核销记录） |

## 到货提醒 + 售罄自动下架

- 缺货商品的详情页按钮变成「🔔 到货提醒我」，点一下即订阅；
- 商品可开「售罄自动下架，补货自动上架」：自动发货商品卖光最后一张就自动下架，补卡密后自动上架；
- 补货时（导入卡密 / 快速补货）会一次性通知所有订阅者并清空订阅。

## 售后工单

- 买家：我的订单 → 点订单 → 「🛠 申请售后」→ 选类型（补发 / 退款 / 其他）→ 写原因；
- 你：面板「售后工单」页看列表、改状态（待处理 / 处理中 / 已解决 / 已驳回）、写处理备注；
- 每次状态变化都会 Telegram 通知买家；订单页工具栏显示待处理数量。


要点：

- **手动发货**会写 `orders.delivery_content/delivery_by/delivered_at`，首次发货扣库存，重复提交只更新内容不重复扣。
- **支付配置写入数据库**（`admin_settings`），`epusdt` / `handlers` / 回调验签每次调用都重新读取 —— 改完不用重启，`.env` 只作为默认值兜底。
- 令牌留空＝不修改；勾选「清空令牌」＝删掉 DB 值，回落到 `.env` 的 `EPUSDT_AUTH_TOKEN`。
- 「连通性测试」用**已保存的**配置：先探网关可达性，再用 0.01 下一笔「连通性测试」单（网关会留一条测试交易）。
- 所有手动作业写入 `admin_logs`，订单详情页与设置页都能查。

## 退款 / 回调幂等 / 登录限流

**退款**（订单详情页底部「退款」区块）

| 场景 | 默认行为 |
|---|---|
| 自动发货商品、已发过卡密 | 卡密置 `void`（作废，**不回可售池**）——回池等于把同一份货卖两次 |
| 确认卡密无效 / 发错单 | 勾选「该单卡密退回可售池」，卡密 `sold → available` |
| 人工商品、付款未发货 | 只把 `products.reserved` 还回去，不动 `stock` |
| 人工商品、已发货 | 只记退款；勾选退回才会 `stock += qty` |

- 记 `refund_amount / refund_reason / refunded_at`，写 `admin_logs`，券按规则退回（`used_count` 减一）；
- 勾选「Telegram 通知买家」→ 发一条含退款原因和金额的通知；
- 只有「待发货 / 已发货」可退，已退款的单不能再退；
- **只做本系统记账**，钱要你在网关或链上自己退回（这里不调任何退款 API）。

**支付回调幂等**（`POST /epusdt/notify`）

- 网关重试同一条回调：第二次起只补流水，不再戳买家「收款已确认」、也不再戳你「等待发货」；
- 已发货的单收到重复回调用不会被打回 `paid`；
- 迟到的 `status=3`（超时）回调不会把已付款的单改成 `expired`；
- 已退款的单收到迟到支付回调 → 回 `ignored`，状态保持 `refunded`。

**登录限流**（`/admin/login`）

- 同一来源 IP 连续输错 5 次密码 → 锁 15 分钟，返回 `429` + `Retry-After`，期间密码正确也不放行；
- 只信 TCP 对端地址；对端是本机（反代）时才取 `X-Forwarded-For` 第一跳，避免换 header 绕过；
- 锁是按 IP 隔离的，别人打你的面板不会把你锁在门外；登录成功即清零；
- 参数在 `admin_auth.py` 顶部：`LOGIN_MAX_FAILS` / `LOGIN_WINDOW_S` / `LOGIN_LOCK_S`。

## 界面

按 `ui-interaction-spec` v2.4.1 的 console-shell 契约重制（详见 [UI.md](UI.md)）：

- 桌面：顶部横向胶囊导航（可收起）+ 右上工具胶囊 + 液态玻璃主面板；
- 手机：底部 4 格标签栏，第 4 格「更多」开玻璃 Sheet（支付 / 用户 / 分类 / 设置），表格转卡片列表；
- 浅色 / 深色主题可切换（右上角月亮/太阳），偏好存 localStorage；
- 门禁：`python snapshot_ui.py` 渲染快照 → `node <skill>/scripts/check-ui-spec.mjs _ui_snapshot`，当前 0 error / 0 warn。


## 运行

```powershell
cd pybot

# 1. 安装依赖
C:\Users\Lenovo\AppData\Local\Programs\Python\Python312\python.exe -m pip install -r requirements.txt

# 2. 配置
copy .env.example .env
# 编辑 .env，填入 BOT_TOKEN 和 ADMIN_TG_ID

# 3. 启动
C:\Users\Lenovo\AppData\Local\Programs\Python\Python312\python.exe main.py

# 可选：本地 mock 网关（无链上环境）
C:\Users\Lenovo\AppData\Local\Programs\Python\Python312\python.exe mock_epusdt.py
```

## 测试

```powershell
cd pybot
python test_admin.py       # 双因子登录 / 会话
python test_pages.py       # 各页面冒烟
python test_pay_flow.py    # USDT 支付闭环（mock 网关 8080）
python test_admin_ops.py   # 手动发货 / 收款 / 支付配置 / 连通性测试 / 通知 / 回调验签
python test_delivery.py    # 预留防超卖 / 过期释放 / 卡密池自动发货 / 缺货转人工 / 风控上限
python test_shop_ops.py    # 优惠券 / 到货提醒 / 售罄下架 / 售后工单
python test_refund.py      # 退款（卡密作废/回池）/ 回调幂等 / 登录限流
```

## 目录结构

```
pybot/
├── main.py        # 入口（长轮询 + HTTP 回调服务）
├── config.py      # .env 默认配置
├── runtime.py     # 运行时配置（DB admin_settings 优先，.env 兜底）
├── db.py          # SQLite 建表/迁移/种子/仓库 + 管理作业
├── epusdt.py      # BEpusdt 网关（下单 / 验签 / 连通性探针）
├── notify.py      # Telegram 推送（买家通知 / 管理员提醒）
├── http_server.py # 支付回调 + /paid 落地页 + 管理后台挂载
├── admin_web.py   # 管理后台页面与路由（外壳 / 组件拼装）
├── admin_auth.py  # 链接 token / 会话 / 密码 / 登录失败限流
├── keyboards.py   # inline keyboard
├── handlers.py    # 命令 + 回调处理
├── text.py        # 文案与渲染
├── snapshot_ui.py # 渲染页面快照到 _ui_snapshot/（跑 UI 规范门禁用）
├── UI.md          # 界面规范落地说明（外壳 / 组件 / 验收）
└── static/
    ├── tokens.css  # 设计令牌（四级字号 / 单强调色 / 语义色 / 浅深两套）
    ├── liquid.css  # 液态玻璃材质与动效（暗色已改「透镜」）
    ├── rail.css    # 桌面横向胶囊导航
    ├── console.css # 外壳 + 组件库
    ├── liquid.js   # 弹簧 / goo / 挂类
    ├── rail.js     # 胶囊展开收起
    └── console.js  # 主题 / 标签栏 / 更多 Sheet / Toast
```

## 回调数据协议

| 数据 | 含义 |
|---|---|
| `cat:root` / `cat:{id}` | 分类列表 / 分类下商品 |
| `prod:{id}` | 商品详情 |
| `buy:{id}` | 开始下单（数量=1） |
| `qty:{id}:{cur}:{delta}` | 调整数量 |
| `confirm:{id}:{qty}` | 确认下单 |
| `paydo:{order}:{trade_type}` | 选网络发起支付 |
| `pay:check:{order}` / `cancelpay:{order}` | 我已付款 / 取消订单 |
| `orders:list` | 我的订单 |
