# 跨境情报雷达 · 分析页深色重设计规范

**版本 1.0 · 2026-06-17**
**方法**:设计评审工作流(3 发散方向 → 评分融合)+ 主线按几何约束精修。
以「材质景深」为骨架,嫁接「发光天文台」的雷达氛围/双层连线、「情报终端」的字体 scale/进度轨道/卡片排版。

---

## 0. 实现红线(对原稿的 3 处修正 —— 必须遵守)

原稿设计师不知道 `radar.ts` 里 `chipWidth()` 与节点渲染的几何耦合,以下三点**覆盖**原稿对应建议:

1. **节点字号 `fontSize` 不可硬编码** —— 必须继续用 `layoutGraph` 给的 `p.fontSize`(来自 `ringFont`:根 13.5 / 圈1 13 / 外圈递减)。`chipWidth()`(radar.ts:188)用 `ringFont` 估宽来排零重叠,硬编码 14/12 会让估宽失配 → 重叠。原稿的 14px/12px 仅作"目标观感",实测已接近,**保持动态**。
2. **节点 padding/尺寸不可动** —— `px-3.5`(14px)、`min-h-[44px]`、盲点 6px 圆点 + `gap-1.5`,全被 `chipWidth = 28 + textWidth + (blind?12:0)` 写死。**保持现状**,只改颜色/底/border/辉光/字重。
3. **连线入场 `strokeDashoffset` 暂不做** —— 边是 `<line>` 元素,做逐边 pathLength 描边入场复杂度/风险高,收益低。改用**双层 line 重绘(粗辉光底 + 细实线)+ Viridian 配色**达成观感,零风险。

> 节点上**只允许改**:color / background / border-color(宽度保持 ~1px)/ box-shadow 辉光 / 圆角 / motion 缓动。辉光在盒外,不影响布局。市场多色染色(`marketColor` 的 HSL)是功能性语义,保留。

---

## 1. 设计哲学 & 氛围

**定调**:一台运行于暗房中的情报终端——铬绿冷光从圆心向外衰减,左侧卡架浮在近黑幕布前一层,节点是悬浮的发光体,整页只有一种颜色的两种形态:静默与激活。

**关键词**:`景深分层` · `克制辉光` · `声呐感` · `电影幕布` · `单色点缀纪律` · `留白呼吸`

**核心原则**:
- 层级靠 **surface 色差 + shadow** 表达,不靠堆灰线
- Viridian 只出现在「激活 / 状态 / 指引」位置,不做面填充
- 辉光是语义:根节点(常驻)> 盲点(脉冲)> hover(触发)> 其余无辉光
- 雷达为绝对主角,左栏主动后退压暗

---

## 2. 新增 Token(追加到 index.css,以 `:root` 块承载,经 `var()` 内联消费)

```css
/* ─ Elevation · Surface 色阶 ─ */
--surface-0:  #0B1A17;               /* = --color-night,页面基底 */
--surface-1:  #0D1E1A;               /* 左栏底板(比 night 略亮一档,成独立面) */
--surface-2:  #112318;               /* 需求卡 / 图例容器 / 扩展节点底 */
--surface-3:  #172C21;               /* hover 浮起 */
--surface-radar: #080F0D;            /* 雷达视口(比 night 深,沉入幕布) */
--surface-glass: rgba(13,30,26,.80); /* 缩放控制条 */

/* ─ Border ─ */
--border-subtle:   rgba(255,255,255,.05);
--border-default:  rgba(255,255,255,.09);
--border-lift:     rgba(255,255,255,.15);
--border-brand:    rgba(79,179,158,.22);
--border-brand-hi: rgba(79,179,158,.50);
--border-inset:    rgba(255,255,255,.10);   /* 顶部受光高光 */

/* ─ Shadow(染 night 色相,禁纯黑) ─ */
--shadow-1: 0 1px 3px rgba(6,18,15,.40), 0 1px 2px rgba(6,18,15,.25);
--shadow-2: 0 4px 12px rgba(6,18,15,.55), 0 2px 4px rgba(6,18,15,.30);
--shadow-3: 0 12px 32px rgba(6,18,15,.70), 0 4px 8px rgba(6,18,15,.45);

/* ─ Viridian 辉光 ─ */
--glow-root:        0 0 0 1px rgba(79,179,158,.50), 0 0 12px 2px rgba(79,179,158,.22), 0 0 28px 6px rgba(23,107,92,.12);
--glow-root-hover:  0 0 0 1px rgba(79,179,158,.70), 0 0 20px 4px rgba(79,179,158,.30), 0 0 40px 10px rgba(23,107,92,.16);
--glow-node-hover:  0 0 0 1px rgba(79,179,158,.40), 0 0 14px 2px rgba(79,179,158,.20), 0 4px 12px rgba(6,18,15,.60);
--glow-blind-idle:  0 0 0 1px rgba(180,121,31,.40), 0 0 10px 2px rgba(180,121,31,.14);
--glow-blind-pulse: 0 0 0 1px rgba(180,121,31,.58), 0 0 16px 4px rgba(180,121,31,.22);
--glow-brand-btn:   inset 0 1px 0 rgba(255,255,255,.10), 0 0 18px rgba(23,107,92,.40);

/* ─ 圆角刻度(六档) ─ */
--radius-xs: 6px; --radius-sm: 10px; --radius-md: 14px; --radius-lg: 20px; --radius-xl: 28px;

/* ─ 语义文字色 ─ */
--text-primary:   rgba(245,245,247,.92);
--text-secondary: rgba(245,245,247,.55);
--text-tertiary:  rgba(245,245,247,.30);
```

