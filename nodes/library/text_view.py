"""
文本展示节点（P0）

一个框搞定三件事：看上游、手改、复制/存词库。

取值规则只有一条，前端只按 followed 决定要不要覆盖框：
  1. 框为空            -> 透传上游，followed=True
  2. 框 == 上游(去空格) -> 透传上游，followed=True
  3. 其他              -> 输出框内容，followed=False（改过就不再被覆盖）

「复制 / 粘贴 / 清空 / 保存到词库」全在前端做（见 web/text_view.js），
不入队、不需要跑工作流；本节点声明 OUTPUT_NODE 只是为了让 ui 回填能到前端。
"""
from __future__ import annotations

from typing import Any, Dict

NODE_ID = "PromptKitTextView"


def _s(value: Any) -> str:
    return "" if value is None else str(value)


class PromptKitTextView:
    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        return {
            "required": {
                "文本内容": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": True,
                        "tooltip": "唯一的文本框：内容等于上游时跟着上游走，改过就以这里为准，清空回到跟随",
                    },
                ),
            },
            "optional": {
                "文本": (
                    "STRING",
                    {
                        "default": "",
                        "forceInput": True,
                        "tooltip": "上游文本；框为空或与上游一致时透传上游",
                    },
                ),
            },
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("文本",)
    FUNCTION = "run"
    OUTPUT_NODE = True
    CATEGORY = "PromptKit/文本"
    SEARCH_ALIASES = ["pk", "promptkit", "文本", "文本展示", "text", "textview"]
    DESCRIPTION = (
        "文本中转展示：自动镜像上游、可手改；"
        "一键复制/粘贴/清空，并可手动保存到词库（点按钮即存，不入队）。"
    )

    def run(self, 文本内容: str = "", 文本: str = "", **kwargs: Any):
        box = _s(kwargs.get("文本内容", 文本内容))
        upstream = _s(kwargs.get("文本", 文本)).strip()
        body = box.strip()

        if not body or body == upstream:
            out = upstream or box
            followed = True
        else:
            out = box
            followed = False

        return {
            "ui": {
                "pk_text": [out],
                "pk_upstream": [upstream],
                "pk_followed": [bool(followed)],
            },
            "result": (out,),
        }


NODE_CLASS_MAPPINGS = {NODE_ID: PromptKitTextView}
NODE_DISPLAY_NAME_MAPPINGS = {NODE_ID: "PromptKit · 文本展示"}
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]