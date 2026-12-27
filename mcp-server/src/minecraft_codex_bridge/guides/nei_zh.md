# GTNH NEI 操作指南

适用 Minecraft 1.7.10 的 GTNH NotEnoughItems。原生书签 API 参考 **2.8.171-GTNH**，快捷键参考 **2.8.155-GTNH**，其余基础行为参考 **2.8.145-GTNH**。升级或重绑后读取当前 Controls、绑定与 tooltip。默认 `compact` 模式优先平铺原生目标（见[快速入门](compact_zh.md)），下文规范业务原名按目录 `readOnly` 属性经 `mcb_observe` 或 `mcb_call` 传入 `tool` 与 `args`（`legacy` 直接调用）。

## 原生结构预览

预览适配支持 BlockRenderer6343 1.4.23/1.4.25 字段布局（含受保护元素映射与处理器内选择）。打开目标物品配方或用途后，用当前 `screenId` 调 `mcb_nei_view(section="preview")`，控件与方块详情用 `section="detail"` + `target="preview_controls"|"preview_blocks"`，沿用 `contextToken` 执行 `mcb_nei_preview_control` 并在修改后重读。

`set_camera`/`set_tier`/`set_layer`/`select_block`/`clear_selection` 走原生模型与回调。层范围以已安装滑块 `minimum`/`maximum` 为准（1.4.25 以 0 表全部层、1..高度表各层；旧版以 -1 表全部层）。切等级可能重建几何与边界；预览方块不证明实际方块或成型。

## 按目标选择收藏与领取

- 仅需成品：人工按 **A** 做物品级收藏，不为取一件用 **Shift+A** 存整方；需要输入输出关系时再收藏配方（`bookmarkItemsWithRecipe` 附配方 ID 不等同收藏全部原料）。
- 区分配方单轮产量、书签记录量与本次领取量：一轮产 N 件仅需 1 件时，直接用 `mcb_nei_item_action(action="take",neiItemId=...,count=1)`，不按配方倍率领取（`take` 仅用于已授权创造领取，须创造模式、developer profile、原生 NEI 权限、玩家物品栏页、空光标、足够普通背包容量且不超原生堆叠上限）。保留完整 metadata/NBT 并核对双端库存增量与光标。
- Agent 优先复用面板精确条目；新增单物品书签用 `mcb_nei_bookmark_action(action="add_item")` + `neiItemId`，存整方用 `mcb_nei_navigate(action="bookmark", index=<原始 recipeIndex>, saveCount=...)`。带 NBT/动态参数的产物不得重建成无 NBT 模板。

