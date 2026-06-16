# DESIGN.md

> 把数据界面当艺术品来拍 —— 苹果官网的克制叙事，承载一个跨境情报产品的专业可信。

适用范围：**首页 `/`、关键词联想页 `/customize`、定价页 `/upgrade`**。
Dashboard / Login 保持现有 Viridian 数据密度风格，仅做视觉对齐（字体、强调色、圆角），**不套巨幅留白**。

---

## 1. Visual Theme & Atmosphere

**Style**: Apple-inspired Editorial Minimal（苹果官网式克制叙事）
**Keywords**: 单色电影节奏 · 巨幅排版 · 极致留白 · 唯一强调色 · 产品即主角 · 系统字体 · 无边框 · 软阴影
**Tone**: 冷静、精密、可信、高级 — NOT 花哨、炫技、渐变滥用、卡片堆砌
**Feel**: 像走进一间只打一束顶光的画廊，每个 section 是一幕镜头，换底色就是换镜头；信息很满，四周很空。

**核心纪律（来自 apple.md，照搬其魂、替换其色）**
1. **单色电影节奏** —— 深墨绿近黑 `#0B1A17` ↔ 浅灰 `#F5F5F7` 交替；每次换底色 = 换一幕镜头。
2. **唯一强调色** —— 全站只有 Viridian `#176B5C` 一种彩色，且**只给交互元素**（CTA / 链接 / focus / 活跃态）。
3. **巨幅排版 + 极致留白** —— hero 标题 `clamp(40px,6vw,68px)`、行高压到 1.08、负字距；section 近满屏，文字紧、四周空。
4. **产品即主角** —— 我们没有实体产品，主角换成**自家 Dashboard UI**（情报卡片 / 可信度 ▰▰▰▱ 槽 / 政策时间轴）放在纯色场上，当成艺术品来拍。

**Interaction Tier**: **L2 强叙事 + 1 个 L3 hero 时刻**
**Dependencies**: 复用项目已装的 **Motion（motion/react）** 做 `whileInView` 滚动 reveal + 原生 `IntersectionObserver`；hero 的 L3 时刻用**纯 CSS `clip-path` mask reveal**（一次性、性能 ⭐）。**不引入 GSAP / Lenis / WebGL** —— 真苹果就是不炫技，克制是高级感的来源。

---

## 2. Color Palette & Roles

> 落地实现：这些变量映射到 Tailwind v4 `@theme` token（`src/index.css`），组件统一用 utility class（`bg-mist` / `text-ink` / `text-brand`）引用，**零硬编码 hex**。

```css
:root {
  /* Backgrounds —— 苹果双底色节奏 */
  --mist: #F5F5F7;          /* 浅灰 section：信息幕、开阔感（苹果原值） */
  --night: #0B1A17;         /* 深墨绿近黑 section：沉浸幕（代替苹果纯黑，品牌同源） */
  --surface: #FFFFFF;       /* 卡片 / 容器 */
  --surface-alt: #FAFAFB;   /* 次级表面、输入框底 */

  /* Borders（苹果几乎不用边框，仅发丝线分隔） */
  --line: #E6EBEA;          /* 浅底发丝分隔线 */
  --line-dark: rgba(255,255,255,.12); /* 暗底分隔线 */

  /* Text on light */
  --ink: #1D1D1F;           /* 主文字（苹果近黑） */
  --ink-2: rgba(29,29,31,.72); /* 正文 / 描述 */
  --ink-3: rgba(29,29,31,.48); /* 标签 / 辅助 */

  /* Text on dark */
  --snow: #FFFFFF;          /* 暗底主文字 */
  --snow-2: rgba(255,255,255,.72); /* 暗底正文 */
  --snow-3: rgba(255,255,255,.48); /* 暗底辅助 */

  /* Accent —— 唯一彩色 Viridian */
  --brand: #176B5C;         /* CTA / 链接 / focus / 活跃 */
  --brand-hover: #2E8F7C;   /* hover 提亮 */
  --brand-on-dark: #4FB39E; /* 暗底上的链接，提高亮度保证对比 */

  /* RGB variants for rgba() */
  --night-rgb: 11,26,23;
  --brand-rgb: 23,107,92;
  --ink-rgb: 29,29,31;

  /* 可信度分层（仅 Dashboard 对齐用，首页/定价页基本不出现） */
  --t-off: #0E3D35;   /* 官方 */
  --t-auth: #3E726A;  /* 权威 */
  --t-local: #94A3B8; /* 地方 */
  --t-self: #CBD8D4;  /* 自媒体 */

  /* Semantic */
  --success: #176B5C;
  --error: #B4503A;
  --warning: #B4791F;
}
```

