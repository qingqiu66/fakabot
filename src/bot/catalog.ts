import type { Context } from 'grammy';
import { listCategories, listProducts, getProduct, getCategory } from '../db/schema.js';
import { categoriesKeyboard, productsKeyboard, productDetailKeyboard, mainMenuKeyboard } from '../keyboards.js';
import { esc, money, flowLabel } from '../render.js';
import { render } from '../render.js';

const WELCOME = (firstName?: string) =>
  `👋 你好${firstName ? '，' + esc(firstName) : ''}！\n\n欢迎使用 <b>FakaBot</b> eSIM 发卡机器人。\n全球 eSIM 流量套餐，即买即用，自动发货。\n\n请选择下方功能 👇`;

export async function showMainMenu(ctx: Context): Promise<void> {
  await render(ctx, WELCOME(ctx.from?.first_name), mainMenuKeyboard());
}

export async function showCategories(ctx: Context): Promise<void> {
  const categories = listCategories();
  const text =
    `🌍 选择国家 / 地区：\n\n` +
    categories.map((c) => `• ${esc(c.name)}`).join('\n');
  await render(ctx, text, categoriesKeyboard(categories));
}

export async function showProducts(ctx: Context, categoryId: number): Promise<void> {
  const category = getCategory(categoryId);
  const products = listProducts(categoryId);
  if (!category) return showCategories(ctx);

  if (products.length === 0) {
    await render(ctx, `${esc(category.name)} 暂无上架套餐。`, categoriesKeyboard(listCategories()));
    return;
  }

  const text =
    `${esc(category.name)} 套餐列表：\n\n` +
    products
      .map(
        (p) =>
          `📶 <b>${esc(p.name)}</b>\n   流量 ${flowLabel(p.flow_gb)} · ${p.days} 天 · ${money(p.price, p.currency)}`
      )
      .join('\n\n') +
    `\n\n点击套餐查看详情 👇`;

  await render(ctx, text, productsKeyboard(products, categoryId));
}

export async function showProduct(ctx: Context, productId: number): Promise<void> {
  const product = getProduct(productId);
  if (!product) return showCategories(ctx);

  const stock = product.stock > 0 ? `${product.stock} 张` : '缺货';
  const text =
    `📶 <b>${esc(product.name)}</b>\n\n` +
    `📝 ${esc(product.description)}\n` +
    `🌐 流量：${flowLabel(product.flow_gb)}\n` +
    `📅 有效期：${product.days} 天\n` +
    `💰 价格：<b>${money(product.price, product.currency)}</b>\n` +
    `📦 库存：${stock}\n\n` +
    `点击「购买」开始下单 👇`;

  await render(ctx, text, productDetailKeyboard(product));
}
