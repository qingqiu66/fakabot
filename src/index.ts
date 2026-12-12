import { Bot } from 'grammy';
import { config } from './config.js';
import { initSchema, ensureSeed } from './db/schema.js';
import { registerCommands } from './bot/commands.js';
import { handleCallback } from './bot/callback.js';

async function main(): Promise<void> {
  if (!config.botToken) {
    console.error('❌ 缺少 BOT_TOKEN。请复制 .env.example 为 .env 并填写 token。');
    process.exit(1);
  }

  initSchema();
  ensureSeed();

  const bot = new Bot(config.botToken);

  registerCommands(bot);
  bot.on('callback_query:data', handleCallback);

  bot.catch((err) => {
    const detail = err.error instanceof Error ? err.error.message : String(err.error ?? '');
    console.error('[bot error]', err.message, detail);
  });

  await bot.api.setMyCommands([
    { command: 'start', description: '开始 / 主菜单' },
    { command: 'shop', description: '选购 eSIM 套餐' },
    { command: 'orders', description: '我的订单' },
    { command: 'admin', description: '管理面板' },
    { command: 'help', description: '使用帮助' },
  ]);

  console.log('🤖 FakaBot 已启动（long polling）...');
  console.log(`   管理员 TG ID: ${config.adminTgId || '（未设置）'}`);
  console.log(`   数据库: ${config.dbPath}`);

  await bot.start();
}

main().catch((err) => {
  console.error('启动失败:', err);
  process.exit(1);
});
