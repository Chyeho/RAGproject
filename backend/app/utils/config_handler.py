'''配置信息管理工具'''
import os

import yaml
from app.utils.env_loader import load_model_env
from app.utils.path_tool import get_abs_path, get_config_path

HYBRID_DEFAULTS = {
    "ENABLE_HYBRID_ROUTER": False,   # 代码兜底：配置缺失时安全回退纯 RAG 直调
    "REACT_MAX_STEPS": 3,
    "REACT_TIMEOUT_MS": 30000,
    "TOOL_TIMEOUT_MS": 10000,
    "ENABLE_REACT_FALLBACK": True,
    "ROUTER_RULES_PATH": "config/router_rules.yml",
    "LOG_TRACE_LEVEL": "summary",
    "OBS_TRACE_DIR": "logs/traces",
    "OBS_TEXT_MAX_CHARS": 200,
    "ENABLE_TRACE_API": False,
    "RETURN_TRACE_TO_CLIENT": False,
    "COMPARE_CALC_MAX_ITEMS": 20,
}

def load_rag_config(config_path:str = get_abs_path("config/rag_config.yml"),encoding:str = "utf-8"):
    '''加载rag配置信息文件'''
    with open(config_path,"r",encoding=encoding) as f:
        return yaml.load(f,yaml.FullLoader)
    
def load_qdrant_config(config_path:str=get_abs_path("config/qdrant_config.yml"),encoding:str="utf-8"):
    '''加载qdrant配置信息文件'''
    with open(config_path,"r",encoding=encoding) as f:
        return yaml.load(f,Loader=yaml.FullLoader)
    
def load_prompts_config(config_path:str=get_abs_path("config/prompts_config.yml"),encoding:str="utf-8"):
    '''加载prompts配置信息文件'''
    with open(config_path,"r",encoding=encoding) as f:
        return yaml.load(f,Loader=yaml.FullLoader)
    
def load_agent_config(config_path:str = get_abs_path("config/agent_config.yml"),encoding:str = "utf-8"):
    '''加载agent配置信息文件'''
    with open(config_path,"r",encoding=encoding) as f:
        return yaml.load(f,yaml.FullLoader)
    
CACHE_DEFAULTS = {
    "ENABLE_ANSWER_CACHE": True,        # 答案缓存总开关
    "ANSWER_CACHE_TTL_SECONDS": 1800,   # 缓存有效期（秒）
    "ANSWER_CACHE_MAX_ENTRIES": 500,    # 最大条目数，超出淘汰最久未使用
    "ENABLE_STATS_CACHE": True,         # 统计接口缓存开关
    "STATS_CACHE_TTL_SECONDS": 60,      # 统计结果有效期（秒）
    "ENABLE_EMBED_CACHE": True,         # 嵌入向量缓存开关
    "EMBED_CACHE_TTL_SECONDS": 86400,   # 向量有效期（秒）
    "EMBED_CACHE_MAX_ENTRIES": 500,     # 向量缓存条数上限
    "ENABLE_RETRIEVAL_CACHE": True,     # 检索结果缓存开关
    "RETRIEVAL_CACHE_TTL_SECONDS": 600, # 检索结果有效期（秒）
    "RETRIEVAL_CACHE_MAX_ENTRIES": 200, # 检索结果缓存条数上限
}


def load_cache_config(config_path: str | None = None, encoding: str = "utf-8") -> dict:
    '''加载缓存配置：代码默认值 ← YAML ← 同名环境变量

    文件缺失、为空或格式异常时仅使用默认值（缓存开启、30 分钟、500 条），
    不阻断应用启动——缓存属于加速手段，不应成为启动前置条件。
    '''
    conf = dict(CACHE_DEFAULTS)
    path = config_path or get_abs_path("config/cache_config.yml")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding=encoding) as f:
                loaded = yaml.load(f, Loader=yaml.FullLoader) or {}
            if isinstance(loaded, dict):
                conf.update({k: loaded[k] for k in CACHE_DEFAULTS if k in loaded})
        except Exception:
            pass
    for key, default in CACHE_DEFAULTS.items():
        if key in os.environ:
            conf[key] = _coerce_env(os.environ[key], default)
    return conf

