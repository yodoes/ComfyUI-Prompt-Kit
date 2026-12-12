# ComfyUI-Prompt-Kit

专业级 Prompt 工作台与工具箱。第一阶段聚焦：**字典管理**、**词库/预设管理**、**结构化生成**。

当前版本：`0.8.0-dev`（共 29 个节点；字典 / 词库 / 结构化 / Skill / 图像 / 文本 六类可用）

## 安装

放入 ComfyUI `custom_nodes` 后**完整重启**。无额外 Python 依赖。  
前端面板依赖 `web/*.js`，仅 F5 不够。

## 节点总览

搜索：`pk` / `promptkit` / `字典` / `词库` / `结构化` / `skill`

```text
PromptKit
├── 字典
│   ├── 选词    → 字典选词、字典面板
│   └── 管理    → 新增字典词条
├── 词库
│   ├── 选词    → 词库选词、词库面板
│   └── 管理    → 快速保存到词库
├── 结构化
│   ├── 结构化生成     → 大节点（11 槽 + 可选 NSFW）
│   ├── 分模块/*       → 11 个 SFW 小节点
│   └── NSFW/*         → 6 个 NSFW 小节点（5 附加槽 + 着装服饰）
├── Skill
│   ├── Skill 面板       → 管理 / 生成 / 导入导出 SKILL.md
│   ├── 选 Skill         → 下拉输出正文 / 全文件 / 名称 / 路径
│   └── 快速生成 Skill   → 素材模板生成（可选润色/写盘）
├── 图像
│   └── 保存图像         → 动态文件名 / 目录模板 / PNG 元数据 / workflow JSON 侧车
└── 文本
    └── 文本展示         → 单框镜像上游 / 复制 / 粘贴 / 清空 / 保存到词库
```

### 字典（阶段 2）

| 显示名 | 说明 |
|--------|------|
| **PromptKit · 字典选词** | 搜索 / 分类浏览 / 收藏 |
| **PromptKit · 字典面板** | 点选工作流入口 |
| **PromptKit · 新增字典词条** | 按英文词 + 中文 + 大类/中类线索写入用户词条，无需手填 entry_id |

### 词库（阶段 3）

| 显示名 | 说明 |
|--------|------|
| **PromptKit · 词库选词** | 按库 / 分类 / 标签(AND) / 搜索 / 收藏取完整 prompt |
| **PromptKit · 词库面板** | Web 面板：库切换、标签筛选、多选应用 |
| **PromptKit · 快速保存到词库** | 把上游文本存成预设（可选词库、标题、标签、NSFW 标记） |

### Skill（0.6.x）

| 显示名 | 说明 |
|--------|------|
| **PromptKit · Skill 面板** | 列表/搜索/收藏/编辑/导入导出/规则模板生成/Ollama 润色设置；输出正文或 name |
| **PromptKit · 选 Skill** | 下拉选取已有 Skill，输出正文 / 完整 SKILL.md / 名称 / 路径；支持下拉热更新 |
| **PromptKit · 快速生成 Skill** | 素材→模板（可选润色）→可选写盘；输出完整 SKILL.md / 正文 / 名称 |

数据：`data/skills/`（系统）+ `user_data/skills/`（用户）；格式为目录 + `SKILL.md`。  
兼容 Claude / Cursor / comfyUI-llama-TE 的开放 Skill 格式。词库与结构化面板支持「沉淀为 Skill」。

Skill API：

- `GET  /prompt-kit/skill/{list,get,settings,ollama/models}`
- `POST /prompt-kit/skill/{save,delete,favorite,generate,import,export,reload,settings}`

### 结构化生成（阶段 4）

| 显示名 | 说明 |
|--------|------|
| **PromptKit · 结构化生成** | 大节点：多槽选词 → 中文 prompt；可开 NSFW |
| **PromptKit · {槽名}** | 分槽小节点：按分组「不选/随机/指定」多选合并；含「其它/未归组」兜底 |

要点：

- **独立精选词表**（`data/builder/`），不绑字典 14 类；预留挂字典口子
- **11 个 SFW 槽**：style / camera / subject / face / hair / expression / pose / clothing / accessories / scene / lighting
- **NSFW**：面板独立「显示 NSFW」；B 并入原槽（另设「着装服饰」小节点）+ C 五个附加槽（body / pose / act / props / fluids）
- **纯中文**输出；全局去重默认开；软单选（单击替换，Ctrl 追加）
- **实时预览**：面板调用 `POST /prompt-kit/builder/compose`
- 节点按钮「打开结构化面板」→ 选词 →「应用到节点」

API：

- `GET  /prompt-kit/builder/slots?nsfw=0|1`
- `GET  /prompt-kit/builder/slot/{id}?q=&group=&nsfw=`
- `POST /prompt-kit/builder/compose`
- `POST /prompt-kit/builder/reload`

### 图像（0.7.0）

| 显示名 | 说明 |
|--------|------|
| **PromptKit · 保存图像** | 官方 `SaveImage` 的扩展：动态文件名（可接上游字符串）、目录/文件名模板、PNG 写入 prompt + workflow、非 PNG 时写同名 workflow JSON 侧车 |