**Color Rules:**
- 所有颜色通过 CSS 变量 / Tailwind token 引用，组件内**禁止硬编码 hex**。
- **唯一强调色铁律**：除 Viridian 外不得出现第二种彩色；徽章、图标、状态点全部走中性灰阶或 Viridian 透明度。
- 深色 section 用 `--night`（深墨绿），**不用纯黑**——纯黑太消费电子，墨绿与品牌同源更"情报终端"。
- 暗底链接用 `--brand-on-dark`（更亮），保证 WCAG AA 对比。

---

## 3. Typography Rules

**字体策略（苹果 DNA）**：苹果官网用 **SF Pro（英文）+ 苹方 PingFang SC（中文）**。Web 上通过系统字体栈调用——在 Mac / iPhone 上**直接渲染成真 SF Pro + 苹方（= 苹果中国官网同款）**，其他平台优雅回退。因此 display 字体**弃用 Outfit**，改用系统栈；中文保留 Noto Sans SC 的 `@import` 作为 Windows/Linux 的 fallback；数字 / 代码保留 JetBrains Mono。

```css
/* 仅为非苹果设备提供中文 fallback；英文走系统 SF/Inter，不再 @import 第三方西文字体 */
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

--font-sans: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Noto Sans SC", system-ui, sans-serif;
--font-disp: -apple-system, BlinkMacSystemFont, "SF Pro Display", "PingFang SC", "Noto Sans SC", system-ui, sans-serif;
--font-mono: "JetBrains Mono", ui-monospace, "SF Mono", Menlo, monospace;
```

| Role | Font | Size | Weight | Line Height | Letter Spacing |
|------|------|------|--------|-------------|----------------|
| Hero H1 | disp | `clamp(40px,6vw,68px)` | 600 | 1.08 | -0.02em |
| Section H2 | disp | `clamp(30px,4vw,46px)` | 600 | 1.1 | -0.015em |
| H3 / Tile | disp | 22px | 600 | 1.18 | -0.01em |
| Lead（hero 副标题） | sans | `clamp(17px,1.6vw,21px)` | 400 | 1.5 | -0.01em |
| Body | sans | 16px | 400 | 1.6 | normal |
| Body 中文长读 | sans | 16px | 400 | 1.75 | 0.01em |
| Label / Eyebrow | mono | 12px | 500 | 1.4 | 0.08em（大写小标） |
| Caption | sans | 13px | 400 | 1.5 | normal |
| Mono / 数字 | mono | inherit | 500 | — | `font-variant-numeric: tabular-nums` |

**Typography Rules:**
- 标题层级靠 `font-disp`（系统 SF/苹方）+ 紧行高 + 负字距制造"机器切割"的精密感。
- 中文正文行高 ≥ 1.6（长读 1.75）、`letter-spacing: 0.01em`，正文字号 ≥ 16px。
- Eyebrow 小标用 mono 大写 + `letter-spacing: 0.08em`，呼应"情报终端"气质。
- 数字（指标、价格、时间）一律 `tabular-nums` 等宽对齐。
- **NEVER use**: Outfit / Inter 作为中文显示字体（让系统回退到苹方）、衬线体、weight ≥ 800、任何装饰性字体。

**Text Decoration（按 text-decoration-rules.md 决策表，风格=极简克制）:**
- Hero H1：**无渐变、无投影**。强调词用 `color: var(--brand)`（同字体改色，不混排其他字体）。
- Section H2：**无渐变、无投影**。
- 正文 p：无任何装饰。
- 唯一允许：Eyebrow 小标下方 2px Viridian 短下划线（可选）。

