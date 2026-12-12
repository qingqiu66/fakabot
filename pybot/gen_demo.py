"""生成管理后台示例 HTML（用于 UI 规范检查与预览）。"""
import db
import admin_web

db.get_conn()
s = db.count_stats()
orders = db.list_orders_all(5)

rows = ""
for o in orders:
    rows += (
        f"<tr><td data-label='订单号'>{o['order_no']}</td>"
        f"<td data-label='商品'>{o['product_name']}</td>"
        f"<td>${o['amount']:.2f}</td></tr>"
    )

content = (
    "<h2>概览</h2><p class='sub'>FakaBot 运营数据总览</p>"
    "<div class='kpis'>"
    f"<div class='kpi lg-frost'><div class='v num'>{s['users']}</div><div class='k'>用户</div></div>"
    f"<div class='kpi lg-frost'><div class='v num'>{s['products']}</div><div class='k'>上架商品</div></div>"
    f"<div class='kpi lg-frost'><div class='v num'>{s['orders']}</div><div class='k'>订单</div></div>"
    f"<div class='kpi lg-frost'><div class='v num'>${s['revenue']:.2f}</div><div class='k'>已收金额</div></div>"
    "</div>"
    "<table class='table'><thead><tr><th>订单号</th><th>商品</th><th>金额</th></tr></thead>"
    f"<tbody>{rows}</tbody></table>"
)
html = admin_web.shell("overview", "概览", content)
open("static/admin-demo.html", "w", encoding="utf-8").write(html)
print("generated", len(html), "bytes")
