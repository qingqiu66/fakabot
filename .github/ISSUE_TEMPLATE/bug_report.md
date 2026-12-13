---
name: Bug 报告
about: 装不上、跑不起来、行为不对
title: "[bug] "
labels: bug
---

**版本**
bot 里发 `/version`（管理员能看到 commit），或 `git rev-parse --short HEAD`：

**部署方式**
- [ ] `./install.sh` 装的
- [ ] 手动 `docker compose`
- [ ] 直接 `python main.py`
- [ ] 其他

**期望发生什么 / 实际发生什么**

**复现步骤**
1.
2.
3.

**日志**
`docker compose logs --tail=100` 里相关的片段（**先删掉 BOT_TOKEN、面板密码、网关令牌**）：

```
粘贴在这里
```

**环境**
- 系统 / 版本：
- Python（如果是源码跑）：
- 有没有挂反向代理：

**改过哪些配置**
面板里改过的项、或 `.env` 里非默认的项（不要贴值，说什么改过就行）。
