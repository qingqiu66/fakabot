import type { Context } from 'grammy';
import { InlineKeyboard } from 'grammy';

/**
 * 统一渲染：callback 场景编辑原消息，否则发送新消息。
 * 编辑失败（内容未变化 / 消息不存在）时降级为发送。
 */
export async function render(
  ctx: Context,
  text: string,
  keyboard?: InlineKeyboard
): Promise<void> {
  const opts = { parse_mode: 'HTML' as const, reply_markup: keyboard };
  if (ctx.callbackQuery?.message) {
    try {
      await ctx.editMessageText(text, opts);
      return;
    } catch {
      // 内容无变化或原消息已删除，走发送
    }
  }
  await ctx.reply(text, opts);
}

export function esc(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

export function money(amount: number, currency: string): string {
  if (currency === 'USD') return `$${amount.toFixed(2)}`;
  if (currency === 'CNY') return `¥${amount.toFixed(2)}`;
  return `${amount.toFixed(2)} ${currency}`;
}

export function fmtTime(ms: number): string {
  return new Date(ms).toLocaleString('zh-CN', { hour12: false });
}

export function flowLabel(gb: number | null): string {
  return gb == null ? '无限流量' : `${gb}GB`;
}
