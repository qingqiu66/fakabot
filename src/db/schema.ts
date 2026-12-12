import { getDb, row } from './connection.js';
import type { Category, Product } from '../types.js';

export function initSchema(): void {
  const db = getDb();
  db.exec(`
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

    CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id, created_at DESC);
    CREATE INDEX IF NOT EXISTS idx_products_cat ON products(category_id, active);
  `);
}

/** 首次运行时写入示例套餐数据 */
export function ensureSeed(): void {
  const db = getDb();
  const count = db.prepare('SELECT COUNT(*) AS c FROM products').get() as { c: number };
  if (count.c > 0) return;

  const seedCategories: Array<[string, number]> = [
    ['🇯🇵 日本', 1],
    ['🇰🇷 韩国', 2],
    ['🇸🇬 新加坡', 3],
    ['🇺🇸 美国', 4],
    ['🇪🇺 欧洲', 5],
  ];

  const insCat = db.prepare('INSERT INTO categories (name, sort) VALUES (?, ?)');
  const catIds: number[] = [];
  for (const [name, sort] of seedCategories) {
    const r = insCat.run(name, sort);
    catIds.push(Number(r.lastInsertRowid));
  }

  const seedProducts: Array<Omit<Product, 'id'>> = [
    // 日本
    { category_id: catIds[0], name: '日本 5GB / 5天', description: 'SoftBank 网络，含数据漫游', flow_gb: 5, days: 5, price: 4.5, currency: 'USD', stock: 100, active: 1 },
    { category_id: catIds[0], name: '日本 10GB / 10天', description: 'KDDI 网络，4G/5G 高速', flow_gb: 10, days: 10, price: 8.0, currency: 'USD', stock: 80, active: 1 },
    { category_id: catIds[0], name: '日本 无限流量 / 15天', description: '无限流量，前 3GB 高速后限速', flow_gb: null, days: 15, price: 12.0, currency: 'USD', stock: 50, active: 1 },
    // 韩国
    { category_id: catIds[1], name: '韩国 3GB / 5天', description: 'KT 网络，即插即用', flow_gb: 3, days: 5, price: 3.5, currency: 'USD', stock: 120, active: 1 },
    { category_id: catIds[1], name: '韩国 10GB / 15天', description: 'SKT 网络，高速稳定', flow_gb: 10, days: 15, price: 7.5, currency: 'USD', stock: 90, active: 1 },
    // 新加坡
    { category_id: catIds[2], name: '新加坡 5GB / 7天', description: 'Singtel 网络，覆盖全岛', flow_gb: 5, days: 7, price: 4.0, currency: 'USD', stock: 60, active: 1 },
    // 美国
    { category_id: catIds[3], name: '美国 10GB / 15天', description: 'T-Mobile 网络，全国覆盖', flow_gb: 10, days: 15, price: 6.0, currency: 'USD', stock: 100, active: 1 },
    { category_id: catIds[3], name: '美国 无限流量 / 30天', description: '无限流量，前 5GB 高速', flow_gb: null, days: 30, price: 15.0, currency: 'USD', stock: 40, active: 1 },
    // 欧洲
    { category_id: catIds[4], name: '欧洲 10GB / 30天', description: '覆盖 30+ 国家，漫游无忧', flow_gb: 10, days: 30, price: 9.0, currency: 'USD', stock: 70, active: 1 },
    { category_id: catIds[4], name: '欧洲 20GB / 30天', description: '覆盖 30+ 国家，多国通用', flow_gb: 20, days: 30, price: 15.0, currency: 'USD', stock: 40, active: 1 },
  ];

  const insProd = db.prepare(`
    INSERT INTO products (category_id, name, description, flow_gb, days, price, currency, stock, active)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
  `);
  for (const p of seedProducts) {
    insProd.run(p.category_id, p.name, p.description, p.flow_gb, p.days, p.price, p.currency, p.stock, p.active);
  }

  console.log(`[seed] 已写入 ${seedProducts.length} 个示例套餐`);
}

export function listCategories(): Category[] {
  const db = getDb();
  const rows = db.prepare('SELECT id, name, sort FROM categories ORDER BY sort, id').all();
  return rows.map((r) => row<Category>(r));
}

export function listProducts(categoryId: number): Product[] {
  const db = getDb();
  const rows = db
    .prepare('SELECT * FROM products WHERE category_id = ? AND active = 1 ORDER BY price, id')
    .all(categoryId);
  return rows.map((r) => row<Product>(r));
}

export function getProduct(id: number): Product | undefined {
  const db = getDb();
  const r = db.prepare('SELECT * FROM products WHERE id = ?').get(id);
  return r ? row<Product>(r) : undefined;
}

export function getCategory(id: number): Category | undefined {
  const db = getDb();
  const r = db.prepare('SELECT id, name, sort FROM categories WHERE id = ?').get(id);
  return r ? row<Category>(r) : undefined;
}
