import type { ReactNode } from "react"
import { BadgeCheck, ChevronRight, Layers, Newspaper, Play, ScanSearch } from "lucide-react"
import { APP, FIXES, Footer, Logo, Mark, PIPELINE, PLAT, Window } from "@/shared"

/* Things 风格（culturedcode.com/things）：浅灰底、窄栏居中、大 App 图标、斜放的产品窗口、
 * 每段「彩色小图标 + 标题 + 一段话 + 蓝色链接 + 产品图」、灰底圆角平台卡片、气泡式卡片。 */

const BG = "#F4F5F7"
const TXT = "#2E3138"
const BODY = "#5A5F69"
const LINK = "#2F7BF5"

function H2({ icon, color, children }: { icon: ReactNode; color: string; children: ReactNode }) {
  return (
    <h2 className="flex items-center justify-center gap-3 text-[30px] font-bold tracking-[-0.01em] md:text-[36px]" style={{ color: TXT }}>
      <span className="grid size-10 place-items-center rounded-full text-white" style={{ background: color }}>{icon}</span>
      {children}
    </h2>
  )
}
function P({ children }: { children: ReactNode }) {
  return <p className="mx-auto mt-5 max-w-[440px] text-center text-[18px] leading-[1.6]" style={{ color: BODY }}>{children}</p>
}
function More({ href = APP, children }: { href?: string; children: ReactNode }) {
  return <a href={href} className="mt-4 inline-flex items-center gap-1 text-[18px] font-medium hover:underline" style={{ color: LINK }}>{children}<ChevronRight className="size-4" /></a>
}

