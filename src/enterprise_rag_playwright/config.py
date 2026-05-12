from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()
def normalize_programming_language(value: str | None) -> str:
    normalized = (value or 'javascript').strip().lower()
    if normalized in {'ts', 'typescript'}:
        return 'typescript'
    if normalized in {'js', 'javascript'}:
        return 'javascript'
    return 'javascript'
def parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {'1', 'true', 'yes', 'y', 'on'}
def parse_csv(value: str | None) -> list[str]:
    if not value:
        return []
    parts: list[str] = []
    for item in value.replace('\n', ',').split(','):
        token = item.strip()
        if token:
            parts.append(token)
    return parts
@dataclass(slots=True)
class Settings:
    llm_provider: str
    openai_api_key: str
    openai_model: str
    openai_embedding_model: str
    azure_openai_api_key: str
    azure_openai_base_url: str
    azure_openai_model: str
    azure_openai_embedding_model: str
    embedding_provider: str
    aws_region: str
    aws_access_key_id: str
    aws_secret_access_key: str
    aws_session_token: str
    bedrock_llm_model_id: str
    bedrock_embedding_model_id: str
    bedrock_anthropic_version: str
    bedrock_max_tokens: int
    bedrock_top_p: float
    bedrock_cohere_document_input_type: str
    bedrock_cohere_query_input_type: str
    bedrock_cohere_truncate: str
    bedrock_cohere_max_chars_per_text: int
    programming_language: str
    workspace_dir: Path
    max_chunk_tokens: int
    chunk_overlap_tokens: int
    dom_max_pages: int
    dom_max_elements_per_page: int
    dom_navigation_timeout_ms: int
    default_output_dir: Path
    log_level: str
    max_validation_repair_rounds: int
    validation_timeout_seconds: int
    runtime_autofix_budget: int
    auth_enabled: bool
    auth_bootstrap_on_scan: bool
    auth_login_url: str
    auth_post_login_url: str
    auth_username: str
    auth_password: str
    auth_username_selector: str
    auth_password_selector: str
    auth_submit_selector: str
    auth_success_selector: str
    auth_success_url_contains: str
    auth_storage_state_path: Path
    auth_wait_after_submit_ms: int
    crawl_seed_urls: list[str]
    crawl_dynamic_route_hints: list[str]
    crawl_nav_keywords: list[str]
    agent_enabled: bool
    agent_max_depth: int
    agent_max_actions_per_page: int
    agent_revisit_template_limit: int
    guided_capture_session_path: Path
    guided_capture_catalog_path: Path
    model_validation_enabled: bool
    model_validation_backends: list[str]
    model_validation_golden_file: Path
    model_validation_fail_on_gate: bool
    model_validation_deepeval_threshold: float
    model_validation_ragas_threshold: float
    model_validation_max_llm_eval_rows: int
    model_validation_enable_text_metrics: bool
    model_validation_gate_text_metrics: bool
    model_validation_text_similarity_threshold: float
    model_validation_rouge_l_threshold: float
    model_validation_bleu_threshold: float
    @classmethod
    def from_env(cls) -> "Settings":
        auth_storage_state = os.getenv("AUTH_STORAGE_STATE_PATH", "playwright/.auth/user.json").strip() or "playwright/.auth/user.json"
        auth_enabled = parse_bool(os.getenv("AUTH_ENABLED"), default=False)
        auth_username = os.getenv("AUTH_USERNAME", "").strip()
        auth_password = os.getenv("AUTH_PASSWORD", "").strip()
        auth_login_url = os.getenv("AUTH_LOGIN_URL", "").strip()
        if not auth_enabled and auth_username and auth_password:
            auth_enabled = True
        return cls(
            llm_provider=os.getenv("LLM_PROVIDER", "openai").strip(),
            openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-5").strip(),
            openai_embedding_model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-large").strip(),
            azure_openai_api_key=os.getenv("AZURE_OPENAI_API_KEY", "").strip(),
            azure_openai_base_url=os.getenv("AZURE_OPENAI_BASE_URL", "").strip(),
            azure_openai_model=os.getenv("AZURE_OPENAI_MODEL", "").strip(),
            azure_openai_embedding_model=os.getenv("AZURE_OPENAI_EMBEDDING_MODEL", "").strip(),
            embedding_provider=os.getenv("EMBEDDING_PROVIDER", os.getenv("LLM_PROVIDER", "openai")).strip(),
            aws_region=os.getenv("BEDROCK_REGION", os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "us-east-1"))).strip(),
            aws_access_key_id=os.getenv("BEDROCK_AWS_ACCESS_KEY_ID", os.getenv("AWS_ACCESS_KEY_ID", "")).strip(),
            aws_secret_access_key=os.getenv("BEDROCK_AWS_SECRET_ACCESS_KEY", os.getenv("AWS_SECRET_ACCESS_KEY", "")).strip(),
            aws_session_token=os.getenv("BEDROCK_AWS_SESSION_TOKEN", os.getenv("AWS_SESSION_TOKEN", "")).strip(),
            bedrock_llm_model_id=os.getenv("BEDROCK_LLM_MODEL_ID", "anthropic.claude-sonnet-4-20250514-v1:0").strip(),
            bedrock_embedding_model_id=os.getenv("BEDROCK_EMBEDDING_MODEL_ID", "cohere.embed-multilingual-v3").strip(),
            bedrock_anthropic_version=os.getenv("BEDROCK_ANTHROPIC_VERSION", "bedrock-2023-05-31").strip(),
            bedrock_max_tokens=int(os.getenv("BEDROCK_MAX_TOKENS", "4096")),
            bedrock_top_p=float(os.getenv("BEDROCK_TOP_P", "0.9")),
            bedrock_cohere_document_input_type=os.getenv("BEDROCK_COHERE_DOCUMENT_INPUT_TYPE", "search_document").strip(),
            bedrock_cohere_query_input_type=os.getenv("BEDROCK_COHERE_QUERY_INPUT_TYPE", "search_query").strip(),
            bedrock_cohere_truncate=os.getenv("BEDROCK_COHERE_TRUNCATE", "END").strip(),
            bedrock_cohere_max_chars_per_text=int(os.getenv("BEDROCK_COHERE_MAX_CHARS_PER_TEXT", "2048")),
            programming_language=normalize_programming_language(os.getenv("PROGRAMMING_LANGUAGE", "javascript")),
            workspace_dir=Path(os.getenv("WORKSPACE_DIR", "workspace")).resolve(),
            max_chunk_tokens=int(os.getenv("MAX_CHUNK_TOKENS", "900")),
            chunk_overlap_tokens=int(os.getenv("CHUNK_OVERLAP_TOKENS", "120")),
            dom_max_pages=int(os.getenv("DOM_MAX_PAGES", "35")),
            dom_max_elements_per_page=int(os.getenv("DOM_MAX_ELEMENTS_PER_PAGE", "500")),
            dom_navigation_timeout_ms=int(os.getenv("DOM_NAVIGATION_TIMEOUT_MS", "15000")),
            default_output_dir=Path(os.getenv("DEFAULT_OUTPUT_DIR", "output/generated")).resolve(),
            log_level=os.getenv("LOG_LEVEL", "INFO").strip(),
            max_validation_repair_rounds=int(os.getenv("MAX_VALIDATION_REPAIR_ROUNDS", "1")),
            validation_timeout_seconds=int(os.getenv("VALIDATION_TIMEOUT_SECONDS", "180")),
            runtime_autofix_budget=int(os.getenv("RUNTIME_AUTOFIX_BUDGET", "6")),
            auth_enabled=auth_enabled,
            auth_bootstrap_on_scan=parse_bool(os.getenv("AUTH_BOOTSTRAP_ON_SCAN", "true"), default=True),
            auth_login_url=auth_login_url,
            auth_post_login_url=os.getenv("AUTH_POST_LOGIN_URL", "").strip(),
            auth_username=auth_username,
            auth_password=auth_password,
            auth_username_selector=os.getenv("AUTH_USERNAME_SELECTOR", "").strip(),
            auth_password_selector=os.getenv("AUTH_PASSWORD_SELECTOR", "").strip(),
            auth_submit_selector=os.getenv("AUTH_SUBMIT_SELECTOR", "").strip(),
            auth_success_selector=os.getenv("AUTH_SUCCESS_SELECTOR", "").strip(),
            auth_success_url_contains=os.getenv("AUTH_SUCCESS_URL_CONTAINS", "").strip(),
            auth_storage_state_path=Path(auth_storage_state),
            auth_wait_after_submit_ms=int(os.getenv("AUTH_WAIT_AFTER_SUBMIT_MS", "5000")),
            crawl_seed_urls=parse_csv(os.getenv("CRAWL_SEED_URLS", "")),
            crawl_dynamic_route_hints=parse_csv(os.getenv("CRAWL_DYNAMIC_ROUTE_HINTS", "submission,new,review,cart,checkout,inventory,products")),
            crawl_nav_keywords=parse_csv(os.getenv("CRAWL_NAV_KEYWORDS", "cart,checkout,review,continue,next,submit,finish,menu,inventory,products,submission,new,review,details,open,edit,view")),
            agent_enabled=parse_bool(os.getenv("AGENT_AUTONOMOUS_EXPLORE", "true"), default=True),
            agent_max_depth=int(os.getenv("AGENT_MAX_DEPTH", "3")),
            agent_max_actions_per_page=int(os.getenv("AGENT_MAX_ACTIONS_PER_PAGE", "12")),
            agent_revisit_template_limit=int(os.getenv("AGENT_REVISIT_TEMPLATE_LIMIT", "2")),
            guided_capture_session_path=Path(os.getenv("GUIDED_CAPTURE_SESSION_PATH", "workspace/dom/guided_capture_session.json")),
            guided_capture_catalog_path=Path(os.getenv("GUIDED_CAPTURE_CATALOG_PATH", "workspace/dom/guided_capture_catalog.json")),
            model_validation_enabled=parse_bool(os.getenv("MODEL_VALIDATION_ENABLED", "false"), default=False),
            model_validation_backends=parse_csv(os.getenv("MODEL_VALIDATION_BACKENDS", "deterministic,huggingface")),
            model_validation_golden_file=Path(os.getenv("MODEL_VALIDATION_GOLDEN_FILE", "").strip() or ""),
            model_validation_fail_on_gate=parse_bool(os.getenv("MODEL_VALIDATION_FAIL_ON_GATE", "false"), default=False),
            model_validation_deepeval_threshold=float(os.getenv("MODEL_VALIDATION_DEEPEVAL_THRESHOLD", "0.80")),
            model_validation_ragas_threshold=float(os.getenv("MODEL_VALIDATION_RAGAS_THRESHOLD", "0.80")),
            model_validation_max_llm_eval_rows=int(os.getenv("MODEL_VALIDATION_MAX_LLM_EVAL_ROWS", "20")),
            model_validation_enable_text_metrics=parse_bool(os.getenv("MODEL_VALIDATION_ENABLE_TEXT_METRICS", "true"), default=True),
            model_validation_gate_text_metrics=parse_bool(os.getenv("MODEL_VALIDATION_GATE_TEXT_METRICS", "false"), default=False),
            model_validation_text_similarity_threshold=float(os.getenv("MODEL_VALIDATION_TEXT_SIMILARITY_THRESHOLD", "0.80")),
            model_validation_rouge_l_threshold=float(os.getenv("MODEL_VALIDATION_ROUGE_L_THRESHOLD", "0.75")),
            model_validation_bleu_threshold=float(os.getenv("MODEL_VALIDATION_BLEU_THRESHOLD", "0.20")),
        )
    def ensure_workspace(self) -> None:
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        (self.workspace_dir / "index").mkdir(parents=True, exist_ok=True)
        (self.workspace_dir / "dom").mkdir(parents=True, exist_ok=True)
        (self.workspace_dir / "runs").mkdir(parents=True, exist_ok=True)
