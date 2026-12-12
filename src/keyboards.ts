import { InlineKeyboard } from 'grammy';
import type { Category, Product } from './types.js';

/** 主菜单键盘 */
export function mainMenuKeyboard(): InlineKeyboard {
  return new InlineKeyboard()
    .text('🛍️ 选购套餐', 'cat:root')
    .text('📦 我的订单', 'orders:list')
    .row()
    .text('❓ 使用帮助', 'help');
}

/** 分类列表键盘 */
export function categoriesKeyboard(categories: Category[]): InlineKeyboard {
  const kb = new InlineKeyboard();
  categories.forEach((c) => kb.text(c.name, `cat:${c.id}`).row());
  kb.text('🏠 主菜单', 'menu:home');
  return kb;
}

/** 分类下商品列表键盘 */
export function productsKeyboard(products: Product[], categoryId: number): InlineKeyboard {
  const kb = new InlineKeyboard();
  products.forEach((p) => {
    kb.text(`${p.name} — $${p.price.toFixed(2)}`, `prod:${p.id}`).row();
  });
  kb.text('⬅️ 返回', 'cat:root');
  return kb;
}

/** 商品详情键盘 */
export function productDetailKeyboard(product: Product): InlineKeyboard {
  return new InlineKeyboard()
    .text('🛒 购买', `buy:${product.id}`)
    .text('⬅️ 返回', 'cat:root');
}

/** 下单页键盘（数量调整 + 确认） */
export function orderKeyboard(product: Product, qty: number): InlineKeyboard {
  return new InlineKeyboard()
    .text('➖', `qty:${product.id}:-1`)
    .text(`数量: ${qty}`, 'qty:noop')
    .text('➕', `qty:${product.id}:1`)
    .row()
    .text('✅ 确认下单', `confirm:${product.id}:${qty}`)
    .row()
    .text('❌ 取消', 'cancel:order');
}

/** 我的订单列表键盘 */
export function ordersKeyboard(): InlineKeyboard {
  return new InlineKeyboard().text('🏠 主菜单', 'menu:home');
}

export const emptyKeyboard = new InlineKeyboard();
