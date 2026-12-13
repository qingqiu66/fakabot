FROM python:3.12-slim

# 别写 .pyc；日志即时输出；容器里统一用上海时区（订单/客服时间才不会差 8 小时）
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# tzdata：python:slim 默认没有，缺了 TZ 就白设
RUN apt-get update \
 && apt-get install -y --no-install-recommends tzdata \
 && rm -rf /var/lib/apt/lists/*

# 非 root 运行：容器里只需要「读代码 + 写 /app/data」
# UID 固定 10001，宿主机上的 data/ 要一并 chown（install.sh / update.sh 会做）
RUN groupadd -g 10001 app \
 && useradd -u 10001 -g app -M -s /usr/sbin/nologin app \
 && mkdir -p /app/data \
 && chown -R app:app /app

COPY --chown=app:app . .

USER app

EXPOSE 8899

CMD ["python", "main.py"]
