import type { ReactNode } from "react"
import { ArrowRight, ArrowUpRight } from "lucide-react"
import { APP, FIXES, Footer, Logo, Mark, PIPELINE, PLAT, ProductShot } from "@/shared"

/* 首页视觉系统：1080px 内容网格；8px 间距刻度；14 / 16 / 40 / 64px 字号；
 * 400 / 600 / 700 字重。功能段统一为左标题与一句话、右墨线头像。
 * 白与暖灰为底，橙 / 黄 / 青的浅色纸面承托原始产品截图。 */

function Btn({ children, href = APP, light }: { children: ReactNode; href?: string; light?: boolean }) {
  return <a href={href} className={`fusion-button ${light ? "fusion-button--secondary" : "fusion-button--primary"}`}>{children}</a>
}

function Head({ id, title, line, doodle }: { id: string; title: ReactNode; line: string; doodle: string }) {
  return (
    <div className="fusion-heading">
      <div className="fusion-heading-copy">
        <h2 id={id}>{title}</h2>
        <p>{line}</p>
      </div>
      <img src={doodle} alt="" width={1600} height={1600} loading="lazy" decoding="async" className="fusion-doodle" />
    </div>
  )
}

function Panel({ tone, children, className = "" }: { tone: "peach" | "butter" | "mint"; children: ReactNode; className?: string }) {
  return <div className={`fusion-panel fusion-panel--${tone} ${className}`}>{children}</div>
}

const PLATFORMS = ["xiaohongshu", "facebook", "tiktok", "wechat", "shopee_my", "lazada_my", "taobao", "amazon"]
const FACEBOOK_RESULT = { x: 1364, y: 304, width: 1444, height: 1160 }

