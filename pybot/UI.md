# 管理后台 UI 规范落地（ui-interaction-spec v2.4.1）

外壳形态、材质、组件全部按 `ui-interaction-spec` 的 `references/console-shell.md` 契约重制，
数据密度与组件语汇参考 `scaffold-master`（珍珠玻璃后台）的 panel / field / table / tag / kv / empty 结构。
容器里没有构建步骤：样式是四份静态 CSS，页面由 aiohttp 渲染 HTML。

## 1. 文件分层

| 文件 | 职责 |
|---|---|
| `static/tokens.css` | 四级字号（44/22/15/12）、面与墨、单一强调色、语义色、圆角、影子、密度、铭牌/浮条（浅深各一套） |
| `static/liquid.css` | 液态玻璃材质五步 + 四个动效（模板原文件，暗色已按 R38 改成「透镜」） |
| `static/rail.css` | 桌面横向胶囊 rail（56 高、圆角 999、可收起、悬停气泡标签） |
| `static/console.css` | 外壳微调 + 组件库：panel / page-head / section / metric / card / kv / table / field / btn / tag / tabbar / sheet / toast / empty |
| `static/console.js` | 主题切换、标签栏滑块、`更多` Sheet（拖拽关闭 + 长按排序）、Toast、复制 |

引入顺序（`admin_web.shell` 里已固定）：`tokens → liquid → rail → console`，脚本 `liquid.js → rail.js → console.js`（全部 `defer`）。

## 2. 外壳

| 宽度 | 形态 |
|---|---|
| ≥861px | `.app` grid：`"rail top" / "glass glass"`；胶囊与工具胶囊都 `sticky; top:16px`；主面板 `.glass.panel.lg.lg--refr` 跨整行并 `min-width:0` |
| ≤860px | 顶部工具行压成一行 + 内容 + 底部 **4 格标签栏**（概览 / 商品 / 订单 / 更多），内容 `padding-bottom: calc(96px + safe-area)` |

- 手机第 4 格是「更多」：点开玻璃 Sheet（3 列宫格，110×78 起），装载 **支付 / 用户 / 分类 / 设置**。
- 进了溢出页，第 4 格的**图标和文字一起换成当前入口**，点它仍回到选项表；Sheet 里当前项有 `is-current` + `aria-current`。
- Sheet 支持下拉 >55% 关闭、Esc 关闭、遮罩点击关闭；宫格支持 380ms 长按 + 8px 死区拖动排序（顺序存 `localStorage`），`Alt+←/→` 为键盘等价。
- 标签栏选中滑块由 JS 定位（宽度/位移跟条目走），`prefers-reduced-motion` 下直接落位。

## 3. 组件约定

- **按钮**：`.btn` / `--primary`（唯一强调色）/ `--ghost` / `--danger`（红字，不铺色）/ `--sm`；`.rowbtn` 视觉 28、热区靠 `::after` 外扩到 36。
- **表单**：`.field` + `.field__label`（12px 常驻）+ 控件 36 高；所有控件 `appearance:none` + `border-radius` 同心；焦点用内描边而不是外框。
- **开关**：`.switch` 自绘（不再是浏览器原生 checkbox 方块），暗色下旋钮仍是白色。
- **表格**：表头 12px 常驻 sticky、行高 48、1px 细线分层；操作列 `.col-actions` 粘右；窄屏整表转卡片列表（`data-label` 作字段名）。
- **标签**：`.tag` + 6px 圆点 + 文字，颜色只表达状态（等/打/发/退/废），不做彩色底块。
- **读数**：`.metric` 44px 等宽数字（`tabular-nums`）；文本型读数用 `.metric--text` 降到 15px。
- **空态**：`.empty`（44px 圆底图标 + 一句话），不再出现"暂无数据"裸文本。
- **提示**：服务端 flash 改成底部胶囊 Toast，成功 4.2s 自动消失，失败保留到手动关闭。

## 4. 验收

```powershell
cd pybot
python snapshot_ui.py                                   # 渲染 16 个页面 + static 到 _ui_snapshot/
node <skill>/scripts/check-ui-spec.mjs _ui_snapshot      # R1–R39 门禁（24 个文件）
```

> 注意 `_ui_snapshot` 是相对 `pybot/` 的路径。在仓库根目录敲成 `pybot/_ui_snapshot` 也能过，
> 但在 `pybot/` 里再带一层前缀会扫到 0 个文件、给出假的 **0 / 0** —— 一定看打印的「文件数」是不是 24。

当前结果：**0 error / 0 warn**（exit 0）。人工验收按 `console-shell.md` §11 的三张截图：

1. 1440 宽：顶部条 + 胶囊（收起）+ 玻璃面板，能看见背后光斑透过玻璃；
2. 1440 宽：展开胶囊，文字齐全、滑块仍在激活项、无横向溢出；
3. 390 宽：底部 4 格标签栏 + 卡片列表，无汉堡、无横向滚动条。

浏览器实测（`getBoundingClientRect` 量的，不是"看着像"）：

| 项 | 判据 | 实测 |
|---|---|---|
| 胶囊图标 vs 圆底中心 | `\|Δx\| ≤ 1`、`\|Δy\| ≤ 1` | 六项全 **0.00 / 0.00** |
| 标签栏选中滑块 | 位移/宽度与条目一致 | `dLeft 0.00`、`dW 0.00` |
| 胶囊材质 | `backdrop-filter ≠ none` | `blur(30px) saturate(1.6) brightness(.84)` |
| 暗色分档 tint | 导航 ≤20% / 阅读面 45–65% | 导航 **18%**、面板 **52%** |
| 390 宽横向溢出 | `scrollWidth ≤ innerWidth` | 375 ≤ 390 |


已按 R38/R39 处理的两处易错点：

- 暗色玻璃 `--lg-bright: .84`（透镜压暗）+ 分档 tint（导航/工具 18%，阅读面 52%）+ `conic-gradient` 暖色亮边；
- 浅色主题里 `--plate-*` / `--float-*` 是**浅面**（与深色主题各用各的值），不会在白卡中间出现一块黑。

## 5. 豁免记录（写在原地）

| 规则 | 理由 |
|---|---|
| `R13-accent-budget` | `tokens.css` 里 ok/warn/danger 只用于状态文字与 6px 圆点，不做彩色块；唯一强调色是 `--accent` |
| `R7-dark-font-weight` | 暗色字重降档在 `tokens.css` 的 `[data-theme="dark"]` 块内统一声明，页面不重复 |
| `R5-split-guards` | 面板没有分屏：唯一的拖拽手柄是 `.textarea` 的右下角。对应动作仍在 `console.js`（`Escape` 关浮层、双击手柄高度归位），两处文件里都写了交叉注释 |
| `R8-tabular-nums` | 动态数字统一由 `.num` 与 `input[type="number"]` 提供等宽数字 |