人工快捷键按需查[书签快捷键详表](#书签快捷键详表)，不作模拟实体修饰键的依据。

## 临时假物品与书签清理

仅用于标记、写样板等一次性步骤的 NEI 假物品与书签默认属临时项，验收后或任务中止时主动清理，不必等待另行要求。

- 先确认目标标记、配置或已编码样板正确，再清理来源假物品与无用任务书签；保留目标标记、已编码样板及真实光标/背包物品（已配置虚拟槽不属待清来源假物品）。
- 语义假物品标记已自动释假光标（核对 `ghostRelease`）；残余假光标调 `mcb_nei_item_action(action="release",screenId=...)`，验 `ghostRelease.available=true` 且 `ghostPresentAfter=false`（不等于书签清理）。失败时单独恢复清理，不重复标记或编码。
- 记录本任务新增书签及所在页；复用的既有书签不自动变临时，永久或后续需用书签在交接中写明用途直至明确弃用。大批量按任务/批次建独立命名空间（namespace：通过 `<`/`>` 切至末尾空白页，有条目后自动再补新空白页，区别于页内翻页、配方分组与 `mcb_nei_navigate(action="page")` 配方翻页；移除空页后索引可变）。

用下文原生书签操作清理，跳过项与缺口如实报告并按[工作区指南](workspace_zh.md#原生控制缺口与必要反馈)登记，不静默转桌面输入或文件编辑。

## 原生书签管理

先调 `mcb_nei_bookmarks(screenId=...)`（紧凑模式：`mcb_nei({"op":"bookmarks","args":{"screenId":"<current-screenId>"}})`）读取 `contextToken`、当前命名空间、分组、可见行与精确条目 ID。条目分页限当前命名空间，状态或内容变化后令牌失效须重读；删尽末项后 NEI 保存前自动整理空白占位页。

`mcb_nei_bookmark_action` 均需当前 `screenId` 与 `contextToken`：

| 动作 | 目标与效果 |
| --- | --- |
| `add_item` | 精确 `neiItemId`、`taskId`，可选 `count`（默认 0）、`groupId`、`retention`；保留完整 NBT，不覆盖已有条目。 |
| `retain` | 明确 `entryIds`、`taskId` 与 `retention=temporary\|permanent\|future` 显式归类已有条目。 |
| `cleanup` | 按 `taskId` 跨页清理本任务临时项，保留未登记/永久/待用项；含保留或未登记项的关联配方整份跳过。 |
| `remove` / `remove_recipe` / `remove_group` | 按 `entryIds`/`groupId` 删除：配方书签按同组同页整份删（他处独立收藏保留）；永久/待用项明确弃用后加 `releaseRetained=true` 解除保护再删。 |
| `namespace_new` / `namespace_select` | 选末尾空白集合或当前 `namespaceId`；新页写入条目后自动提供下页。 |
| `group_rows` | 按 `visibleRows` 的 `startRow`/`endRow` 新建组（省 `groupId`）、回默认组（0）或并入已有组，沿用原生配方链规则。 |
| `group_mode` / `recipe_collapse` | 设组 `viewMode`（`DEFAULT`/`TODO_LIST`）、`crafting` 或 `collapsed`；`recipe_collapse` 需实际 crafting 组内 `entryId`。 |
| `move_item` / `move_group` | 按条目 ID/可见行排序，`move_group` 可传 `sourceNamespaceId` 跨页移动。 |
| `quantity` | 按 `item`/`recipe`/`group` 作用域与精确 ID 施加有界倍率 `delta`（仅改书签需求，不动真实库存）。 |

存整方用 `mcb_nei_navigate(action="bookmark", index=<原始 recipeIndex>, saveCount=..., taskId=..., retention="temporary")`，仅登记新建条目；需复用项清理前改为 `future`/`permanent`。保留归属随当次客户端/世界内存对象存在，重载后失归属按未登记保留，须按任务记录核对再显式归类。`add_item.count` 为传入 NEI 的来源堆叠数量，保存后的实际需求量由原生流体/NBT 转换决定，不直接等同保存量，须回读原生 `amount` 与 `multiplier`（普通组调量仅作用于正需求项，零需求模板不变；0 号组永久存在）。单次清理限 512 项、观察限 64 命名空间 / 4096 项；核 `deletedEntryIds`/`skippedEntryIds`/`cleanupComplete`/`changed`；原生保存不等于磁盘持久证明，异常先观察不重放。

## 先确认焦点，悬停和按键来源

优先用 `mcb_gui`/`mcb_gui_widgets`/`mcb_inventory`/`mcb_gui_tooltip`/`mcb_nei` 读取当前界面（精确查身份用 `mcb_item`），实际 `ItemStack.getTooltip` 优于模板；仅必要或授权时截图（`mcb_capture` 默认不含截图，桥接不写 PNG 也不清除宿主媒体历史）。

`mcb_nei(screenId=...)` 读当前 GuiRecipe 的 handler、原始 recipeIndex 与 PositionedStack（默认 `offset=0`、`limit=4`/上限 16，`includeTooltips` 默认 false，`advanced` 不模拟修饰键）。虚拟位非容器槽号；支持 GT 原始输入输出、流体、rawEUt/耗时/概率/metadata 与 `displayOverclock`（非实机计算）。offset 对应可见原始引用而非全 handler `recipeCount`；每配方限 64 位、每位 32 候选，核 `positionsVisited`/`softBudgetPartial`/`alternativesTruncated`（软预算耗尽致空数组不代表无输出）。`chance` 以 0.01% 计（10000=100%）。

人工操作前注意搜索框焦点（聚焦时 R/U/A 当文本输入，首次 Esc 可能仅失焦）。实时绑定查 `mcb_bindings` 或 Controls（2.8.145 起走 `options.txt` 的 `key_nei.options.keys.*`，忽略 `config/NEI/client.cfg` 旧 `keys.gui.*`）。`mcb_gui_key` 仅支持固定导航与有限文本，不模拟 `Keyboard.isKeyDown`、悬停或修饰键；坐标手势仅用 `mcb_gui_click`，真槽用 `mcb_slot_click`，AE 虚拟资源用 `mcb_ae_action`。

## 后台语义打开与导航

`mcb_nei_open` 传当前 `screenId`（无 GUI 时传空串）、`mode=crafting|usage` 与单一 `source`：`registry`（无实时 NBT 模板）、`inventory`（0..255 背包槽）、`container`（当前真槽号）、`recipe`（当前 handler 原 `recipeIndex`、`inputs`/`outputs`/`other`、`position` 0..63、`alternative` 0..31）；优先实际堆叠源。

`mcb_nei_navigate` 需非空 `screenId`：`handler`/`page` 传有效 `index`，`back` 无 `index`；`bookmark` 传原 `recipeIndex` 与 `saveCount`（默认 true），始终添加**整份配方**并保留已有项（非切换删除）。提交后重读 GUI 与配方引用，不因异步未变重复提交。

## 批量取物与创造背包同步

先预检库存、普通 36 格容量与堆叠上限（`take` 要求创造模式、developer profile、原生 NEI 权限、玩家物品栏页与空光标），在 `mcb_sequence` 组合 `search` -> 等精确 panel 身份（约 1 秒）-> 绑定 `neiItemId` -> `take`，批次末统一核对完整 NBT、双端库存增量与光标；提交不证拾取，异常不重领。

MC 1.7.10 创造分类页会忽略部分普通背包 `S2FPacketSetSlot`。`inventoryPlayerTabVersion>=1` 时 `mcb_open_inventory` 自动切至玩家物品栏并返回 GUI 状态（旧模组用 `inventoryTabWidgetId`）；`take` 在分类页会预拒。双端已不同步时先核双端数，用正常开容器触发全槽同步，不以再次 `take` 修补显示。

## 查询，书签与导航

| 参考默认输入 | 悬停或前提 | 行为 |
| --- | --- | --- |
| R / U / Ctrl+U | 物品，搜索未聚焦 | 查合成 / 查用途（含催化剂）/ 仅普通用途（排催化剂） |
| Shift+R / Shift+U | 同上 | 仍为 R/U 查询，NEI 本体无独立配方树动作 |
| Backspace / Esc / E | 配方界面 | 返回上层查询 / 退回原容器（文本框聚焦时先失焦） |
| Up/Down、Left/Right | 配方界面未聚焦 | 切 handler / 翻配方页（PgUp/PgDn 翻面板页） |
| O / B | 容器 GUI | 显隐 NEI / 显隐书签面板 |

面板图标通常左键查合成、右键查用途（作弊模式且有权限可能发物，Shift+点击保查询；世界模式可覆盖全局设置）；`bookmarkItemsWithRecipe`/`bookmarkRecipeWithCount` 均须查实时配置。

## 书签快捷键详表

以下为 **2.8.155-GTNH** 源码默认键（可重绑项含 `bookmark.add`/`remove_recipe`/`favorite`/`favorite_item`/`pull_items`/`chat_link`/`open_crafting_tree`/`hide`、`gui.prev/next`，`add` 与组删为独立绑定；运行时以 `mcb_bindings` 为准）。**读** = `mcb_nei_view(section="panel",panel="bookmarks",scope="visible"|"all")`（限当前命名空间）；**原生限定** = 尚无 MCB 语义动作（人工可按表操作，Agent 记缺口）。逻辑悬停 `mcb_gui_pointer` 且完成自然帧后可用 `detail target="hover_hotkeys"` 读本地化快捷键提示。

### 收藏、删除与配方树

| 默认输入 / 目标 | 原生行为与范围 | MCB 入口或边界 |
| --- | --- | --- |
| A / Ctrl+A（非书签物品） | 切换单物品收藏（Ctrl+A 保留来源量/数量控件值） | `add_item`（可选 `count`）/ `remove` |
| Shift+A / Ctrl+Shift+A（配方物品或填充按钮） | 切换整方原料与输出（无配方退回单物，Ctrl 保量） | `mcb_nei_navigate(action="bookmark",saveCount=...)` 仅增不删 |
| A / Shift+A（已有书签） | 删单项（链/折叠组可拒）/ 删关联配方或整链 | `remove` / `remove_recipe`（按精确 ID） |
| Shift+A（组边栏或默认组页码区） | 删除整个目标组 | `remove_group`（查保留项） |
| 左键 / 滚轮（星号 favorite 按钮） | 切优选配方 / 多输出选关联输出 | 左键支持 `mcb_gui_click`；滚轮原生限定 |
| Shift+A（星号）/ Shift+F（面板或替代原料） | 新建 favorite 配方树组 / 存树或切优选原料 | 原生限定（整方 bookmark 不等价） |
| T（crafting 组边栏）/ Shift+T（星号） | 开配方树 / 先存树再开 | 原生限定；已开树用 `section="tree"` 读 |
| Ctrl+L / Ctrl+Shift+L | 发物品/组/配方聊天链接（有外发副作用） | 原生限定，仅用户要求时 |

原生 A 为 toggle；`count=0` 书签是完整 NBT **模板**而非库存，取物作用于副本不回写模板。

### 数量与滚轮

滚轮上/下增减；物品量、配方倍率与整组需求互异，大步长按原生档位对齐。

| 输入 / 目标 | 步进与联动范围 | MCB 入口或边界 |
| --- | --- | --- |
| Ctrl+滚轮（物品 / 配方 / 组边栏或折叠组） | 物品/配方/整组倍率 ±1（链中间下限可为 1，普通组只调正量） | `quantity` 指定 `item`/`recipe`/`group` 与 `delta` |
| Ctrl+Alt+滚轮（物品 / 组边栏） | 按非零数量控件值步进（否则流体 144、余按最大堆叠、组默认 64） | `quantity` 显式传核对步长作 `delta` |
| 滚轮 / Shift / Ctrl+滚轮（全局数量框） | ±1 / ±10 / ±64（下限 0，Shift 优先） | 原生限定（广告控件时用 widget 设值） |
| Up/Down（数量框已聚焦） | ±1（下限 0） | `mcb_gui_key` 导航后回读 |
| Shift+滚轮（带替代项书签）/ 普通滚轮（正文） | 切替代物 / 面板翻页 | 原生限定（`detail target="bookmark_permutations"` 读候选）/ 读分页不翻 UI |

单轮产 4 件需 1 件时勿滚配方倍率至 1，应用物品收藏调量或 `take(count=1)`；0 数量书签左键领取会回退数量控件/默认堆叠。

### 领取、移物与实际合成

| 输入 / 前提 | 原生效果 | MCB 入口或边界 |
| --- | --- | --- |
| 左/右键（容器书签，允作弊、非 Shift/GuiRecipe） | 按准备量 / 领 1 件（0 回退） | `mcb_nei_item_action(action="take",count=1..64)` 独立于书签量 |
| 左/右键（GuiRecipe、Shift 或禁作弊） | 查合成 / 用途 | `mcb_nei_open(mode="crafting"\|"usage")` |
| 中键 / 拖面板条目 | 假拖放/模板（非到货） | 优先 `ghostSource`；`ghost_pick` 仅支持已广告 item 面板 |
| V / Shift+V（有容器处理器 / 组边栏、P 按钮） | 从容器提取目标量或仅补缺口 / 整组提取（P 为 UI 按钮） | AE 用 `mcb_ae_action(resource_take)`；通用 V / 整组原生限定 |
| S / Shift+S / Ctrl+Shift+S | 幽灵布局 / 尽量填料（≤64 份）/ 按书签倍率填料 | `mcb_nei_navigate(action="overlay",index=...,shift=...)`（不全覆倍率） |
| Shift+C / Ctrl+Shift+C（自动合成处理器） | 正常合成 / 仅合成缺口 | 原生限定；AE 下单与 GT 加工分开 |

Ctrl+左键可能进无限物品分支，禁作有限领取；生存标记用 `ghostSource` 不刷实物。

### 分组、排序、折叠与分页

| 输入 / 目标 | 原生效果 | MCB 入口或边界 |
| --- | --- | --- |
| 左/右拖（组边栏跨行） | 建/入组 / 排回默认组 | `group_rows` |
| Shift+左拖（物品/边栏） | 重排条目或整组（RESULT 可带整方） | `move_item` / `move_group` |
| 左/右键（组边栏或默认页码区） | 切视图模式 / 切 crafting chain | `group_mode` |
| Alt+左键（边栏/折叠图标） | 折叠/展开整组或关联配方 | `group_mode` / `recipe_collapse` |
| PgUp/PgDn 或页箭头 / 滚轮或 `<` `>` | 书签翻页 / 切命名空间 | 导航键需逻辑悬停 / `namespace_select`、`namespace_new` |
| B（搜索未聚焦） | 显隐书签面板 | 原生限定（`mcb_gui_key` 字符 b 不等价） |

## 搜索

`mcb_nei({"op":"recipe","name":"铁板","requestId":"query-1"})` 按客户端语言匹配。仅唯一精确无标签匹配可直接配 `machine` 与 `bookmark=true`；遇 `selectionRequired` 按候选传 `item`/`meta` 与新 `requestId`。`view` 用 `contextToken`/`nextOffset` 续读，`detailsRequired` 用 `detail="full"`；分别核 `guiChanged` 与 `bookmarksWritten`，写入不明按原任务与新增 ID 核对。

F 聚焦全局搜索框（非 Ctrl+F），右键清空，左键双击切背包高亮，Up/Down 查历史，`widgetAutofocus` 可配。Extended 模式（`patternMode=1`、`spaceMode=0`）支持空格 AND、`|` OR、`-` 排除、引号短语、`*`/`?`、`r/.../` 正则、`@GregTech` 模组显示名、`%` subsets、`=` 化学式（视扩展）。过滤器 `0=ALWAYS`、`1=PREFIX`、`2=NEVER`：ALWAYS 时普通词已搜 tooltip/identifier/oreDict，不假定 `#`/`&`/`$` 注册。配方放大镜为独立过滤框（`<text` 原料、`>text` 产出、`!text` 排除，按 Shift 看当前提示）。

## 配方滚轮、覆盖与收藏树

配方页按住 Shift 暂停替代项轮换；Shift+滚轮悬停替代原料切替代项，否则切 handler；普通滚轮翻配方/面板页（控件可先接管）。

S 显示/离位清除支持容器的幽灵布局；Shift+S 填料（默认最多 64 份），Ctrl+Shift+S 按书签倍率（非书签 1 份，第三方 handler 可仅 `maxTransfer`）。`?` 按钮在 `shiftOverlayRecipe=true` 时通常左键布局、Shift+左键填料（AE/NEE 可覆盖，看即时 tooltip）。Shift+C / Ctrl+Shift+C 正常合成/补缺，需真实材料且不绕过 GT 条件。

星号左键选优选配方、滚轮选多输出、Shift+A 存 favorite 配方树；Shift+F 按位置存树或切优选原料；T 在 crafting 组开树（星号 Shift+T 存并开），与 BogoSorter 在 AE 终端的 T 悬停搜索不同（见[AE 指南](ae_zh.md)）。Ctrl+C/D/X 分别复制转义搜索名/矿辞/注册 ID；F7/F9 为世界刷怪/区块 overlay；Z 的 zoom/next tooltip 存在默认冲突须实测。

## 版本参考

快捷键以当前界面与绑定为准，源码版本依据见 `mcb_help({"topic":"testing"})` 的[NEI 版本参考](testing_zh.md#nei-版本参考)。