字体 scale 沿用现有 `--font-disp / --font-sans / --font-mono`;字号节奏:水印/编号 10px(mono)、图例/扩展 12px、卡片正文/按钮 14px、左栏标题 18–20px(disp)。字距:mono 标签 `0.04em~0.10em`,disp 标题 `-0.03em`。

---

## 3. 基底氛围层

页面根容器在 `--surface-0` 上叠极淡顶光:
```css
background-image: radial-gradient(ellipse 75% 45% at 50% -5%, rgba(23,107,92,.07) 0%, transparent 65%);
```
雷达视口内叠两层(`pointer-events:none; z-index:0; inset-0`,纯 CSS 背景,不含 filter):
- **圆心能量源**:`radial-gradient(ellipse 55% 55% at 50% 50%, rgba(23,107,92,.07), rgba(23,107,92,.03) 35%, transparent 65%)`
- **四角 Vignette**:`radial-gradient(ellipse 88% 88% at 50% 50%, transparent 38%, rgba(5,10,9,.60) 100%)`

---

## 4. 顶部步骤条 HUD

由「单标签轮播」升级为**克制的进度面包屑**(仍后退,不抢戏):
- 容器 `bg rgba(11,26,23,.80)`,底边 `1px rgba(23,107,92,.10)`(Viridian 极淡),**无 backdrop-filter**。
- 五阶段(`00 等待 / 01 分词 / 02 清洗 / 03 发射 / 04 成网`)以 mono 小字 + `›` 分隔横排;状态三态:
  - 当前 = `--text-primary` + 6px 脉冲绿点(`step-pulse` 仅 box-shadow)
  - 已完成 = `--color-brandd` 字 + 实绿点(opacity .65)
  - 未到达 = `--text-tertiary` + 灰点(`--color-muted` opacity .45)
- 底部 2px **进度轨道**(绝对定位):宽度按 phase 映射 `idle 0% / shred 20% / clean 45% / reveal 70% / web 100%`,`linear-gradient(90deg, brand, brandd 60%, transparent)`,`transition: width .6s [.16,1,.3,1]`。
- 右侧 mono 10px 元信息:`web` 阶段显示 `N 节点 · M 市场`。

---

## 5. 左需求栏(w-[300px] 锁定)

升级为**独立浮起面板**:`bg --surface-1` + 右边框 `--border-default` + 向右景深阴影 `2px 0 16px rgba(6,18,15,.55)`。
- **标题**「我的需求」disp 18–20px semibold;计数用 **徽标**:`bg rgba(23,107,92,.18)` + `border --border-brand` + brandd 字 + 胶囊。
- **需求卡**:`bg --surface-2` + `--border-default` + `--radius-sm` + `--shadow-1` + 顶部 inset 高光;**左侧 2px Viridian 竖条**(渐变上下淡出)。hover → `--surface-3` + `--border-lift` + `--glow-node-hover` + `translateY(-1px)`。删除键默认 `opacity:0`,hover 卡片淡入,自身 hover 变语义红(替换现在常驻的 🗑 emoji)。
- **加句输入框**:胶囊,`bg --surface-2` + 内凹 inset 阴影;focus → border brandd + `0 0 0 3px rgba(79,179,158,.12)` 柔光环。
- **图例**:收进 `--surface-2` 小卡,mono 标题「节点图例」;点规格:产品根=绿实心带微光 / 扩展=空心白圈 / 盲点=琥珀描边带微光 / 各市场=染色。
- **保存主按钮**:`linear-gradient(160deg, brandh, brand)` + `--glow-brand-btn` + 近黑绿字;hover 提亮 + `translateY(-1px)`,active 下沉。
- **重新开始**:幽灵按钮,透明底 + `--border-default`;hover → border brand + 字提亮 + 图标转 brandd。

---

## 6. 雷达视口

容器 `bg --surface-radar(#080F0D)` + `--radius-md` + `--border-subtle`;外壳浮起 `--shadow-3` + 顶部 inset 高光 + `inset 0 0 1px rgba(79,179,158,.06)`(Viridian 极淡内描边)。顶部 55% 宽冷光发丝线(伪元素,与 HUD 进度线呼应)。

