import type { CSSProperties, ReactNode } from "react"

export const APP = "http://127.0.0.1:8000/"

export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="flex-none">
      <path d="M8 3h16a5 5 0 0 1 5 5v11a5 5 0 0 1-5 5H14l-6.2 5.1c-.7.6-1.8.1-1.8-.8V24a5 5 0 0 1-3-4.6V8a5 5 0 0 1 5-5Z" fill="#0B4A7A" />
      <rect x="8.5" y="8.5" width="15" height="2.6" rx="1.3" fill="#fff" />
      <rect x="8.5" y="13" width="11" height="2.6" rx="1.3" fill="#fff" opacity=".7" />
      <rect x="8.5" y="17.5" width="8" height="2.6" rx="1.3" fill="#89CFF0" />
    </svg>
  )
}

/* 平台记号：和工作台里用的一样（字母/汉字记号，不用真实 logo） */
export const PLAT: Record<string, { mark: string; color: string; name: string; rule: string }> = {
  xiaohongshu: { mark: "小", color: "#E2203A", name: "小红书", rule: "标题 20 字 · 正文 1000 字 · 不留联系方式" },
  facebook: { mark: "f", color: "#1671E5", name: "Facebook", rule: "开头先抓人 · 话题 3 个以内" },
  instagram: { mark: "IG", color: "#D62976", name: "Instagram", rule: "文案 2200 字符 · 话题 5 个" },
  tiktok: { mark: "T", color: "#111111", name: "TikTok", rule: "文案 2200 字符 · 第一句就是钩子" },
  douyin: { mark: "抖", color: "#111111", name: "抖音", rule: "标题 30 字 · 文案 1000 字" },
  wechat: { mark: "公", color: "#048743", name: "公众号", rule: "标题 32 字 · 摘要 120 字 · 分小标题" },
  shopee_my: { mark: "S", color: "#D14327", name: "Shopee MY", rule: "标题 120 字符 · 英文 · 不放外链" },
  lazada_my: { mark: "L", color: "#0F146D", name: "Lazada MY", rule: "标题 255 字符 · 卖点列表" },
  taobao: { mark: "淘", color: "#D34200", name: "淘宝/天猫", rule: "标题 60 字节（汉字算 2）· 避开广告法用语" },
  amazon: { mark: "a", color: "#A86400", name: "Amazon", rule: "标题 75 字符 · 5 条卖点" },
}

export function Mark({ k, size = 28, tone = "brand", decorative = false }: { k: string; size?: number; tone?: "brand" | "ink"; decorative?: boolean }) {
  const p = PLAT[k]
  return (
    <span aria-hidden={decorative || undefined} className="grid flex-none place-items-center font-bold text-white" style={{ background: tone === "ink" ? "#242424" : p.color, width: size, height: size, borderRadius: size * 0.28, fontSize: size * 0.4 }}>{p.mark}</span>
  )
}

type ShotCrop = { x: number; y: number; width: number; height: number }

/* 按原图像素裁切，只改变取景；图片本身和截图里的界面都不重绘。 */
export function ProductShot({ src, alt, width, height, crop, mobileCrop = crop, className = "", eager = false }: {
  src: string
  alt: string
  width: number
  height: number
  crop: ShotCrop
  mobileCrop?: ShotCrop
  className?: string
  eager?: boolean
}) {
  const framing = (box: ShotCrop, prefix: string) => ({
    [`--${prefix}-ratio`]: `${box.width} / ${box.height}`,
    [`--${prefix}-width`]: `${width / box.width * 100}%`,
    [`--${prefix}-left`]: `${-box.x / box.width * 100}%`,
    [`--${prefix}-top`]: `${-box.y / box.height * 100}%`,
  })
  const style = { ...framing(crop, "shot"), ...framing(mobileCrop, "shot-mobile") } as CSSProperties

  return (
    <a className={`fusion-shot ${className}`} href={src} target="_blank" rel="noreferrer" aria-label={`${alt}，打开原图`} style={style}>
      <img src={src} alt={alt} width={width} height={height} loading={eager ? "eager" : "lazy"} decoding="async" draggable={false} />
    </a>
  )
}

/* 真实截图外面套一个浏览器窗口 */
export function Window({ src, alt, className = "", bar = true }: { src: string; alt: string; className?: string; bar?: boolean }) {
  return (
    <div className={`overflow-hidden rounded-[12px] bg-white shadow-[0_1px_0_rgba(0,0,0,.03),0_30px_70px_-25px_rgba(15,23,42,.35)] ring-1 ring-black/[.07] ${className}`}>
      {bar && (
        <div className="flex h-7 items-center gap-1.5 border-b border-black/[.06] bg-[#F6F6F4] px-3">
          <i className="size-2.5 rounded-full bg-[#FF5F57]" /><i className="size-2.5 rounded-full bg-[#FEBC2E]" /><i className="size-2.5 rounded-full bg-[#28C840]" />
        </div>
      )}
      <img src={src} alt={alt} className="block w-full" />
    </div>
  )
}

/* 真实的核对结果（来自暖山咖啡、明川智能两组真实生成） */
export const FIXES: { k: string; before?: string; after: string; note: string }[] = [
  { k: "xiaohongshu", before: "想了解的加我微信 abc123", after: "删掉", note: "小红书站内不能留联系方式" },
  { k: "taobao", before: "全网最低价", after: "价格实惠", note: "广告法不许用绝对化说法" },
  { k: "shopee_my", before: "Warm Mountain Coffee", after: "暖山咖啡 Nuanshan Coffee", note: "品牌名保留原文，不意译" },
  { k: "wechat", after: "原文 10 个数字，全部保留", note: "写完逐个核对，没有新编的数字" },
  { k: "taobao", after: "标题 56 / 60 字节", note: "按淘宝的算法：汉字算 2" },
  { k: "tiktok", after: "文案 151 / 2200 字符", note: "第一句就是钩子，结尾抛问题" },
]

export function Footer({ children, className = "" }: { children?: ReactNode; className?: string }) {
  return (
    <footer className={`py-10 ${className}`}>
      <div className="mx-auto flex max-w-[1080px] flex-wrap items-center gap-x-4 gap-y-2 px-6 text-[13px] text-[#787774]">
        <Logo size={20} /><span className="font-semibold text-[#37352F]">人话</span>
        <span className="sm:ml-auto">{children ?? "请只改写你们有权使用的内容"}</span>
      </div>
    </footer>
  )
}

/* 编辑部流水线：从找选题到发出去（这些是工具里已经做好的功能） */
export const PIPELINE: { n: string; t: string; d: string }[] = [
  { n: "01", t: "订阅新闻源", d: "RSS 和网站都行" },
  { n: "02", t: "去重、按主题筛", d: "同一条新闻只留一次" },
  { n: "03", t: "学你们的文风", d: "导入几篇代表作就行" },
  { n: "04", t: "改写，事实不动", d: "数字逐个核对" },
  { n: "05", t: "编辑审核", d: "改了哪里都有记录" },
  { n: "06", t: "发出去", d: "官网和各个平台" },
]
