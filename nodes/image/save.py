"""
PromptKit · 保存图像

在 ComfyUI 官方 SaveImage 的基础上扩展，官方行为原样保留：
  - 单张出图和官方一样好用，默认文件名 `ComfyUI_00001`
  - PNG 写入 prompt + workflow 两个文本块，拖回画布能完整复原

扩展点：
  - `文件名` 单行、可接线：接上游动态字符串（每个词组一次执行），也能直接手填
  - 三级模板：输出目录 / 子目录模板 / 文件名模板，都支持变量
  - 兼容官方 %width% %date:yyyy-MM-dd% 写法
  - 非 PNG 或关闭元数据时，写同名 workflow JSON 侧车（可直接拖进画布）
  - 目标目录在 output 之外时，额外生成 temp 缩略图保证节点上有预览
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, PngImagePlugin

try:
    import folder_paths  # type: ignore
except Exception:  # 脱离 ComfyUI 时（离线单测）允许缺失
    folder_paths = None

try:
    from ...core.image_names import (
        DEFAULT_MAX_BYTES,
        INDEX_MARKER,
        build_context,
        fit_stem_to_path,
        has_index_token,
        is_within,
        next_index_from_dir,
        render_template,
        resolve_unique_path,
        sanitize_component,
        sanitize_relative_dir,
        truncate_utf8,
    )
except ImportError:  # pragma: no cover - 作为顶层包被加载时
    from core.image_names import (  # type: ignore
        DEFAULT_MAX_BYTES,
        INDEX_MARKER,
        build_context,
        fit_stem_to_path,
        has_index_token,
        is_within,
        next_index_from_dir,
        render_template,
        resolve_unique_path,
        sanitize_component,
        sanitize_relative_dir,
        truncate_utf8,
    )

_EXT_MAP = {"png": ".png", "jpg": ".jpg", "webp": ".webp"}
_PREVIEW_SUBFOLDER = "promptkit_preview"
_PREVIEW_MAX_KEEP = 400
_DISABLE_METADATA: Optional[bool] = None


def _output_dir() -> Path:
    """ComfyUI 的 output 目录；脱离 ComfyUI 时退化为当前目录下的 output。"""
    if folder_paths is not None:
        try:
            return Path(folder_paths.get_output_directory())
        except Exception:
            pass
    return Path.cwd() / "output"


def _comfy_root() -> Path:
    """ComfyUI 根目录，用来支持 `{comfy}` 这种短写法。"""
    if folder_paths is not None:
        try:
            base = getattr(folder_paths, "base_path", None)
            if base:
                return Path(base)
        except Exception:
            pass
    return _output_dir().parent


# 输出目录里可用的位置占位符：写 `{output}` 比一整条绝对路径好认
_LOCATION_TOKENS = {
    "output": _output_dir,
    "comfy": _comfy_root,
}
_LOCATION_TOKEN_RE = re.compile(r"\{(output|comfy)\}", re.IGNORECASE)


def _resolve_root(raw: str) -> Path:
    """把「输出目录」的原始值解析成绝对路径。

    顺序：位置占位符 → 日期变量 → 环境变量 → ~ → 相对路径挂到 output 下。
    """
    text = str(raw or "").strip()
    if not text:
        return _output_dir()

    text = _LOCATION_TOKEN_RE.sub(lambda m: str(_LOCATION_TOKENS[m.group(1).lower()]()), text)

    # 日期变量：{date:%Y-%m} / {time} 等，与文件名模板同一套写法
    ctx = build_context()
    date_ctx = {k: v for k, v in ctx.items() if k in ("date", "time", "year", "month", "day")}
    text = render_template(text, date_ctx)

    text = os.path.expandvars(os.path.expanduser(text))
    root = Path(text)
    if not root.is_absolute():
        root = _output_dir() / root
    return root


def _temp_dir() -> Path:
    if folder_paths is not None:
        try:
            return Path(folder_paths.get_temp_directory())
        except Exception:
            pass
    return Path(tempfile.gettempdir())


def _metadata_disabled() -> bool:
    """尊重 --disable-metadata 启动参数，和官方节点行为一致。"""
    global _DISABLE_METADATA
    if _DISABLE_METADATA is None:
        try:
            from comfy.cli_args import args as comfy_args  # type: ignore

            _DISABLE_METADATA = bool(getattr(comfy_args, "disable_metadata", False))
        except Exception:
            _DISABLE_METADATA = False
    return _DISABLE_METADATA


def _pick(kwargs: Dict[str, Any], *names: str, default: Any = None) -> Any:
    """兼容中英文键名取值（与项目其它节点一致）。"""
    for n in names:
        if n in kwargs and kwargs[n] is not None:
            return kwargs[n]
    return default


def _to_pil(image: Any) -> Image.Image:
    arr = 255.0 * image.cpu().numpy()
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _build_pnginfo(prompt: Any, extra_pnginfo: Any) -> PngImagePlugin.PngInfo:
    """和官方 SaveImage 完全一致的写法。

    注意这里刻意不加 ensure_ascii=False：Pillow 的 tEXt 块按 latin-1 写，
    含中文时用默认转义才安全，官方的行为也是转义。
    """
    info = PngImagePlugin.PngInfo()
    if prompt is not None:
        info.add_text("prompt", json.dumps(prompt))
    if extra_pnginfo:
        for key, value in extra_pnginfo.items():
            info.add_text(str(key), json.dumps(value))
    return info


def _sidecar_payload(prompt: Any, extra_pnginfo: Any) -> Tuple[Optional[dict], str]:
    """侧车写"纯 workflow 格式"，才能直接拖回画布。

    没有 workflow（例如脚本调 /prompt 跑的）时退回写 API prompt，
    这时拖进画布不保证能还原布局，只作为存档。
    """
    if isinstance(extra_pnginfo, dict):
        wf = extra_pnginfo.get("workflow")
        if isinstance(wf, dict):
            return wf, "workflow"
    if isinstance(prompt, dict) and prompt:
        return prompt, "prompt"
    return None, ""


def _prune_preview_dir(directory: Path) -> None:
    """预览缩略图只留最近若干张，避免 temp 无限膨胀。"""
    try:
        files = [p for p in directory.glob("*.jpg") if p.is_file()]
        if len(files) <= _PREVIEW_MAX_KEEP:
            return
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files[_PREVIEW_MAX_KEEP:]:
            try:
                p.unlink()
            except OSError:
                pass
    except OSError:
        pass


class PromptKitSaveImage:
    """把图像存到指定目录，文件名可接动态字符串，并保留可复原的元数据。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "图像": ("IMAGE", {"tooltip": "要保存的图像，支持批次"}),
                "输出目录": (
                    "STRING",
                    {
                        "default": "{output}",
                        "tooltip": "{output} = ComfyUI 的 output 目录（默认），{comfy} = ComfyUI 根目录；写到别的盘直接填绝对路径，如 D:\\图集；相对路径按 output 解析；也认 {date:%Y-%m}",
                    },
                ),
                "子目录模板": (
                    "STRING",
                    {
                        "default": "",
                        "tooltip": "在输出目录下再分一层，如 {date:%Y-%m-%d}；留空则直接放输出目录",
                    },
                ),
                "文件名": (
                    "STRING",
                    {
                        "default": "ComfyUI",
                        "tooltip": "文件名主体，{name} 取这里的值。可接线接上游动态字符串（每个词组一次执行），也可直接手填；留空按 ComfyUI",
                    },
                ),
                "文件名模板": (
                    "STRING",
                    {
                        "default": "{name}_{index}",
                        "tooltip": "可用变量：{name} {index} {date} {time} {width} {height}；也兼容官方的 %width% %date:yyyy-MM-dd%",
                    },
                ),
                "文件格式": (
                    ["png", "jpg", "webp"],
                    {
                        "default": "png",
                        "tooltip": "png 带 prompt + workflow，可拖回画布完整复原；jpg / webp 体积小但不带元数据，需要事后追溯就把「保存工作流JSON」设为自动",
                    },
                ),
                "重名处理": (
                    ["加序号", "覆盖", "跳过"],
                    {"default": "加序号", "tooltip": "加序号：同名自动追加 _2 _3；覆盖：直接盖；跳过：存在就不存"},
                ),
                "序号位数": (
                    "INT",
                    {
                        "default": 5,
                        "min": 0,
                        "max": 12,
                        "tooltip": "序号的补零位数，{index} 和重名追加的 _00002 都按它算。序号还会接续目录里已有编号（重名处理为「加序号」时生效）",
                    },
                ),
                "保存工作流JSON": (
                    ["不保存", "自动", "总是"],
                    {
                        "default": "不保存",
                        "tooltip": "自动：图片本身不带元数据时才写（选 jpg/webp 时建议开，否则图里没词、事后无从追溯）。JSON 是纯 workflow 格式，可直接拖进画布",
                    },
                ),
            },
            "optional": {
                "图片质量": (
                    "INT",
                    {
                        "default": 95,
                        "min": 1,
                        "max": 100,
                        "tooltip": "jpg / webp 的有损质量，默认 95 即质量优先档。推荐区间：jpg 90–95（越高细节越多、体积越大），webp 80–90（同质量下码率效率更高，80 已接近 jpg 的 92）；低于 80 会明显丢细节",
                    },
                ),
                "压缩级别": (
                    "INT",
                    {
                        "default": 4,
                        "min": 0,
                        "max": 9,
                        "tooltip": "仅 PNG。无损压缩强度，只影响体积与耗时、不影响画质。推荐区间 4–6：4 与 ComfyUI 官方 SaveImage 一致（速度优先），6 体积更小但慢约一倍；0 不压缩（体积最大），9 最慢且收益递减。默认 4",
                    },
                ),
                "生成预览图": (
                    "BOOLEAN",
                    {"default": True, "tooltip": "目标目录在 output 之外时，额外生成一张缩略图用于节点预览"},
                ),
            },
            "hidden": {"prompt": "PROMPT", "extra_pnginfo": "EXTRA_PNGINFO"},
        }

    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("图像",)
    FUNCTION = "save"
    OUTPUT_NODE = True
    CATEGORY = "PromptKit/图像"
    SEARCH_ALIASES = ["pk", "promptkit", "保存图像", "save image", "保存图片"]
    DESCRIPTION = "保存图像：动态文件名（可接上游字符串）、目录与文件名模板、PNG 元数据，非 PNG 时写 workflow JSON 侧车。"

    def save(self, **kwargs) -> Dict[str, Any]:
        images = _pick(kwargs, "图像", "images")
        if images is None:
            return {"ui": {"images": []}, "result": (None,)}

        root_raw = str(_pick(kwargs, "输出目录", "output_dir", default="") or "").strip()
        subdir_template = str(_pick(kwargs, "子目录模板", "subdir_template", default="") or "")
        name_template = str(_pick(kwargs, "文件名模板", "filename_template", default="{name}_{index}") or "")
        name_raw = str(_pick(kwargs, "文件名", "filename", default="ComfyUI") or "").strip()
        file_format = str(_pick(kwargs, "文件格式", "format", default="png") or "png").lower()
        dup_policy = str(_pick(kwargs, "重名处理", "dup_policy", default="加序号") or "加序号")
        index_digits = int(_pick(kwargs, "序号位数", "index_digits", default=5) or 0)
        # 元数据不再给开关：PNG 一律写 prompt + workflow。
        # 唯一例外是 ComfyUI 启动时的 --disable-metadata（那是全局的显式意图，不该被节点绕过）。
        write_meta = bool(_pick(kwargs, "写入元数据", "write_metadata", default=True))
        json_policy = str(_pick(kwargs, "保存工作流JSON", "save_workflow_json", default="不保存") or "不保存")
        quality = int(_pick(kwargs, "图片质量", "JPG质量", "quality", default=95) or 95)
        compress_level = int(_pick(kwargs, "压缩级别", "compress_level", default=4) or 4)
        make_preview = bool(_pick(kwargs, "生成预览图", "preview", default=True))
        # 只有一个名字来源：接线的动态字符串，或者手填；空着按官方默认前缀
        name = sanitize_component(name_raw or "ComfyUI", max_bytes=DEFAULT_MAX_BYTES)

        prompt = kwargs.get("prompt")
        extra_pnginfo = kwargs.get("extra_pnginfo")

        if file_format not in _EXT_MAP:
            file_format = "png"
        ext = _EXT_MAP[file_format]

        # 根目录：{output}/{comfy} 占位符 → 绝对路径直接用 → 相对路径挂到 output 下
        root = _resolve_root(root_raw)

        output_root = _output_dir()
        meta_enabled = write_meta and not _metadata_disabled()
        png_has_meta = file_format == "png" and meta_enabled
        want_sidecar = json_policy == "总是" or (json_policy == "自动" and not png_has_meta)

        saved_paths: List[str] = []
        json_paths: List[str] = []
        notes: List[str] = []
        ui_images: List[Dict[str, str]] = []
        preview_dir = _temp_dir() / _PREVIEW_SUBFOLDER
        preview_buffer: List[Path] = []

        total = len(images) if hasattr(images, "__len__") else 1

        # 序号起始值：默认像官方 SaveImage 那样扫目录接续（第二次跑给 002），
        # 只在"加序号"策略且模板用到 {index} 时才做；覆盖/跳过交给策略本身处理。
        start_index: Optional[int] = None

        for i in range(total):
            try:
                image = images[i]
                img = _to_pil(image)
                width, height = img.size

                def _ctx(idx: int) -> Dict[str, Any]:
                    return build_context(
                        name=name,
                        index=idx,
                        index_digits=index_digits,
                        width=width,
                        height=height,
                        batch_num=i,
                    )

                def _dir_for(context: Dict[str, Any]) -> Path:
                    if not subdir_template:
                        return root
                    sub_rel = sanitize_relative_dir(render_template(subdir_template, context))
                    return root / sub_rel if sub_rel else root

                # 先探一次目录（子目录模板通常不含 {index}，用 1 探足够）
                probe_dir = _dir_for(_ctx(1))

                if start_index is None:
                    start_index = 1
                    if dup_policy == "加序号" and has_index_token(name_template):
                        probe_ctx = _ctx(1)
                        probe_ctx["index"] = INDEX_MARKER
                        stem_pattern = sanitize_component(
                            render_template(name_template, probe_ctx),
                            fallback=name,
                            max_bytes=DEFAULT_MAX_BYTES,
                        )
                        if INDEX_MARKER in stem_pattern:
                            probe_dir.mkdir(parents=True, exist_ok=True)
                            start_index = next_index_from_dir(probe_dir, stem_pattern, ext)

                ctx = _ctx(start_index + i)
                target_dir = _dir_for(ctx)
                target_dir.mkdir(parents=True, exist_ok=True)

                stem_raw = render_template(name_template, ctx)
                # 模板里若混进了分隔符，这里按单段清洗，避免写到别处
                stem = sanitize_component(stem_raw, fallback=name, max_bytes=DEFAULT_MAX_BYTES)
                stem = fit_stem_to_path(target_dir, stem, ext)
                if not stem:
                    stem = "untitled"

                final_path = resolve_unique_path(
                    target_dir, stem, ext, policy=dup_policy, digits=index_digits
                )
                if final_path is None:
                    notes.append(f"{stem}{ext} 已存在，按策略跳过")
                    continue

                save_kwargs: Dict[str, Any] = {}
                if file_format == "png":
                    save_kwargs["compress_level"] = max(0, min(9, compress_level))
                    if png_has_meta:
                        save_kwargs["pnginfo"] = _build_pnginfo(prompt, extra_pnginfo)
                elif file_format == "jpg":
                    if img.mode not in ("RGB", "L"):
                        img = img.convert("RGB")
                    save_kwargs["quality"] = max(1, min(100, quality))
                    save_kwargs["optimize"] = True
                else:  # webp
                    save_kwargs["quality"] = max(1, min(100, quality))
                    save_kwargs["method"] = 6

                img.save(str(final_path), **save_kwargs)
                saved_paths.append(str(final_path))

                # 侧车 JSON
                if want_sidecar:
                    payload, kind = _sidecar_payload(prompt, extra_pnginfo)
                    if payload is None:
                        notes.append("没有可写的工作流数据，未生成 JSON")
                    else:
                        jpath = final_path.with_suffix(".json")
                        with open(jpath, "w", encoding="utf-8") as fh:
                            json.dump(payload, fh, ensure_ascii=False, indent=1)
                        json_paths.append(str(jpath))
                        if kind == "prompt":
                            notes.append("本次运行没有 workflow，JSON 里存的是 API prompt")

                # 节点预览：output 内走标准通道，output 外生成缩略图
                if is_within(final_path, output_root):
                    try:
                        rel = os.path.relpath(str(final_path.parent), str(output_root))
                    except ValueError:
                        rel = ""
                    subfolder = "" if rel in (".", "") else rel.replace("\\", "/")
                    ui_images.append(
                        {"filename": final_path.name, "subfolder": subfolder, "type": "output"}
                    )
                elif make_preview:
                    # 缩略图只服务节点预览：前端预览控件只缩小不放大（scale 上限 1），
                    # 所以节点拉大到超过这张图后预览就不再变大、改为居中留白。
                    # 512 长边在默认节点尺寸下已够清晰，故不上调配尺寸；output 内的图
                    # 走原图通道，预览上限即出图像素，两者表现不同属预期。
                    preview_dir.mkdir(parents=True, exist_ok=True)
                    thumb = img.copy()
                    thumb.thumbnail((512, 512))
                    if thumb.mode not in ("RGB", "L"):
                        thumb = thumb.convert("RGB")
                    tpath = preview_dir / f"{uuid.uuid4().hex[:12]}.jpg"
                    thumb.save(str(tpath), "JPEG", quality=85)
                    preview_buffer.append(tpath)
                    ui_images.append({"filename": tpath.name, "subfolder": _PREVIEW_SUBFOLDER, "type": "temp"})
            except Exception as exc:  # 单张失败不影响整批
                notes.append(f"第 {i + 1} 张失败：{exc}")

        if preview_buffer:
            _prune_preview_dir(preview_dir)

        note_text = "；".join(notes)
        if saved_paths:
            print(f"[Prompt-Kit] 保存图像：{len(saved_paths)} 张 -> {root}")
        if json_paths:
            print(f"[Prompt-Kit] 保存图像：workflow JSON {len(json_paths)} 份")
        if note_text:
            print(f"[Prompt-Kit] 保存图像备注：{note_text}")

        return {
            "ui": {"images": ui_images},
            "result": (images,),
        }


NODE_CLASS_MAPPINGS = {"PromptKitSaveImage": PromptKitSaveImage}
NODE_DISPLAY_NAME_MAPPINGS = {"PromptKitSaveImage": "PromptKit · 保存图像"}