---

## 7. 同心环 + 中心锚点

- 同心环改用 `--color-brandh(#2E8F7C)` 描边 + **由内向外 opacity 衰减**(声呐感):内 .22 → .12 → .07 → .04;线宽 1 → .6 递减。准星线 `rgba(46,143,124,.05)` 虚线 `3 9`。
- 整个 `<g class="rings">` 挂极轻 `feGaussianBlur stdDeviation=.8`(只在静态环组,**绝不**挂节点)。
- 中心锚点(多根):收进 `bg rgba(8,15,13,.80)` + `border rgba(79,179,158,.18)` 小卡 + 双层外扩散环 box-shadow;`RADAR` mono brandd 字 + `N 个方向` 灰字。

---

## 8. 连线(双层叠加,无 filter)

每条边渲染**两条 line**:底层 `stroke rgba(79,179,158,.08) width 3.5`(辉散)+ 上层 `stroke rgba(79,179,158,.24) width 1.2`(实线),`strokeDasharray` 沿用 `dashFor(strength)` 不变。
hover 激活:底层 `.16/width5`,上层 `#4FB39E/.85/width1.8`,marker 由灰转 brandd。`transition: stroke/stroke-width .18s`。

---

## 9. 四类节点 Chip(只改观感,几何见 §0)

- **根**:`linear-gradient(135deg, brandh, brand)` + `border --border-brand-hi` + 近黑字 + 常驻 `--glow-root`;hover → `--glow-root-hover`。
- **扩展**:`bg --surface-2` + `--border-default` + `--text-primary` + `--shadow-1`+inset 高光;hover → `--surface-3` + `--border-lift` + `--glow-node-hover` + 字提亮 mist。
- **盲点**:`bg rgba(180,121,31,.10)` + `border rgba(180,121,31,.42)` + 字 `#D4A855`(提亮保对比);6px 圆点带微光;常驻 `blind-pulse` 呼吸(仅 box-shadow);hover 加深并暂停脉冲。
- **地区**:市场 tint(HSL)做 border + 低透底 + hover tint 辉光环(用市场色,不用 Viridian,保持语义独立)。

---

## 10. 缩放控制条

`bg --surface-glass` + `backdrop-filter: blur(16px) saturate(160%)`(小面积静态 overlay,性能允许)+ `--radius-sm` + `--shadow-2`+inset 高光。按钮透明底 hover 微亮;百分比数字用 brandd 突显。

---

## 11. 动效缓动

- 节点入场:`opacity 0→1 + scale .72→1`,`duration .5`,`ease [.16,1,.3,1]`,delay `ring*.08 + idxInRing*.035`(根先,外圈最慢)。**禁 blur 入场**。
- 节点 hover:`scale 1.08` spring(stiffness 340 / damping 26),box-shadow 走 CSS transition .2s。
- 需求卡入场:`opacity 0→1 + x -10→0`,.32s。
- 步骤标签切换:`AnimatePresence`,y ±4,.22s。进度线 width .6s。
- 按钮 hover/active:纯 CSS,hover `translateY(-1px)`,active 下沉 .08s。

---

## 12. Do's & Don'ts

**Do's**
1. 层级靠 surface 色差(基底 `#0B1A17` / 左栏 `#0D1E1A` / 雷达 `#080F0D`),边界不靠线。
2. 辉光是语义:根常驻、盲点脉冲、可交互 hover 触发,其余 idle 无辉光。
3. Viridian 只做激活/状态/指引(脉冲点、进度线、竖条、徽标、focus 环、按钮、根、hover 环、环/线、缩放数字),不平铺背景。
4. mono 只给机器元信息(编号、统计、缩放数字、图例标题、水印);叙述文字一律 sans。
5. 圆角严格六档 `6/10/14/20/28/full`。
6. 阴影/辉光基础投影染 night 色相 `rgba(6,18,15,…)`,禁纯黑。
7. SVG filter 只挂静态 rings 组,节点/连线绝不挂。
8. 留白是一级决策:左栏子块间距 ≥20px,卡片内距 ≥16px。
9. 节点入场必 stagger,禁同帧爆出。
10. 声呐环由内向外衰减。

**Don'ts**
1. 节点 chip 禁 `filter:blur()` / `backdrop-filter`(移动元素,合成层爆炸)。
2. 禁第二强调色做装饰(蓝/紫/粉/青);市场 tint 与盲点琥珀是语义,不外扩。
3. 雷达视口整体禁 `backdrop-filter`;仅缩放条小 overlay 可用。
4. Viridian 禁大面积填充背景,只以细线/小点/渐变末端/文字/1px tint 出现。
5. 声呐环禁由外向内增强。
6. 步骤条禁做展示性加法(渐变底/多色点/加粗),它必须后退。
7. 禁用字重叠加代替颜色层级;≤12px mono 标签最大 `font-weight:500`,禁 700。
