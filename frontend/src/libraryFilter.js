/** 文章库和计时试用共用的筛选规则。保留原有顺序，排序由调用方决定。 */
export function filterArticles(articles, f) {
  const query = (f.search || "").trim().toLowerCase();
  return articles.filter(article => {
    if (f.source && article.source !== f.source) return false;
    if (f.status && f.status !== "all") {
      if (article.status !== f.status) return false;
    } else if (article.status === "ignored") return false;
    if (f.rewritten === "yes" && !article.has_rewrite) return false;
    if (f.rewritten === "no" && article.has_rewrite) return false;
    if (f.drafted === "yes" && !article.in_draft) return false;
    if (f.drafted === "no" && article.in_draft) return false;
    return !query || [article.title, article.source, article.summary].join(" ").toLowerCase().includes(query);
  });
}
