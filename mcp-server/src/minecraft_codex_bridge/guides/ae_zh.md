# GTNH AE2 终端，样板与自动合成指南

适用 Minecraft 1.7.10 的 GTNH AE2。基础来源：AE2 rv3-beta-1073-GTNH、AE2FC 1.5.110-gtnh、NEE 1.7.45、NEI 2.8.145-GTNH、InventoryBogoSorter 1.3.54-GTNH；较新接口另标 AE2 1080 / AE2FC 1.5.113。默认 `compact` 模式优先使用平铺原生目标（见[快速入门](compact_zh.md)），下文规范业务原名按目录 `readOnly` 属性经 `mcb_observe` 或 `mcb_call` 传入 `tool` 与 `args`（`legacy` 直接调用）。

## 批量配置、安装和可续查订单

本地 developer 权限且广告 `aeGoalWorkflowVersion=1` 时优先复用：

- `mcb_ae_configure`：1..32 精确宿主/部件，设 `priority` 或 `BLOCK`/`STORAGE_FILTER`/`ADVANCED_BLOCKING_MODE`，提交后读服务端宿主状态确认（文本框不证持久化）。
- `mcb_ae_install`：精确附着面、`hotbarSlot` 与 `expectedPart`；`placement=host` 装目标宿主（挂载面=点击面），`adjacent` 装邻格（挂载面=反面），线缆为 6。原生先试宿主再试邻格，禁拼异步 sneak/use；以精确部件与完整库存守恒验收。
- `mcb_ae_order`：`action=start` 传唯一 `requestId`、`terminal`、`item`、`amount`，自动预览、下单、跟原生 `craftingId`、取货并验双端完整身份/NBT；超时用 `action=resume` 保留原 `requestId`、会话、世界和维度，省略 `terminal`、`item` 和 `amount` 续查。缺料返预览，满包可腾空续查，部分取货停自动并保光标。兼容入口为 `mcb_ae(op="order", args=...)`。

三入口均绑定 `expectedSessionId`/`expectedWorld`/`dimension`（默认 30 秒/上限 60 秒）；配置与安装首错即停并保已完成项。订单限 1..64 单组内物品、空闲 CPU、空光标、空背包槽（放置终端需空快捷栏，便携终端须手持）；省 `item.nbt` 为无 NBT；会清搜索并切 `CRAFTABLE`（需已启类型过滤）；单进程保留 ≤64 单、重启不恢复。`collecting` 为产完未取，`delivery_sync` 为服务端已交付待客户端同步（只读续查，禁再取）。`approachWalkingSegmentsVersion=1` 支持分段步行与最终原生射线确认；普通等待约 1 秒，订单保事件等待。

## 操作路径确认

从零搭机与 AE 前统一规划：把终端、驱动器、CPU、接口与操作空间填入 `mcb_placement_preflight.layoutComponents` 或构建器 `placement.layoutComponents`（唯一 `id`、`role=equipment|io_routing`、`relativeBounds` 为已校准朝向下的相对控制器世界 XYZ，非 ABC，不自动旋转）。默认 `above_ground` 参与地面高度计算，禁先贴地放机再下扩 AE。

仅纯 IO 线路可设 `role=io_routing, placement=hidden_bottom`（恰在地上包络下一层，需已有净空，`hiddenRoutingBlocked` 不授权挖掘）。按回执 `assemblyLayout.components[].worldBounds` 同步平移安装，布局声明本身不安装也不搬机。

先读 `snapshot`/`gui`/`inventory`、`mcb_bindings` 与 `mcb_gui_widgets`，优先结构化观察，数据不足查对应版本源码，截图仅作必要视觉证据（`mcb_capture` 默认不含截图）。ME 列表与样板格为 **VirtualMESlot** 非原版槽：禁对之用通用 `mcb_gui_click` 或 `mcb_slot_click`（真背包槽才用 `windowId`/`slot`），改用 `mcb_ae`/`resourceId`/`mcb_ae_action` 与 `mcb_gui_widgets`（调用 `mcb_gui_widget_action` 激活前确保实体修饰键与鼠标未按住）。`mcb_gui_key` 不保证触发全局快捷键；未覆盖控制报缺口。从终端开的 NEI 屏用 `mcb_nei`/`mcb_nei_open`/`mcb_nei_navigate` 读，其显示超频≠实机计算。装线缆/部件优先 `mcb_ae_install`（通用 `mcb_interact` 或底层 `mcb_input` 缺安装校验），核查用 `mcb_world_inspect_many` 与 `mcb_machine_capture`。

