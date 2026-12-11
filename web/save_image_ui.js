/**
 * Prompt-Kit 保存图像 · 控件动态显隐
 *
 * 按「文件格式」只展示当前格式有用的参数，避免节点被一堆无关控件撑满：
 *   png        -> 压缩级别
 *   jpg / webp -> 图片质量
 *
 * 只改界面层：Python 侧 INPUT_TYPES 保持全量，老工作流不会因为缺参数报错；
 * 被隐藏的控件依然参与序列化（只是不绘制），所以提交给后端的值不变。
 *
 * 三条尺寸规则（踩过的坑，别改）：
 *   1. 新建节点时贴合自然高度
 *   2. 用户一旦手动调过节点高度，切格式不再动尺寸 —— 否则会把多出来的空间抹掉
 *   3. 加载工作流时完全不动尺寸，尊重工作流里存的高度
 *
 * 另外不能拿 computeSize 是否为 undefined 当"有没有记录过原值"的标记：
 * 前端多数 widget 本来就没有自己的 computeSize（走原型默认）。
 *
 * 文件名的多行框单独锁高度（见 lockFileNameHeight）：它是弹性高度的 DOM 控件，
 * 节点一拉大它就把空间吃掉，预览图反而长不大。这里让它的高度只跟内容行数走，
 * 多出来的高度全部留给预览。
 */
import { app } from "../../scripts/app.js";

const NODE_NAME = "PromptKitSaveImage";

/** 记录一次控件的原始状态，之后反复切换都从这里还原 */
function rememberOriginal(widget) {
  if (widget.__pkPatched) return;
  widget.__pkPatched = true;
  widget.__pkHadOwnComputeSize = Object.prototype.hasOwnProperty.call(widget, "computeSize");
  widget.__pkOriginalComputeSize = widget.__pkHadOwnComputeSize ? widget.computeSize : null;
  widget.__pkHadOwnLayoutSize = Object.prototype.hasOwnProperty.call(widget, "computeLayoutSize");
  widget.__pkOriginalLayoutSize = widget.__pkHadOwnLayoutSize ? widget.computeLayoutSize : null;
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
    if (widget.__pkHadOwnLayoutSize && typeof widget.__pkOriginalLayoutSize === "function") {
      widget.computeLayoutSize = widget.__pkOriginalLayoutSize;
    } else {
      delete widget.computeLayoutSize;
    }
    if (widget.element) widget.element.style.display = widget.__pkOriginalDisplay ?? "";
  } else {
    widget.computeSize = () => [0, -4];
    // 新版前端的 DOM 控件走 computeLayoutSize，单压 computeSize 会留半截空档
    widget.computeLayoutSize = () => ({ minHeight: 0, maxHeight: 0, minWidth: 0 });
    if (widget.element) widget.element.style.display = "none";
  }
}

function naturalHeight(node) {
  try {
    return node.computeSize ? node.computeSize()[1] : null;
  } catch (e) {
    return null;
  }
}

/* ---------------- 文件名多行框：高度只跟行数走 ---------------- */

const FILE_NAME_WIDGET = "文件名";
const MIN_ROWS = 1;
const MAX_ROWS = 8;

function textareaOf(widget) {
  const el = widget?.element;
  if (!el) return null;
  if (el.tagName === "TEXTAREA") return el;
  return el.querySelector?.("textarea") ?? null;
}

/** 行高与内边距从真实 textarea 上量，别写死像素 */
function rowMetrics(widget) {
  const ta = textareaOf(widget);
  if (!ta) return { lineHeight: 20, padding: 16 };
  const cs = getComputedStyle(ta);
  let lineHeight = parseFloat(cs.lineHeight);
  if (!isFinite(lineHeight) || lineHeight <= 0) {
    lineHeight = (parseFloat(cs.fontSize) || 14) * 1.4;
  }
  const padding =
    (parseFloat(cs.paddingTop) || 0) +
    (parseFloat(cs.paddingBottom) || 0) +
    (parseFloat(cs.borderTopWidth) || 0) +
    (parseFloat(cs.borderBottomWidth) || 0) +
    2;
  return { lineHeight, padding };
}

function fileNameHeight(widget) {
  const text = String(widget?.value ?? "");
  const lines = Math.max(1, text.split("\n").length);
  const rows = Math.min(Math.max(lines, MIN_ROWS), MAX_ROWS);
  const { lineHeight, padding } = rowMetrics(widget);
  return Math.round(rows * lineHeight + padding);
}

