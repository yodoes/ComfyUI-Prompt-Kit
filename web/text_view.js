/**
 * Prompt-Kit 文本展示节点（P0）
 *
 * 一个框 + 一行按钮（复制 / 粘贴 / 清空 / 保存到词库）。
 * 四个动作全在前端完成：不入队、不重跑工作流，点一下就算数。
 *
 * 单框取值规则由 Python 侧决定，这里只认两个信号：
 *   followed=true  -> 框刷新成执行结果（还在跟随上游）
 *   followed=false -> 框一律不动（用户改过，别再覆盖）
 *
 * 保存到词库：GET /prompt-kit/library/list + POST /prompt-kit/library/preset
 * 只列可写库（排除 readonly / system / bulk_*），否则会写进 data/library 的仓库文件。
 */
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODE_NAME = "PromptKitTextView";
const BOX_WIDGET = "文本内容";
const MIRROR_WIDGET = "镜像";
const BASE = "/prompt-kit";
const LS_LIB = "pk.textview.library";

const STYLE = {
  row: "display:flex;align-items:center;gap:6px;width:100%;height:28px;padding:2px 6px;box-sizing:border-box;",
  btn:
    "flex:1 1 0;min-width:0;padding:3px 0;cursor:pointer;background:#2f2f2f;border:1px solid #555;" +
    "border-radius:4px;color:#ddd;font:12px system-ui,sans-serif;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;",
  field:
    "padding:6px 8px;border:1px solid #555;border-radius:4px;background:#2a2a2a;color:#eee;" +
    "outline:none;font:inherit;box-sizing:border-box;width:100%;margin-bottom:10px;",
  label: "font-size:12px;color:#aaa;margin-bottom:4px;",
  primary: "padding:6px 14px;cursor:pointer;background:#4a7dff;border:1px solid #4a7dff;border-radius:4px;color:#fff;font:inherit;",
  ghost: "padding:6px 14px;cursor:pointer;background:transparent;border:1px solid #555;border-radius:4px;color:#eee;font:inherit;",
};

function el(tag, style, text) {
  const n = document.createElement(tag);
  if (style) n.style.cssText = style;
  if (text != null) n.textContent = text;
  return n;
}

async function apiGet(path) {
  const res = await api.fetchApi(BASE + path);
  return await res.json();
}

async function apiPost(path, body) {
  const res = await api.fetchApi(BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  return await res.json();
}

let toastTimer = null;
function toast(message, isError) {
  document.querySelectorAll(".pk-toast").forEach((n) => n.remove());
  const box = el(
    "div",
    "position:fixed;left:50%;bottom:68px;transform:translateX(-50%);z-index:100001;" +
      "padding:8px 16px;border-radius:6px;font:13px system-ui,sans-serif;pointer-events:none;" +
      `background:${isError ? "#5a2a2a" : "#243656"};border:1px solid ${isError ? "#b45555" : "#4a7dff"};color:#fff;`,
    message
  );
  box.className = "pk-toast";
  document.body.appendChild(box);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.remove(), 2200);
}

function boxWidget(node) {
  return node?.widgets?.find((w) => w.name === BOX_WIDGET);
}

function mirrorWidget(node) {
  return node?.widgets?.find((w) => w.name === MIRROR_WIDGET);
}

/**
 * 隐藏内部状态控件「镜像」。
 * 踩过的坑：widget 的 DOM 元素是延迟创建的，onNodeCreated 时 element 还是 null，
 * 只压 computeSize 会让"元素还在、布局高度为 0"，于是它和下面的按钮行叠在一起。
 * 所以这里既压尺寸、又隐藏元素，并且每帧补一次（元素/节点重载后可能被重建）。
 */
function hideMirror(node) {
  const w = mirrorWidget(node);
  if (!w) return;
  if (!w.__pkSized) {
    w.computeSize = () => [0, -4];
    w.computeLayoutSize = () => ({ minHeight: 0, maxHeight: 0, minWidth: 0 });
    w.__pkSized = true;
  }
  if (w.element && w.element.style.display !== "none") {
    w.element.style.display = "none";
    w.element.style.height = "0px";
    w.element.style.minHeight = "0px";
  }
}

