"""SQLite 数据层：建表、种子数据、订单/商品仓库。"""
import sqlite3
import time
from pathlib import Path

from config import DB_PATH

_conn: sqlite3.Connection | None = None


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

        CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_products_cat ON products(category_id, active);
        CREATE INDEX IF NOT EXISTS idx_logs_ts ON admin_logs(ts DESC);
        CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status, created_at DESC);
        """
    )
    _migrate_columns(db)


# 后加的列：老库用 ALTER TABLE 补，不重建、不丢数据
_EXTRA_COLUMNS: dict[str, dict[str, str]] = {
    "orders": {
        "delivery_content": "TEXT NOT NULL DEFAULT ''",
        "delivery_by": "TEXT NOT NULL DEFAULT ''",
        "delivered_at": "INTEGER",
        "paid_at": "INTEGER",
        "admin_note": "TEXT NOT NULL DEFAULT ''",
    },
    "products": {
        "delivery_template": "TEXT NOT NULL DEFAULT ''",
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


def list_products(category_id: int):
    return get_conn().execute(
        "SELECT * FROM products WHERE category_id = ? AND active = 1 ORDER BY price, id",
        (category_id,),
    ).fetchall()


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


def list_orders_by_user(user_id: int, limit: int = 10):
    return get_conn().execute(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()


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
        "SELECT * FROM products ORDER BY category_id, price"
    ).fetchall()


def list_users(limit: int = 30):
    return get_conn().execute(
        "SELECT * FROM users ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()


def create_admin_link(token: str, tg_id: int, expires_at: int):
    db = get_conn()
    db.execute(
        "INSERT OR REPLACE INTO admin_links (token, tg_id, expires_at, created_at) "
        "VALUES (?, ?, ?, ?)",
        (token, tg_id, expires_at, int(time.time() * 1000)),
    )
    db.commit()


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
                   flow_gb=None, days=None):
    """局部更新商品字段（只更新传入的字段）。"""
    db = get_conn()
    fields, params = [], []
    for key, val in (
        ("price", price), ("stock", stock), ("name", name),
        ("description", description), ("active", active),
        ("category_id", category_id), ("flow_gb", flow_gb), ("days", days),
    ):
        if val is not None:
            fields.append(f"{key} = ?")
            params.append(val)
    if not fields:
        return
    params.append(product_id)
    db.execute(f"UPDATE products SET {', '.join(fields)} WHERE id = ?", params)
    db.commit()


def create_product(category_id, name, description, flow_gb, days, price, stock, active=1):
    db = get_conn()
    cur = db.execute(
        "INSERT INTO products (category_id, name, description, flow_gb, days, price, currency, stock, active) "
        "VALUES (?, ?, ?, ?, ?, ?, 'USD', ?, ?)",
        (category_id, name, description, flow_gb, days, price, stock, active),
    )
    db.commit()
    return cur.lastrowid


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


def search_orders(status=None, q=None, limit=100):
    db = get_conn()
    sql = "SELECT * FROM orders WHERE 1=1"
    params = []
    if status:
        sql += " AND status = ?"
        params.append(status)
    if q:
        sql += " AND (order_no LIKE ? OR product_name LIKE ?)"
        params.append(f"%{q}%")
        params.append(f"%{q}%")
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    return db.execute(sql, params).fetchall()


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
    """手动确认收款：补/改付款流水 + 订单转 paid。不发货。"""
    db = get_conn()
    order = get_order(order_id)
    if not order:
        return None
    now = int(time.time() * 1000)
    amount = order["amount"] if actual_amount in (None, "") else actual_amount
    pay = get_payment_by_order(order_id)
    if pay:
        db.execute(
            "UPDATE payments SET status = 'paid', actual_amount = ?, "
            "block_tx = COALESCE(NULLIF(?, ''), block_tx), updated_at = ? WHERE id = ?",
            (amount, block_tx or "", now, pay["id"]),
        )
    else:
        db.execute(
            "INSERT INTO payments (order_id, provider, trade_id, address, amount_cny, "
            "amount_usdt, actual_amount, block_tx, status, created_at, updated_at) "
            "VALUES (?, ?, '', '人工确认', NULL, NULL, ?, ?, 'paid', ?, ?)",
            (order_id, provider, amount, block_tx or "", now, now),
        )
    db.commit()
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
    deducted = False
    if first_time and deduct_stock:
        db.execute(
            "UPDATE products SET stock = MAX(0, stock - ?) WHERE id = ?",
            (max(0, int(order["qty"] or 0)), order["product_id"]),
        )
        deducted = True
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
    """库存增减（delta 可正可负），返回调整后的库存。"""
    db = get_conn()
    db.execute(
        "UPDATE products SET stock = MAX(0, stock + ?) WHERE id = ?",
        (int(delta), product_id),
    )
    db.commit()
    row = db.execute("SELECT stock FROM products WHERE id = ?", (product_id,)).fetchone()
    stock = row["stock"] if row else 0
    log_action("product.stock", f"P{product_id}", f"库存 {delta:+d} → {stock}", by)
    return stock


def low_stock_products(threshold: int = 5, limit: int = 8):
    return get_conn().execute(
        "SELECT * FROM products WHERE active = 1 AND stock <= ? ORDER BY stock, id LIMIT ?",
        (threshold, limit),
    ).fetchall()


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