---

## 4. Component Stylings

### Buttons

```css
/* 主 CTA —— 填充 Viridian（苹果 Buy 按钮的位置） */
.btn-primary {
  background: var(--brand);
  color: #fff;
  font: 500 16px/1 var(--font-sans);
  padding: 13px 26px;
  border-radius: 980px;            /* 苹果胶囊 */
  border: 1px solid transparent;
  transition: background .2s ease, transform .12s ease;
}
.btn-primary:hover  { background: var(--brand-hover); }
.btn-primary:active { transform: translateY(1px); }
.btn-primary:focus-visible { outline: 2px solid var(--brand); outline-offset: 3px; }
.btn-primary:disabled { opacity: .45; cursor: not-allowed; }

/* 次级 —— 描边胶囊（苹果 "了解更多" / Learn more） */
.btn-ghost {
  background: transparent;
  color: var(--brand);
  font: 500 16px/1 var(--font-sans);
  padding: 13px 26px;
  border-radius: 980px;
  border: 1px solid color-mix(in srgb, var(--brand) 45%, transparent);
  transition: border-color .2s ease, background .2s ease;
}
.btn-ghost:hover  { border-color: var(--brand); background: rgba(var(--brand-rgb),.05); }
.btn-ghost:focus-visible { outline: 2px solid var(--brand); outline-offset: 3px; }

/* 暗底变体（night section 上） */
.btn-ghost--dark { color: var(--brand-on-dark); border-color: rgba(255,255,255,.28); }
.btn-ghost--dark:hover { border-color: #fff; background: rgba(255,255,255,.08); }

/* 文字链接 CTA —— "了解更多 ›"（苹果签名内联链接） */
.link-cta { color: var(--brand); font-weight: 500; }
.link-cta::after { content: " ›"; transition: margin .2s ease; }
.link-cta:hover { text-decoration: underline; }
.link-cta:hover::after { margin-left: 3px; }
```

### Cards（苹果：无边框、靠背景对比，阴影极少）

```css
.card {
  background: var(--surface);
  border-radius: 18px;             /* 苹果大圆角范围（12–18px） */
  padding: 28px;
  border: none;
  box-shadow: none;                /* 默认无阴影，靠 mist 底与白卡的对比分层 */
  transition: box-shadow .25s ease, transform .25s ease;
}
.card:hover { box-shadow: rgba(var(--ink-rgb),.10) 0 8px 36px; transform: translateY(-2px); }
.card:focus-within { outline: 2px solid var(--brand); outline-offset: 2px; }

/* 暗底卡片 */
.card--dark { background: rgba(255,255,255,.04); }
.card--dark:hover { background: rgba(255,255,255,.07); box-shadow: none; }
```

### Navigation（苹果玻璃，悬浮于内容之上）

```css
.nav {
  position: sticky; top: 0; z-index: 50;
  height: 52px;
  background: rgba(245,245,247,.72);
  backdrop-filter: saturate(180%) blur(20px);   /* 苹果玻璃，blur ≤ 20 */
  -webkit-backdrop-filter: saturate(180%) blur(20px);
  border-bottom: 1px solid var(--line);
  transition: background .3s ease, border-color .3s ease;
}
/* 滚过 hero 后 / 处于暗 section 上方时切换为暗玻璃 */
.nav--dark {
  background: rgba(var(--night-rgb),.72);
  border-bottom-color: var(--line-dark);
}
.nav a { color: var(--ink-2); font: 400 13px/1 var(--font-sans); transition: color .2s; }
.nav a:hover { color: var(--ink); }
.nav--dark a { color: var(--snow-2); }
.nav--dark a:hover { color: var(--snow); }
```

### Links

```css
.link { color: var(--brand); text-decoration: none; transition: color .2s; }
.link:hover { color: var(--brand-hover); text-decoration: underline; text-underline-offset: 3px; }
.link:focus-visible { outline: 2px solid var(--brand); outline-offset: 2px; border-radius: 2px; }
```

