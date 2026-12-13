# 安全说明（生产环境必读）

上线前请把这份清单逐条走一遍。标 **必做** 的项不做，钱和卡密就有直接风险。

## 1. 必做：配好网关令牌

`EPUSDT_AUTH_TOKEN`（面板「支付」页也能填）是回调验签的唯一密钥。

- 令牌为空时，签名 = 参数拼接后的 MD5，**任何人都能伪造「已支付」回调**；
- 所以代码里做了硬性拦截：令牌为空 → 所有回调一律 400，并打一条 `ERROR` 日志；
- 上线后确认网关和本系统填的是同一个值，面板「支付 → 连通性测试」能过。

## 2. 必做：面板只走 HTTPS

会话 cookie 是 `HttpOnly + SameSite=Lax`，并在检测到 HTTPS（`X-Forwarded-Proto: https`）时自动加 `Secure`。
反向代理记得带这个头，否则 cookie 会被降级成明文传输：

```nginx
location / {
    proxy_pass http://127.0.0.1:8899;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Real-IP $remote_addr;
}
```

另外建议在 nginx 上再叠一层限制：面板路径加 Basic Auth 或 IP 白名单。

## 3. 必做：改掉默认密码、确认管理员 ID

- 默认面板密码是 `123456`，登录后第一件事去「设置 → 访问密码」改掉（scrypt 加盐存储）；
- 管理员 ID 在「设置 → 环境」，填成自己的 Telegram 数字 ID；
- 登录链接**同一时间只有一条**，重发即作废旧链接，24 小时自动过期。

## 4. 已经内置的防护

| 面 | 措施 |
|---|---|
| 面板认证 | 链接 token（DB）+ 密码（scrypt N=2^14）+ 会话（ML-DSA 签名存库）；链接一次性语义 |
| 暴力破解 | 同 IP 15 分钟错 5 次锁 15 分钟，锁定期内正确密码也不放行；按 IP 隔离 |
| 越权 | 61 个后台路由全部过 `_require_admin`（有测试逐条抽查） |
| 支付回调 | MD5 验签 + `compare_digest`；**金额核对**（少付 >2% 拒绝自动确认并告警）；同一笔链上交易只能核销一单；重复回调幂等 |
| 上传 | 只认文件头（PNG / JPEG / WebP），不信后缀；5MB 上限；按内容哈希命名；`/uploads/` 不带执行权限 |
| SQL 注入 | 全部参数化；动态拼接只有列名和白名单枚举 |
| XSS | 面板与 bot 输出统一 `esc()`；响应带 `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer` |
| 点击劫持 | `X-Frame-Options: DENY` |
| 缓存泄露 | `/admin/*` 带 `Cache-Control: no-store` |
| CSV 注入 | 导出的单元格若以 `= + - @` 开头会被加 `'` 前缀 |
| 信息泄露 | 公开的 `/healthz` 只回 `{ok, version}`；commit / 运行时长要管理员身份 |
| 资源滥用 | 请求体上限 8MB；客服消息 60 秒 6 条；下单有待付单上限与每小时上限 |
| 容器 | `cap_drop: ALL` + `no-new-privileges`，容器内不需要任何 Linux capability |
| 数据 | 备份文件 `600`，落在 `data/backups/`（`data/` 已在 `.gitignore` 里） |
| 文件权限 | `install.sh` 生成的 `.env` 权限 `600` |

## 5. 反向代理（强烈建议）

仓库里带了一份可直接用的示例：[`nginx/fakabot.conf`](nginx/fakabot.conf)。它会做四件事：

| 做什么 | 为什么 |
|---|---|
| TLS 终止 + HSTS | 面板和回调都走 https，cookie 才会自动加 `Secure` |
| `/admin` 套一层 HTTP Basic | 纵深防御：就算面板密码被猜到，还有一道门 |
| `/epusdt/notify` 单独限速、不挂 Basic | 网关不会带认证头；限速防回调被打爆 |
| `client_max_body_size 10m` | nginx 默认 1m，商品图 5MB 会被 413 |