function editableOf(element) {
  if (!element) return null;
  if (element.tagName === "TEXTAREA" || element.tagName === "INPUT") return element;
  return element.querySelector?.("textarea, input") || null;
}

/** 写值：同时写 widget.value 与真实 DOM，避免新版前端 DOM 控件不同步 */
function setBoxValue(node, text) {
  const w = boxWidget(node);
  if (!w) return false;
  const v = text ?? "";
  w.value = v;
  const dom = editableOf(w.element);
  if (dom) dom.value = v;
  node.setDirtyCanvas?.(true, true);
  app.graph?.setDirtyCanvas?.(true, true);
  return true;
}

/** 镜像位：记录"上一次自动写进框的值"，只由执行结果回填，用户不该碰 */
function setMirrorValue(node, text) {
  const w = mirrorWidget(node);
  if (!w) return;
  const v = text ?? "";
  w.value = v;
  const dom = editableOf(w.element);
  if (dom) dom.value = v;
}

function getBoxText(node) {
  const w = boxWidget(node);
  if (w) {
    const dom = editableOf(w.element);
    if (dom && typeof dom.value === "string") return dom.value;
    return typeof w.value === "string" ? w.value : "";
  }
  return "";
}

async function copyText(node) {
  const text = getBoxText(node).trim();
  if (!text) {
    toast("没有可复制的内容", true);
    return false;
  }
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (e) {
    // 老环境兜底：临时 textarea + execCommand
    const ta = el("textarea", "position:fixed;left:-9999px;top:0;opacity:0;");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (err) {
      ok = false;
    }
    ta.remove();
    if (!ok) toast("复制失败，请手动选中文本复制", true);
    return ok;
  }
}

async function pasteText(node) {
  let text = "";
  try {
    text = await navigator.clipboard.readText();
  } catch (e) {
    const dom = editableOf(boxWidget(node)?.element);
    dom?.focus?.();
    toast("浏览器未放行读取剪贴板，请点开文本框按 Ctrl+V", true);
    return false;
  }
  if (!text) {
    toast("剪贴板是空的", true);
    return false;
  }
  setBoxValue(node, text);
  return true;
}

function flash(btn, okText) {
  if (!btn) return;
  if (!btn.dataset.pkLabel) btn.dataset.pkLabel = btn.textContent;
  btn.textContent = okText;
  btn.disabled = true;
  setTimeout(() => {
    btn.textContent = btn.dataset.pkLabel;
    btn.disabled = false;
  }, 1200);
}

function makeButton(label, onClick) {
  const btn = el("button", STYLE.btn, label);
  btn.onclick = async (e) => {
    e?.stopPropagation?.();
    await onClick(btn);
  };
  return btn;
}

/* ---------------- 保存到词库 ---------------- */

const isWritable = (lib) =>
  !!lib &&
  !lib.readonly &&
  !lib.system &&
  (lib.group || "user") === "user" &&
  !String(lib.id || "").startsWith("bulk");

