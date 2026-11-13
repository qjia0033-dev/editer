"""配置加载：合并 YAML 业务配置 + 环境变量密钥。"""
import os
from urllib.parse import urlparse

import yaml
from dotenv import load_dotenv

# 设了 ENV_FILE 就只读那一份（测试指到临时文件，不读开发者本机的 .env）；否则按默认向上找 .env
load_dotenv(os.getenv("ENV_FILE") or None)

# 写作模型预设（都走 OpenAI 兼容的 /chat/completions）。openai_compat = 全靠 REWRITE_* 自己填。
LLM_PRESETS = {
    "deepseek": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat",
                 "key_env": "DEEPSEEK_API_KEY", "model_env": "DEEPSEEK_MODEL",
                 "hosts": ("api.deepseek.com",)},
    "moonshot": {"base_url": "https://api.moonshot.cn/v1", "model": "moonshot-v1-8k",
                 "key_env": "MOONSHOT_API_KEY", "model_env": "MOONSHOT_MODEL",
                 "hosts": ("api.moonshot.cn", "api.moonshot.ai")},
    "openai_compat": {"base_url": "", "model": "", "key_env": "", "model_env": "", "hosts": ()},
}


def provider_for_base_url(base_url: str) -> str | None:
    """按接口地址的域名认出是哪家预设；认不出返回 None。"""
    host = urlparse(base_url or "").hostname or ""
    for name, preset in LLM_PRESETS.items():
        if host in preset["hosts"]:
            return name
    return None


def _default_provider() -> str:
    """LLM_PROVIDER 没填时默认 DeepSeek。老配置继续用 Moonshot：

    - 只填了 MOONSHOT_API_KEY；
    - 只填了 REWRITE_API_KEY、没填地址：老版本的默认地址是 Moonshot，那把 key 多半是 Kimi 的，
      不能换成 DeepSeek 的地址发出去。
    """
    name = os.getenv("LLM_PROVIDER", "").strip().lower()
    if name:
        return name if name in LLM_PRESETS else "openai_compat"
    if os.getenv("DEEPSEEK_API_KEY", "").strip():
        return "deepseek"
    if os.getenv("MOONSHOT_API_KEY", "").strip():
        return "moonshot"
    if os.getenv("REWRITE_API_KEY", "").strip() and not os.getenv("REWRITE_API_BASE_URL", "").strip():
        return "moonshot"
    return "deepseek"


