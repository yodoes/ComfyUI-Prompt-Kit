/**
 * Prompt-Kit 保存图像 · 控件动态显隐
 *
 * 按「文件格式」只展示当前格式有用的参数，避免节点被一堆无关控件撑满：
 *   png        -> 压缩级别、写入元数据
 *   jpg / webp -> JPG质量
 *
 * 只改界面层：Python 侧 INPUT_TYPES 保持全量，老工作流不会因为缺参数报错；
 * 被隐藏的控件依然参与序列化（只是不绘制），所以提交给后端的值不变。
 *
 * 注意：不能拿 computeSize 是否为 undefined 当"有没有记录过原值"的标记 ——
 * 前端多数 widget 本来就没有自己的 computeSize（走原型默认），
 * 那样第一次隐藏时会把隐藏函数存成"原值"，之后永远恢复不回来。
 */
import { app } from "../../scripts/app.js";

const NODE_NAME = "PromptKitSaveImage";

/** 记录一次控件的原始状态，之后反复切换都从这里还原 */
function rememberOriginal(widget) {
  if (widget.__pkPatched) return;
  widget.__pkPatched = true;
  widget.__pkHadOwnComputeSize = Object.prototype.hasOwnProperty.call(widget, "computeSize");
  widget.__pkOriginalComputeSize = widget.__pkHadOwnComputeSize ? widget.computeSize : null;
  widget.__pkOriginalDisplay = widget.element ? widget.element.style.display : null;
}

function setWidgetVisible(widget, visible) {
  if (!widget) return;
  rememberOriginal(widget);

  if (visible) {
    if (widget.__pkHadOwnComputeSize && typeof widget.__pkOriginalComputeSize === "function") {
      widget.computeSize = widget.__pkOriginalComputeSize;
    } else {
      // 原本没有自己的 computeSize，删掉自加的那份，回落到原型默认
      delete widget.computeSize;
    }
    if (widget.element) widget.element.style.display = widget.__pkOriginalDisplay ?? "";
  } else {
    widget.computeSize = () => [0, -4];
    if (widget.element) widget.element.style.display = "none";
  }
}

function resizeNode(node) {
  try {
    const size = node.computeSize();
    const width = node.size && node.size[0] ? node.size[0] : size[0];
    node.setSize([Math.max(width, size[0]), size[1]]);
    node.setDirtyCanvas?.(true, true);
  } catch (e) {
    // 尺寸重算失败不影响保存逻辑，最多留一块空白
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

  resizeNode(node);
  // DOM 控件的高度有时要等一帧才结算，再补一次
  requestAnimationFrame(() => resizeNode(node));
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

      // 加载已有工作流时控件值在 onConfigure 之后才到位，先存个入口再调一次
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