"""
图像保存的文件名 / 目录名工具。

这里全部是纯函数，不 import ComfyUI、不碰 torch，方便离线单测。
职责三件：
  1. 清洗单个路径片段（Windows 非法字符、保留名、长度）
  2. 渲染模板（{name} / {index} / {date:%Y-%m} 等，兼容官方 %width% 一族）
  3. 按策略规避重名
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Windows 文件名非法字符：\ / : * ? " < > |  以及 0x00-0x1f 控制字符
_ILLEGAL_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
# 零宽 / 方向控制字符，肉眼不可见但会污染文件名
_INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_SPACE_RUN_RE = re.compile(r"[ \t\u3000]+")
# 标点两侧的空格直接吃掉，别换成下划线，否则 "街道, 雨夜" 会变成 "街道,_雨夜"
_PUNCT_CHARS = "、，。；：！？,;:!?"
_SPACE_BEFORE_PUNCT_RE = re.compile(r"[ \t\u3000]+(?=[%s])" % re.escape(_PUNCT_CHARS))
_SPACE_AFTER_PUNCT_RE = re.compile(r"(?<=[%s])[ \t\u3000]+" % re.escape(_PUNCT_CHARS))

_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"}
_RESERVED_NAMES |= {f"COM{i}" for i in range(1, 10)}
_RESERVED_NAMES |= {f"LPT{i}" for i in range(1, 10)}

# 单段文件名的 UTF-8 字节上限。Windows 单段理论上限 255 字符，
# 但中文按字节算会翻三倍，留足余量避免撞 MAX_PATH。
DEFAULT_MAX_BYTES = 80
# 整条路径的目标上限，超过就继续压缩文件名部分
MAX_PATH_CHARS = 240

_VAR_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::([^{}]*))?\}")
_LEGACY_RE = re.compile(r"%([A-Za-z_][^%]*)%")

# 官方 SaveImage 的 python 侧变量，外加几个我们自己的同义写法
_LEGACY_SIMPLE = {
    "width": "width",
    "height": "height",
    "year": "year",
    "month": "month",
    "day": "day",
    "hour": "hour",
    "minute": "minute",
    "second": "second",
    "batch_num": "batch_num",
    "name": "name",
    "index": "index",
    "date": "date",
    "time": "time",
}

# Java 风格日期标记 -> strftime。只收常见的双字符标记，
# 单字符标记（M/d/H/m/s）容易和普通字母打架，不瞎猜。
_JAVA_TOKENS: Tuple[Tuple[str, str], ...] = (
    ("yyyy", "%Y"),
    ("yy", "%y"),
    ("MM", "%m"),
    ("dd", "%d"),
    ("HH", "%H"),
    ("mm", "%M"),
    ("ss", "%S"),
)
_JAVA_RE = re.compile("|".join(tok for tok, _ in _JAVA_TOKENS))
_JAVA_MAP = dict(_JAVA_TOKENS)


def truncate_utf8(text: str, max_bytes: int) -> str:
    """按 UTF-8 字节数截断，但不切碎字符。"""
    if max_bytes <= 0:
        return ""
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    # 逐步回退到合法的码点边界
    cut = raw[:max_bytes]
    while cut:
        try:
            return cut.decode("utf-8")
        except UnicodeDecodeError:
            cut = cut[:-1]
    return ""


def sanitize_component(
    text: str,
    *,
    fallback: str = "untitled",
    collapse_spaces: bool = True,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> str:
    """把任意文本清洗成一个合法的文件名/目录名片段。

    只处理真正会出事的情况：非法字符、首尾点与空格、保留名、长度。
    逗号、括号、中文标点一律保留 —— 它们是合法的，也是词组原貌的一部分。
    """
    s = _INVISIBLE_RE.sub("", str(text or ""))
    s = _SPACE_BEFORE_PUNCT_RE.sub("", s)
    s = _SPACE_AFTER_PUNCT_RE.sub("", s)
    s = _ILLEGAL_RE.sub("_", s)
    if collapse_spaces:
        s = _SPACE_RUN_RE.sub("_", s)
    else:
        s = s.strip()

    # 首尾的空白、点、下划线都去掉：Windows 不允许以点或空格结尾，
    # 顺带把 ".." 这类相对路径残渣清掉。
    s = s.strip(" ._")
    s = truncate_utf8(s, max_bytes).strip(" ._")

    if not s:
        s = fallback
    # 保留设备名（CON、NUL、COM1…）加前缀，否则写盘会失败
    if s.split(".")[0].upper() in _RESERVED_NAMES:
        s = f"_{s}"
    return s


def sanitize_relative_dir(text: str, *, max_bytes: int = DEFAULT_MAX_BYTES) -> str:
    """清洗由模板渲染出来的相对子目录，逐段清洗后重新拼。"""
    s = _INVISIBLE_RE.sub("", str(text or ""))
    # 统一分隔符，逐段清洗
    parts = [p for p in re.split(r"[\\/]+", s) if p.strip()]
    cleaned: List[str] = []
    for p in parts:
        if p in (".", ".."):
            continue  # 防路径穿越
        seg = sanitize_component(p, fallback="", max_bytes=max_bytes)
        if seg:
            cleaned.append(seg)
    return os.sep.join(cleaned)


def java_date_to_strftime(fmt: str) -> str:
    """把 yyyy-MM-dd 这类写法转成 strftime。认不出的部分原样保留。"""
    out: List[str] = []
    pos = 0
    for m in _JAVA_RE.finditer(fmt):
        out.append(fmt[pos : m.start()].replace("%", "%%"))
        out.append(_JAVA_MAP[m.group(0)])
        pos = m.end()
    out.append(fmt[pos:].replace("%", "%%"))
    return "".join(out)


def _format_datetime(now: datetime, fmt: Optional[str]) -> str:
    if not fmt:
        return now.strftime("%Y-%m-%d")
    # 已经带 % 的说明用户直接写了 strftime，别再走 Java 风格转换
    pattern = fmt if "%" in fmt else java_date_to_strftime(fmt)
    try:
        return now.strftime(pattern)
    except Exception:
        return now.strftime("%Y-%m-%d")


def _format_time(now: datetime, fmt: Optional[str]) -> str:
    if not fmt:
        return now.strftime("%H%M%S")
    pattern = fmt if "%" in fmt else java_date_to_strftime(fmt)
    try:
        return now.strftime(pattern)
    except Exception:
        return now.strftime("%H%M%S")


def normalize_legacy_tokens(template: str) -> str:
    """把官方 SaveImage 的 %width% / %date:yyyy-MM-dd% 转成 {} 写法。"""
    def _replace(m: re.Match) -> str:
        expr = m.group(1).strip()
        low = expr.lower()
        if low.startswith("date:"):
            return "{%s}" % expr  # 交给 {date:...} 分支处理
        if low in _LEGACY_SIMPLE:
            return "{%s}" % _LEGACY_SIMPLE[low]
        # %Empty Latent Image.width% 这类跨节点引用在前端展开，
        # 服务端拿不到，原样留着让人看见没生效
        return m.group(0)

    return _LEGACY_RE.sub(_replace, template)


def render_template(template: str, context: Dict[str, Any]) -> str:
    """渲染模板。认不出的 {xxx} 原样保留，方便一眼看出写错了。"""
    if not template:
        return ""
    text = normalize_legacy_tokens(str(template))

    def _sub(m: re.Match) -> str:
        key = m.group(1)
        arg = m.group(2)
        if key not in context:
            return m.group(0)
        value = context[key]
        if callable(value):
            return str(value(arg))
        return str(value)

    return _VAR_RE.sub(_sub, text)


def build_context(
    *,
    name: str = "",
    index: int = 1,
    index_digits: int = 5,
    width: int = 0,
    height: int = 0,
    batch_num: int = 0,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """构造模板变量表。date / time 以可调用对象暴露，支持 {date:%Y-%m}。"""
    now = now or datetime.now()
    return {
        "name": name,
        "index": str(index).zfill(max(int(index_digits), 0)),
        "width": str(width),
        "height": str(height),
        "batch_num": str(batch_num),
        "year": now.strftime("%Y"),
        "month": now.strftime("%m"),
        "day": now.strftime("%d"),
        "hour": now.strftime("%H"),
        "minute": now.strftime("%M"),
        "second": now.strftime("%S"),
        "date": lambda fmt=None: _format_datetime(now, fmt),
        "time": lambda fmt=None: _format_time(now, fmt),
    }


def split_phrases(text: str) -> List[str]:
    """词组输入按行拆。词组内部可能自带逗号，所以不按逗号切。"""
    if not text:
        return []
    return [ln.strip() for ln in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n") if ln.strip()]


def resolve_unique_path(
    directory: Path,
    stem: str,
    ext: str,
    *,
    policy: str = "加序号",
    digits: int = 5,
) -> Optional[Path]:
    """按策略给出最终路径。返回 None 表示按策略应当跳过这张。

    重名后缀也按 `digits` 补零（甲_00002），和 {index} 的位数保持一致：
    否则 甲_2 / 甲_10 在资源管理器里会排成 甲_10 在前，看着像乱序。
    """
    directory = Path(directory)
    candidate = directory / f"{stem}{ext}"
    exists = candidate.exists()

    if policy == "覆盖":
        return candidate
    if policy == "跳过":
        return None if exists else candidate

    # 默认：加序号。不用"扫目录取最大值"这种做法，
    # 那样换目录或进程重启就会错乱，这里只看文件在不在，天然幂等。
    if not exists:
        return candidate
    width = max(int(digits or 0), 0)
    for i in range(2, 10000):
        suffix = str(i).zfill(width) if width else str(i)
        alt = directory / f"{stem}_{suffix}{ext}"
        if not alt.exists():
            return alt
    return None


def fit_stem_to_path(directory: Path, stem: str, ext: str, max_chars: int = MAX_PATH_CHARS) -> str:
    """整条路径过长时继续压缩文件名主体，给重名后缀留 6 个字符。"""
    budget = max_chars - len(str(directory)) - len(ext) - 6
    if budget < 16:
        budget = 16
    if len(stem) <= budget:
        return stem
    return truncate_utf8(stem, max(budget, 8)) or "untitled"


def is_within(child: Path, parent: Path) -> bool:
    """判断 child 是否在 parent 目录内（跨盘符时返回 False）。"""
    try:
        c = os.path.normcase(os.path.abspath(str(child)))
        p = os.path.normcase(os.path.abspath(str(parent)))
        return os.path.commonpath([c, p]) == p
    except ValueError:
        return False


# 序号占位标记：用它代替 {index} 渲染一次，得到可拿去匹配已有文件的模式
INDEX_MARKER = "PKIDXMARK"


def has_index_token(template: str) -> bool:
    """模板里有没有用到序号（含官方 %index% 写法）。"""
    if not template:
        return False
    normalized = normalize_legacy_tokens(str(template))
    return any(m.group(1) == "index" for m in _VAR_RE.finditer(normalized))


def next_index_from_dir(directory: Path, stem_pattern: str, ext: str, default: int = 1) -> int:
    """扫目标目录里同模式的文件，返回下一个可用序号。

    这是官方 SaveImage 的行为：第二次跑接着 002 往下编，
    而不是每次都从 001 开始、撞名后生出 _2 _3 这种尾巴。
    """
    try:
        if not Path(directory).exists():
            return default
        rx = re.compile(
            "^" + re.escape(stem_pattern).replace(INDEX_MARKER, r"(\d+)") + re.escape(ext) + "$",
            re.IGNORECASE,
        )
        best = 0
        found = False
        for p in Path(directory).iterdir():
            if not p.is_file():
                continue
            m = rx.match(p.name)
            if not m:
                continue
            found = True
            try:
                best = max(best, int(m.group(1)))
            except (TypeError, ValueError):
                continue
        return best + 1 if found else default
    except OSError:
        return default