```bash
sudo apt install -y nginx apache2-utils
sudo htpasswd -c /etc/nginx/.htpasswd faka
sudo cp nginx/fakabot.conf /etc/nginx/conf.d/fakabot.conf   # 改域名与证书路径
sudo nginx -t && sudo systemctl reload nginx
```

**关键**：反代一定要带 `proxy_set_header X-Forwarded-Proto $scheme;`，否则 cookie 不会加 `Secure`。

## 6. 部署要点

- **不要**把 `8899` 直接暴露公网，只让 nginx 反代；
- `docker.sock` **绝对不要**挂进容器（自动更新是宿主机上的 `autoupdate.sh` 做的，就是为了不挂）；
- **容器以非 root（UID 10001）运行**：宿主机上的 `data/` 必须归 10001 所有，`install.sh` 和 `update.sh` 会自动 `chown`；手动部署的话执行一次
  `sudo chown -R 10001:10001 data`，否则容器起不来（写不了数据库）；
- 依赖已锁死版本（`requirements.txt` 全是 `==`），升级流程：改版本 → `docker compose up -d --build` → 看日志与 `/healthz` → `pip-audit` → 再上生产；
- 定期备份：面板「设置 → 数据备份」一键热备，或 `update.sh` 每次更新前自动备份；
- 想看当前版本：bot 里 `/version`（普通用户只看版本号）。

## 7. 已知边界（设计取舍，不是漏洞）

| 项 | 说明 |
|---|---|
| 网关签名是 MD5 | BEpusdt/EPUSDT 协议本身如此，改不了；靠「令牌不出内网 + HTTPS + 金额核对」兜底 |
| 回调没有时间戳/nonce | 重放不会造成二次发货（订单状态幂等 + 交易号唯一），但会多写一条日志 |
| 单实例 | 限流、消息指针在进程内存里；横向扩展要换 Postgres + Redis |
| 代理信任 | 只有对端是本机（反代）时才信 `X-Forwarded-For`，否则用 TCP 对端地址 |
| 上传图片是公开的 | `/uploads/` 无鉴权，这是商品图；别把敏感截图当商品图传 |

## 8. 上线前自查

代码里已经没有自动化测试，所以**这几项必须人工点一遍**（都是"出事就是亏钱"的地方）：

| 项 | 怎么查 | 期望 |
|---|---|---|
| 网关令牌生效 | 面板「支付」页故意填错令牌，点一次「连通性测试」 | 失败；改回正确值后成功 |
| 伪造回调被拒 | `curl -X POST http://<你的地址>/epusdt/notify -d '{"order_id":"x","status":"2"}'` | 返回 `sign error` + 400 |
| 面板要登录 | 无 cookie 访问 `/admin/orders` | 302 回 `/admin/login` |
| 旧登录链接失效 | 发两次 `/admin`，点第一条链接 | 页面提示「链接无效」 |
| 上传过滤 | 把 `a.php` 改名 `a.png` 上传 | 提示「文件内容不是图片」 |
| 响应头 | `curl -I http://<地址>/admin/login` | 有 `X-Content-Type-Options: nosniff` |
| 健康检查不泄露 | `curl http://<地址>/healthz` | 只有 `ok` + `version`，没有 commit |

外加两条命令：

```bash
pip-audit -r requirements.txt              # 依赖漏洞（当前：No known vulnerabilities found）
bash -n install.sh uninstall.sh update.sh autoupdate.sh deploy.sh
```

发现安全问题请**不要**开 public issue。两种方式：

- 首选：仓库 **Security → Report a vulnerability**（GitHub 私有漏洞报告，只有维护者能看到）；
- 或者私信维护者（Telegram / 邮箱见个人主页）。

请带上：版本（`/version` 里的 commit）、复现步骤、影响范围。不要贴真实的 `BOT_TOKEN`、面板密码、网关令牌。
