import type { Bot } from 'grammy';
import { upsertUser } from '../db/repo.js';
import { showMainMenu, showCategories } from './catalog.js';
import { showOrders } from './order.js';
import { showAdmin } from './admin.js';

export function registerCommands(bot: Bot): void {
  bot.command('start', async (ctx) => {
    upsertUser(ctx.from!.id, ctx.from!.username, ctx.from!.first_name);
    await showMainMenu(ctx);
  });

  bot.command('menu', async (ctx) => {
    upsertUser(ctx.from!.id, ctx.from!.username, ctx.from!.first_name);
    await showMainMenu(ctx);
  });

  bot.command('shop', async (ctx) => {
    upsertUser(ctx.from!.id, ctx.from!.username, ctx.from!.first_name);
    await showCategories(ctx);
  });

  bot.command('orders', async (ctx) => {
    upsertUser(ctx.from!.id, ctx.from!.username, ctx.from!.first_name);
    await showOrders(ctx);
  });

  bot.command('admin', async (ctx) => {
    await showAdmin(ctx);
  });

  bot.command('help', async (ctx) => {
    await ctx.reply(
      `❓ <b>使用帮助</b>\n\n` +
        `<code>/start</code> — 开始 / 主菜单\n` +
        `<code>/shop</code> — 选购 eSIM 套餐\n` +
        `<code>/orders</code> — 我的订单\n` +
        `<code>/admin</code> — 管理面板（仅管理员）\n` +
        `<code>/help</code> — 本帮助\n\n` +
        `选购流程：选择国家 → 选择套餐 → 购买 → 调整数量 → 确认下单。`,
      { parse_mode: 'HTML' }
    );
  });
}
