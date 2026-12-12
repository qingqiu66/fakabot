export interface Category {
  id: number;
  name: string;
  sort: number;
}

export interface Product {
  id: number;
  category_id: number;
  name: string;
  description: string;
  flow_gb: number | null; // null = 无限流量
  days: number;
  price: number;
  currency: string;
  stock: number;
  active: number; // 1 = 上架
}

export type OrderStatus =
  | 'pending' // 已下单，待支付
  | 'paid' // 已支付，待发货
  | 'delivered' // 已发货
  | 'expired' // 已过期
  | 'refunded' // 已退款
  | 'cancelled'; // 已取消

export interface Order {
  id: number;
  order_no: string;
  user_id: number;
  product_id: number;
  product_name: string;
  qty: number;
  amount: number;
  currency: string;
  status: OrderStatus;
  created_at: number;
}
