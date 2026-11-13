import ThingsPage from "@/pages/Things"
import NotionPage from "@/pages/Notion"
import FusionPage from "@/pages/Fusion"

/* 首页 / 是融合版；/things 和 /notion 留着对比 */
export default function App() {
  const p = location.pathname
  if (p.startsWith("/things")) return <ThingsPage />
  if (p.startsWith("/notion")) return <NotionPage />
  return <FusionPage />
}
