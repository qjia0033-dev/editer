import { useState, type ReactNode } from "react"
import { ArrowRight, Check, ClipboardCheck, Grid2x2, Hash, Lock } from "lucide-react"
import { APP, FIXES, Footer, Logo, Mark, PIPELINE, PLAT, Window } from "@/shared"

/* Notion AI 风格（notion.com/product/ai）：左大粗标题 + 右墨线插画、实心蓝 + 浅蓝按钮、
 * 一排功能标签切换下面带纸纹的大色块、每段「标题 + 一句话 + 了解更多 → + 右边小墨线头像」再接大色块里的产品窗口。
 * 插画是按这个画法新画的原创角色（public/ink），产品图都是工作台真实截图（public/app）。 */

const INK = "#191919"
const BODY = "#4B4B4B"
const BLUE = "#0B6FDE"

// 纸张颗粒：SVG 噪点叠在色块上
const GRAIN = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='200' height='200'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 .22 0'/%3E%3C/filter%3E%3Crect width='200' height='200' filter='url(%23n)'/%3E%3C/svg%3E")`

function Panel({ color, children, className = "" }: { color: string; children: ReactNode; className?: string }) {
  return (
    <div className={`relative overflow-hidden rounded-[14px] ${className}`} style={{ backgroundColor: color, backgroundImage: GRAIN }}>
      {children}
    </div>
  )
}

function Btn({ children, href = APP, light }: { children: ReactNode; href?: string; light?: boolean }) {
  return (
    <a href={href} className={`inline-flex items-center gap-1.5 rounded-[8px] px-4 py-2.5 text-[15px] font-semibold transition-colors ${light ? "bg-[#E8F1FD] text-[#0B6FDE] hover:bg-[#DCEAFC]" : "bg-[#0B6FDE] text-white hover:bg-[#0A5FC0]"}`}>{children}</a>
  )
}

/* 首屏下面的功能标签：点哪个，下面色块里就换成哪张真实截图 */
const TABS = [
  { icon: Grid2x2, label: "文案矩阵", color: "#F7C9A8", img: "/app/n-matrix.png", note: { k: "tiktok", t: "TikTok 视频文案", d: "151 / 2200 字符 · 4 个话题 · 合规" } },
  { icon: Hash, label: "平台规则", color: "#A9DDD6", img: "/app/n-picker.png", note: { k: "taobao", t: "淘宝/天猫", d: "标题按字节算，汉字算 2" } },
  { icon: Lock, label: "数字核对", color: "#FCD97B", img: "/app/n-taobao.png", note: { k: "wechat", t: "数字锁", d: "原文 10 个数字，全部保留" } },
  { icon: ClipboardCheck, label: "团队审核", color: "#F6B0A6", img: "/app/n-review.png", note: { k: "xiaohongshu", t: "小红书笔记", d: "待审核 → 已通过 → 导出" } },
]

function Feature({ title, text, doodle, color, img, alt, wide, narrow }: { title: ReactNode; text: string; doodle: string; color: string; img: string; alt: string; wide?: boolean; narrow?: boolean }) {
  return (
    <section className="pt-28">
      <div className="flex items-end justify-between gap-8">
        <div>
          <h2 className="text-[34px] font-bold leading-[1.15] tracking-[-0.025em] md:text-[44px]" style={{ color: INK }}>{title}</h2>
          <p className="mt-4 max-w-[520px] text-[17px] leading-[1.6]" style={{ color: BODY }}>{text}</p>
          <a href={APP} className="mt-4 inline-flex items-center gap-1 text-[16px] font-medium hover:underline" style={{ color: BLUE }}>了解更多 <ArrowRight className="size-4" /></a>
        </div>
        <img src={doodle} alt="" className="hidden w-[120px] flex-none md:block" />
      </div>
      <Panel color={color} className="mt-8 px-6 pt-10 md:px-16 md:pt-14">
        <div className={`mx-auto ${wide ? "max-w-[980px]" : narrow ? "max-w-[460px]" : "max-w-[620px]"}`}>
          <Window src={img} alt={alt} bar={false} className="rounded-b-none" />
        </div>
      </Panel>
    </section>
  )
}