要点：

- **一个名字来源**：`文件名` 单行、可接线。接上游动态字符串（每个词组一次执行）或直接手填都行，留空按 `ComfyUI`；输出只有 `图像` 直通
- **序号接续**：`{index}` 会扫目标目录接续已有编号（已有 `yodoes_00001` 则下次出 `yodoes_00002`），与官方 SaveImage 行为一致
- **一个目录一条计数器**：编号只增不减，`序号位数` 只改补零宽度、不改计数；换模板或改位数后编号接着往下走，不会撞名
- **位数统一**：`序号位数` 同时管 `{index}` 和重名追加的 `_00002`，所以 `甲.png` 撞名后是 `甲_00002.png` 而不是 `甲_2.png`，排序不会乱
- **三级模板**：输出目录（默认 `{output}`，即 ComfyUI 的 output；`{comfy}` 为 ComfyUI 根目录，写别的盘用绝对路径）→ 子目录模板 → 文件名模板
- **变量**：`{name} {index} {date} {time} {width} {height}`，`{date:%Y-%m}` 支持 strftime；另兼容官方 `%width%`、`%date:yyyy-MM-dd%`
- **元数据**：PNG 一律同时写 `prompt` 与 `workflow`（无开关），拖回画布可完整复原；`--disable-metadata` 启动参数同样生效
- **侧车 JSON**：纯 workflow 格式，可直接拖进画布；默认 `不保存`，选 jpg/webp 时建议切到 `自动`
- **界面联动**：`文件格式` 切换时自动只显示当前格式有用的参数（png 显示压缩级别，jpg/webp 显示图片质量）
- **文件名清洗**：非法字符、保留名、长度全处理，逗号等中文标点原样保留；单张失败只跳过，不中断队列
- **预览**：目标目录在 output 之外时自动生成缩略图（`temp/promptkit_preview/`，最长边 512，保留最近 400 张），默认开；前端预览控件只缩不放，所以这些图的预览在节点拉大到超过缩略图尺寸后不再变大、改为居中留白。output 内的图直接读原图，预览上限即出图像素
- **开关**：不需要预览可把 `生成预览图` 关掉，省一次缩放和一点 temp 占用

### 文本（0.8.0）

| 显示名 | 说明 |
|--------|------|
| **PromptKit · 文本展示** | 一个框：自动镜像上游、可手改、可一键复制/粘贴/清空，并能手动保存到词库；两个输出：`文本` / `字数` |

要点：

- **一个框的取值规则**：节点内部记一个「镜像」值（上次自动同步进框的内容，存在 `node.properties.pk_text_mirror`，随工作流存盘，不进界面）。框为空、或框仍等于该镜像值 → 透传上游并刷新框（上游每次变都能跟上）；框被改过 → 以框内为准，不再覆盖；点「清空」连镜像一起清掉，回到跟随。判断依据是"框 vs 上次同步值"，不是"框 vs 当前上游"——否则随机上游永远判成手动改过。**节点上因此只有「文本」口 + 一个框，没有任何隐藏控件**
- **四个按钮都在前端**：复制、粘贴、清空、保存到词库，点一下即生效，**不入队、不重跑工作流**
- **保存到词库**：弹窗选词库 / 填标题 / 标签 / NSFW，正文取当前框内容；只列可写库（排除只读、系统与 `bulk_*`），并记住上次选的库。保存前**同库同文判重**，命中时先提示再确认；存完若词库面板开着会顺手刷新它
- **`字数` 输出**：当前输出文本的字符数，接上游后能一眼看出 prompt 涨了多少，估 token 量用
- **与「快速保存到词库」的区别**：那个是执行期自动落库（适合跑批），这个是交互期手动落库（适合挑一条存下来）
- **没有上游也能用**：`文本` 是可选输入，单独摆一个框手打/粘贴同样成立

## 数据目录

```text
data/dictionary/          系统字典（SFW）
data/dictionary_nsfw/     NSFW 字典（可插拔）
data/library/             系统词库 demo
data/builder/             结构化 SFW 精选（index + 11×jsonl）
data/builder_nsfw/        结构化 NSFW（overlay + 5 附加槽）
user_data/library/         用户/全量词库
user_data/builder/        用户覆盖结构化 SFW
user_data/builder_nsfw/   用户覆盖结构化 NSFW
user_data/favorites.json / library_favorites.json / skill_favorites.json / settings.json
data/skills/              系统 Skill 示例
user_data/skills/         用户 Skill
```

## 路线

| 阶段 | 状态 |
|------|------|
| 0 骨架 | ✅ |
| 1 字典数据 | ✅ |
| 2 字典管理 + 面板 | ✅ |
| 3 词库/预设 | ✅ 0.3.x |
| 4 结构化生成 | ✅ 0.4.x 可试用 |
| 5 Skill 资产/生成 | ✅ 0.6.2-dev 可试用 |
| 6 图像保存 | ✅ 0.7.0-dev |
| 7 文本中转（展示 / 复制 / 存库） | ✅ 0.8.0-dev |

## 许可

待定。
