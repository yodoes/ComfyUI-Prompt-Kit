"""
文本展示节点（P0）

一个框搞定三件事：看上游、手改、复制/存词库。

取值规则（`镜像` 是隐藏的状态位，记录"上次自动同步进框的值"）：
  1. 框为空                    -> 透传上游，followed=True
  2. 框 == 镜像（上次同步值）   -> 透传上游，followed=True（上游换了，框跟着换）
  3. 无镜像记录且框 == 上游     -> 透传上游，followed=True（老工作流兼容）
  4. 其他                      -> 输出框内容，followed=False（改过就不再被覆盖）

只比较"框 vs 当前上游"是不够的：上游每次随机变化时，框里存的正是上一次的值，
会永远被判成"手动改过"而不刷新——这是首次实机试用就撞到的 bug，故加 `镜像`。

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
                        "tooltip": "上游文本；框为空或与上次同步值一致时透传上游",
                    },
                ),
                "镜像": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": False,
                        "tooltip": "内部状态：上一次自动同步进框的值，用来判断框有没有被手动改过。前端隐藏，不要手改",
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

    def run(self, 文本内容: str = "", 文本: str = "", 镜像: str = "", **kwargs: Any):
        box = _s(kwargs.get("文本内容", 文本内容))
        upstream = _s(kwargs.get("文本", 文本)).strip()
        mirror = _s(kwargs.get("镜像", 镜像)).strip()
        body = box.strip()

        # 判断"框还是不是上游的镜像"：空框、等于上次同步值、或(无同步记录时)等于当前上游
        if not body:
            followed = True
        elif mirror and body == mirror:
            followed = True
        elif not mirror and body == upstream:
            followed = True
        else:
            followed = False

        out = (upstream or box) if followed else box
        mirror_out = (upstream or body) if followed else mirror

        return {
            "ui": {
                "pk_text": [out],
                "pk_upstream": [upstream],
                "pk_mirror": [mirror_out],
                "pk_followed": [bool(followed)],
            },
            "result": (out,),
        }


NODE_CLASS_MAPPINGS = {NODE_ID: PromptKitTextView}
NODE_DISPLAY_NAME_MAPPINGS = {NODE_ID: "PromptKit · 文本展示"}
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]