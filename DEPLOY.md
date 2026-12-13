# 环境配置对照：本地开发 vs 生产

> ⚠️ 当前仓库所有默认值均为「本地 Windows 开发环境」配置。
> **生产部署时必须按下表逐项修改 `.env`**，不要直接复用开发环境的 `.env`。

## 配置对照表

| 配置项 | 本地开发（当前值） | 生产环境（要改） |
|---|---|---|
| `BOT_TOKEN` | 测试 bot（@esimfakai） | 生产 bot 的 token |
| `ADMIN_TG_ID` | 本地测试 ID | 真实管理员 Telegram ID |
| `DB_PATH` | `data/fakabot.db`（本地文件） | 持久化路径；量大可换 PostgreSQL |
| （商品图片） | `data/uploads/` | 上传的封面图，跟库同一个 volume，`update.sh` 一并备份 |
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
- `mock_epusdt.py` 仅本地联调用（假装网关），生产不部署、不运行。
- 回调验签密钥（`EPUSDT_AUTH_TOKEN`）与支付相关配置属于敏感信息，不要提交到公开仓库。

---

## 服务器更新流程

代码在 `qingqiu66/qqfakabot`（分支 `master`）。`.env`、`data/` 都在 `.gitignore` 里，
**拉代码不会覆盖你的配置和数据库**。

### 一次性准备（只在第一次做）

```bash
sudo apt install -y git
cd /opt                                   # 换成你想放的目录
git clone https://github.com/qingqiu66/qqfakabot.git
cd qqfakabot
cp .env.production.example .env           # 按 DEPLOY.md 上表逐项改
chmod +x deploy.sh update.sh
./deploy.sh                               # 首次构建并启动
```

私有仓库拉取需要凭据，二选一：

```bash
# A. 用 Personal Access Token（把 <TOKEN> 换成你的）
git remote set-url origin https://<TOKEN>@github.com/qingqiu66/qqfakabot.git
# B. 用部署密钥（Deploy Key，只读，更安全）
ssh-keygen -t ed25519 -C "fakabot-server" -f ~/.ssh/qqfakabot -N ""
# 把 ~/.ssh/qqfakabot.pub 加到仓库 Settings → Deploy keys，然后：
git remote set-url origin git@github.com:qingqiu66/qqfakabot.git
```

### 日常更新（每次改完都这样）

```bash
cd /opt/qqfakabot
./update.sh
```

`update.sh` 做的事：备份 `data/` → `git pull --ff-only` → 写 `.build-info` → `docker compose up -d --build` → 打印状态与日志。
也可以手动三步：

```bash
git pull --ff-only
docker compose up -d --build      # 必须 --build：static 与代码都打进镜像
docker compose logs --tail=50
```

> 只 `docker compose restart` 跑的还是旧镜像，界面与后端都不会变 —— 这是最常见的"更新了没反应"。

### 自动更新（可选，装一次以后不用再登录服务器）

```bash
cd /opt/qqfakabot
chmod +x autoupdate.sh
./autoupdate.sh --once            # 先手动验证一遍
./autoupdate.sh --install-cron    # 装进 crontab，每 5 分钟检查一次
```

装好之后：

- 容器里每 5 分钟查一次 GitHub（`updater.py`），发现新版本推一条 Telegram 给管理员（同一版本只推一次）；
- 面板「设置 → 版本与更新」随时**检查更新**；点**立即更新**只写一个 `data/update.request`，由 `autoupdate.sh` 在 5 分钟内接单：备份 → pull → 重建 → 重启；
- 日志：`autoupdate.log`。

为什么不干脆让容器自己更新：容器要跑 `docker compose` 必须挂 `docker.sock`，等于把宿主机 root 交给容器里的进程。所以容器只查版本、排队，重建在宿主机做。

相关 `.env`（都可选）：`UPDATE_CHECK_MINUTES=5`（填 0 关掉自动检查）、`GITHUB_REPO`、`GITHUB_BRANCH`、`GITHUB_TOKEN`（私有仓库或撞限速时用）。

### 更新后要确认的三件事

