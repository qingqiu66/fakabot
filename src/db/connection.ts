import { DatabaseSync } from 'node:sqlite';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
import { config } from '../config.js';

let db: DatabaseSync | null = null;

export function getDb(): DatabaseSync {
  if (!db) {
    if (config.dbPath !== ':memory:') {
      mkdirSync(dirname(config.dbPath), { recursive: true });
    }
    db = new DatabaseSync(config.dbPath);
    db.exec('PRAGMA journal_mode = WAL;');
    db.exec('PRAGMA foreign_keys = ON;');
    db.exec('PRAGMA busy_timeout = 5000;');
  }
  return db;
}

/** 行类型辅助：把 node:sqlite 返回的匿名对象转为指定类型 */
export function row<T>(value: unknown): T {
  return value as T;
}
