import 'dotenv/config';

export const config = {
  botToken: process.env.BOT_TOKEN ?? '',
  adminTgId: Number(process.env.ADMIN_TG_ID ?? 0),
  dbPath: process.env.DB_PATH ?? 'data/fakabot.db',
  orderExpireMinutes: Number(process.env.ORDER_EXPIRE_MINUTES ?? 15),
} as const;

export const BOT_NAME = 'fakabot';