### Tags / Badges（中性灰阶，唯一彩色让位给 CTA）

```css
.badge {
  display: inline-flex; align-items: center; gap: 6px;
  font: 500 12px/1 var(--font-mono);
  letter-spacing: .04em;
  padding: 6px 10px;
  border-radius: 8px;
  background: rgba(var(--ink-rgb),.05);
  color: var(--ink-2);
}
/* 联想关键词 chip（/customize 页用），Viridian 弱填充 */
.chip {
  font: 500 13px/1 var(--font-sans);
  padding: 8px 14px;
  border-radius: 980px;
  background: rgba(var(--brand-rgb),.06);
  color: var(--brand);
  border: 1px solid rgba(var(--brand-rgb),.16);
}
```

### Input（首页尾页 + /customize 关键词输入）

```css
.field {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 16px 18px;
  font: 400 17px/1.4 var(--font-sans);
  color: var(--ink);
  transition: border-color .2s ease, box-shadow .2s ease;
}
.field::placeholder { color: var(--ink-3); }
.field:focus { outline: none; border-color: var(--brand); box-shadow: 0 0 0 3px rgba(var(--brand-rgb),.12); }
```

---

## 5. Layout Principles

**Container:**
- 标准容器：`max-width: 1120px`，左右 padding 24px（移动 20px）。
- 窄容器（hero 文案 / 长读正文）：`max-width: 720px`，居中。
- Section 满宽底色块通铺到视口边缘（`width: 100%`），内容块在容器内居中——**底色块全宽、内容居中**是苹果节奏的关键。

**Spacing Scale:**（8px 基准）
- Section 垂直 padding：`clamp(80px,12vh,140px)`（每幕近满屏呼吸）。
- 内容块间距：48–64px。
- 卡片内 padding：28px。
- 元素间：8 / 12 / 16 / 24 / 32 / 48。

**Grid:**
```css
.grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 24px; }
.grid-2 { display: grid; grid-template-columns: repeat(2, 1fr); gap: 24px; }
@media (max-width: 860px)  { .grid-3 { grid-template-columns: 1fr 1fr; } }
@media (max-width: 600px)  { .grid-3, .grid-2 { grid-template-columns: 1fr; } }
```

---

## 6. Depth & Elevation

| Level | Treatment | Use |
|-------|-----------|-----|
| Flat (0) | 无阴影，纯背景色 | 所有 section、文字块——默认状态 |
| Color-contrast | 白卡浮在 `--mist` 底 / 半透明白卡浮在 `--night` 底 | 卡片分层主要靠这个，**不靠阴影** |
| Soft Lift | `rgba(29,29,31,.10) 0 8px 36px` | 卡片 hover、"产品照"浮起 |
| Nav Glass | `backdrop-filter: saturate(180%) blur(20px)` | 悬浮导航——苹果签名玻璃 |
| Focus | `outline: 2px solid var(--brand)` + `offset` | 所有可交互元素键盘 focus |

**阴影哲学**：苹果极少用阴影。全站默认无阴影，分层靠 `mist↔night↔白卡` 的背景对比；仅卡片 hover 与 hero "产品照"用一层柔和宽阴影（offset + 大 blur，模拟柔光打在实物下方）。**禁止多层阴影、纯黑硬阴影。**

---

## 7. Animation & Interaction

**Motion Philosophy**: 克制优雅，只动 `opacity` 与 `transform`；进场一次性，滚动不劫持；宁可少一个动效，也不要躁。
**Tier**: L2 强叙事 + 1 个 L3 hero 时刻

### Dependencies
复用项目已装的 `motion`（motion/react）。不新增 GSAP / Lenis / 任何 WebGL 库。

### Base Setup
原生平滑滚动即可，**不劫持滚动**：
```css
html { scroll-behavior: smooth; }
```