async function openSaveModal(node) {
  if (!getBoxText(node).trim()) {
    toast("文本框是空的，先放入内容", true);
    return;
  }

  let libs = [];
  try {
    const res = await apiGet("/library/list?include_nsfw=1");
    libs = (res?.libraries || []).filter(isWritable);
  } catch (e) {
    toast("取词库列表失败：" + e, true);
    return;
  }
  if (!libs.length) {
    toast("没有可写的词库，请先用词库面板新建一个", true);
    return;
  }

  const last = localStorage.getItem(LS_LIB) || "";
  const picked = libs.find((l) => l.id === last) || libs[0];

  const overlay = el(
    "div",
    "position:fixed;inset:0;z-index:100000;background:rgba(0,0,0,0.45);display:flex;align-items:center;justify-content:center;"
  );
  const box = el(
    "div",
    "background:#1e1e1e;border:1px solid #555;border-radius:8px;padding:16px;width:440px;max-width:92vw;color:#eee;font:13px system-ui,sans-serif;"
  );
  box.appendChild(el("div", "font-weight:700;margin-bottom:12px;font-size:14px;", "保存到词库"));

  // 词库
  box.appendChild(el("div", STYLE.label, "词库"));
  const sel = el("select", STYLE.field);
  libs.forEach((l) => {
    const opt = el("option", "", `${l.name_zh || l.id}（${l.preset_count ?? 0} 条）`);
    opt.value = l.id;
    if (l.id === picked.id) opt.selected = true;
    sel.appendChild(opt);
  });
  box.appendChild(sel);

  // 标题
  box.appendChild(el("div", STYLE.label, "标题（留空自动取前 20 字）"));
  const title = el("input", STYLE.field);
  title.type = "text";
  title.placeholder = "可不填";
  box.appendChild(title);

  // 标签
  box.appendChild(el("div", STYLE.label, "标签（逗号分隔，可空）"));
  const tags = el("input", STYLE.field);
  tags.type = "text";
  tags.placeholder = "例：人像, 雨夜";
  box.appendChild(tags);

  // NSFW
  const nsfwRow = el("div", "display:flex;align-items:center;gap:8px;margin:2px 0 12px;");
  const nsfw = el("input");
  nsfw.type = "checkbox";
  const nsfwLabel = el("span", "font-size:12px;color:#aaa;", "标记 NSFW");
  nsfwRow.append(nsfw, nsfwLabel);
  box.appendChild(nsfwRow);

  // 正文预览：定高 + 可滚动，长 prompt 也能看全
  const previewText = getBoxText(node).trim();
  const preview = el(
    "div",
    "font-size:12px;color:#bbb;line-height:1.55;height:132px;overflow-y:auto;overflow-x:hidden;" +
      "background:#161616;border:1px solid #333;border-radius:4px;padding:8px;margin-bottom:8px;" +
      "white-space:pre-wrap;word-break:break-word;",
    previewText
  );
  box.appendChild(preview);
  box.appendChild(el("div", "font-size:11px;color:#666;margin-bottom:12px;", `正文共 ${previewText.length} 字`));

  const close = () => overlay.remove();
  const row = el("div", "display:flex;gap:8px;justify-content:flex-end;");
  const cancel = el("button", STYLE.ghost, "取消");
  cancel.onclick = close;
  const save = el("button", STYLE.primary, "保存");
  save.onclick = async () => {
    const prompt = getBoxText(node).trim();
    if (!prompt) {
      toast("文本框是空的", true);
      return;
    }
    const lib = libs.find((l) => l.id === sel.value) || picked;
    save.disabled = true;
    try {
      const res = await apiPost("/library/preset", {
        library_id: sel.value,
        action: "add",
        title_zh: title.value.trim(),
        prompt,
        tags: tags.value
          .split(/[,，;；]/)
          .map((s) => s.trim())
          .filter(Boolean),
        nsfw: !!nsfw.checked,
      });
      if (res?.error || res?.ok === false) {
        toast("保存失败：" + (res.error || "未知错误"), true);
        save.disabled = false;
        return;
      }
      localStorage.setItem(LS_LIB, sel.value);
      toast(`已存入「${lib.name_zh || lib.id}」`);
      close();
    } catch (e) {
      toast("保存失败：" + e, true);
      save.disabled = false;
    }
  };
  row.append(cancel, save);
  box.appendChild(row);
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  title.focus();
}

/* ---------------- 节点装配 ---------------- */

function buildActionRow(node) {
  const row = el("div", STYLE.row);

  const btnCopy = makeButton("复制", async (btn) => {
    if (await copyText(node)) flash(btn, "已复制");
  });
  const btnPaste = makeButton("粘贴", async (btn) => {
    if (await pasteText(node)) flash(btn, "已粘贴");
  });
  const btnClear = makeButton("清空", async (btn) => {
    if (!getBoxText(node).trim()) {
      toast("本来就是空的", true);
      return;
    }
    setBoxValue(node, "");
    setMirrorValue(node, "");
    flash(btn, "已清空");
  });
  const btnSave = makeButton("保存到词库", () => openSaveModal(node));

  row.append(btnCopy, btnPaste, btnClear, btnSave);
  return row;
}