export default function NotionPage() {
  const [tab, setTab] = useState(0)
  const cur = TABS[tab]
  return (
    <div className="min-h-screen bg-white antialiased" style={{ color: INK }}>
      {/* 顶栏 */}
      <header className="sticky top-0 z-40 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-[60px] max-w-[1080px] items-center gap-8 px-6">
          <a href="#" className="flex items-center gap-2"><Logo size={26} /><span className="text-[17px] font-bold">人话</span></a>
          <nav className="mx-auto hidden gap-7 text-[15px] font-medium md:flex" style={{ color: BODY }}>
            <a href="#product" className="hover:text-black">产品</a>
            <a href="#platforms" className="hover:text-black">平台</a>
            
          </nav>
          <div className="ml-auto md:ml-0"><Btn>打开工作台</Btn></div>
        </div>
      </header>

      <main className="mx-auto max-w-[1080px] px-6">
        {/* 首屏：左字右图 */}
        <section className="grid items-center gap-8 pt-12 md:grid-cols-[1fr_1.05fr] md:pt-16">
          <div>
            <h1 className="text-[48px] font-extrabold leading-[1.05] tracking-[-0.035em] md:text-[68px]">你的多平台<br />文案小队</h1>
            <p className="mt-6 max-w-[440px] text-[19px] leading-[1.55]" style={{ color: BODY }}>
              一份素材，写成每个平台的文案。
            </p>
            <div className="mt-7 flex flex-wrap gap-2.5"><Btn>免费试用</Btn><Btn light href="#product">看看怎么用</Btn></div>
          </div>
          <img src="/ink/hero.png" alt="一位戴耳麦的内容编辑，身边是喇叭、手机、购物袋、放大镜和另一位写稿的同事" className="w-full" />
        </section>

        {/* 支持的平台（学 Notion 的客户 logo 行，这里放平台名，不用真实 logo） */}
        <section id="platforms" className="scroll-mt-20 pt-10 text-center">
          <div className="text-[13px] font-medium" style={{ color: BODY }}>支持 25 个平台</div>
          <div className="mt-5 flex flex-wrap items-center justify-center gap-x-10 gap-y-4">
            {["xiaohongshu", "tiktok", "facebook", "wechat", "shopee_my", "lazada_my", "taobao", "amazon"].map((k) => (
              <span key={k} className="flex items-center gap-2 text-[19px] font-bold tracking-[-0.01em]" style={{ color: "#2B2B2B" }}><Mark k={k} size={24} />{PLAT[k].name}</span>
            ))}
          </div>
        </section>

        {/* 功能标签 + 大色块 */}
        <section id="product" className="scroll-mt-20 pt-14">
          <div className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
            {TABS.map((t, i) => (
              <button key={t.label} onClick={() => setTab(i)}
                className={`flex flex-col items-start gap-3 rounded-[12px] px-4 py-3.5 text-left text-[16px] font-semibold transition ${tab === i ? "bg-white shadow-[0_0_0_1px_rgba(0,0,0,.1),0_4px_12px_-4px_rgba(0,0,0,.15)]" : "bg-[#F6F5F4] hover:bg-[#EFEEEC]"}`}>
                <t.icon className="size-5" style={{ color: BLUE }} />{t.label}
              </button>
            ))}
          </div>
          <Panel color={cur.color} className="mt-3 h-[300px] md:h-[520px]">
            <div className="absolute left-[14%] top-[9%] w-[100%] md:left-[22%] md:w-[88%]">
              <Window key={cur.img} src={cur.img} alt={`工作台截图：${cur.label}`} bar={false} />
            </div>
            <div className="absolute bottom-[10%] left-[4%] hidden w-[300px] rounded-[12px] bg-white p-4 shadow-[0_12px_30px_-10px_rgba(0,0,0,.3)] md:block">
              <div className="flex items-center gap-2.5 text-[15px] font-semibold"><Mark k={cur.note.k} size={26} />{cur.note.t}</div>
              <div className="mt-2 flex items-center gap-1.5 text-[14px]" style={{ color: BODY }}><Check className="size-4 text-[#1A9B5C]" />{cur.note.d}</div>
            </div>
          </Panel>
        </section>

        {/* 编辑部流水线 */}
        <section className="pt-28">
          <h2 className="text-[34px] font-bold leading-[1.15] tracking-[-0.025em] md:text-[44px]">从找选题，<br />到发出去</h2>
          <ol className="mt-10 grid grid-cols-2 gap-x-6 gap-y-8 border-t border-black/[.08] pt-8 md:grid-cols-6">
            {PIPELINE.map((s) => (
              <li key={s.n}>
                <div className="text-[13px] font-semibold" style={{ color: BLUE }}>{s.n}</div>
                <div className="mt-1.5 text-[17px] font-semibold">{s.t}</div>
                <div className="mt-1 text-[14px] leading-[1.5]" style={{ color: BODY }}>{s.d}</div>
              </li>
            ))}
          </ol>
        </section>

        <Feature title={<>按平台的规矩写，<br />不用你去记</>} doodle="/ink/doodle-platforms.png" color="#BFE3DD"
          text="25 个平台的规则，自动照着来。"
          img="/app/n-picker.png" alt="平台按社交、视频、电商、文章分组选择" narrow />
        <Feature title={<>数字一个不错，<br />也不会多编一个</>} doodle="/ink/doodle-check.png" color="#FBE3A2"
          text="写完逐个核对，编出来的自动重写。"
          img="/app/n-shopee.png" alt="Shopee 版本：标题和正文字数都在上限内，合规" />
        <Feature title={<>电商详情页，<br />卖点一条条写好</>} doodle="/ink/doodle-commerce.png" color="#F8CDBF"
          text="标题、卖点、详情分开，复制就能上架。"
          img="/app/n-taobao.png" alt="淘宝版本：标题、卖点、正文分开" />
        <Feature title={<>团队审过，<br />再发出去</>} doodle="/ink/doodle-team.png" color="#C9DDF7"
          text="改、审、发，都在一处。"
          img="/app/n-review.png" alt="审核发布：待审核列表和稿件详情" />

        {/* 真实核对结果（学 Notion 的「Designed for teams」小格子） */}
        <section className="pt-28">
          <h2 className="text-[34px] font-bold tracking-[-0.025em] md:text-[44px]">真实跑出来的结果</h2>
          
          <div className="mt-8 grid gap-x-8 gap-y-8 border-t border-black/[.08] pt-8 sm:grid-cols-2 md:grid-cols-3">
            {FIXES.map((f, i) => (
              <div key={i}>
                <Mark k={f.k} size={26} />
                {f.before && <div className="mt-3 text-[15px] text-[#B42318]/80 line-through">{f.before}</div>}
                <div className={`${f.before ? "mt-1" : "mt-3"} text-[17px] font-semibold`}>{f.before ? `→ ${f.after}` : f.after}</div>
                <div className="mt-1 text-[15px]" style={{ color: BODY }}>{f.note}</div>
              </div>
            ))}
          </div>
        </section>

        {/* 收尾 */}
        <section className="py-28 text-center">
          <h2 className="text-[40px] font-extrabold tracking-[-0.03em] md:text-[56px]">拿一份素材试试</h2>
          <div className="mt-7 flex justify-center gap-2.5"><Btn>免费试用</Btn><Btn light href="#product">看看怎么用</Btn></div>
        </section>
      </main>
      <div className="border-t border-black/[.06]"><Footer /></div>
    </div>
  )
}
