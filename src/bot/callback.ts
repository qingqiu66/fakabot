import type { Context } from 'grammy';
import { upsertUser } from '../db/repo.js';
import { showMainMenu, showCategories, showProducts, showProduct } from './catalog.js';
import { startBuy, adjustQty, confirmOrder, showOrders } from './order.js';
import { showAdmin } from './admin.js';

/**
 * 统一回调路由。回调数据协议：
 *   cat:root        -> 分类列表
 *   cat:{id}        -> 分类下商品
 *   prod:{id}       -> 商品详情
 *   buy:{id}        -> 下单页(数量=1)
 *   qty:{id}:{delta}-> 调整数量
 *   qty:noop        -> 忽略
 *   confirm:{id}:{q}-> 确认下单
 *   cancel:order    -> 取消，回主菜单
 *   orders:list     -> 我的订单
 *   menu:home       -> 主菜单
 *   help            -> 帮助
 */
export async function handleCallback(ctx: Context): Promise<void> {
  const data = ctx.callbackQuery?.data;
  if (!data) return;

  try {
    await ctx.answerCallbackQuery();
  } catch {
    /* 忽略重复应答 */
  }

  if (ctx.from) {
    upsertUser(ctx.from.id, ctx.from.username, ctx.from.first_name);
  }

  // ---- 无状态动作 ----
  if (data === 'menu:home' || data === 'cancel:order' || data === 'help') {
    if (data === 'help') {
      await ctx.reply(
        `❓ <b>使用帮助</b>\n\n选购流程：选择国家 → 选择套餐 → 购买 → 调整数量 → 确认下单。\n\n支付与自动发货功能下一步接入。`,
        { parse_mode: 'HTML' }
      );
      return;
    }
    await showMainMenu(ctx);
    return;
  }

  if (data === 'orders:list') {
    await showOrders(ctx);
    return;
  }

  if (data === 'qty:noop') return;

  // ---- 分类 ----
  if (data === 'cat:root') {
    await showCategories(ctx);
    return;
  }
  const catMatch = data.match(/^cat:(\d+)$/);
  if (catMatch) {
    await showProducts(ctx, Number(catMatch[1]));
    return;
  }

  // ---- 商品 ----
  const prodMatch = data.match(/^prod:(\d+)$/);
  if (prodMatch) {
    await showProduct(ctx, Number(prodMatch[1]));
    return;
  }

  // ---- 下单 ----
  const buyMatch = data.match(/^buy:(\d+)$/);
  if (buyMatch) {
    await startBuy(ctx, Number(buyMatch[1]));
    return;
  }

  const qtyMatch = data.match(/^qty:(\d+):(-?\d+)$/);
  if (qtyMatch) {
    await adjustQty(ctx, Number(qtyMatch[1]), Number(qtyMatch[2]));
    return;
  }

  const confirmMatch = data.match(/^confirm:(\d+):(\d+)$/);
  if (confirmMatch) {
    await confirmOrder(ctx, Number(confirmMatch[1]), Number(confirmMatch[2]));
    return;
  }

  // ---- 兜底 ----
  await showMainMenu(ctx);
}