function installUI(node) {
  // 先收拾隐藏位：它必须在 ready 判断之前，否则重载工作流时会被早退跳过
  hideMirror(node);
  if (node.__pkTextViewReady) return;
  const boxW = boxWidget(node);
  if (!boxW) return;
  node.__pkTextViewReady = true;

  // 老工作流没有镜像记录：把当前框内容当成"上次同步值"，否则一升级就被误判成手动改过
  const mw = mirrorWidget(node);
  if (mw && !String(mw.value || "").trim()) {
    const t = getBoxText(node).trim();
    if (t) setMirrorValue(node, t);
  }

  // 一行按钮放在框上方。DOM 控件在 1.59+ 可用；拿不到就退回 4 个原生按钮，至少功能不丢。
  if (typeof node.addDOMWidget === "function") {
    try {
      const dom = node.addDOMWidget("pk_text_actions", "pk_text_actions", buildActionRow(node), {
        serialize: false,
        hideOnZoom: false,
        margin: 4,
        getMinHeight: () => 28,
        getMaxHeight: () => 28,
      });
      if (dom) dom.serialize = false;
    } catch (e) {
      console.warn("[Prompt-Kit] DOM 按钮行创建失败，退回原生按钮", e);
      addNativeButtons(node);
    }
  } else {
    addNativeButtons(node);
  }

  // 让按钮排到文本框前面：widget 绘制顺序 = 数组顺序
  const idx = node.widgets.indexOf(boxW);
  if (idx >= 0) {
    node.widgets.splice(idx, 1);
    node.widgets.push(boxW);
  }

  // 新建时给个像样的初始高度；用户手动调过就不再碰
  requestAnimationFrame(() => {
    if (!node.size) return;
    if (node.size[0] < 340) node.size[0] = 340;
    if (node.size[1] < 240) node.size[1] = 240;
    node.setDirtyCanvas?.(true, true);
  });
}

function addNativeButtons(node) {
  const specs = [
    ["复制", async (btn) => { if (await copyText(node)) flash(btn, "已复制"); }],
    ["粘贴", async (btn) => { if (await pasteText(node)) flash(btn, "已粘贴"); }],
    ["清空", async () => setBoxValue(node, "")],
    ["保存到词库", () => openSaveModal(node)],
  ];
  specs.forEach(([label, fn]) => {
    const w = node.addWidget("button", label, null, () => fn(null));
    if (w) w.serialize = false;
  });
}

app.registerExtension({
  name: "PromptKit.TextView",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData?.name !== NODE_NAME) return;

    const onNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const r = onNodeCreated?.apply(this, arguments);
      const self = this;
      // widgets 可能稍后才齐，微任务 + 下一帧 + 延时各试一次
      installUI(self);
      queueMicrotask(() => installUI(self));
      requestAnimationFrame?.(() => installUI(self));
      setTimeout(() => installUI(self), 120);
      return r;
    };

    const onConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const r = onConfigure?.apply(this, arguments);
      const self = this;
      queueMicrotask(() => installUI(self));
      setTimeout(() => installUI(self), 120);
      return r;
    };

    // DOM 元素可能晚于节点创建、也可能在重载后重建，每帧补一次隐藏（前几帧之后即空转）
    const onDrawForeground = nodeType.prototype.onDrawForeground;
    nodeType.prototype.onDrawForeground = function () {
      hideMirror(this);
      return onDrawForeground?.apply(this, arguments);
    };

    // 执行完只认 followed：跟随就刷框，改过就一个字都不动
    const onExecuted = nodeType.prototype.onExecuted;
    nodeType.prototype.onExecuted = function (message) {
      const r = onExecuted?.apply(this, arguments);
      const m = message || {};
      const followed = Array.isArray(m.pk_followed) ? !!m.pk_followed[0] : false;
      const out = Array.isArray(m.pk_text) ? m.pk_text[0] ?? "" : "";
      const upstream = Array.isArray(m.pk_upstream) ? m.pk_upstream[0] ?? "" : "";
      const mirror = Array.isArray(m.pk_mirror) ? m.pk_mirror[0] ?? "" : "";
      this.__pkLastUpstream = upstream;
      // 跟随：框刷新成新文本，同时把"上次同步值"一起更新；
      // 不跟随：框和镜像都不动，用户改过的内容一个字也不碰
      if (followed) {
        setBoxValue(this, out);
        setMirrorValue(this, mirror);
      }
      this.setDirtyCanvas?.(true, true);
      return r;
    };
  },
});