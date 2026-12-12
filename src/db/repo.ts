import { getDb, row } from './connection.js';
import type { Order, OrderStatus } from '../types.js';

export interface UserRow {
  id: number;
  tg_id: number;
  username: string | null;
  first_name: string | null;
  lang: string;
  created_at: number;
}

export function upsertUser(tgId: number, username?: string, firstName?: string): UserRow {
  const db = getDb();
  const now = Date.now();
  db.prepare(
    `INSERT INTO users (tg_id, username, first_name, lang, created_at)
     VALUES (?, ?, ?, 'zh', ?)
     ON CONFLICT(tg_id) DO UPDATE SET
       username = excluded.username,
       first_name = excluded.first_name`
  ).run(tgId, username ?? null, firstName ?? null, now);

  return row<UserRow>(
    db.prepare('SELECT * FROM users WHERE tg_id = ?').get(tgId)
  );
}

export function createOrder(
  userId: number,
  productId: number,
  productName: string,
  qty: number,
  amount: number,
  currency: string
): Order {
  const db = getDb();
  const now = Date.now();
  const orderNo = `FKA${now}${Math.floor(Math.random() * 1000)}`;
  const r = db
    .prepare(
      `INSERT INTO orders (order_no, user_id, product_id, product_name, qty, amount, currency, status, created_at, updated_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)`
    )
    .run(orderNo, userId, productId, productName, qty, amount, currency, now, now);

  return row<Order>(
    db.prepare('SELECT * FROM orders WHERE id = ?').get(Number(r.lastInsertRowid))
  );
}

export function listOrdersByUser(userId: number, limit = 10): Order[] {
  const db = getDb();
  const rows = db
    .prepare('SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC LIMIT ?')
    .all(userId, limit);
  return rows.map((r) => row<Order>(r));
}

export function getOrder(id: number): Order | undefined {
  const db = getDb();
  const r = db.prepare('SELECT * FROM orders WHERE id = ?').get(id);
  return r ? row<Order>(r) : undefined;
}

export function updateOrderStatus(id: number, status: OrderStatus): void {
  const db = getDb();
  db.prepare('UPDATE orders SET status = ?, updated_at = ? WHERE id = ?').run(
    status,
    Date.now(),
    id
  );
}

export function countStats() {
  const db = getDb();
  const users = (db.prepare('SELECT COUNT(*) AS c FROM users').get() as { c: number }).c;
  const orders = (db.prepare('SELECT COUNT(*) AS c FROM orders').get() as { c: number }).c;
  const products = (db.prepare('SELECT COUNT(*) AS c FROM products WHERE active = 1').get() as { c: number }).c;
  const revenue = (db.prepare("SELECT COALESCE(SUM(amount),0) AS s FROM orders WHERE status IN ('paid','delivered')").get() as { s: number }).s;
  return { users, orders, products, revenue };
}
