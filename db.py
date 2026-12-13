"""SQLite 数据层：建表、种子数据、订单/商品仓库。"""
import json
import logging
import sqlite3
import time
from pathlib import Path

from config import DB_PATH

_conn: sqlite3.Connection | None = None

# update_* 里表示「这个字段没传，别动它」的哨兵（None 可能是合法值，比如清空 parent_id）
UNSET = object()

# 发货方式：manual = 人工发货（默认），auto = 从卡密池自动发货
DELIVERY_MANUAL = "manual"
DELIVERY_AUTO = "auto"


def get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode = WAL")
        _conn.execute("PRAGMA foreign_keys = ON")
        _conn.execute("PRAGMA busy_timeout = 5000")
        init_schema()
        seed()
    return _conn


def init_schema() -> None:
    db = get_conn()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            tg_id       INTEGER UNIQUE NOT NULL,
            username    TEXT,
            first_name  TEXT,
            lang        TEXT NOT NULL DEFAULT 'zh',
            created_at  INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS categories (
            id    INTEGER PRIMARY KEY AUTOINCREMENT,
            name  TEXT NOT NULL,
            sort  INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS products (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            category_id INTEGER NOT NULL REFERENCES categories(id),
            name        TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            flow_gb     REAL,
            days        INTEGER NOT NULL,
            price       REAL NOT NULL,
            currency    TEXT NOT NULL DEFAULT 'USD',
            stock       INTEGER NOT NULL DEFAULT 0,
            active      INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS orders (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            order_no     TEXT UNIQUE NOT NULL,
            user_id      INTEGER NOT NULL REFERENCES users(id),
            product_id   INTEGER NOT NULL REFERENCES products(id),
            product_name TEXT NOT NULL,
            qty          INTEGER NOT NULL,
            amount       REAL NOT NULL,
            currency     TEXT NOT NULL DEFAULT 'USD',
            status       TEXT NOT NULL DEFAULT 'pending',
            created_at   INTEGER NOT NULL,
            updated_at   INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS payments (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id      INTEGER NOT NULL REFERENCES orders(id),
            provider      TEXT NOT NULL DEFAULT 'epusdt',
            trade_id      TEXT,
            address       TEXT,
            amount_cny    REAL,
            amount_usdt   REAL,
            actual_amount REAL,
            block_tx      TEXT,
            status        TEXT NOT NULL DEFAULT 'created',
            created_at    INTEGER NOT NULL,
            updated_at    INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS admin_links (
            token      TEXT PRIMARY KEY,
            tg_id      INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS admin_sessions (
            token      TEXT PRIMARY KEY,
            tg_id      INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            signature  TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS admin_settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS admin_logs (
            id     INTEGER PRIMARY KEY AUTOINCREMENT,
            ts     INTEGER NOT NULL,
            actor  TEXT NOT NULL DEFAULT 'admin',
            action TEXT NOT NULL,
            target TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS inventory_items (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id  INTEGER NOT NULL REFERENCES products(id),
            payload     TEXT NOT NULL,
            status      TEXT NOT NULL DEFAULT 'available',   -- available | reserved | sold | void
            order_id    INTEGER,
            created_at  INTEGER NOT NULL,
            reserved_at INTEGER,
            sold_at     INTEGER
        );

        CREATE TABLE IF NOT EXISTS coupons (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            code        TEXT UNIQUE NOT NULL,
            kind        TEXT NOT NULL DEFAULT 'percent',      -- percent | amount
            value       REAL NOT NULL,
            min_amount  REAL NOT NULL DEFAULT 0,
            product_id  INTEGER,                              -- NULL = 全站
            max_uses    INTEGER NOT NULL DEFAULT 0,           -- 0 = 不限
            used_count  INTEGER NOT NULL DEFAULT 0,
            per_user    INTEGER NOT NULL DEFAULT 1,
            starts_at   INTEGER,
            ends_at     INTEGER,
            active      INTEGER NOT NULL DEFAULT 1,
            created_at  INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS coupon_redemptions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            coupon_id  INTEGER NOT NULL REFERENCES coupons(id),
            user_id    INTEGER NOT NULL,
            order_id   INTEGER NOT NULL UNIQUE,
            amount     REAL NOT NULL,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS stock_watchers (
            product_id INTEGER NOT NULL REFERENCES products(id),
            tg_id      INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            PRIMARY KEY (product_id, tg_id)
        );

        CREATE TABLE IF NOT EXISTS tickets (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id   INTEGER NOT NULL REFERENCES orders(id),
            user_id    INTEGER NOT NULL,
            kind       TEXT NOT NULL DEFAULT 'redeliver',     -- redeliver | refund | other
            reason     TEXT NOT NULL DEFAULT '',
            status     TEXT NOT NULL DEFAULT 'open',          -- open | processing | resolved | rejected
            admin_note TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS support_messages (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            tg_id        INTEGER NOT NULL,
            direction    TEXT NOT NULL DEFAULT 'in',          -- in = 买家发来 / out = 客服回复
            body         TEXT NOT NULL DEFAULT '',
            kind         TEXT NOT NULL DEFAULT 'text',        -- text | photo | other
            admin_msg_id INTEGER,                             -- 转给管理员那条消息的 id（reply 映射用）
            by           TEXT NOT NULL DEFAULT '',
            read_at      INTEGER,
            created_at   INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_products_cat ON products(category_id, active);
        CREATE INDEX IF NOT EXISTS idx_logs_ts ON admin_logs(ts DESC);
        CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_inv_pool ON inventory_items(product_id, status, id);
        CREATE INDEX IF NOT EXISTS idx_inv_order ON inventory_items(order_id);
        CREATE INDEX IF NOT EXISTS idx_coupon_code ON coupons(code);
        CREATE INDEX IF NOT EXISTS idx_redemptions ON coupon_redemptions(coupon_id, user_id);
        CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_support_user ON support_messages(user_id, id DESC);
        CREATE INDEX IF NOT EXISTS idx_support_msg ON support_messages(admin_msg_id);
        """
    )
    _migrate_columns(db)
    ensure_payment_tx_unique(db)


def ensure_payment_tx_unique(db: sqlite3.Connection | None = None) -> bool:
    """给 payments.block_tx 建唯一索引：同一笔链上交易只能核销一个订单。

    老库里可能已经有重复（历史上人工确认时抄错 / 同一 tx 贴了两单），
    这种情况下不建索引、只记日志，避免升级直接把库搞挂。
    """
    db = db or get_conn()
    dup = db.execute(
        "SELECT block_tx, COUNT(*) AS c, GROUP_CONCAT(order_id) AS ids FROM payments"
        " WHERE block_tx IS NOT NULL AND block_tx != '' GROUP BY block_tx HAVING c > 1"
    ).fetchall()
    if dup:
        detail = "；".join(f"{r['block_tx'][:12]}… → 订单 {r['ids']}" for r in dup[:5])
        logging.warning("block_tx 存在 %d 组重复，跳过唯一索引：%s", len(dup), detail)
        set_setting("payment_tx_dup_alert", detail)
        return False
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_pay_tx ON payments(block_tx)"
        " WHERE block_tx IS NOT NULL AND block_tx != ''"
    )
    db.commit()
    delete_setting("payment_tx_dup_alert")
    return True


def payment_tx_owner(block_tx: str, exclude_order_id: int | None = None) -> int | None:
    """这笔链上交易已经被哪个订单用掉了（排除自己），没被用过返回 None。"""
    tx = str(block_tx or "").strip()
    if not tx:
        return None
    row = get_conn().execute(
        "SELECT order_id FROM payments WHERE block_tx = ? AND order_id != ? LIMIT 1",
        (tx, exclude_order_id if exclude_order_id is not None else -1),
    ).fetchone()
    return row["order_id"] if row else None


# 后加的列：老库用 ALTER TABLE 补，不重建、不丢数据
_EXTRA_COLUMNS: dict[str, dict[str, str]] = {
    "orders": {
        "delivery_content": "TEXT NOT NULL DEFAULT ''",
        "delivery_by": "TEXT NOT NULL DEFAULT ''",
        "delivered_at": "INTEGER",
        "paid_at": "INTEGER",
        "admin_note": "TEXT NOT NULL DEFAULT ''",
        "delivery_mode": "TEXT NOT NULL DEFAULT 'manual'",   # 下单时的发货方式快照
        "coupon_code": "TEXT NOT NULL DEFAULT ''",
        "discount": "REAL NOT NULL DEFAULT 0",
        "refund_reason": "TEXT NOT NULL DEFAULT ''",         # 退款原因（管理员填）
        "refunded_at": "INTEGER",                            # 退款时间（ms）
        "refund_amount": "REAL",                             # 实退金额
    },
    "products": {
        "delivery_template": "TEXT NOT NULL DEFAULT ''",
        "delivery_mode": "TEXT NOT NULL DEFAULT 'manual'",   # manual | auto（卡密池）
        "reserved": "INTEGER NOT NULL DEFAULT 0",            # 人工商品已预留的库存
        "auto_off_soldout": "INTEGER NOT NULL DEFAULT 0",    # 售罄自动下架 + 到货自动上架
        "image_url": "TEXT NOT NULL DEFAULT ''",             # 封面图（外链或 /uploads/xxx）
        "full_description": "TEXT NOT NULL DEFAULT ''",      # 长介绍，bot 里「详情」按钮展开
        "low_stock_alerted_at": "INTEGER",                   # 上次低库存告警时间（防刷屏）
        "parent_id": "INTEGER",                              # 规格：指向主商品；主商品为 NULL
        "spec_name": "TEXT NOT NULL DEFAULT ''",             # 规格名，如「7 天」
        "sort": "INTEGER NOT NULL DEFAULT 0",                # 列表排序，小的在前
        "images": "TEXT NOT NULL DEFAULT '[]'",              # 图集（JSON 数组），第一张当封面
    },
    "users": {
        "banned": "INTEGER NOT NULL DEFAULT 0",
    },
}


def _migrate_columns(db: sqlite3.Connection) -> None:
    for table, columns in _EXTRA_COLUMNS.items():
        have = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
        if not have:  # 表还没建出来（理论上不会发生）
            continue
        for name, decl in columns.items():
            if name not in have:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
    db.commit()


def seed() -> None:
    db = get_conn()
    count = db.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"]
    if count > 0:
        return

    categories = [
        ("🇯🇵 日本", 1),
        ("🇰🇷 韩国", 2),
        ("🇸🇬 新加坡", 3),
        ("🇺🇸 美国", 4),
        ("🇪🇺 欧洲", 5),
        ("🧪 测试", 99),
    ]
    cat_ids = []
    for name, sort in categories:
        cur = db.execute("INSERT INTO categories (name, sort) VALUES (?, ?)", (name, sort))
        cat_ids.append(cur.lastrowid)

    products = [
        (cat_ids[0], "日本 5GB / 5天", "SoftBank 网络，含数据漫游", 5, 5, 4.5, 100),
        (cat_ids[0], "日本 10GB / 10天", "KDDI 网络，4G/5G 高速", 10, 10, 8.0, 80),
        (cat_ids[0], "日本 无限流量 / 15天", "无限流量，前 3GB 高速后限速", None, 15, 12.0, 50),
        (cat_ids[1], "韩国 3GB / 5天", "KT 网络，即插即用", 3, 5, 3.5, 120),
        (cat_ids[1], "韩国 10GB / 15天", "SKT 网络，高速稳定", 10, 15, 7.5, 90),
        (cat_ids[2], "新加坡 5GB / 7天", "Singtel 网络，覆盖全岛", 5, 7, 4.0, 60),
        (cat_ids[3], "美国 10GB / 15天", "T-Mobile 网络，全国覆盖", 10, 15, 6.0, 100),
        (cat_ids[3], "美国 无限流量 / 30天", "无限流量，前 5GB 高速", None, 30, 15.0, 40),
        (cat_ids[4], "欧洲 10GB / 30天", "覆盖 30+ 国家，漫游无忧", 10, 30, 9.0, 70),
        (cat_ids[4], "欧洲 20GB / 30天", "覆盖 30+ 国家，多国通用", 20, 30, 15.0, 40),
        (cat_ids[5], "测试商品 0.01 USDT", "仅用于测试支付流程，不发货", 1, 1, 0.01, 9999),
    ]
    for cat_id, name, desc, flow, days, price, stock in products:
        db.execute(
            "INSERT INTO products (category_id, name, description, flow_gb, days, price, currency, stock, active) "
            "VALUES (?, ?, ?, ?, ?, ?, 'USD', ?, 1)",
            (cat_id, name, desc, flow, days, price, stock),
        )
    db.commit()


# ---------- 查询 ----------

def list_categories():
    return get_conn().execute(
        "SELECT id, name, sort FROM categories ORDER BY sort, id"
    ).fetchall()


def get_category(category_id: int):
    return get_conn().execute(
        "SELECT id, name, sort FROM categories WHERE id = ?", (category_id,)
    ).fetchone()


def list_products(category_id: int, include_specs: bool = False):
    """分类下的商品；默认只列"主商品"，规格（子商品）由 list_specs 单独取。"""
    sql = "SELECT * FROM products WHERE category_id = ? AND active = 1"
    if not include_specs:
        sql += " AND parent_id IS NULL"
    sql += " ORDER BY sort, price, id"
    return get_conn().execute(sql, (category_id,)).fetchall()


def list_specs(parent_id: int, include_inactive: bool = False):
    """某个商品的规格（子商品），按排序 + 价格。"""
    sql = "SELECT * FROM products WHERE parent_id = ?"
    if not include_inactive:
        sql += " AND active = 1"
    sql += " ORDER BY sort, price, id"
    return get_conn().execute(sql, (int(parent_id),)).fetchall()


def specs_map(parent_ids=None):
    """主商品 id → 规格列表，一次查完，避免列表页 N+1。"""
    conn = get_conn()
    ids = list(parent_ids) if parent_ids is not None else [r["id"] for r in conn.execute(
        "SELECT id FROM products WHERE parent_id IS NULL"
    ).fetchall()]
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    rows = conn.execute(
        f"SELECT * FROM products WHERE parent_id IN ({marks}) AND active = 1"
        " ORDER BY sort, price, id",
        ids,
    ).fetchall()
    out: dict[int, list] = {}
    for r in rows:
        out.setdefault(r["parent_id"], []).append(r)
    return out


def get_product(product_id: int):
    return get_conn().execute(
        "SELECT * FROM products WHERE id = ?", (product_id,)
    ).fetchone()


def upsert_user(tg_id: int, username: str | None, first_name: str | None):
    db = get_conn()
    now = int(time.time() * 1000)
    db.execute(
        "INSERT INTO users (tg_id, username, first_name, lang, created_at) VALUES (?, ?, ?, 'zh', ?) "
        "ON CONFLICT(tg_id) DO UPDATE SET username = excluded.username, first_name = excluded.first_name",
        (tg_id, username, first_name, now),
    )
    db.commit()
    return db.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,)).fetchone()


def create_order(user_id: int, product_id: int, product_name: str, qty: int, amount: float, currency: str):
    db = get_conn()
    now = int(time.time() * 1000)
    order_no = f"FKA{now}{__import__('random').randint(100, 999)}"
    cur = db.execute(
        "INSERT INTO orders (order_no, user_id, product_id, product_name, qty, amount, currency, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
        (order_no, user_id, product_id, product_name, qty, amount, currency, now, now),
    )
    db.commit()
    return db.execute("SELECT * FROM orders WHERE id = ?", (cur.lastrowid,)).fetchone()


def list_orders_by_user(user_id: int, limit: int = 10, offset: int = 0):
    return get_conn().execute(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
        (user_id, max(1, int(limit)), max(0, int(offset))),
    ).fetchall()


def count_orders_by_user(user_id: int) -> int:
    row = get_conn().execute(
        "SELECT COUNT(*) AS c FROM orders WHERE user_id = ?", (int(user_id),)
    ).fetchone()
    return row["c"] if row else 0


def count_stats():
    db = get_conn()
    users = db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    orders = db.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
    products = db.execute("SELECT COUNT(*) AS c FROM products WHERE active = 1").fetchone()["c"]
    revenue = db.execute(
        "SELECT COALESCE(SUM(amount), 0) AS s FROM orders WHERE status IN ('paid','delivered')"
    ).fetchone()["s"]
    return {"users": users, "orders": orders, "products": products, "revenue": revenue}


def get_order(order_id: int):
    return get_conn().execute(
        "SELECT * FROM orders WHERE id = ?", (order_id,)
    ).fetchone()


def get_order_by_no(order_no: str):
    return get_conn().execute(
        "SELECT * FROM orders WHERE order_no = ?", (order_no,)
    ).fetchone()


def get_user(user_id: int):
    return get_conn().execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)
    ).fetchone()


def get_user_by_order(order_id: int):
    return get_conn().execute(
        "SELECT u.* FROM users u JOIN orders o ON o.user_id = u.id WHERE o.id = ?",
        (order_id,),
    ).fetchone()


def create_payment(order_id: int, provider: str, trade_id, address, amount_cny, amount_usdt):
    db = get_conn()
    now = int(time.time() * 1000)
    cur = db.execute(
        "INSERT INTO payments (order_id, provider, trade_id, address, amount_cny, amount_usdt, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'created', ?, ?)",
        (order_id, provider, trade_id, address, amount_cny, amount_usdt, now, now),
    )
    db.commit()
    return cur.lastrowid


def get_payment_by_order(order_id: int):
    return get_conn().execute(
        "SELECT * FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1",
        (order_id,),
    ).fetchone()


def mark_payment_paid(order_id: int, actual_amount, block_tx: str):
    db = get_conn()
    db.execute(
        "UPDATE payments SET status = 'paid', actual_amount = ?, block_tx = ?, updated_at = ? "
        "WHERE order_id = ? AND status = 'created'",
        (actual_amount, block_tx, int(time.time() * 1000), order_id),
    )
    db.commit()


def update_order_status(order_id: int, status: str):
    """改状态（顺带补 paid_at / delivered_at 时间戳，只补不覆盖）。"""
    db = get_conn()
    now = int(time.time() * 1000)
    row = db.execute(
        "SELECT paid_at, delivered_at FROM orders WHERE id = ?", (order_id,)
    ).fetchone()
    pairs: list[tuple[str, object]] = [("status", status), ("updated_at", now)]
    if row is not None:
        if status == "paid" and row["paid_at"] is None:
            pairs.append(("paid_at", now))
        if status == "delivered" and row["delivered_at"] is None:
            pairs.append(("delivered_at", now))
    sql = "UPDATE orders SET " + ", ".join(f"{k} = ?" for k, _ in pairs) + " WHERE id = ?"
    db.execute(sql, [v for _, v in pairs] + [order_id])
    db.commit()


def list_orders_all(limit: int = 30):
    return get_conn().execute(
        "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()


def list_all_products():
    return get_conn().execute(
        "SELECT * FROM products ORDER BY category_id, parent_id IS NOT NULL, sort, price"
    ).fetchall()


def list_users(limit: int = 30):
    return get_conn().execute(
        "SELECT * FROM users ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()


def create_admin_link(token: str, tg_id: int, expires_at: int) -> int:
    """写入登录链接。

    同一个管理员**只保留一条有效链接**：发新的就把旧的删掉（旧的立刻失效），
    顺手清掉所有已过期的。返回被作废的旧链接条数。
    """
    db = get_conn()
    now = int(time.time())
    db.execute("DELETE FROM admin_links WHERE expires_at < ?", (now,))
    cur = db.execute("DELETE FROM admin_links WHERE tg_id = ?", (int(tg_id),))
    killed = cur.rowcount
    db.execute(
        "INSERT OR REPLACE INTO admin_links (token, tg_id, expires_at, created_at) "
        "VALUES (?, ?, ?, ?)",
        (token, tg_id, expires_at, int(time.time() * 1000)),
    )
    db.commit()
    return killed


def count_admin_links(tg_id: int | None = None) -> int:
    db = get_conn()
    if tg_id is None:
        row = db.execute("SELECT COUNT(*) AS c FROM admin_links").fetchone()
    else:
        row = db.execute(
            "SELECT COUNT(*) AS c FROM admin_links WHERE tg_id = ?", (int(tg_id),)
        ).fetchone()
    return row["c"] if row else 0


def get_admin_link(token: str):
    return get_conn().execute(
        "SELECT * FROM admin_links WHERE token = ?", (token,)
    ).fetchone()


def delete_expired_admin_links():
    db = get_conn()
    db.execute("DELETE FROM admin_links WHERE expires_at < ?", (int(time.time()),))
    db.commit()


def create_admin_session(token: str, tg_id: int, expires_at: int, signature: str):
    db = get_conn()
    db.execute(
        "INSERT OR REPLACE INTO admin_sessions (token, tg_id, expires_at, signature, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (token, tg_id, expires_at, signature, int(time.time() * 1000)),
    )
    db.commit()


def get_admin_session(token: str):
    return get_conn().execute(
        "SELECT * FROM admin_sessions WHERE token = ?", (token,)
    ).fetchone()


def delete_expired_admin_sessions():
    db = get_conn()
    db.execute(
        "DELETE FROM admin_sessions WHERE expires_at < ?", (int(time.time()),)
    )
    db.commit()


def update_product(product_id: int, price=None, stock=None, name=None,
                   description=None, active=None, category_id=None,
                   flow_gb=None, days=None, delivery_template=None,
                   delivery_mode=None, auto_off_soldout=None,
                   image_url=None, full_description=None,
                   parent_id=UNSET, spec_name=None, sort=None, images=None):
    """局部更新商品字段（只更新传入的字段）。"""
    db = get_conn()
    fields, params = [], []
    for key, val in (
        ("price", price), ("stock", stock), ("name", name),
        ("description", description), ("active", active),
        ("category_id", category_id), ("flow_gb", flow_gb), ("days", days),
        ("delivery_template", delivery_template),
        ("delivery_mode", None if delivery_mode is None else (DELIVERY_AUTO if delivery_mode == DELIVERY_AUTO else DELIVERY_MANUAL)),
        ("auto_off_soldout", auto_off_soldout),
        ("image_url", image_url),
        ("full_description", full_description),
        ("spec_name", spec_name),
        ("sort", sort),
        ("images", images),
    ):
        if val is not None:
            fields.append(f"{key} = ?")
            params.append(val)
    if parent_id is not UNSET:          # 允许把规格重新挂到别的商品，或清空成主商品
        fields.append("parent_id = ?")
        params.append(parent_id)
    if not fields:
        return
    params.append(product_id)
    db.execute(f"UPDATE products SET {', '.join(fields)} WHERE id = ?", params)
    db.commit()


def create_product(category_id, name, description, flow_gb, days, price, stock, active=1,
                   delivery_mode=DELIVERY_MANUAL, image_url="", full_description="",
                   parent_id=None, spec_name="", sort=0, images="[]"):
    db = get_conn()
    mode = DELIVERY_AUTO if delivery_mode == DELIVERY_AUTO else DELIVERY_MANUAL
    cur = db.execute(
        "INSERT INTO products (category_id, name, description, flow_gb, days, price, currency, stock,"
        " active, delivery_mode, image_url, full_description, parent_id, spec_name, sort, images)"
        " VALUES (?, ?, ?, ?, ?, ?, 'USD', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (category_id, name, description, flow_gb, days, price, stock, active, mode,
         image_url or "", full_description or "", parent_id, spec_name or "",
         int(sort or 0), images or "[]"),
    )
    db.commit()
    return cur.lastrowid


def product_images(product) -> list[str]:
    """商品图集（第一张当封面）。坏数据当空列表，不炸。"""
    if product is None:
        return []
    try:
        keys = product.keys()
    except AttributeError:
        return []
    raw = product["images"] if "images" in keys else "[]"
    try:
        data = json.loads(raw or "[]")
    except (ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    return [str(u).strip() for u in data if str(u).strip()]


def set_product_images(product_id: int, urls: list[str]) -> list[str]:
    clean = [str(u).strip() for u in (urls or []) if str(u).strip()][:12]
    db = get_conn()
    db.execute(
        "UPDATE products SET images = ? WHERE id = ?",
        (json.dumps(clean, ensure_ascii=False), product_id),
    )
    db.commit()
    return clean


def move_product(product_id: int, direction: str) -> bool:
    """在同类目（或同一主商品下）里上移/下移一位。"""
    db = get_conn()
    p = get_product(product_id)
    if not p:
        return False
    siblings = db.execute(
        "SELECT id, sort FROM products WHERE parent_id IS ? AND category_id = ?"
        " ORDER BY sort, price, id",
        (p["parent_id"], p["category_id"]),
    ).fetchall()
    ids = [r["id"] for r in siblings]
    if product_id not in ids:
        return False
    idx = ids.index(product_id)
    swap = idx - 1 if direction == "up" else idx + 1
    if swap < 0 or swap >= len(ids):
        return False
    # 整组重排，避免 sort 相同导致"点一下没动静"
    ordered = list(ids)
    ordered[idx], ordered[swap] = ordered[swap], ordered[idx]
    for i, pid in enumerate(ordered):
        db.execute("UPDATE products SET sort = ? WHERE id = ?", (i * 10, pid))
    db.commit()
    return True


def delete_product(product_id: int):
    db = get_conn()
    db.execute("DELETE FROM products WHERE id = ?", (product_id,))
    db.commit()


def create_category(name: str, sort: int = 0):
    db = get_conn()
    cur = db.execute("INSERT INTO categories (name, sort) VALUES (?, ?)", (name, sort))
    db.commit()
    return cur.lastrowid


def delete_category(category_id: int):
    db = get_conn()
    db.execute("DELETE FROM categories WHERE id = ?", (category_id,))
    db.commit()


def _order_filter(status=None, q=None) -> tuple[str, list]:
    sql = " WHERE 1=1"
    params: list = []
    if status:
        sql += " AND status = ?"
        params.append(status)
    if q:
        sql += " AND (order_no LIKE ? OR product_name LIKE ?)"
        params.append(f"%{q}%")
        params.append(f"%{q}%")
    return sql, params


def search_orders(status=None, q=None, limit=100, offset: int = 0):
    db = get_conn()
    where, params = _order_filter(status, q)
    sql = "SELECT * FROM orders" + where + " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    return db.execute(sql, params + [max(1, int(limit)), max(0, int(offset))]).fetchall()


def count_orders(status=None, q=None) -> int:
    """分页用：同样的筛选条件下一共多少单。"""
    where, params = _order_filter(status, q)
    row = get_conn().execute("SELECT COUNT(*) AS c FROM orders" + where, params).fetchone()
    return row["c"] if row else 0


def search_users(q=None, limit=100):
    db = get_conn()
    if q:
        return db.execute(
            "SELECT * FROM users WHERE username LIKE ? OR first_name LIKE ? "
            "OR CAST(tg_id AS TEXT) LIKE ? ORDER BY created_at DESC LIMIT ?",
            (f"%{q}%", f"%{q}%", f"%{q}%", limit),
        ).fetchall()
    return db.execute(
        "SELECT * FROM users ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()


def get_order_detail(order_id: int):
    return get_conn().execute(
        "SELECT o.*, p.address, p.actual_amount, p.block_tx, p.status AS pay_status "
        "FROM orders o LEFT JOIN payments p ON p.order_id = o.id "
        "WHERE o.id = ? ORDER BY p.id DESC LIMIT 1",
        (order_id,),
    ).fetchone()


def get_setting(key: str):
    row = get_conn().execute(
        "SELECT value FROM admin_settings WHERE key = ?", (key,)
    ).fetchone()
    return row["value"] if row else None


def set_setting(key: str, value: str):
    db = get_conn()
    db.execute(
        "INSERT OR REPLACE INTO admin_settings (key, value) VALUES (?, ?)",
        (key, value),
    )
    db.commit()


def today_stats():
    """今日已付订单数 / 收入 / 待发货数。"""
    from datetime import date, datetime, time

    today = date.today()
    start = int(datetime.combine(today, time.min).timestamp() * 1000)
    db = get_conn()
    row = db.execute(
        "SELECT COUNT(*) AS c, COALESCE(SUM(amount),0) AS s FROM orders "
        "WHERE status IN ('paid','delivered') AND created_at >= ?",
        (start,),
    ).fetchone()
    pending = db.execute(
        "SELECT COUNT(*) AS c FROM orders WHERE status = 'paid'"
    ).fetchone()["c"]
    return {"orders": row["c"], "revenue": row["s"], "pending": pending}


def daily_stats(days: int = 14):
    """近 N 天（含今天）每日已付订单数/收入。"""
    from datetime import date, datetime, time, timedelta

    today = date.today()
    db = get_conn()
    out = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        start = int(datetime.combine(d, time.min).timestamp() * 1000)
        end = start + 86400 * 1000
        r = db.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(amount),0) AS s FROM orders "
            "WHERE status IN ('paid','delivered') AND created_at >= ? AND created_at < ?",
            (start, end),
        ).fetchone()
        out.append({"date": d.isoformat(), "orders": r["c"], "revenue": r["s"]})
    return out


def get_user_detail(user_id: int):
    return get_conn().execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)
    ).fetchone()


def list_user_orders(user_id: int, limit: int = 50):
    return get_conn().execute(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()


def user_stats(user_id: int):
    return get_conn().execute(
        "SELECT COUNT(*) AS c, COALESCE(SUM(amount),0) AS s FROM orders "
        "WHERE user_id = ? AND status IN ('paid','delivered')",
        (user_id,),
    ).fetchone()


# ---------- 管理面板：手动作业 ----------

def delete_setting(key: str) -> None:
    db = get_conn()
    db.execute("DELETE FROM admin_settings WHERE key = ?", (key,))
    db.commit()


def log_action(action: str, target: str = "", detail: str = "", actor: str = "admin") -> None:
    """写一条管理操作日志（面板上的「操作日志」读它）。"""
    db = get_conn()
    db.execute(
        "INSERT INTO admin_logs (ts, actor, action, target, detail) VALUES (?, ?, ?, ?, ?)",
        (int(time.time() * 1000), str(actor), str(action), str(target)[:120], str(detail)[:1000]),
    )
    db.commit()


def recent_logs(limit: int = 30):
    return get_conn().execute(
        "SELECT * FROM admin_logs ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()


def logs_for_target(target: str, limit: int = 20):
    return get_conn().execute(
        "SELECT * FROM admin_logs WHERE target = ? ORDER BY id DESC LIMIT ?",
        (str(target), limit),
    ).fetchall()


def status_counts() -> dict:
    rows = get_conn().execute(
        "SELECT status, COUNT(*) AS c FROM orders GROUP BY status"
    ).fetchall()
    return {r["status"]: r["c"] for r in rows}


def list_orders_by_status(status: str, limit: int = 50):
    return get_conn().execute(
        "SELECT * FROM orders WHERE status = ? ORDER BY created_at ASC LIMIT ?",
        (status, limit),
    ).fetchall()


def order_payments(order_id: int):
    return get_conn().execute(
        "SELECT * FROM payments WHERE order_id = ? ORDER BY id DESC", (order_id,)
    ).fetchall()


def mark_order_paid(
    order_id: int,
    actual_amount=None,
    block_tx: str = "",
    by: str = "admin",
    provider: str = "manual",
):
    """手动确认收款：补/改付款流水 + 订单转 paid。不发货。

    已退款的单不再回滚成 paid（迟到回调 / 误点），返回 None。
    """
    db = get_conn()
    order = get_order(order_id)
    if not order:
        return None
    if order["status"] == "refunded":
        log_action("order.paid_ignored", f"#{order_id}", f"{by} 确认收款被忽略：订单已退款", by)
        return None
    now = int(time.time() * 1000)
    amount = order["amount"] if actual_amount in (None, "") else actual_amount
    tx = str(block_tx or "").strip()
    if tx:
        owner = payment_tx_owner(tx, exclude_order_id=order_id)
        if owner is not None:
            log_action(
                "payment.dup_tx",
                f"#{order_id}",
                f"{by} 想用交易号 {tx} 核销，但该交易已核销订单 #{owner}，已拒绝",
                by,
            )
            return None
    pay = get_payment_by_order(order_id)
    try:
        if pay:
            db.execute(
                "UPDATE payments SET status = 'paid', actual_amount = ?, "
                "block_tx = COALESCE(NULLIF(?, ''), block_tx), updated_at = ? WHERE id = ?",
                (amount, tx, now, pay["id"]),
            )
        else:
            db.execute(
                "INSERT INTO payments (order_id, provider, trade_id, address, amount_cny, "
                "amount_usdt, actual_amount, block_tx, status, created_at, updated_at) "
                "VALUES (?, ?, '', '人工确认', NULL, NULL, ?, ?, 'paid', ?, ?)",
                (order_id, provider, amount, tx, now, now),
            )
        db.commit()
    except sqlite3.IntegrityError:
        # 唯一索引兜底（并发下两个回调同时写同一 tx）
        db.rollback()
        log_action(
            "payment.dup_tx",
            f"#{order_id}",
            f"{by} 交易号 {tx} 违反唯一约束，疑似同一笔钱付了两个订单",
            by,
        )
        return None
    if order["status"] == "delivered":
        # 已发货的单重复确认收款：只补时间戳，绝不把状态降回 paid
        db.execute("UPDATE orders SET paid_at = COALESCE(paid_at, ?) WHERE id = ?", (now, order_id))
        db.commit()
    else:
        update_order_status(order_id, "paid")
    log_action(
        "order.paid",
        f"#{order_id}",
        f"{by} 确认收款 {amount} {order['currency']}" + (f"，tx {block_tx}" if block_tx else ""),
        by,
    )
    return get_order(order_id)


def deliver_order(
    order_id: int,
    content: str,
    by: str = "admin",
    deduct_stock: bool = True,
):
    """手动发货：写发货内容 + 订单转 delivered（首次发货扣库存）。"""
    db = get_conn()
    order = get_order(order_id)
    if not order:
        return None
    now = int(time.time() * 1000)
    first_time = order["status"] != "delivered"
    text = str(content or "").strip()
    deducted = first_time and deduct_stock
    if deducted and order["delivery_mode"] == DELIVERY_AUTO:
        # 卡密在下单时已预留、发货时已转 sold，stock 是派生值，这里不再扣
        deducted = False
    elif deducted:
        db.execute(
            "UPDATE products SET stock = MAX(0, stock - ?), reserved = MAX(0, reserved - ?) WHERE id = ?",
            (max(0, int(order["qty"] or 0)), max(0, int(order["qty"] or 0)), order["product_id"]),
        )
    db.execute(
        "UPDATE orders SET status = 'delivered', delivery_content = ?, delivery_by = ?, "
        "delivered_at = COALESCE(delivered_at, ?), updated_at = ? WHERE id = ?",
        (text, by, now, now, order_id),
    )
    db.commit()
    log_action(
        "order.deliver",
        f"#{order_id}",
        f"{by} 发货 {len(text)} 字" + ("，扣库存" if deducted else ""),
        by,
    )
    return get_order(order_id)


def set_order_note(order_id: int, note: str, by: str = "admin") -> None:
    db = get_conn()
    db.execute(
        "UPDATE orders SET admin_note = ?, updated_at = ? WHERE id = ?",
        (str(note or ""), int(time.time() * 1000), order_id),
    )
    db.commit()
    log_action("order.note", f"#{order_id}", "更新备注", by)


def delete_order(order_id: int, by: str = "admin") -> None:
    db = get_conn()
    db.execute("DELETE FROM payments WHERE order_id = ?", (order_id,))
    db.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    db.commit()
    log_action("order.delete", f"#{order_id}", "删除订单（含付款流水）", by)


def stock_adjust(product_id: int, delta: int, by: str = "admin") -> int:
    """人工发货商品的库存增减，返回调整后的可售库存。

    自动发货商品的库存来自卡密池，这里不直接改（返回 -1，面板提示去卡密池）。
    """
    db = get_conn()
    row = db.execute("SELECT delivery_mode FROM products WHERE id = ?", (product_id,)).fetchone()
    if row and row["delivery_mode"] == DELIVERY_AUTO:
        return -1
    db.execute(
        "UPDATE products SET stock = MAX(0, stock + ?) WHERE id = ?",
        (int(delta), product_id),
    )
    db.commit()
    avail = available_of(get_product(product_id))
    log_action("product.stock", f"P{product_id}", f"库存 {delta:+d} → 可售 {avail}", by)
    return avail


def low_stock_products(threshold: int = 5, limit: int = 8):
    """低库存预警：自动发货看卡密池余量，人工发货看 stock - reserved。"""
    rows = get_conn().execute(
        "SELECT * FROM products WHERE active = 1 ORDER BY id"
    ).fetchall()
    low = [(available_of(p), p) for p in rows]
    low = [(n, p) for n, p in low if n <= threshold]
    low.sort(key=lambda pair: pair[0])
    return [p for _, p in low[:limit]]


def user_set_ban(user_id: int, banned: bool, by: str = "admin") -> None:
    db = get_conn()
    db.execute("UPDATE users SET banned = ? WHERE id = ?", (1 if banned else 0, user_id))
    db.commit()
    log_action("user.ban" if banned else "user.unban", f"U{user_id}", "封禁" if banned else "解封", by)


def is_banned(tg_id: int) -> bool:
    row = get_conn().execute(
        "SELECT banned FROM users WHERE tg_id = ?", (tg_id,)
    ).fetchone()
    return bool(row and row["banned"])


# ---------- 库存池 / 预留 / 过期（发卡主链路） ----------

def _begin(db: sqlite3.Connection) -> None:
    """显式开事务（已经在一个事务里就直接复用）。"""
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")


def set_product_delivery_mode(product_id: int, mode: str, by: str = "admin") -> None:
    mode = DELIVERY_AUTO if mode == DELIVERY_AUTO else DELIVERY_MANUAL
    db = get_conn()
    db.execute("UPDATE products SET delivery_mode = ? WHERE id = ?", (mode, product_id))
    db.commit()
    sync_product_stock(product_id)
    log_action("product.delivery_mode", f"P{product_id}", "自动发货" if mode == DELIVERY_AUTO else "人工发货", by)


def sync_product_stock(product_id: int) -> int:
    """自动发货商品的 stock 列 = 卡密池里 available 的数量（派生缓存，供列表/概览用）。"""
    db = get_conn()
    row = db.execute("SELECT delivery_mode FROM products WHERE id = ?", (product_id,)).fetchone()
    if not row:
        return 0
    if row["delivery_mode"] == DELIVERY_AUTO:
        avail = db.execute(
            "SELECT COUNT(*) AS c FROM inventory_items WHERE product_id = ? AND status = 'available'",
            (product_id,),
        ).fetchone()["c"]
        db.execute("UPDATE products SET stock = ? WHERE id = ?", (avail, product_id))
        db.commit()
        return avail
    return db.execute(
        "SELECT stock - reserved AS c FROM products WHERE id = ?", (product_id,)
    ).fetchone()["c"]


def available_of(product) -> int:
    """可卖数量：自动发货看卡密池，人工发货看 stock - reserved。"""
    if product is None:
        return 0
    try:
        mode = product["delivery_mode"]
    except (IndexError, KeyError):
        mode = DELIVERY_MANUAL
    if mode == DELIVERY_AUTO:
        return inventory_counts(product["id"])["available"]
    return max(0, int(product["stock"]) - int(product["reserved"] or 0))


def inventory_counts(product_id: int) -> dict:
    rows = get_conn().execute(
        "SELECT status, COUNT(*) AS c FROM inventory_items WHERE product_id = ? GROUP BY status",
        (product_id,),
    ).fetchall()
    counts = {r["status"]: r["c"] for r in rows}
    return {
        "available": counts.get("available", 0),
        "reserved": counts.get("reserved", 0),
        "sold": counts.get("sold", 0),
        "void": counts.get("void", 0),
    }


def inventory_list(product_id: int, status: str = "", limit: int = 100):
    db = get_conn()
    if status:
        return db.execute(
            "SELECT * FROM inventory_items WHERE product_id = ? AND status = ? ORDER BY id DESC LIMIT ?",
            (product_id, status, limit),
        ).fetchall()
    return db.execute(
        "SELECT * FROM inventory_items WHERE product_id = ? ORDER BY id DESC LIMIT ?",
        (product_id, limit),
    ).fetchall()


def inventory_import(product_id: int, payloads, by: str = "admin") -> int:
    """往卡密池导入条目（一行一条），同一商品内重复的跳过。返回真正新增的条数。"""
    db = get_conn()
    now = int(time.time() * 1000)
    added = 0
    _begin(db)
    for raw in payloads:
        text = str(raw).strip()
        if not text:
            continue
        dup = db.execute(
            "SELECT 1 FROM inventory_items WHERE product_id = ? AND payload = ? AND status != 'void' LIMIT 1",
            (product_id, text),
        ).fetchone()
        if dup:
            continue
        db.execute(
            "INSERT INTO inventory_items (product_id, payload, status, created_at) VALUES (?, ?, 'available', ?)",
            (product_id, text, now),
        )
        added += 1
    db.commit()
    sync_product_stock(product_id)
    if added:
        log_action("inventory.import", f"P{product_id}", f"导入 {added} 条", by)
    return added


def inventory_void_available(product_id: int, by: str = "admin") -> int:
    """清空未售出的卡密（导入错了时用）。已预留/已售的不动。"""
    db = get_conn()
    cur = db.execute(
        "UPDATE inventory_items SET status = 'void' WHERE product_id = ? AND status = 'available'",
        (product_id,),
    )
    db.commit()
    sync_product_stock(product_id)
    if cur.rowcount:
        log_action("inventory.void", f"P{product_id}", f"作废 {cur.rowcount} 条未售出", by)
    return cur.rowcount


def inventory_delete_item(item_id: int, by: str = "admin") -> bool:
    db = get_conn()
    row = db.execute("SELECT * FROM inventory_items WHERE id = ?", (item_id,)).fetchone()
    if not row or row["status"] != "available":
        return False
    db.execute("DELETE FROM inventory_items WHERE id = ?", (item_id,))
    db.commit()
    sync_product_stock(row["product_id"])
    log_action("inventory.delete", f"I{item_id}", "删除一条未售出卡密", by)
    return True


def place_order(user_id: int, product, qty: int, amount: float, currency: str,
                coupon=None, discount: float = 0.0):
    """建单 + 预留库存（+ 核销优惠券），一个事务里完成。

    返回订单；库存不足或券已失效返回 None（调用方提示用户）。自动发货商品预留卡密条目，
    人工发货商品累加 products.reserved。过期/取消时用 release_order_stock 还回去。
    """
    db = get_conn()
    now = int(time.time() * 1000)
    mode = product["delivery_mode"] if "delivery_mode" in product.keys() else DELIVERY_MANUAL
    order_no = f"FKA{now}{__import__('random').randint(100, 999)}"
    code = coupon["code"] if coupon else ""
    discount = round(float(discount or 0), 2)

    _begin(db)
    try:
        items = []
        if mode == DELIVERY_AUTO:
            items = db.execute(
                "SELECT id FROM inventory_items WHERE product_id = ? AND status = 'available'"
                " ORDER BY id LIMIT ?",
                (product["id"], qty),
            ).fetchall()
            if len(items) < qty:
                db.rollback()
                return None
        else:
            cur = db.execute(
                "UPDATE products SET reserved = reserved + ? WHERE id = ? AND stock - reserved >= ?",
                (qty, product["id"], qty),
            )
            if cur.rowcount != 1:
                db.rollback()
                return None

        if coupon:
            fresh = db.execute("SELECT * FROM coupons WHERE id = ?", (coupon["id"],)).fetchone()
            if not fresh or not fresh["active"]:
                db.rollback()
                return None
            if fresh["max_uses"] and fresh["used_count"] >= fresh["max_uses"]:
                db.rollback()
                return None
            used = db.execute(
                "SELECT COUNT(*) AS c FROM coupon_redemptions WHERE coupon_id = ? AND user_id = ?",
                (fresh["id"], user_id),
            ).fetchone()["c"]
            if used >= max(1, fresh["per_user"]):
                db.rollback()
                return None

        cur = db.execute(
            "INSERT INTO orders (order_no, user_id, product_id, product_name, qty, amount, currency,"
            " status, delivery_mode, coupon_code, discount, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)",
            (order_no, user_id, product["id"], product["name"], qty, amount, currency,
             mode, code, discount, now, now),
        )
        order_id = cur.lastrowid
        if items:
            db.executemany(
                "UPDATE inventory_items SET status = 'reserved', order_id = ?, reserved_at = ? WHERE id = ?",
                [(order_id, now, r["id"]) for r in items],
            )
        if coupon:
            db.execute("UPDATE coupons SET used_count = used_count + 1 WHERE id = ?", (coupon["id"],))
            db.execute(
                "INSERT INTO coupon_redemptions (coupon_id, user_id, order_id, amount, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (coupon["id"], user_id, order_id, discount, now),
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return get_order(order_id)


def release_order_stock(order_id: int) -> None:
    """把该单预留的库存与优惠券还回去（过期 / 取消 / 退款）。"""
    order = get_order(order_id)
    if not order:
        return
    db = get_conn()
    _begin(db)
    if order["delivery_mode"] == DELIVERY_AUTO:
        db.execute(
            "UPDATE inventory_items SET status = 'available', order_id = NULL, reserved_at = NULL"
            " WHERE order_id = ? AND status = 'reserved'",
            (order_id,),
        )
    else:
        db.execute(
            "UPDATE products SET reserved = MAX(0, reserved - ?) WHERE id = ?",
            (int(order["qty"] or 0), order["product_id"]),
        )
    db.commit()
    release_coupon(order_id)
    sync_product_stock(order["product_id"])


def claim_order_inventory(order_id: int) -> list[str]:
    """把该单预留的卡密标为已售，返回卡密内容。"""
    db = get_conn()
    now = int(time.time() * 1000)
    _begin(db)
    rows = db.execute(
        "SELECT id, payload FROM inventory_items WHERE order_id = ? AND status = 'reserved' ORDER BY id",
        (order_id,),
    ).fetchall()
    if rows:
        db.executemany(
            "UPDATE inventory_items SET status = 'sold', sold_at = ? WHERE id = ?",
            [(now, r["id"]) for r in rows],
        )
    db.commit()
    return [r["payload"] for r in rows]


def auto_deliver(order_id: int, by: str = "auto") -> dict | None:
    """自动发货：发该单预留的卡密，订单转 delivered。

    None = 没有可发的卡密（订单保持 paid，等人工处理，并写一条日志给面板看）。
    """
    order = get_order(order_id)
    if not order or order["delivery_mode"] != DELIVERY_AUTO:
        return None
    if order["status"] not in ("paid", "delivered"):
        return None
    payloads = claim_order_inventory(order_id)
    if not payloads:
        log_action("order.auto_deliver_failed", f"#{order_id}", "预留卡密不足，转人工", by)
        return None

    content = (
        payloads[0]
        if len(payloads) == 1
        else "\n".join(f"{i}. {p}" for i, p in enumerate(payloads, 1))
    )
    db = get_conn()
    now = int(time.time() * 1000)
    db.execute(
        "UPDATE orders SET status = 'delivered', delivery_content = ?, delivery_by = ?,"
        " delivered_at = COALESCE(delivered_at, ?), updated_at = ? WHERE id = ?",
        (content, by, now, now, order_id),
    )
    db.commit()
    log_action("order.auto_deliver", f"#{order_id}", f"自动发货 {len(payloads)} 条卡密", by)
    sync_product_stock(order["product_id"])
    return {"order": get_order(order_id), "payloads": payloads, "content": content}


def low_stock_gate(product_id: int, cooldown_minutes: int = 360) -> bool:
    """该发低库存提醒吗？发就顺手记时间：同一商品冷却期内只提醒一次，免得刷屏。"""
    db = get_conn()
    now = int(time.time() * 1000)
    row = db.execute(
        "SELECT low_stock_alerted_at FROM products WHERE id = ?", (product_id,)
    ).fetchone()
    if not row:
        return False
    last = row["low_stock_alerted_at"] or 0
    if now - last < max(1, cooldown_minutes) * 60_000:
        return False
    db.execute(
        "UPDATE products SET low_stock_alerted_at = ? WHERE id = ?", (now, product_id)
    )
    db.commit()
    return True


def refund_order(
    order_id: int,
    reason: str = "",
    restock: bool = False,
    by: str = "admin",
    amount=None,
) -> dict:
    """退款：改状态、记原因与金额、处理该单占用的卡密/库存、还券。

    restock=False（默认）时已发出的卡密直接作废（void），不回到可售池 ——
    卡密已经发给过买家，回池等于把同一份货卖第二次。
    只有确认卡密无效 / 发错单、要重新卖时才勾 restock，退回可售池。

    返回 {"ok": bool, "reason": str, "order": row|None, "voided": n, "restocked": n}
    """
    order = get_order(order_id)
    if not order:
        return {"ok": False, "reason": "订单不存在", "order": None, "voided": 0, "restocked": 0}
    if order["status"] not in ("paid", "delivered"):
        return {
            "ok": False,
            "reason": "只有「待发货 / 已发货」的订单可以退款",
            "order": order,
            "voided": 0,
            "restocked": 0,
        }

    db = get_conn()
    now = int(time.time() * 1000)
    try:
        amount_v = order["amount"] if amount in (None, "") else float(amount)
    except (TypeError, ValueError):
        amount_v = order["amount"]
    qty = max(0, int(order["qty"] or 0))
    voided = restocked = 0

    _begin(db)
    try:
        if order["delivery_mode"] == DELIVERY_AUTO:
            # 还没发的预留卡密：一律放回池子
            db.execute(
                "UPDATE inventory_items SET status = 'available', order_id = NULL, reserved_at = NULL"
                " WHERE order_id = ? AND status = 'reserved'",
                (order_id,),
            )
            if restock:
                cur = db.execute(
                    "UPDATE inventory_items SET status = 'available', order_id = NULL,"
                    " sold_at = NULL, reserved_at = NULL WHERE order_id = ? AND status = 'sold'",
                    (order_id,),
                )
                restocked = cur.rowcount
            else:
                cur = db.execute(
                    "UPDATE inventory_items SET status = 'void' WHERE order_id = ? AND status = 'sold'",
                    (order_id,),
                )
                voided = cur.rowcount
        else:
            # 人工商品：先把预留额度还掉（未发货的单只有预留，没有扣库存）
            if restock and order["status"] == "delivered":
                db.execute(
                    "UPDATE products SET stock = stock + ?, reserved = MAX(0, reserved - ?) WHERE id = ?",
                    (qty, qty, order["product_id"]),
                )
                restocked = qty
            else:
                db.execute(
                    "UPDATE products SET reserved = MAX(0, reserved - ?) WHERE id = ?",
                    (qty, order["product_id"]),
                )
        db.execute(
            "UPDATE orders SET status = 'refunded', refund_reason = ?, refund_amount = ?,"
            " refunded_at = ?, updated_at = ? WHERE id = ?",
            (str(reason or ""), amount_v, now, now, order_id),
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    release_coupon(order_id)
    sync_product_stock(order["product_id"])
    log_action(
        "order.refund",
        f"#{order_id}",
        f"{by} 退款 {amount_v} {order['currency']}"
        + (f"，原因：{reason}" if reason else "")
        + (f"，退回卡密/库存 {restocked}" if restocked else "")
        + (f"，作废卡密 {voided}" if voided else ""),
        by,
    )
    return {
        "ok": True,
        "reason": "",
        "order": get_order(order_id),
        "voided": voided,
        "restocked": restocked,
    }


def user_pending_stats(user_id: int, window_ms: int = 3600_000) -> dict:
    """待付单数量：用于限制刷单占库存。"""
    db = get_conn()
    now = int(time.time() * 1000)
    pending = db.execute(
        "SELECT COUNT(*) AS c FROM orders WHERE user_id = ? AND status = 'pending'",
        (user_id,),
    ).fetchone()["c"]
    recent = db.execute(
        "SELECT COUNT(*) AS c FROM orders WHERE user_id = ? AND status = 'pending' AND created_at >= ?",
        (user_id, now - window_ms),
    ).fetchone()["c"]
    return {"pending": pending, "last_hour": recent}


def expire_pending_orders(ttl_minutes: int) -> list:
    """超时未支付的订单转 expired，并释放预留库存。返回被处理的订单。"""
    db = get_conn()
    now = int(time.time() * 1000)
    cutoff = now - max(1, int(ttl_minutes)) * 60_000
    rows = db.execute(
        "SELECT * FROM orders WHERE status = 'pending' AND created_at < ?", (cutoff,)
    ).fetchall()
    expired = []
    for row in rows:
        update_order_status(row["id"], "expired")
        release_order_stock(row["id"])
        log_action("order.expire", f"#{row['id']}", f"超过 {ttl_minutes} 分钟未支付", "system")
        expired.append(get_order(row["id"]))
    return expired


# ---------- 优惠券 ----------

COUPON_KIND_LABEL = {"percent": "折扣（%）", "amount": "立减（USD）"}


def list_coupons(limit: int = 200):
    return get_conn().execute(
        "SELECT * FROM coupons ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()


def get_coupon_by_code(code: str):
    if not code:
        return None
    return get_conn().execute(
        "SELECT * FROM coupons WHERE UPPER(code) = ?", (code.strip().upper(),)
    ).fetchone()


def create_coupon(code: str, kind: str, value: float, min_amount: float = 0,
                  product_id: int | None = None, max_uses: int = 0, per_user: int = 1,
                  ends_at: int | None = None, by: str = "admin") -> int:
    db = get_conn()
    now = int(time.time() * 1000)
    cur = db.execute(
        "INSERT INTO coupons (code, kind, value, min_amount, product_id, max_uses, per_user,"
        " ends_at, active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
        (code.strip().upper(), kind if kind in ("percent", "amount") else "percent",
         round(float(value), 2), round(float(min_amount or 0), 2), product_id,
         max(0, int(max_uses or 0)), max(1, int(per_user or 1)), ends_at, now),
    )
    db.commit()
    log_action("coupon.create", f"C{cur.lastrowid}", f"{code.upper()} {kind} {value}", by)
    return cur.lastrowid


def toggle_coupon(coupon_id: int, by: str = "admin") -> None:
    db = get_conn()
    row = db.execute("SELECT * FROM coupons WHERE id = ?", (coupon_id,)).fetchone()
    if row:
        db.execute("UPDATE coupons SET active = ? WHERE id = ?", (0 if row["active"] else 1, coupon_id))
        db.commit()
        log_action("coupon.toggle", f"C{coupon_id}", "停用" if row["active"] else "启用", by)


def delete_coupon(coupon_id: int, by: str = "admin") -> None:
    db = get_conn()
    db.execute("DELETE FROM coupon_redemptions WHERE coupon_id = ?", (coupon_id,))
    db.execute("DELETE FROM coupons WHERE id = ?", (coupon_id,))
    db.commit()
    log_action("coupon.delete", f"C{coupon_id}", "", by)


def validate_coupon(code: str, user_id: int, product_id: int, subtotal: float):
    """返回 (coupon, discount, error)。error 是给用户看的中文原因。"""
    coupon = get_coupon_by_code(code)
    if not coupon:
        return None, 0.0, "优惠券不存在"
    now = int(time.time() * 1000)
    if not coupon["active"]:
        return None, 0.0, "优惠券已停用"
    if coupon["ends_at"] and now > coupon["ends_at"]:
        return None, 0.0, "优惠券已过期"
    if coupon["product_id"] and coupon["product_id"] != product_id:
        return None, 0.0, "该优惠券不适用这个商品"
    if subtotal < float(coupon["min_amount"] or 0):
        return None, 0.0, f"订单需满 ${coupon['min_amount']:.2f} 才能用"
    if coupon["max_uses"] and coupon["used_count"] >= coupon["max_uses"]:
        return None, 0.0, "优惠券已被领完"
    used = get_conn().execute(
        "SELECT COUNT(*) AS c FROM coupon_redemptions WHERE coupon_id = ? AND user_id = ?",
        (coupon["id"], user_id),
    ).fetchone()["c"]
    if used >= max(1, coupon["per_user"]):
        return None, 0.0, "你已用过这张券了"
    if coupon["kind"] == "percent":
        discount = round(subtotal * float(coupon["value"]) / 100, 2)
    else:
        discount = round(float(coupon["value"]), 2)
    discount = max(0.0, min(discount, round(float(subtotal), 2) - 0.01))
    if discount <= 0:
        return None, 0.0, "这张券对当前订单没有优惠"
    return coupon, discount, ""


def release_coupon(order_id: int) -> None:
    """订单作废（过期/取消/退款）时把券还回去。"""
    db = get_conn()
    _begin(db)
    row = db.execute(
        "SELECT * FROM coupon_redemptions WHERE order_id = ?", (order_id,)
    ).fetchone()
    if row:
        db.execute("DELETE FROM coupon_redemptions WHERE order_id = ?", (order_id,))
        db.execute("UPDATE coupons SET used_count = MAX(0, used_count - 1) WHERE id = ?", (row["coupon_id"],))
    db.commit()


# ---------- 到货提醒 / 缺货自动下架 ----------

def watch_stock(product_id: int, tg_id: int) -> bool:
    db = get_conn()
    cur = db.execute(
        "INSERT OR IGNORE INTO stock_watchers (product_id, tg_id, created_at) VALUES (?, ?, ?)",
        (product_id, tg_id, int(time.time() * 1000)),
    )
    db.commit()
    return cur.rowcount == 1


def stock_watchers(product_id: int):
    return get_conn().execute(
        "SELECT tg_id FROM stock_watchers WHERE product_id = ?", (product_id,)
    ).fetchall()


def clear_watchers(product_id: int) -> None:
    db = get_conn()
    db.execute("DELETE FROM stock_watchers WHERE product_id = ?", (product_id,))
    db.commit()


def after_restock(product_id: int, by: str = "admin") -> dict:
    """补货之后：库存 > 0 时自动上架，并返回需要通知的到货订阅者。"""
    p = get_product(product_id)
    if not p:
        return {"watch": [], "relisted": False, "avail": 0}
    avail = available_of(p)
    out = {"watch": [], "relisted": False, "avail": avail}
    if avail <= 0:
        return out
    if p["auto_off_soldout"] and not p["active"]:
        update_product(product_id, active=1)
        out["relisted"] = True
        log_action("product.relist", f"P{product_id}", "到货自动上架", by)
    watchers = [w["tg_id"] for w in stock_watchers(product_id)]
    if watchers:
        clear_watchers(product_id)
        out["watch"] = watchers
        log_action("stock.notify", f"P{product_id}", f"通知 {len(watchers)} 位订阅者", by)
    return out


def maybe_auto_off(product_id: int, by: str = "auto") -> bool:
    """自动发货商品售罄且开了开关 → 下架。返回是否发生了下架。"""
    p = get_product(product_id)
    if not p or p["delivery_mode"] != DELIVERY_AUTO or not p["auto_off_soldout"] or not p["active"]:
        return False
    if available_of(p) > 0:
        return False
    update_product(product_id, active=0)
    log_action("product.soldout_off", f"P{product_id}", "售罄自动下架", by)
    return True


# ---------- 售后工单 ----------

TICKET_KIND_LABEL = {"redeliver": "补发 / 重新发货", "refund": "退款", "other": "其他问题"}
TICKET_STATUS_LABEL = {"open": "待处理", "processing": "处理中", "resolved": "已解决", "rejected": "已驳回"}


def create_ticket(order_id: int, user_id: int, kind: str, reason: str, by: str = "user") -> int:
    db = get_conn()
    now = int(time.time() * 1000)
    cur = db.execute(
        "INSERT INTO tickets (order_id, user_id, kind, reason, status, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, 'open', ?, ?)",
        (order_id, user_id, kind if kind in TICKET_KIND_LABEL else "other", reason[:1000], now, now),
    )
    db.commit()
    log_action("ticket.create", f"T{cur.lastrowid}", f"#{order_id} {kind}", by)
    return cur.lastrowid


def get_ticket(ticket_id: int):
    return get_conn().execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()


def list_tickets(status: str = "", limit: int = 100):
    db = get_conn()
    if status:
        return db.execute(
            "SELECT t.*, o.order_no, o.product_name, o.amount, o.currency, u.tg_id, u.username"
            " FROM tickets t LEFT JOIN orders o ON o.id = t.order_id"
            " LEFT JOIN users u ON u.id = t.user_id"
            " WHERE t.status = ? ORDER BY t.id DESC LIMIT ?",
            (status, limit),
        ).fetchall()
    return db.execute(
        "SELECT t.*, o.order_no, o.product_name, o.amount, o.currency, u.tg_id, u.username"
        " FROM tickets t LEFT JOIN orders o ON o.id = t.order_id"
        " LEFT JOIN users u ON u.id = t.user_id ORDER BY t.id DESC LIMIT ?",
        (limit,),
    ).fetchall()


def tickets_for_order(order_id: int):
    return get_conn().execute(
        "SELECT * FROM tickets WHERE order_id = ? ORDER BY id DESC", (order_id,)
    ).fetchall()


def user_tickets(user_id: int, limit: int = 10):
    return get_conn().execute(
        "SELECT * FROM tickets WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)
    ).fetchall()


def ticket_counts() -> dict:
    rows = get_conn().execute(
        "SELECT status, COUNT(*) AS c FROM tickets GROUP BY status"
    ).fetchall()
    return {r["status"]: r["c"] for r in rows}


def update_ticket(ticket_id: int, status: str | None = None, admin_note: str | None = None,
                  by: str = "admin") -> None:
    db = get_conn()
    pairs, params = [], []
    if status:
        pairs.append("status = ?")
        params.append(status if status in TICKET_STATUS_LABEL else "open")
    if admin_note is not None:
        pairs.append("admin_note = ?")
        params.append(admin_note[:1000])
    if not pairs:
        return
    pairs.append("updated_at = ?")
    params.append(int(time.time() * 1000))
    params.append(ticket_id)
    db.execute(f"UPDATE tickets SET {', '.join(pairs)} WHERE id = ?", params)
    db.commit()
    log_action("ticket.update", f"T{ticket_id}", f"{status or ''} {admin_note or ''}".strip(), by)


# ---------- 联系客服（双向消息中转） ----------

def log_support(user_id: int, tg_id: int, direction: str, body: str,
                kind: str = "text", admin_msg_id: int | None = None,
                by: str = "") -> int:
    """记一条客服对话。direction: in = 买家发来，out = 客服回复。"""
    db = get_conn()
    cur = db.execute(
        "INSERT INTO support_messages (user_id, tg_id, direction, body, kind,"
        " admin_msg_id, by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, int(tg_id or 0), direction if direction in ("in", "out") else "in",
         str(body or "")[:4000], kind or "text", admin_msg_id, by or "",
         int(time.time() * 1000)),
    )
    db.commit()
    return cur.lastrowid


def support_threads(limit: int = 60):
    """会话列表：每个来过消息的买家一行，带最后一条、时间、未读数。"""
    return get_conn().execute(
        """
        SELECT u.id AS user_id, u.tg_id, u.username, u.first_name,
               (SELECT body FROM support_messages m WHERE m.user_id = u.id
                 ORDER BY m.id DESC LIMIT 1) AS last_body,
               (SELECT direction FROM support_messages m WHERE m.user_id = u.id
                 ORDER BY m.id DESC LIMIT 1) AS last_dir,
               (SELECT created_at FROM support_messages m WHERE m.user_id = u.id
                 ORDER BY m.id DESC LIMIT 1) AS last_at,
               (SELECT COUNT(*) FROM support_messages m WHERE m.user_id = u.id
                 AND m.direction = 'in' AND m.read_at IS NULL) AS unread
        FROM users u
        WHERE EXISTS (SELECT 1 FROM support_messages m WHERE m.user_id = u.id)
        ORDER BY last_at DESC LIMIT ?
        """,
        (max(1, int(limit)),),
    ).fetchall()


def support_messages_for(user_id: int, limit: int = 200):
    rows = get_conn().execute(
        "SELECT * FROM support_messages WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, max(1, int(limit))),
    ).fetchall()
    return list(reversed(rows))


def support_unread(user_id: int | None = None) -> int:
    db = get_conn()
    if user_id is None:
        row = db.execute(
            "SELECT COUNT(*) AS c FROM support_messages WHERE direction = 'in' AND read_at IS NULL"
        ).fetchone()
    else:
        row = db.execute(
            "SELECT COUNT(*) AS c FROM support_messages WHERE direction = 'in'"
            " AND read_at IS NULL AND user_id = ?",
            (user_id,),
        ).fetchone()
    return row["c"] if row else 0


def support_mark_read(user_id: int) -> int:
    db = get_conn()
    cur = db.execute(
        "UPDATE support_messages SET read_at = ? WHERE user_id = ?"
        " AND direction = 'in' AND read_at IS NULL",
        (int(time.time() * 1000), int(user_id)),
    )
    db.commit()
    return cur.rowcount


def support_reply_target(admin_msg_id: int):
    """管理员 reply 的那条转发消息 → 原买家。取不到返回 None。"""
    if not admin_msg_id:
        return None
    return get_conn().execute(
        "SELECT * FROM support_messages WHERE admin_msg_id = ? AND direction = 'in'"
        " ORDER BY id DESC LIMIT 1",
        (int(admin_msg_id),),
    ).fetchone()


def support_user(user_id: int):
    return get_conn().execute(
        "SELECT * FROM users WHERE id = ?", (int(user_id),)
    ).fetchone()


def support_stats() -> dict:
    db = get_conn()
    today = int(time.time() * 1000) - 24 * 3600 * 1000
    row = db.execute(
        "SELECT COUNT(*) AS c FROM support_messages WHERE direction = 'in' AND created_at >= ?",
        (today,),
    ).fetchone()
    return {
        "unread": support_unread(),
        "today": row["c"] if row else 0,
        "threads": len(support_threads(500)),
    }


# ---------- 备份 / 日志保留 ----------

BACKUP_DIR = Path(DB_PATH).parent / "backups"
BACKUP_PREFIX = "fakabot-"


def backup_now(keep: int = 14) -> dict:
    """热备份数据库到 data/backups/。

    用 sqlite3 的在线备份 API：开着的连接直接拷，不用停容器、不会锁库读不到。
    """
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{BACKUP_PREFIX}{time.strftime('%Y%m%d-%H%M%S')}.db"
    dest = BACKUP_DIR / name
    n = 2
    while dest.exists():                    # 同一秒点两次
        dest = BACKUP_DIR / f"{BACKUP_PREFIX}{time.strftime('%Y%m%d-%H%M%S')}-{n}.db"
        n += 1
    src = get_conn()
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
    try:
        dest.chmod(0o600)          # 备份里有卡密和订单，别让同机其他账号读到
    except OSError:
        pass
    pruned = prune_backups(keep)
    return {
        "name": dest.name,
        "size": dest.stat().st_size,
        "pruned": pruned,
        "path": str(dest),
    }


def prune_backups(keep: int = 14) -> int:
    """只留最近 keep 份，返回删掉几份。"""
    keep = max(1, int(keep))
    files = sorted(
        (p for p in BACKUP_DIR.glob(f"{BACKUP_PREFIX}*.db") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for p in files[keep:]:
        try:
            p.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def list_backups(limit: int = 30) -> list[dict]:
    if not BACKUP_DIR.exists():
        return []
    files = sorted(
        (p for p in BACKUP_DIR.glob(f"{BACKUP_PREFIX}*.db") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    out = []
    for p in files[: max(1, int(limit))]:
        st = p.stat()
        out.append({
            "name": p.name,
            "size": st.st_size,
            "mtime": int(st.st_mtime * 1000),
        })
    return out


def backup_path(name: str) -> Path | None:
    """只认 backups 目录里的 .db 文件名，防目录穿越。"""
    raw = str(name or "").strip()
    if not raw or "/" in raw or "\\" in raw or ".." in raw:
        return None
    if not raw.startswith(BACKUP_PREFIX) or not raw.endswith(".db"):
        return None
    p = BACKUP_DIR / raw
    return p if p.is_file() else None


def prune_logs(days: int = 90) -> int:
    """清掉超过 N 天的管理日志；0 或负数 = 不清理。返回删除行数。"""
    days = int(days or 0)
    if days <= 0:
        return 0
    cutoff = int((time.time() - days * 86400) * 1000)
    db = get_conn()
    cur = db.execute("DELETE FROM admin_logs WHERE ts < ?", (cutoff,))
    db.commit()
    return cur.rowcount
