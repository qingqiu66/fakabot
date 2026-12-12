# 环境配置对照：本地开发 vs 生产

> ⚠️ 当前仓库所有默认值均为「本地 Windows 开发环境」配置。
> **生产部署时必须按下表逐项修改 `.env`**，不要直接复用开发环境的 `.env`。

## 配置对照表

| 配置项 | 本地开发（当前值） | 生产环境（要改） |
|---|---|---|
| `BOT_TOKEN` | 测试 bot（@esimfakai） | 生产 bot 的 token |
| `ADMIN_TG_ID` | 本地测试 ID | 真实管理员 Telegram ID |
| `DB_PATH` | `data/fakabot.db`（本地文件） | 持久化路径；量大可换 PostgreSQL |
| `EPUSDT_URL` | `http://127.0.0.1:8080`（mock 网关） | 真实 Bepusdt 网关地址（公网/IP） |
| `EPUSDT_AUTH_TOKEN` | `123234`（mock 默认） | 真实 Bepusdt 的 `AUTH_TOKEN` |
| `HTTP_HOST` | `127.0.0.1` | `0.0.0.0`（对外监听） |
| `HTTP_PORT` | `8899` | 按需（对外端口） |
| `NOTIFY_URL` | 留空（自动 localhost） | 公网回调 `https://你的域名/epusdt/notify` |
| `CNY_PER_USD` | `7.2`（固定） | 真实汇率或接动态汇率 |
| `PROXY_URL` | `http://127.0.0.1:7890`（Clash） | **留空**（海外 VPS 直连 Telegram） |

## 生产部署改动清单（逐条）

1. **换 bot**：`BOT_TOKEN` 换成生产机器人（用 @BotFather 新建）。
2. **关代理**：`PROXY_URL=`（清空）——海外服务器直连 Telegram，不需要代理。
3. **换网关**：`EPUSDT_URL` 从本地 mock 换成真实 Bepusdt 容器地址。
4. **换密钥**：`EPUSDT_AUTH_TOKEN` 换成真实网关的 `AUTH_TOKEN`。
5. **公网回调**：`NOTIFY_URL` 换成 `https://域名/epusdt/notify`，且 `HTTP_HOST=0.0.0.0`。
6. **汇率**：`CNY_PER_USD` 换成真实汇率（或后续接交易所动态汇率）。
7. **数据库**：`DB_PATH` 指向持久化磁盘路径；高并发再考虑迁移 PostgreSQL。

## 生产环境注意

- 服务器选海外（香港/新加坡），直连 Telegram + Bepusdt 无需代理。
- `mock_epusdt.py` / `test_pay_flow.py` 仅本地测试用，生产不部署、不运行。
- 回调验签密钥（`EPUSDT_AUTH_TOKEN`）与支付相关配置属于敏感信息，不要提交到公开仓库。