export default function FusionPage() {
  return (
    <div className="fusion-page" id="top">
      <a className="fusion-skip" href="#main">跳到正文</a>
      <header className="fusion-header">
        <div className="fusion-container fusion-header-inner">
          <a href="#top" className="fusion-brand" aria-label="人话，回到顶部"><Logo size={28} /><span>人话</span></a>
          <nav className="fusion-nav" aria-label="主导航">
            <a href="#how">怎么用</a>
            <a href="#platforms">平台</a>
            <a href="#check">核对</a>
          </nav>
          <Btn light>打开工作台 <ArrowUpRight size={16} aria-hidden="true" /></Btn>
        </div>
      </header>

      <main id="main" tabIndex={-1}>
        <section className="fusion-container fusion-hero" aria-labelledby="hero-title">
          <div className="fusion-hero-copy">
            <img src="/app-icon.png" alt="人话 App 图标" width={1024} height={1024} className="fusion-hero-icon" decoding="async" />
            <h1 id="hero-title">你的多平台<br />文案小队</h1>
            <p>一份素材，写成每个平台的文案。</p>
            <div className="fusion-actions"><Btn>免费试用 <ArrowRight size={16} aria-hidden="true" /></Btn><Btn light href="#how">看看怎么用</Btn></div>
          </div>
          <img src="/ink/hero.png" alt="戴耳麦的内容编辑，身边是喇叭、手机、购物袋、放大镜和写稿的同事" width={1448} height={1086} fetchPriority="high" decoding="async" className="fusion-hero-art" />
        </section>

        {/* 斜放大窗口只取结果区，避开侧栏和密集的素材表单。 */}
        <div className="fusion-container fusion-hero-product">
          <div className="fusion-hero-stage">
            <ProductShot src="/app/n-matrix.png" alt="人话文案矩阵：Facebook 生成结果与数字核对" width={2880} height={1800} crop={FACEBOOK_RESULT} eager className="fusion-hero-window" />
          </div>
        </div>

        <div className="fusion-container">
          <section className="fusion-section" aria-labelledby="how">
            <Head id="how" title="从找选题，到发出去" line="编辑部的整条流水线。" doodle="/ink/doodle-team.png" />
            <ol className="fusion-grid fusion-pipeline">
              {PIPELINE.map((s) => (
                <li key={s.n} className="fusion-card">
                  <span className="fusion-step">{s.n}</span>
                  <h3>{s.t}</h3>
                  <p>{s.d}</p>
                </li>
              ))}
            </ol>
          </section>

          <section className="fusion-section" aria-labelledby="matrix-title">
            <Head id="matrix-title" title={<>一份素材，<br />多个平台</>} line="勾上平台，一次写好。" doodle="/ink/doodle-platforms.png" />
            <Panel tone="peach" className="fusion-devices-panel">
              <div className="fusion-devices">
                <ProductShot src="/app/n-matrix.png" alt="电脑上的 Facebook 版本：生成正文、话题和核对结果" width={2880} height={1800} crop={FACEBOOK_RESULT} className="fusion-desktop" />
                <div className="fusion-phone">
                  <ProductShot src="/app/n-mobile.png" alt="手机上的 TikTok 版本：文案、话题和数字核对" width={1170} height={2532} crop={{ x: 48, y: 210, width: 1074, height: 1794 }} mobileCrop={{ x: 80, y: 236, width: 1010, height: 1580 }} />
                </div>
              </div>
            </Panel>
          </section>

          <section className="fusion-section" aria-labelledby="platforms">
            <Head id="platforms" title="按平台的规矩写" line="字数、话题、禁用词，自动照着来。" doodle="/ink/doodle-platforms.png" />
            <ul className="fusion-grid fusion-platforms">
              {PLATFORMS.map((k) => (
                <li key={k} className="fusion-card">
                  <Mark k={k} size={32} decorative />
                  <h3>{PLAT[k].name}</h3>
                  <p>{PLAT[k].rule}</p>
                </li>
              ))}
            </ul>
            <p className="fusion-platform-count">共 25 个平台</p>
          </section>

          <section className="fusion-section" aria-labelledby="commerce-title">
            <Head id="commerce-title" title={<>电商详情页，<br />卖点一条条写好</>} line="复制过去就能上架。" doodle="/ink/doodle-commerce.png" />
            <Panel tone="butter" className="fusion-commerce-panel">
              <figure className="fusion-commerce-detail">
                <figcaption><Mark k="taobao" size={32} decorative /><span>{PLAT.taobao.name}</span></figcaption>
                <ProductShot src="/app/n-taobao.png" alt="淘宝卖点局部：产品规格、产地、风味和冲泡方式分条写好" width={1444} height={1426} crop={{ x: 24, y: 940, width: 1396, height: 246 }} mobileCrop={{ x: 38, y: 956, width: 680, height: 218 }} />
              </figure>
              <figure className="fusion-commerce-detail">
                <figcaption><Mark k="shopee_my" size={32} decorative /><span>{PLAT.shopee_my.name}</span></figcaption>
                <ProductShot src="/app/n-shopee.png" alt="Shopee 英文卖点局部：包装、产地、烘焙和冲泡建议" width={1444} height={1360} crop={{ x: 24, y: 484, width: 1396, height: 304 }} mobileCrop={{ x: 38, y: 484, width: 680, height: 304 }} />
              </figure>
            </Panel>
          </section>

          <section className="fusion-section" aria-labelledby="review-title">
            <Head id="review-title" title={<>团队审过，<br />再发出去</>} line="改、审、发，都在一处。" doodle="/ink/doodle-team.png" />
            <Panel tone="mint" className="fusion-review-panel">
              <ProductShot src="/app/n-review.png" alt="稿件审核：编辑、评分备注、通过和驳回" width={1432} height={1068} crop={{ x: 0, y: 0, width: 1432, height: 1068 }} mobileCrop={{ x: 24, y: 808, width: 600, height: 230 }} className="fusion-review-shot" />
            </Panel>
          </section>
        </div>

        <section className="fusion-check" aria-labelledby="check">
          <div className="fusion-divider-icon" aria-hidden="true"><img src="/app-icon.png" alt="" width={1024} height={1024} loading="lazy" decoding="async" /></div>
          <div className="fusion-container">
            <Head id="check" title={<>写完，<br />再查一遍</>} line="数字、字数、违规说法，逐条核对。" doodle="/ink/doodle-check.png" />
            <ul className="fusion-grid fusion-fixes">
              {FIXES.map((f) => (
                <li key={f.after} className="fusion-fix">
                  <div className="fusion-fix-copy">
                    {f.before && <del>{f.before}</del>}
                    <p className="fusion-fix-result">{f.before && <ArrowRight size={16} aria-hidden="true" />}<span>{f.after}</span></p>
                  </div>
                  <p className="fusion-fix-note"><Mark k={f.k} size={24} decorative /><span>{f.note}</span></p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="fusion-container fusion-cta" aria-labelledby="cta-title">
          <img src="/ink/trio.png" alt="" width={1600} height={533} loading="lazy" decoding="async" />
          <h2 id="cta-title">拿一份素材试试</h2>
          <Btn>免费试用 <ArrowRight size={16} aria-hidden="true" /></Btn>
        </section>
      </main>
      <Footer className="fusion-footer" />
    </div>
  )
}
