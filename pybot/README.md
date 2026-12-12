# FakaBot — Telegram eSIM 发卡机器人（Python 版）

对标 `@eSIMfakabot` / `umfaka_core` 的 eSIM 发卡机器人，**Python + aiogram 3.x + SQLite** 实现。

## 当前已完成功能

- `/start` 主菜单、`/shop` 商品目录、`/orders` 我的订单、`/admin` 管理面板、`/help` 帮助
- 国家/地区分类 → 套餐列表 → 套餐详情 → 购买 → 数量调整 → 确认下单（订单落库）
- SQLite 建表 + 首次运行自动写入 10 个示例套餐
- 订单状态机（pending / paid / delivered / expired / refunded / cancelled）已预留

> 支付（USDT / Stars / 易支付）与自动发货为下一步开发，当前下单只落库不扣库存。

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
```

## 目录结构

```
pybot/
├── main.py        # 入口（长轮询）
├── config.py      # 配置（.env 加载）
├── db.py          # SQLite 建表/种子/仓库
├── keyboards.py   # inline keyboard
├── handlers.py    # 命令 + 回调处理
└── text.py        # 文案与渲染
```

## 回调数据协议

| 数据 | 含义 |
|---|---|
| `cat:root` / `cat:{id}` | 分类列表 / 分类下商品 |
| `prod:{id}` | 商品详情 |
| `buy:{id}` | 开始下单（数量=1） |
| `qty:{id}:{cur}:{delta}` | 调整数量 |
| `confirm:{id}:{qty}` | 确认下单 |
| `orders:list` | 我的订单 |
