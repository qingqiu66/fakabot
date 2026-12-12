import type { Context } from 'grammy';
import { countStats } from '../db/repo.js';
import { config } from '../config.js';
import { emptyKeyboard } from '../keyboards.js';
import { render } from '../render.js';

export async function showAdmin(ctx: Context): Promise<void> {
  const isAdmin = ctx.from?.id === config.adminTgId;
  if (!isAdmin) {
    await ctx.reply('⛔ 无权限。', { reply_markup: emptyKeyboard });
    return;
  }

  const s = countStats();
  const text =
    `🛠️ <b>管理面板</b>\n\n` +
    `👥 用户：${s.users}\n` +
    `📦 上架套餐：${s.products}\n` +
    `🧾 订单总数：${s.orders}\n` +
    `💰 已收金额：$${s.revenue.toFixed(2)}\n\n` +
    `—— 更多管理功能（补库存/上下架/发货）下一步接入 ——`;

  await render(ctx, text, emptyKeyboard);
}
