/**
 * Prompt-Kit 保存图像 · 控件动态显隐
 *
 * 按「文件格式」只展示当前格式有用的参数，避免节点被一堆无关控件撑满：
 *   png        -> 压缩级别、写入元数据
 *   jpg / webp -> JPG质量
 *
 * 只改界面层：Python 侧 INPUT_TYPES 保持全量，老工作流不会因为缺参数报错；
 * 被隐藏的控件依然参与序列化（只是不绘制），所以提交给后端的值不变。
 */
import { app } from "../../scripts/app.js";

const NODE_NAME = "PromptKitSaveImage";

/** 隐藏控件：把高度算成 0，并顺手隐藏它自己的 DOM 元素 */
function setWidgetVisible(widget, visible) {
  if (!widget) return;
  if (widget.__pkOriginalComputeSize === undefined) {
    widget.__pkOriginalComputeSize = widget.computeSize;
  }
  if (visible) {
    widget.computeSize = widget.__pkOriginalComputeSize;
    if (widget.element) widget.element.style.display = "";
  } else {
    widget.computeSize = () => [0, -4];
    if (widget.element) widget.element.style.display = "none";
  }
}

function applyVisibility(node) {
  const widgets = node.widgets;
  if (!widgets) return;
  const fmt = widgets.find((w) => w.name === "文件格式");
  if (!fmt) return;

  const isPng = String(fmt.value ?? "png") === "png";
  setWidgetVisible(widgets.find((w) => w.name === "JPG质量"), !isPng);
  setWidgetVisible(widgets.find((w) => w.name === "压缩级别"), isPng);
  setWidgetVisible(widgets.find((w) => w.name === "写入元数据"), isPng);

  // 高度按新的控件集合重算，宽度保持用户当前拖的宽度
  try {
    const size = node.computeSize();
    const width = node.size && node.size[0] ? node.size[0] : size[0];
    node.setSize([Math.max(width, size[0]), size[1]]);
  } catch (e) {
    // 尺寸重算失败不影响功能，最多留一块空白
  }
}

app.registerExtension({
  name: "PromptKit.SaveImage.WidgetVisibility",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData?.name !== NODE_NAME) return;

    const onNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = onNodeCreated?.apply(this, arguments);
      const node = this;

      const fmt = node.widgets?.find((w) => w.name === "文件格式");
      if (fmt) {
        const originalCallback = fmt.callback;
        fmt.callback = function (...args) {
          const out = originalCallback ? originalCallback.apply(this, args) : undefined;
          applyVisibility(node);
          return out;
        };
      }

      // 加载已有工作流时控件值在 onConfigure 之后才到位，
      // 先存一份入口，onConfigure 里再调一次
      node.__pkApplyVisibility = () => applyVisibility(node);
      requestAnimationFrame(() => applyVisibility(node));
      return result;
    };

    const onConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = onConfigure?.apply(this, arguments);
      this.__pkApplyVisibility?.();
      return result;
    };
  },
});