## 通用布线、输出与阻挡检查

按频道、布局与净空选包层/玻璃/智能线缆及 IO（GT ME 输出可直回网，普通输出接接口须验推送与接受面）。**同时规划样板主网接口与物料返回口**：将供料样板主网接口置于允许输出口附近共用短主网，投料子网贯穿输入，分料顺序靠优先级、过滤与真实端口验收，转向后重算不固定方向。

| 隔离方式 | 核对要点 |
| --- | --- |
| 染色 | 相邻可隔离组件用不同非默认色；Fluix 默认色可连他色，不能隔离 |
| 线缆锚 | 装在需断开的精确挂载面与邻格，不必全线铺满 |
| 石英纤维 | 隔断数据/频道同时传能；线缆伪装板不提供隔离 |

普通线 8 频道、致密主干 32 频道（含接口/存储总线）；局部断支线不证整网隔离，分别验直连、主干、在线与当前 grid ID（跨重启不可直接比），转向后重算挂载面。

阻挡按物流角色检查：**存样板供料端接口开 `BLOCK=YES`；接收端投料子网接口装高级阻挡卡**（双方互不替代）。2.9.0 高级阻挡 `DEFAULT` 忽略规定催化剂、`STRICT` 不忽略；智能阻挡另论，未验有序分槽/容量勿默认开启。