### Entrance Animation（首屏一次性）
```css
@keyframes rise { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }
.rise { animation: rise .6s cubic-bezier(.16,1,.3,1) both; }
/* hero 内多元素用 animation-delay 阶梯：0 / 80 / 160 / 240ms */
```

### L3 Hero 时刻 —— "产品照" mask reveal（纯 CSS，一次性，性能 ⭐）
hero 右侧/下方的 Dashboard 截图随首屏揭幕：
```css
@keyframes mask-reveal {
  from { clip-path: inset(0 0 100% 0); transform: translateY(24px) scale(.98); opacity: 0; }
  to   { clip-path: inset(0 0 0 0);    transform: none;                       opacity: 1; }
}
.hero-shot { animation: mask-reveal .9s cubic-bezier(.16,1,.3,1) .2s both; }
```

### Scroll Behavior（L2，Motion whileInView）
每个 section 进入视口时 fadeInUp；相邻元素 stagger：
```jsx
// 复用为通用包装：<Reveal delay={0.08*i}>...</Reveal>
import { motion } from 'motion/react'
const reveal = {
  hidden: { opacity: 0, y: 24 },
  show:   { opacity: 1, y: 0, transition: { duration: .6, ease: [.16,1,.3,1] } },
}
// <motion.div variants={reveal} initial="hidden" whileInView="show" viewport={{ once: true, margin: '-12%' }} />
```
- **导航变色**：滚过 hero（或进入 night section）时给 `.nav` 加 `.nav--dark`（IntersectionObserver 监听 hero 哨兵元素）。
- **轻视差**：hero "产品照"随滚动 `translateY` 慢 8–12%（`useScroll` + `useTransform`，rAF 驱动，**不用 useState**）。
- **数字爆发**：指标条数字用现有 `useCountUp` 在进入视口时 count-up。

### Hover & Focus States
- 卡片：hover 上浮 2px + 柔和阴影；`focus-within` 描边。
- 按钮 / 链接 / chip：见 §4，全部含 hover + `:focus-visible`。
- 触摸设备（`@media (hover: none)`）禁用上浮，只保留 active 反馈。

### Special Effects
- **不用**自定义光标、不用 WebGL、不用 pin-scrub。1 个 hero mask reveal 即全站唯一 L3 时刻。

### Reduced Motion
```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
  .hero-shot { clip-path: none; opacity: 1; transform: none; }
  html { scroll-behavior: auto; }
}
```

---

## 8. Do's and Don'ts

### Do
- 用系统字体栈（`-apple-system` + 苹方）—— 苹果设备上即真 SF Pro + 苹方。
- 让 `--mist`（浅灰）与 `--night`（深墨绿）交替做 section 底色，每换一次底色就是换一幕镜头。
- Viridian 只给交互元素，其余全走中性灰阶。
- hero 标题压紧行高（1.08）+ 负字距，制造"机器切割"的精密感。
- 底色块通铺全宽、内容块容器内居中。
- CTA 用 980px 胶囊；卡片 12–18px 大圆角；徽章 8px。
- 数字一律 `tabular-nums`。
- 进场动效一次性，滚动用原生平滑，永远提供 `prefers-reduced-motion` 降级。

### Don't
- ❌ 不引入第二种彩色（整个色彩预算只给 Viridian）。
- ❌ 不给标题加渐变 / 投影（极简克制风的红线）。
- ❌ 不用纯黑做暗 section（用深墨绿 `--night`）。
- ❌ 不用边框分隔卡片（靠背景对比；仅发丝线 `--line` 做分隔）。
- ❌ 不用多层阴影 / 纯黑硬阴影（全站默认无阴影）。
- ❌ 不让中文回退到 Outfit / Inter（必须落到苹方 / Noto Sans SC）。
- ❌ 不上 WebGL / 自定义光标 / 滚动劫持 / pin-scrub（真苹果不炫技）。
- ❌ 不把巨幅留白套到 Dashboard（数据应用要密度，范围外）。
- ❌ 不居中正文（仅标题 / hero 居中，正文左对齐）。
- ❌ 不用 emoji 当图标（用 @phosphor-icons / 内联 SVG）。

---

