import type { Context } from 'grammy';
import { getProduct } from '../db/schema.js';
import { createOrder, upsertUser, listOrdersByUser } from '../db/repo.js';
import { orderKeyboard, ordersKeyboard } from '../keyboards.js';
import { esc, money, fmtTime } from '../render.js';
import { render } from '../render.js';
import { showMainMenu } from './catalog.js';

const STATUS_LABEL: Record<string, string> = {
  pending: '⏳ 待支付',
  paid: '💳 已支付',
  delivered: '✅ 已发货',
  expired: '⌛ 已过期',
  refunded: '↩️ 已退款',
  cancelled: '❌ 已取消',
};

export async function startBuy(ctx: Context, productId: number): Promise<void> {
  const product = getProduct(productId);
  if (!product) return showMainMenu(ctx);

  const qty = 1;
  const text =
    `🛒 <b>${esc(product.name)}</b>\n\n` +
    `单价：${money(product.price, product.currency)}\n` +
    `数量：<b>${qty}</b>\n` +
    `合计：<b>${money(product.price * qty, product.currency)}</b>\n\n` +
    `调整数量后点击「确认下单」👇`;

  await render(ctx, text, orderKeyboard(product, qty));
}

export async function adjustQty(ctx: Context, productId: number, delta: number): Promise<void> {
  const product = getProduct(productId);
  if (!product) return showMainMenu(ctx);

  // 从当前消息解析已有数量（以「数量: N」为准）
  const current = parseQtyFromText(ctx.callbackQuery?.message?.text) ?? 1;
  const qty = Math.min(Math.max(current + delta, 1), 999);

  const text =
    `🛒 <b>${esc(product.name)}</b>\n\n` +
    `单价：${money(product.price, product.currency)}\n` +
    `数量：<b>${qty}</b>\n` +
    `合计：<b>${money(product.price * qty, product.currency)}</b>\n\n` +
    `调整数量后点击「确认下单」👇`;

  await render(ctx, text, orderKeyboard(product, qty));
}

export async function confirmOrder(ctx: Context, productId: number, qty: number): Promise<void> {
  const product = getProduct(productId);
  if (!product) return showMainMenu(ctx);

  const tgId = ctx.from!.id;
  const user = upsertUser(tgId, ctx.from?.username, ctx.from?.first_name);

  if (product.stock <= 0) {
    await ctx.answerCallbackQuery({ text: '该套餐已缺货', show_alert: true });
    return;
  }
  if (qty > product.stock) {
    await ctx.answerCallbackQuery({ text: `库存不足，最多 ${product.stock} 张`, show_alert: true });
    return;
  }

  const amount = Math.round(product.price * qty * 100) / 100;
  const order = createOrder(user.id, product.id, product.name, qty, amount, product.currency);

  const text =
    `✅ <b>订单已创建！</b>\n\n` +
    `订单号：<code>${order.order_no}</code>\n` +
    `商品：${esc(order.product_name)} × ${order.qty}\n` +
    `金额：<b>${money(order.amount, order.currency)}</b>\n` +
    `状态：${STATUS_LABEL[order.status]}\n\n` +
    `💳 支付通道将在下一步接入（USDT / Stars / 易支付）。\n` +
    `📦 可在「我的订单」查看。`;

  await ctx.answerCallbackQuery({ text: '订单已创建' });
  await render(ctx, text, ordersKeyboard());
}

export async function showOrders(ctx: Context): Promise<void> {
  const tgId = ctx.from!.id;
  const user = upsertUser(tgId, ctx.from?.username, ctx.from?.first_name);
  const orders = listOrdersByUser(user.id, 10);

  if (orders.length === 0) {
    await render(
      ctx,
      `📦 你还没有订单。\n\n点击「选购套餐」开始下单 👇`,
      ordersKeyboard()
    );
    return;
  }

  const lines = orders.map(
    (o) =>
      `<b>#${o.id}</b> ${esc(o.product_name)} × ${o.qty}\n` +
      `   ${money(o.amount, o.currency)} · ${STATUS_LABEL[o.status] ?? o.status} · ${fmtTime(o.created_at)}`
  );
  await render(ctx, `📦 我的订单：\n\n${lines.join('\n\n')}`, ordersKeyboard());
}

function parseQtyFromText(text: string | undefined): number | null {
  if (!text) return null;
  const m = text.match(/数量：<b>(\d+)<\/b>/);
  return m ? Number(m[1]) : null;
}