拆装或转向后用 `mcb_world_inspect_many(includeAe=true)` 批量复核部件、grid、优先级（有序分槽严格递减防混 0）与过滤（GT 不可抽输入用 `STORAGE_FILTER=NONE`）；公开字段缺升级卡时读真 GUI 升级槽或授权 `mcb_machine_capture(includeNbt=true)`，不凭 `BLOCK` 推断。配置读回与真实投料/回网分开验收。参考 Wiki：[连接 ME](https://gtnh.huijiwiki.com/wiki/应用能源2/连接ME网络)、[线缆伪装板](https://gtnh.huijiwiki.com/wiki/线缆伪装板)、[自动合成](https://gtnh.huijiwiki.com/wiki/应用能源与自动合成)、[装配线自动化](https://gtnh.huijiwiki.com/wiki/装配线自动化)（2.8.0 角色范例）。

## 流水线的投料缓存与并发验收

高级阻挡直看机器输入时，后续片层余料可能阻挡下批（加安培无效）；可选按片序优先级投向单槽暂存箱再由传送带入多槽，子网只观察暂存层（核接受面、盖板、优先级/过滤、频道与隔离）。

重 IO 布局露出仓口、暂存箱与盖板留通路，暂存箱纳入设备占位规划，换朝向重验访问。GT 盖板安撬取决于九宫格命中点：`interactionHitPointVersion=1` 时在 approach 与 interact 绑定同一 `hitPoint`（方块内 0..1，如 SOUTH 中心 `{x:0.5,y:0.5,z:1}`），并读回盖板面与模式。

组合约 1 秒 `watch`、`capture`、`order` 按实片数核进度、耗电与取货：GT5U 5.09.54.205 `mProgressTimeArray` 记片进度，`lEUt = working * baseEUt`，`currentParallel=1` 为单片并行，闲置旧耗电不证并发；前单交付排空再切单，参考[进阶装配线自动化](https://gtnh.huijiwiki.com/wiki/进阶装配线自动化)。整包配置后重读快捷栏，保订单内置同步、完整身份与空光标核对。

## 结构化读取与语义操作

`mcb_ae` 需当前 `screenId`、`scope=auto|terminal|pattern|preview|cpu|interfaces`（默认 auto）、`offset=0`、`limit=64`（上限 128）。terminal 读完整过滤排序列表，pattern 含隐藏页与空槽，preview 读 storage/pending/missing，cpu/interfaces 读同步态；核 `coverage`/`scanTruncated`/`byteLimited`/`nextOffset`/`hasMore`，缺字段非空网。`resourceId` 绑定完整 typed AEStack+NBT（截断显示不重建），观察返回的大数量为非负十进制字符串（可为 `"0"`），动作参数 `amount` 须为正整数字符串（`"1"`..`"9223372036854775807"`，禁浮点或科学计数法）。

| `mcb_ae_action` 类别 | 关键参数与约束 |
| --- | --- |
| `terminal_search` / `terminal_setting` | `text` + `field=resources\|inputs\|outputs\|names`；`SORT_BY`/`SORT_DIRECTION`/`VIEW_MODE` 用广告枚举 |
| `terminal_type_filter` / `resource_container` | `type` + 布尔 `enabled`；`resourceId` + `fill_single\|fill_all\|drain_single\|drain_all` 走原生容器 |
| `resource_take` / `resource_deposit` | `stack\|single\|half\|inventory`；`all\|single` 存真实光标 |
| `craft_open` / `craft_request` | 精确资源；`amount`、默认 `STANDARD`、`lite`/`autoStart`/`follow` 默认 false（测试保预览） |
| `pattern_set` / `pattern_mode` | `input\|output`、完整存储槽、`resourceId` 或 `playerSlot0..35`+`amount`（`clear=true` 禁传源/量）；`field=crafting\|substitute\|beSubstitute\|inverted` 与布尔 `value` |
| `pattern_multiply` / `pattern_page` | `-8/-2/2/8` 走全槽整除/溢出校验；有效页（参考版 0..1，非协议上限 127） |
| `pattern_encode` / `pattern_clear` | `move`/`wholeStack` 默认 false（`wholeStack=true` 须 `move=true`） |
| `preview_start` / `cpu_select` | `follow` 默认 false；真实 `serial` 或 `-1` 自动 |
| `job_cancel` / `job_pause` | 当前 `expectedCpuSerial`（`job_pause` 另传布尔 `paused`；仅适用网络 `GuiCraftingStatus`，固定 `GuiCraftingCPU` 只读不伪造 serial） |

所有动作走原生容器包，回执 `submitted` 不证完成，等同步重读不重提交。读取限每页 128 条、遍历 4096 条/128 KiB、4 ms 软预算；interface 单条 ≤64 槽/48 KiB；`state.virtualSlots` ≤64 槽；`childIds` ≤128。MUI2 `set_text` 的 `commit` 控失焦校验，AE 文本框 `onTextChange` 即刻生效。

## 搜索与人工手势参考

AE 搜索框独立于 NEI（右键清并聚焦，Enter 失焦），NEI 存在时复用其解析器（见[NEI 搜索](nei_zh.md#搜索)）。搜不到查显示模式、类型过滤与 View Cell；`CRAFTABLE` 可显 0 数量，`PAUSE_WHEN_HOLDING_SHIFT` 仅停列表重排。

| 参考按键 / ME 列表手势 | 前提与原生效果（Agent 优先语义动作） |
| --- | --- |
| R / U / P / F / T | 悬停查 NEI 配方/用途 / 查样板配方 / NEI 搜索焦点 / BogoSorter 悬停填 ME 搜索 |
| Tab / Shift+Tab / 中键（pickItem） | 接口终端三搜索框切换 / 可合成项（含已有库存）开数量请求 |
| 空手左/右键、手持左/右键 | 取一组/半组向上取整（0 存可合成开请求）；存全部/1 个 |
| Shift+左/右键、Space+点击 | 取一组进包 / 取 1 个到光标；连取整组直至满包或耗尽 |
| Shift+滚轮上/下 | 光标存 1 个 / 取 1 个到光标 |
| 容器交互键（常为左 Ctrl）+左/右（+Shift） | 填充/存入容器内容（+Shift 批量）；容器物品与流体身份不同 |

## 样板与 NEI 转入

工作台样板记真实网格，处理样板记机器 IO 约定（虚拟占位不耗实物；左键按手持设值/空手清空，右键 ±1，容器交互键记内容，NEI 流体转流体资源）。

- **单格/整方倍率**：中键单格输正整数或算式（`64*8`）；整方按钮左/右键 ×2/÷2，左 Shift+左/右键 ×8/÷8（全槽须整除无溢出，中键任意倍率，固定读左 Shift）。
- **编码与增广终端**：普通写输出槽，Shift 进包，容器交互键+Shift 复制剩余全部空白样板进包（防满包掉落）。增广终端大侧 **32 槽**（4×4×2）、小侧 **8 槽**（4×2），倒置会清超出侧，先定布局再填；`substitution`/`beSubstitution` 语义不同，未核勿默认开。
- **虚拟假槽与空盘 NBT**：`ae_phantom_slot` 支持 `ghost_drag(source)`/`phantom_click(button)`，重开或序列化确认配置。悬停空 1k/64k 盘可能生空标签，用 `mcb_gui(waitFor={})` 重同步后再读完整 NBT（区分 null 与空 compound；末件 `count=0` 残影亦先同步不重复放）。
- **NEI 转入与清理**：从终端按 R 选配方后 **Shift+点击 `?`**（`shiftOverlayRecipe=true` 时 NEE 1.7.45 未覆盖 Shift 门控，普通点击可能只显幽灵），核对模式、数量、两页与替代项。写完核对后按[NEI 清理规则](nei_zh.md#临时假物品与书签清理)自动清临时来源假物品与任务书签（大批量分命名空间，缺原生清理记待办）。注意 `includeNonConsumableIngredients=false` 省 0 数量电路/模具（机器仍可能需预放）、`itemCombinationMode` 有限合并、**概率副产不保证自动过滤**（防卡单）、NEE 修饰键滚轮与预览门控以当前 tooltip 为准。

## 自动合成与排查

流程：空光标 → 搜目标 → 中键可合成项 → 输数量 → Next → 等预览核缺料/CPU/内存 → Start → 查目标 CPU（常规测试不按 Shift/交互键跳过预览，不因延迟重发 Start）。确认页 Shift+Cancel 将缺料加书签退出；CPU 状态页 Cancel 才实际取消，Merge 有变更副作用。排查序：可合成 → 样板输出身份/量 → 接口在线与类型 → CPU/存储/供电 → 机器结构/电压/非消耗工具 → 产物回网。

## ME 接口终端与便携终端

三独立搜索框为输入、输出（须同张样板双命中，走 NEI 解析）与名称（纯词过滤），Tab 切框；过滤模式可隐藏 offline/P2P/无空位/损坏条目。

AE2 1080 / AE2FC 1.5.113 / GT5U 5.09.54.205 / WCT 1.12.16：`mcb_ae(scope="interfaces")` 读同步接口 ID、坐标、维度与槽数，`interface_pattern_slot` 控件用 `activate` 原生取放真实样板（核源/目的槽、完整 NBT 与空光标；GT ME 样板输入总成 36 槽不证机器接受）。选忙碌 CPU 后可用 `cpu_locate_providers` 在 `providerLocator` 拿坐标，或 `cpu_highlight_providers`/`interface_highlight` 高亮并组合 `mcb_navigate`/`mcb_world_inspect`/`mcb_machine_inspect` 排查（无请求 ID，受并发限制；受 `IGridHost`/`openContext` 制约，客户端 `openContext` 空不判不可用但仍须收原生坐标回复）。

普通无线连接器限同维度，跨维度量子桥见[操作指南](operations_zh.md#跨维度加载物流与连续运行)；无线访问点有线接背面，独立验能量/绑定/范围。各类无线终端（WCT/AE2FC）逐一验证；安全终端关闭前取回输出；通用终端换模式重取 `screenId`/`widgets`。`aePortableOwnerVersion=1` 时 `scope=owner` 供 `mcb_ae_order.terminal={portable:owner}` 下单（便携元件无网不作订单入口；取货仅允许原生能量 API 精确复现的扣电）。`scope=requests` 分页读 AE2FC 请求/维持器（核 `online`/`slotsPending`/`slotsTruncated`，等级发射器 `quantity` 为阈值、`batchSize=-1`，读列表不发订单）。

## 适用版本与运行设置

源码类名与行号见 `mcb_help({"topic":"testing"})` 的[AE2 源码依据](testing_zh.md#ae2-源码依据)。修饰键、虚拟槽拖拽、概率过滤、无线升级与替代设置均以当前客户端绑定和能力为准。