## 9. Responsive Behavior

**Breakpoints:**
| Name | Width | Key Changes |
|------|-------|-------------|
| Desktop | > 1024px | 全布局，hero 68px，3 列网格 |
| Tablet | 600–1024px | hero 40–48px，3 列降 2 列，section padding 收窄 |
| Mobile | < 600px | hero `clamp` 落到 ~32px，全部单列，CTA 全宽，导航收为汉堡/精简 |

**Touch Targets:** 最小 44×44px；CTA 移动端 `width:100%` 或 ≥ 48px 高。
**Collapsing Strategy:** 底色块在所有断点保持全宽（电影节奏不断）；"产品照"等比缩放不裁切；hero 文案与图从并排 → 上下堆叠。

```css
@media (max-width: 600px) {
  .btn-primary, .btn-ghost { width: 100%; text-align: center; }
  section { padding-top: 80px; padding-bottom: 80px; }
}
```

---

## 附：页面结构与动线（Phase C 蓝图）

### 路由
| 路由 | 页面 | 风格 |
|------|------|------|
| `/` | 首页（苹果风叙事） | 本规范 |
| `/customize` | **关键词联想页（新增）** | 本规范，单屏聚焦 |
| `/upgrade` | 定价页 | 本规范 |
| `/login` | 软门禁 | 现有，仅视觉对齐 |
| `/dashboard` | 看板（免费/付费） | 现有数据密度，仅视觉对齐 |

### 首页 `/` —— 苹果式单色节奏（底色交替）
1. **Hero（night 暗幕）** — eyebrow「跨境外贸情报终端 · 墨西哥/拉美」+ 巨幅 H1「把你关心的外贸主题，变成持续更新的情报雷达」+ 一行副标 + 主/次 CTA。右下「产品照」= Dashboard UI（mask reveal，**全站唯一 L3 时刻**）。
2. **我们能给你什么（mist 亮幕）** — 3 段：完整中文摘要 / 关联脉络 / 政策时间轴。滚动 reveal。
3. **我们有什么（night 暗幕）** — 信源按可信度分层（▰▰▰▱ 当视觉主角）/ 覆盖全链路 / 一手来源。
4. **优势在哪儿（mist 亮幕）** — 需求驱动不灌水 / 历史回填+实时监测 / 省去西语门槛。
5. **尾页 CTA（night 暗幕，收尾镜头）** — 苹果式大标题收束「定制你自己的情报雷达」+ **关键词输入框** + 「生成我的雷达 ›」。提交 → 跳 `/customize?kw=...`。
6. Footer。

### 关键词联想页 `/customize` —— 单屏聚焦
- 顶部回显「为「{kw}」准备情报雷达」。
- AI **实时联想**：thinking（Viridian 心跳点 + 骨架）→ ready（EXPANSION 关键词 chips 阶梯浮现）。
- 「确认，生成我的雷达 ›」→ `/login?kw=...`；「重新输入」回退。
- 这页把原首页内嵌的 CustomizeBox 三态拆出来独立承载，动线更清晰。

### 定价页 `/upgrade` —— 苹果式对比
- 巨幅标题 + 免费 vs 专业版对比（无边框、靠 mist/白对比分层）。
- 假收款：QR 占位 + 「模拟支付成功」→ `/dashboard?upgraded=1`。

### 组件改造清单（Phase C）
- **新增**：`Reveal`（Motion whileInView 包装）、`Section`（带 tone=mist|night 的全宽底色块）、`HeroShot`（产品照 mask reveal）、`CustomizePage`（/customize）。
- **改造**：`Header`（玻璃 + 滚动变暗）、`Landing`（重构为 5 幕单色节奏）、`UpgradePage`（苹果式对比）。
- **拆分**：`CustomizeBox` → 首页尾页只留输入框（idle），联想三态搬到 `/customize`。
- **token 调整**（`src/index.css` @theme）：新增 `--color-mist/--color-night/--color-brand-on-dark`；`--font-disp`/`--font-sans` 前置 `-apple-system`；弃用 Outfit `@import`。