function lockFileNameHeight(node) {
  const widget = node.widgets?.find((w) => w.name === FILE_NAME_WIDGET);
  if (!widget || widget.__pkHeightLocked) return;
  widget.__pkHeightLocked = true;

  // 新版前端按 computeLayoutSize 分配高度：min = max 就把高度钉死
  widget.computeLayoutSize = () => {
    const h = fileNameHeight(widget);
    return { minHeight: h, maxHeight: h, minWidth: 0 };
  };
  // 组件的 options 钩子是最稳的一层：ComponentWidgetImpl 的 computeLayoutSize
  // 直接读 getMinHeight / getMaxHeight，改这里不依赖原型补丁是否被绕过
  const options = widget.options ?? (widget.options = {});
  options.getMinHeight = () => fileNameHeight(widget);
  options.getMaxHeight = () => fileNameHeight(widget);
  // 旧版画布路径读 computeSize，一并钉住
  widget.computeSize = (width) => [width ?? node.size?.[0] ?? 320, fileNameHeight(widget)];

  /** 行数变多时把节点撑到装得下；行数变少不动，多余空间留给预览 */
  const grow = () => {
    requestAnimationFrame(() => {
      const need = naturalHeight(node);
      if (need == null) return;
      const width = node.size?.[0] ?? 320;
      if ((node.size?.[1] ?? 0) < need - 1) node.setSize([width, need]);
      node.setDirtyCanvas?.(true, true);
    });
  };

  const bindInput = () => {
    const ta = textareaOf(widget);
    if (!ta) return false;
    if (!ta.__pkInputBound) {
      ta.__pkInputBound = true;
      ta.addEventListener("input", grow);
    }
    return true;
  };

  if (!bindInput()) {
    // DOM 可能还没挂上，短暂重试几次
    let tries = 0;
    const timer = setInterval(() => {
      if (bindInput() || ++tries > 20) clearInterval(timer);
    }, 50);
  }

  const originalCallback = widget.callback;
  widget.callback = function (...args) {
    const out = originalCallback ? originalCallback.apply(this, args) : undefined;
    grow();
    return out;
  };
}

/**
 * @param {"init"|"change"|"configure"} mode
 *   init      新建节点：贴合自然高度
 *   change    用户切格式：仅当节点没被手动撑大时才重算高度
 *   configure 加载工作流：一律不动尺寸
 */
function applyVisibility(node, mode = "change") {
  const widgets = node.widgets;
  if (!widgets) return;
  const fmt = widgets.find((w) => w.name === "文件格式");
  if (!fmt) return;

  const before = naturalHeight(node);
  const savedHeight = node.size?.[1] ?? before ?? 0;
  // 用户手动多拉出来的高度。>1 就认为"这是用户要的版式，别碰"
  const extra = before == null ? 0 : Math.max(0, savedHeight - before);

  const isPng = String(fmt.value ?? "png") === "png";
  // 图片质量：jpg / webp 都有损，png 用不到
  setWidgetVisible(widgets.find((w) => w.name === "图片质量"), !isPng);
  setWidgetVisible(widgets.find((w) => w.name === "压缩级别"), isPng);

  if (mode === "configure") return;

  const shouldResize = mode === "init" || extra <= 1;
  if (!shouldResize) return;

  const after = naturalHeight(node);
  if (after == null) return;
  const target = mode === "init" ? after : after + extra;
  if (Math.abs(savedHeight - target) > 1) {
    node.setSize([node.size?.[0] ?? 240, target]);
    node.setDirtyCanvas?.(true, true);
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

      // 先锁文件名高度，后面的自然高度计算才是准的
      lockFileNameHeight(node);

      const fmt = node.widgets?.find((w) => w.name === "文件格式");
      if (fmt) {
        const originalCallback = fmt.callback;
        fmt.callback = function (...args) {
          const out = originalCallback ? originalCallback.apply(this, args) : undefined;
          applyVisibility(node, "change");
          return out;
        };
      }

      requestAnimationFrame(() => applyVisibility(node, "init"));
      return result;
    };

    const onConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = onConfigure?.apply(this, arguments);
      // 工作流里存了节点高度，这里只对齐控件显隐，绝不改尺寸
      return result;
    };
  },
});
