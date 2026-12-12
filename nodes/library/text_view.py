"""
文本展示节点（P0）

一个框搞定三件事：看上游、手改、复制/存词库。

取值规则（"镜像"= 上一次自动同步进框的值，用来区分"框里的字是我填的还是用户改的"）：
  1. 框为空                  -> 透传上游，followed=True
  2. 框 == 镜像（上次同步值） -> 透传上游，followed=True（上游换了，框跟着换）
  3. 其他                    -> 输出框内容，followed=False（改过就不再被覆盖）

只比较"框 vs 当前上游"是不够的：上游每次随机变化时，框里存的正是上一次的值，
会永远被判成"手动改过"而不刷新——这是首次实机试用就撞到的 bug。

镜像值不存在 Python 控件里，而是由前端写在 node.properties["pk_text_mirror"]，
经 hidden 输入 extra_pnginfo 带下来的工作流 JSON 读回。这样节点上永远只有
"文本"口 + 一个框，不需要藏任何假控件（v0.8.0-dev 早期版本藏过，元素绝对定位
导致重叠，见台账 15.9）。

「复制 / 粘贴 / 清空 / 保存到词库」全在前端做（见 web/text_view.js），
不入队、不需要跑工作流；本节点声明 OUTPUT_NODE 只是为了让 ui 回填能到前端。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

NODE_ID = "PromptKitTextView"
MIRROR_KEY = "pk_text_mirror"


def _s(value: Any) -> str:
    return "" if value is None else str(value)


def _find_self(extra_pnginfo: Any, unique_id: Any) -> Optional[dict]:
    """在工作流 JSON 里找到本节点自己（extra_pnginfo["workflow"]["nodes"]）。"""
    if not isinstance(extra_pnginfo, dict):
        return None
    workflow = extra_pnginfo.get("workflow")
    if not isinstance(workflow, dict):
        return None
    nodes = workflow.get("nodes")
    if not isinstance(nodes, list):
        return None

    target: Any = unique_id
    try:
        target = int(unique_id)
    except (TypeError, ValueError):
        pass

    for node in nodes:
        if isinstance(node, dict) and node.get("id") == target:
            return node
    # id 可能是字符串/数字混用，再按字符串兜一次
    for node in nodes:
        if isinstance(node, dict) and str(node.get("id")) == str(unique_id):
            return node
    return None


def _read_mirror(extra_pnginfo: Any, unique_id: Any) -> str:
    node = _find_self(extra_pnginfo, unique_id)
    if not node:
        return ""
    props = node.get("properties")
    if not isinstance(props, dict):
        return ""
    return _s(props.get(MIRROR_KEY)).strip()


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
                        "tooltip": "唯一的文本框：内容等于上次同步值就跟着上游走，改过就以这里为准，清空回到跟随",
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
            },
            "hidden": {
                "unique_id": "UNIQUE_ID",
                "extra_pnginfo": "EXTRA_PNGINFO",
            },
        }

    RETURN_TYPES = ("STRING", "INT")
    RETURN_NAMES = ("文本", "字数")
    FUNCTION = "run"
    OUTPUT_NODE = True
    CATEGORY = "PromptKit/文本"
    SEARCH_ALIASES = ["pk", "promptkit", "文本", "文本展示", "text", "textview"]
    DESCRIPTION = (
        "文本中转展示：自动镜像上游、可手改；"
        "一键复制/粘贴/清空，并可手动保存到词库（点按钮即存，不入队）。"
        "第二个输出给字数，方便估 token 量。"
    )

    def run(
        self,
        文本内容: str = "",
        文本: str = "",
        unique_id: Any = None,
        extra_pnginfo: Any = None,
        **kwargs: Any,
    ):
        box = _s(kwargs.get("文本内容", 文本内容))
        upstream = _s(kwargs.get("文本", 文本)).strip()
        mirror = _read_mirror(extra_pnginfo, unique_id)
        body = box.strip()

        # 框还是不是上游的镜像：空框、或等于上次同步值，都算跟随
        if not body:
            followed = True
        elif mirror and body == mirror:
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
            "result": (out, len(out)),
        }


NODE_CLASS_MAPPINGS = {NODE_ID: PromptKitTextView}
NODE_DISPLAY_NAME_MAPPINGS = {NODE_ID: "PromptKit · 文本展示"}
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]