export default function ThingsPage() {
  return (
    <div className="min-h-screen bg-white antialiased" style={{ color: TXT }}>
      {/* 顶栏 */}
      <header style={{ background: BG }}>
        <div className="mx-auto flex h-[60px] max-w-[900px] items-center gap-2 border-b border-black/[.08] px-6">
          <Logo size={20} /><span className="text-[15px] font-semibold">人话</span>
          <nav className="ml-auto flex gap-6 text-[14px]" style={{ color: BODY }}>
            <a href="#features" className="hover:text-black">功能</a>
            <a href="#platforms" className="hover:text-black">平台</a>
            
          </nav>
        </div>
      </header>

      {/* 首屏 */}
      <section className="overflow-hidden" style={{ background: `linear-gradient(${BG} 70%, #fff)` }}>
        <div className="mx-auto max-w-[900px] px-6 pt-16 text-center">
          <img src="/app-icon.png" alt="人话 App 图标" className="mx-auto w-[148px] drop-shadow-[0_18px_30px_rgba(11,74,122,.28)] md:w-[172px]" />
          <h1 className="mt-6 text-[52px] font-bold tracking-[-0.02em] md:text-[60px]">人话</h1>
          <p className="mx-auto mt-5 max-w-[470px] text-[19px] leading-[1.6] md:text-[21px]" style={{ color: BODY }}>
            一份素材，写成每个平台的文案。
          </p>
          <a href={APP} className="mt-6 inline-flex items-center gap-2 text-[20px] font-medium hover:underline" style={{ color: LINK }}>
            <span className="grid size-7 place-items-center rounded-full text-white" style={{ background: LINK }}><Play className="size-3.5 fill-white" /></span>
            打开工作台
          </a>
        </div>
        {/* 斜放的产品窗口（学 Things 首屏） */}
        <div className="relative mx-auto mt-14 h-[300px] max-w-[1200px] md:h-[440px]" style={{ perspective: "2200px" }}>
          <div className="absolute left-[8%] top-0 w-[110%] origin-top-left md:left-[18%] md:w-[95%]"
            style={{ transform: "rotateX(38deg) rotateZ(-11deg)", transformStyle: "preserve-3d" }}>
            <Window src="/app/n-matrix.png" alt="人话工作台：文案矩阵" className="shadow-[0_60px_120px_-30px_rgba(15,23,42,.45)]" />
          </div>
        </div>
      </section>

      {/* 一份素材，多个平台 */}
      <section id="features" className="scroll-mt-4 pt-24 text-center">
        <div className="mx-auto max-w-[900px] px-6">
          <H2 icon={<Layers className="size-5" />} color="#3E8BF7">一份素材，多个平台</H2>
          <P>勾上平台，一次写好。</P>
          <More>打开工作台</More>
        </div>
        <div className="relative mx-auto mt-14 max-w-[1000px] px-6">
          <Window src="/app/n-matrix.png" alt="文案矩阵：左边素材和平台，右边每个平台的版本" className="mx-auto w-[88%]" />
          {/* 手机：工作台在手机上也能用 */}
          <div className="absolute -bottom-10 left-2 w-[26%] overflow-hidden rounded-[30px] border-[7px] border-[#1B1C1F] bg-white shadow-[0_30px_60px_-20px_rgba(15,23,42,.5)] md:left-0 md:w-[22%]">
            <img src="/app/n-mobile.png" alt="手机上的人话：TikTok 版本" className="block w-full" />
          </div>
        </div>
      </section>

      {/* 编辑部流水线 */}
      <section className="pt-32 text-center">
        <div className="mx-auto max-w-[900px] px-6">
          <H2 icon={<Newspaper className="size-5" />} color="#0B4A7A">从找选题到发出去</H2>
          <P>编辑部的整条流水线，都在这里。</P>
          <ol className="mt-12 grid grid-cols-2 gap-3 text-left md:grid-cols-3">
            {PIPELINE.map((s) => (
              <li key={s.n} className="rounded-[18px] p-5" style={{ background: BG }}>
                <div className="text-[13px] font-semibold" style={{ color: LINK }}>{s.n}</div>
                <div className="mt-1 text-[17px] font-semibold">{s.t}</div>
                <div className="mt-1 text-[13px]" style={{ color: BODY }}>{s.d}</div>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* 平台卡片（学 Things 的「Get Things」设备卡片） */}
      <section id="platforms" className="scroll-mt-4 pt-36 text-center">
        <div className="mx-auto max-w-[900px] px-6">
          <H2 icon={<BadgeCheck className="size-5" />} color="#F2405D">按平台的规矩写</H2>
          <P>字数、话题、禁用词，自动照着来。</P>
          <div className="mt-12 grid grid-cols-2 gap-3 text-left md:grid-cols-4">
            {["xiaohongshu", "facebook", "tiktok", "wechat", "shopee_my", "lazada_my", "taobao", "amazon"].map((k) => (
              <div key={k} className="rounded-[18px] p-5" style={{ background: BG }}>
                <Mark k={k} size={34} />
                <div className="mt-3 text-[17px] font-semibold">{PLAT[k].name}</div>
                <div className="mt-1 text-[13px] leading-[1.6]" style={{ color: BODY }}>{PLAT[k].rule}</div>
              </div>
            ))}
          </div>
          <p className="mt-5 text-[14px]" style={{ color: BODY }}>共 25 个平台</p>
        </div>
      </section>

      {/* 大图标压在分区线上（学 Things） */}
      <div className="relative mt-28 h-[110px] overflow-hidden">
        <img src="/app-icon.png" alt="" className="absolute left-1/2 top-0 w-[220px] -translate-x-1/2" />
      </div>

      {/* 核对结果：气泡卡片（学 Things 的评价墙，内容是真实核对结果） */}
      <section className="pb-24 pt-20 text-center" style={{ background: BG }}>
        <div className="mx-auto max-w-[900px] px-6">
          <H2 icon={<ScanSearch className="size-5" />} color="#35B37E">写完，再查一遍</H2>
          <P>数字、字数、违规说法，逐条核对。</P>
          <div className="mt-12 grid gap-4 text-left sm:grid-cols-2 md:grid-cols-3">
            {FIXES.map((f, i) => (
              <div key={i} className="rounded-[16px] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,.05)]">
                {f.before && <div className="text-[15px] text-[#B42318]/80 line-through">{f.before}</div>}
                <div className="mt-1 text-[16px] font-semibold">{f.before ? `→ ${f.after}` : f.after}</div>
                <div className="mt-4 flex items-center gap-2 text-[13px]" style={{ color: BODY }}><Mark k={f.k} size={20} />{f.note}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <div className="border-t border-black/[.06]" style={{ background: BG }}><Footer /></div>
    </div>
  )
}
