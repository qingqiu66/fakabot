# 参与开发

谢谢愿意帮忙。这个项目是「一个人的小店」形态，所以流程尽量轻。

## 先跑起来

```bash
git clone https://github.com/qingqiu66/qqfakabot.git
cd qqfakabot
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.production.example .env
# 至少填 BOT_TOKEN 和 ADMIN_TG_ID；只想看界面可以把 PAYMENT_ENABLED 留 0
python main.py
```

不需要真的 bot token 也能把界面跑起来 —— `PAYMENT_ENABLED=0` 时不接网关，
随便点几下就能看完 19 个页面。

## 提 PR 前

1. **自检**：`python -m compileall -q .`、`bash -n *.sh`、`docker build -t fakabot:dev .` 都要过；
2. **改了界面**：`python snapshot_ui.py` 生成快照，用 `ui-interaction-spec` 的门禁脚本过一遍（0 error / 0 warn）；
3. **动了依赖**：改 `requirements.txt` 时保持 `==` 锁版本，并跑 `pip-audit -r requirements.txt`；
4. **动了 shell**：**必须是 LF 换行**（CRLF 在 Linux 上会 `syntax error`）；
5. **动了业务逻辑**（下单 / 回款 / 发货 / 库存）：在真实环境用 0.1 USDT 的小额单跑一遍完整链路，
   并在 PR 里写清"怎么验的" —— 这几条链路出错是直接亏钱。

## 代码风格

- Python 3.12，不引入新依赖前先开 issue 讨论；
- 数据层全走 `db.py`，SQL 一律参数化（动态拼接只能拼列名和白名单枚举）；
- 面板 HTML 一律 `esc()` 输出，bot 消息一律 `t.esc()`；
- 注释写"为什么"，不写"是什么"；
- 提交信息用中文，一行说清做了什么。

## 报 bug

请带上：版本（bot 里 `/version`）、复现步骤、`docker compose logs --tail=100` 的相关片段、
以及你改过哪些配置（**不要贴 BOT_TOKEN / 面板密码 / 网关令牌**）。

安全问题不要开 public issue，见 [SECURITY.md](SECURITY.md)。

## 想加什么

欢迎先开 issue 说场景，再动手。明确不在范围内的：支付宝/微信（需要商户资质）、
余额钱包、分销返利、多语言 —— 这些不是技术问题，是产品选择。