1. `docker compose ps` 里 `fakabot` 是 `Up`，日志没有 Traceback；
2. 打开 `http(s)://<你的地址>:8899/admin`，能看到新界面（顶部胶囊 + 玻璃面板）；
3. 数据库自动迁移：老库会补 `delivery_content/delivery_by/delivered_at/paid_at/admin_note` 等列，
   启动日志无报错即可，历史订单不受影响。

### 回滚

```bash
git log --oneline -5              # 找到要回到的提交
git checkout <commit>
docker compose up -d --build
```

数据不受影响（`data/` 是宿主机上的目录）。想连数据一起回到更新前：

```bash
docker compose down
rm -rf data && mv data/backups/update-20261213-161500 data
docker compose up -d --build
```

### 更新不会动你的数据（这一点是硬保证）

| 脚本 | 对 `data/` 的动作 |
|---|---|
| `update.sh` | 停容器 → **复制**一份到 `data/backups/update-<时间>`（保留最近 5 份）→ 拉代码 → 重建 → 起容器 |
| `autoupdate.sh` | 定时调 `update.sh`，同样只备份不删 |
| `install.sh` | 已有 `.env` 沿用；`mkdir -p data` + 改归属（UID 10001），不删 |
| `uninstall.sh` | 默认**保留** `data/` 与 `.env`；只有 `--purge` 删，且二次确认 |

- `docker-compose.yml` 里是 bind mount（`./data:/app/data`），`docker compose down` 不会带走数据；
- 全仓库没有 `down -v`，也没有整体 `rm -rf data`（除 `uninstall.sh --purge`）；
- `data/` 同时在 `.gitignore` 与 `.dockerignore` 里，`git pull` / `docker build` 都碰不到。

更新前后的备份都在 `data/backups/`：`update-*` 是脚本自动建的，其余是面板一键备份。

### 只改配置、不改代码

支付网关 / 令牌 / 交易网络 / 回调地址 / 订单有效期，直接在管理面板「支付」页改，
写入数据库即时生效，**不需要更新服务器、也不用重启**。
面板改过的值优先于 `.env`；勾选「清空令牌」会回落到 `.env` 的 `EPUSDT_AUTH_TOKEN`。

BOT_TOKEN / 管理员 ID / 代理 / 监听地址端口 / 检查间隔在面板「设置 → 环境」改，
其中「保存并重启」会让进程退出、由 `restart: unless-stopped` 拉起来（约 2 秒）。

## 从旧版本升级（非 root 容器）

容器现在以 **UID 10001** 运行。老部署的 `data/` 是 root 建的，升级时要把归属交出去，
否则容器起来后写不了数据库（日志里会看到 `attempt to write a readonly database`）。

```bash
cd /opt/qqfakabot
sudo chown -R 10001:10001 data     # 只做一次
./update.sh                        # 现在的 update.sh 也会自动做这一步
```

容器里没有 root，`data/` 之外的任何东西都不可写 —— 这是刻意的。

## 反向代理（强烈建议）

不要直接把 8899 暴露到公网。仓库带了一份 nginx 示例：`nginx/fakabot.conf`。

```bash
sudo apt install -y nginx apache2-utils
sudo htpasswd -c /etc/nginx/.htpasswd faka          # 面板再加一道 Basic Auth
sudo cp nginx/fakabot.conf /etc/nginx/conf.d/        # 改成自己的域名与证书路径
sudo nginx -t && sudo systemctl reload nginx
```

它做了四件事：TLS + HSTS、`/admin` 套 Basic Auth、`/epusdt/notify` 单独限速（网关不带认证头）、
`client_max_body_size 10m`（nginx 默认 1m，5MB 商品图会被 413）。
**反代必须带 `proxy_set_header X-Forwarded-Proto $scheme;`**，否则会话 cookie 不会加 `Secure`。

## 依赖升级

`requirements.txt` 全是 `==` 锁死版本（当前 `pip-audit` 无已知漏洞）。升级流程：

```bash
# 改 requirements.txt 的版本号 → 重建 → 自检 → 再上生产
docker compose up -d --build
docker compose logs --tail=50            # 没有 Traceback
curl http://127.0.0.1:8899/healthz       # {"ok":true,...}
pip-audit -r requirements.txt
```

升级完用一笔 0.1 USDT 的小额单走一遍「下单 → 付款 → 发货」，比看日志更快发现问题。