class Settings:
    def __init__(self):
        self.vector_backend = os.getenv("VECTOR_BACKEND", "local").lower()
        self.pinecone_api_key = os.getenv("PINECONE_API_KEY", "")
        self.pinecone_index_host = os.getenv("PINECONE_INDEX_HOST", "")
        self.rewrite_enabled = os.getenv("REWRITE_ENABLED", "false").lower() == "true"
        self.moonshot_api_key = os.getenv("MOONSHOT_API_KEY", "")
        self.moonshot_model = os.getenv("MOONSHOT_MODEL", "moonshot-v1-8k")
        # 写作模型：LLM_PROVIDER 只决定默认地址/模型/key 从哪来；REWRITE_* 和设置页优先。
        self.llm_provider_default = _default_provider()
        preset = LLM_PRESETS.get(self.llm_provider_default, {})
        base_url = (os.getenv("REWRITE_API_BASE_URL", "").strip() or preset.get("base_url", "")).rstrip("/")
        # 地址指向哪家，就拿哪家的 key/模型兜底，避免把 DeepSeek 的 key 发给 Moonshot
        fallback = LLM_PRESETS.get(provider_for_base_url(base_url) or self.llm_provider_default, {})
        self.rewrite_api_base_url = base_url
        self.rewrite_api_key = (os.getenv("REWRITE_API_KEY", "").strip()
                                or os.getenv(fallback.get("key_env", ""), "").strip())
        self.rewrite_model = (os.getenv("REWRITE_MODEL", "").strip()
                              or os.getenv(fallback.get("model_env", ""), "").strip()
                              or fallback.get("model", ""))
        self.rewrite_timeout_seconds = int(os.getenv("REWRITE_TIMEOUT_SECONDS", "600"))
        self.rewrite_max_tokens = int(os.getenv("REWRITE_MAX_TOKENS", "0"))
        # 外部搜索（第四期）：按主题搜外部文章/来源。provider=tavily|brave，空=未配置。
        self.search_provider = os.getenv("SEARCH_PROVIDER", "").strip().lower()
        self.tavily_api_key = os.getenv("TAVILY_API_KEY", "")
        self.brave_search_api_key = os.getenv("BRAVE_SEARCH_API_KEY", "")
        self.config_path = os.getenv("CONFIG_PATH", "config/clients.yaml")
        # 设置页写回的 .env 路径（可用 ENV_FILE 覆盖，方便测试隔离）。
        self.env_file = os.getenv("ENV_FILE", ".env")
        self.local_store_path = os.getenv("LOCAL_STORE_PATH", "data/store.json")
        self.style_store_path = os.getenv("STYLE_STORE_PATH", "data/style_store.json")
        self.draft_store_path = os.getenv("DRAFT_STORE_PATH", "data/draft_store.json")
        self.job_store_path = os.getenv("JOB_STORE_PATH", "data/job_store.json")
        self.source_health_path = os.getenv("SOURCE_HEALTH_PATH", "data/source_health.json")
        self.usage_store_path = os.getenv("USAGE_STORE_PATH", "data/usage_store.json")
        # 人工修订日志（只追加）。单开一个文件，不塞进 draft_store——那是热路径。
        self.edit_log_path = os.getenv("EDIT_LOG_PATH", "data/edit_log.jsonl")
        # 自动发布：平台口令（权限 600）和发布记录（只追加，不含密钥）。
        self.publish_accounts_path = os.getenv("PUBLISH_ACCOUNTS_PATH", "data/publish_accounts.json")
        self.publish_log_path = os.getenv("PUBLISH_LOG_PATH", "data/publish_log.jsonl")
        # 发到手机：扫码打开的文案页，24 小时有效（只存文案，不存密钥）。
        self.handoff_path = os.getenv("HANDOFF_PATH", "data/handoff.json")
        # 二维码里的地址。Docker 里查到的是容器内部地址，手机连不上，要设成 http://电脑局域网IP:端口
        self.handoff_base_url = os.getenv("HANDOFF_BASE_URL", "").strip().rstrip("/")
        # 除本机外还信任哪些来源（逗号分隔的 IP / 网段；* = 全部信任）。其余来源只能打开 /m/ 文案页。
        # 留空：裸机只信本机；Docker 里信任私网段（宿主机的请求从网桥进来）
        self.trusted_clients = os.getenv("TRUSTED_CLIENTS", "").strip()
        self._yaml = None

    @property
    def yaml(self) -> dict:
        if self._yaml is None:
            with open(self.config_path, "r", encoding="utf-8") as f:
                self._yaml = yaml.safe_load(f)
        return self._yaml

    @property
    def sources(self) -> list:
        return self.yaml.get("sources", [])

    @property
    def fetch(self) -> dict:
        return self.yaml.get("fetch", {})

    @property
    def match(self) -> dict:
        return self.yaml.get("match", {})

    @property
    def vectordb(self) -> dict:
        return self.yaml.get("vectordb", {})

    @property
    def rewrite(self) -> dict:
        return self.yaml.get("rewrite", {})

    @property
    def llm_provider(self) -> str:
        """当前生效的厂商名：按接口地址认，设置页改了地址也跟着变。"""
        return provider_for_base_url(self.rewrite_api_base_url) or "openai_compat"

    @property
    def rewrite_temperature(self) -> float:
        return float(os.getenv("REWRITE_TEMPERATURE", self.rewrite.get("temperature", 0.3)))

    def apply_rewrite(self, values: dict) -> None:
        """把设置页保存的重写配置立即应用到运行时，无需重启进程。

        只更新 values 里明确给出的键；temperature 走 os.environ，因为它是读 env
        的 property。同时同步写 os.environ，保证任何 getenv 读到的值一致。
        """
        if "enabled" in values:
            self.rewrite_enabled = bool(values["enabled"])
            os.environ["REWRITE_ENABLED"] = "true" if self.rewrite_enabled else "false"
        if "base_url" in values:
            self.rewrite_api_base_url = str(values["base_url"]).rstrip("/")
            os.environ["REWRITE_API_BASE_URL"] = self.rewrite_api_base_url
        if "api_key" in values:
            self.rewrite_api_key = str(values["api_key"])
            os.environ["REWRITE_API_KEY"] = self.rewrite_api_key
        if "model" in values:
            self.rewrite_model = str(values["model"])
            os.environ["REWRITE_MODEL"] = self.rewrite_model
        if "timeout_seconds" in values:
            self.rewrite_timeout_seconds = int(values["timeout_seconds"])
            os.environ["REWRITE_TIMEOUT_SECONDS"] = str(self.rewrite_timeout_seconds)
        if "max_tokens" in values:
            self.rewrite_max_tokens = int(values["max_tokens"])
            os.environ["REWRITE_MAX_TOKENS"] = str(self.rewrite_max_tokens)
        if "temperature" in values:
            os.environ["REWRITE_TEMPERATURE"] = str(float(values["temperature"]))

    def apply_search(self, values: dict) -> None:
        """把设置页保存的外部搜索配置立即应用到运行时，无需重启进程。

        只更新 values 里明确给出的键；同步写 os.environ，保证 getenv 一致。
        provider 允许置空（表示停用外部搜索）；空 key 由调用方过滤后不传，
        这里收到的都是要写入的有效值。
        """
        if "provider" in values:
            self.search_provider = str(values["provider"]).strip().lower()
            os.environ["SEARCH_PROVIDER"] = self.search_provider
        if "tavily_api_key" in values:
            self.tavily_api_key = str(values["tavily_api_key"])
            os.environ["TAVILY_API_KEY"] = self.tavily_api_key
        if "brave_api_key" in values:
            self.brave_search_api_key = str(values["brave_api_key"])
            os.environ["BRAVE_SEARCH_API_KEY"] = self.brave_search_api_key


settings = Settings()