MULTIMODAL_DEFAULTS = {
    "ENABLE_IMAGE_OCR": True,             # 图片 OCR 总开关
    "OCR_MAX_IMAGE_BYTES": 10 * 1024 * 1024,  # 单图处理上限
    "OCR_SCORE_THRESHOLD": 0.5,           # 识别置信度阈值
    "PDF_PREVIEW_OCR_PAGE_LIMIT": 3,      # 扫描 PDF 预览 OCR 页数上限
}


def load_multimodal_config(config_path: str | None = None, encoding: str = "utf-8") -> dict:
    '''加载多模态 OCR 配置：代码默认值 ← YAML ← 同名环境变量

    文件缺失或格式异常时仅使用代码默认值，不阻断应用启动。
    '''
    conf = dict(MULTIMODAL_DEFAULTS)
    path = config_path or get_abs_path("config/multimodal_config.yml")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding=encoding) as f:
                loaded = yaml.load(f, Loader=yaml.FullLoader) or {}
            if isinstance(loaded, dict):
                conf.update({k: loaded[k] for k in MULTIMODAL_DEFAULTS if k in loaded})
        except Exception:
            pass
    for key, default in MULTIMODAL_DEFAULTS.items():
        if key in os.environ:
            conf[key] = _coerce_env(os.environ[key], default)
    return conf


def load_retrieval_config(config_path:str | None = None,encoding:str = "utf-8"):
    '''加载检索链路配置信息文件（P2 起 chunk/检索参数收敛于此）

    config_path 为空时走 get_config_path：容器部署下优先读运行时可写副本。
    '''
    config_path = config_path or get_config_path("retrieval_config.yml")
    with open(config_path,"r",encoding=encoding) as f:
        return yaml.load(f,Loader=yaml.FullLoader)


def _coerce_env(value: str, default):
    '''按默认值类型转换环境变量，转换失败时保留默认值'''
    try:
        if isinstance(default, bool):
            return value.strip().lower() in ("1", "true", "yes", "on")
        if isinstance(default, int):
            return int(value)
        return value
    except (TypeError, ValueError):
        return default


def load_hybrid_config(config_path: str | None = None, encoding: str = "utf-8") -> dict:
    '''加载 RAG+ReAct 混合架构配置：代码默认值 ← YAML ← 同名环境变量

    YAML 缺失或格式异常时仅使用代码默认值（ENABLE_HYBRID_ROUTER=False 安全回退），
    不阻断应用启动。
    '''
    conf = dict(HYBRID_DEFAULTS)
    path = config_path or get_abs_path("config/hybrid_config.yml")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding=encoding) as f:
                loaded = yaml.load(f, Loader=yaml.FullLoader) or {}
            if isinstance(loaded, dict):
                conf.update({k: loaded[k] for k in HYBRID_DEFAULTS if k in loaded})
        except Exception:
            # 配置错误不阻断启动：保留代码默认值（默认关闭混合路由）
            pass
    for key, default in HYBRID_DEFAULTS.items():
        if key in os.environ:
            conf[key] = _coerce_env(os.environ[key], default)
    return conf

    
rag_conf        = load_rag_config()
qdrant_conf     = load_qdrant_config()
prompts_conf    = load_prompts_config()
agent_conf      = load_agent_config()
cache_conf      = load_cache_config()
retrieval_conf  = load_retrieval_config()
hybrid_conf     = load_hybrid_config()
multimodal_conf = load_multimodal_config()

# 模型相关环境变量兜底加载（本地直跑场景）：必须在模块尾部、先于
# modelFactory.factory 的模块级单例构建执行（factory 导入 rag_conf 时本模块
# 已执行完毕）。Docker Compose / 启动脚本注入的真实环境变量优先，仅注入缺失键
load_model_env()
