# GTNH 操作检查与边界

适用 Minecraft 1.7.10。以当前 health、权限和 coverage 为准。默认 `compact` 模式优先平铺原生目标（见[快速入门](compact_zh.md)），下文规范业务原名按目录 `readOnly` 属性经 `mcb_observe` 或 `mcb_call` 传入 `tool` 与 `args`（`legacy` 直接调用）。`mcb_operation_check` 用于独立排错，既有工作流已做的检查无需重复。缺少原生路径按[工作区指南](workspace_zh.md#原生控制缺口与必要反馈)记录，外部输入不计作原生验收。

## 接口选择

已有结构化接口时须直接调用：原版箱转移用 `mcb_chest_transfer`，配方翻页用 `mcb_nei_navigate`，寻路用 `mcb_navigate`，采掘用 `mcb_mine`；界面控件先查 `mcb_gui_widgets` 再调 `mcb_gui_widget_action`（含滚动、拖动）。覆盖不足且目标不明时保持待确认。遇权限拒绝、目标失效、部分完成或结果未知先核实当前状态，禁止改用坐标绕过拒绝或重放未确认动作。

## 界面鼠标手势

仅在可见控件已识别、手势获授权且无结构化动作（如滚自定义帮助面板），或专门测试指针时使用虚拟鼠标。先用 `mcb_gui` 读 `screenId` 和缩放尺寸（必要时将帧缓冲像素换算为 GUI 坐标）；客户端声明 `gui.virtual_mouse` 时向 `mcb_virtual_mouse` 传 `expectedSessionId`，支持 `move`/`click`/`scroll`（带符号 `notches`）/`drag`（`x/y` 至 `toX/toY`），事件随绘制投递，原版列表在绘制时读滚轮。

接管期手势、按住、坐标点击反馈及 `mcb_gui_pointer` 悬停期内 `virtualMouse.displayMode=pointer`（跟随操作点），其余为 `status`（准星下方 Codex 标志），交还或 F1 隐藏 HUD 为 `hidden`。按住/文本聚焦/原生等待分别显示按下/文本/忙碌；`indicate_thinking` 以 `durationMillis`（0..120000）设忙碌不唤指针（0/换屏/交还清除）；启用 Codex 钩子后压缩亦显忙碌，结束仅清压缩信号。

分次手势用 `press` 返回的 `gestureId` 在 15 秒内移动并 `release`；换屏或尺寸变化中断手势，先查界面与光标栈。派发仅证送达，须回读实际效果；补缺成功仍按[缺口模板](workspace_zh.md#原生控制缺口与必要反馈)登记。`mcb_gui_pointer` 与 `mcb_gui_click` 保留原参数并共用指针占用。

## 服务端日志与运行信息

查询服务端日志、权限和运行信息，见 `mcb_help({"topic":"maintenance"})` 的[服务端日志与运行信息](maintenance_zh.md#服务端日志与运行信息)。

## 局域网与专用服务器上的地面移动

`mcb_spatial` 读取射线或一页坐标空间信息；具 OP 且启增强观测、服务端声明 `spatialObservationVersion=1` 时走服务端游戏线程，选目的地前核对来源与范围。拾掉落物先查 `mcb_entities`，到达后以背包增量验收。

`mcb_navigate` 需当前会话、维度及服务端 `worldName`/`worldFolder`。`clientGroundPlanVersion=1` 时在已加载区块规划并遇阻最多重算 4 次，较远平地分段推进，`segmented=true` 最长 60000 ms；可经原版木门（需空快捷栏位）、梯子和同色 OpenBlocks 电梯。核对 `serverProbes` 与 `serverArrival`（`walkArrivalVersion=1` 单请求核稳；旧 `remoteGroundWalkVersion=1` 限 32 格同高）。

`mcb_approach` 传单方块坐标及含注册名/元数据的 `targetIdentity`；`move=false` 仅返路径，`interact=true` 在双端确认到达且面可见后提交一次使用。箱子存物先读开箱与槽位，转移后回读库存；中断或延迟开窗先查站位与容器。

## 按目标值配置创建世界选项

一次设置并回读创建世界选项，见 `mcb_help({"topic":"testing"})` 的[创建世界设置](testing_zh.md#按目标值配置创建世界选项)。

## 合并重复操作与结果回读

明确的有依赖连续操作组合为一次 `mcb_sequence`（控件编辑、槽操作、NEI/AE 配置等），每动作只调一次并内部等待声明观察；已有目标设值、批量库存/AE/书签或目标工作流时优先复用，独立读取用 `mcb_observe`。容器同步用 `after.tool=mcb_gui` 配 `after.args.waitFor` 并在 `waitFor.conditions` 声明条件。

动作可附 `after`（独立 `id`、只读 `tool`、可选 `args`/`bind`/`fields`；无 `condition` 读一次，有则有界等待并关联父动作验收）。展开后共受 32 步上限，执行前统一校验全部身份与引用。GUI/NEI/AE 动作遇部分完成、拒绝或未知即停 `after` 与后续步，依据留存回执续处理未完成项。

世界内流程须传 `expectedWorld`；未加载菜单用 `menuScreenId`（需原生菜单边界能力，仅限 health/GUI/控件读与 widget/key 动作及断言，每步在客户端线程核对空闲未载世界与屏幕身份；世界开载或生命周期任务即停）。示例：

```json
{"expectedSessionId":"<current-session>","menuScreenId":"<current-screen>","steps":[{"id":"open","kind":"action","tool":"mcb_gui_widget_action","args":{"screenId":"<current-screen>","widgetId":"<observed-button>","action":"activate"},"after":{"id":"opened","tool":"mcb_gui","condition":{"path":"screen","operator":"equals","value":"<observed-destination-class>"},"fields":["screenId","controls.widgets"]}}]}
```

后续步可从 `opened.screenId` 与 `opened.controls.widgets` 精确绑定；同步延迟放 `after` 条件或显式 `wait`，超时不重发前步。控件动作已返回 `after` 与 `localSelectionMatched` 时本地值直接复用，服务端效果仍须权威同步读回。

## 一次调用的快捷检查

玩家操作历史用 `mcb_recording({"view":"summary"})`（`list` 列出记录，`events` 按 `recordingId`/`since`/`nextSince` 与 `kinds` 分页，`live` 查实时队列，离线/重启后可读、不接管不回放，缺停止标记为未知；独立 CLI `scripts/mcb.ps1 -Profile <profile> -Action Recording`）。

搭建 AE 前读[AE 布线与阻挡](ae_zh.md#通用布线输出与阻挡检查)，供料端 `BLOCK` 与接收端高级阻挡分别验收，拆装后批量读回优先级、过滤、方向和网络。

单次快捷诊断 `mcb_operation_check` 示例（替换实时会话、世界和坐标）：

```json
{"kind":"machine","expectedSessionId":"<current-session>","expectedWorld":"<current-world>","target":{"x":0,"y":64,"z":0,"dimension":0}}
```

| kind | 实际读取 | 权限与范围 |
| --- | --- | --- |
| `machine` | `mcb_machine_inspect` | 明确世界/维度/坐标与授权机器观察 |
| `ae` | `mcb_gui` -> 新 `screenId` 调 `mcb_ae` | 当前已开 AE 界面，可选 `scope`（默认 auto），每页 16 条 |
| `ae_buffers` | `mcb_world_inspect(includeAe=true)` | 明确接口/部件宿主坐标（非必为控制器）与本地 developer 能力 |
| `nei` | `mcb_gui` -> `mcb_nei_view(summary)` -> 同 `contextToken` 可见配方 | 当前界面 4 条，不打开或翻页 |

`ae`/`nei` 传当前 `expectedSessionId`；`ae_buffers` 同 `machine` 参数。默认预算 10 秒（上限 30000 ms），结果限 56 KiB（含说明 ≤64 KiB），非原子、不翻页/重试/接管/截图/修改。`completed` 不等于生产验收（`productionVerified=false`），缺能力/漂移/超时即停。

## 构建前的工序收支检查

`mcb_operation_check(kind="process", process=...)` 离线运行，仅传入当前已核实的确定配方与次数：

```json
{"kind":"process","process":{"machines":["processor"],"resources":[{"id":"input","identity":{"kind":"item","registryName":"example:input","metadata":0},"role":"feed","initial":"6"},{"id":"output","identity":{"kind":"item","registryName":"example:output","metadata":0},"role":"product","initial":"0","expectedFinal":"2"}],"recipes":[{"id":"convert","machine":"processor","source":"<observed-recipe-and-version>","batches":2,"inputs":[{"resource":"input","amount":"3"}],"outputs":[{"resource":"output","amount":"1"}]}]}}
```

角色为有限主料 `feed`、无限辅料 `external`（`initial="0"` 且不可同时产出）、中间物 `intermediate`、成品 `product`、循环/非消耗 `cycle`；流体用 `{"kind":"fluid","fluidName":"..."}`，资源数量（含 `initial`、`expectedFinal`）为非负十进制字符串（可为 `"0"`），每条配方输入输出数量必须大于零，`catalysts` 要求存在不扣除。核查缺工序/机器、断链、未回收循环与启动缺料并做有界整批模拟；`feed`/`intermediate` 默认终值为零，允许余料须写 `expectedFinal`。`balances` 与 `externalInputs` 分列；`pairwiseBatchMultiples`（如 360 与 11000 对应 275/9 批）仅为局部配比约束而非整线最小投料证明。不解全网或把概率均值当确定产出，超算限返回 `unknown`，`planValid` 为检查结论。

## 投料前的整站检查

`kind="site"` 绑定会话、世界与维度，支持非空集合：

- `machines`：`id`、`position`、可选 `metaTileId` 与 `{path,operator,value}`（`equals`/`not_equals`/`gt`/`gte`/`lt`/`lte`）。核对身份、成型、启用、维护与覆盖，标准 GT 消声仓自动查前方空气；不凭主机 `storedEU=0` 推能源仓无电。
- `endpoints`：`id`、`position`、`targetIdentity`、`mountingSide`（普通方块 -1）与 `network`。同名网络须同 grid，`isolatedNetworks` 检查隔离；活动节点不证传输（`logisticsTransferVerified=false`）。
- `clearance`：声明位置须为原版空气（未加载为 `unknown`）。
- `layout`：`id`、`kind`（`machine`/`ae`/`pipe`/`clearance`）与 `min/max XYZ` 查独占体积重叠；勿重复声明已含在主机内的仓室，用多盒描述净空。

`readiness` 为 `passed`/`blocked`/`unknown`（仅覆盖声明且支持项，不证吞吐/强载/生产，不执行写动作）。`process`/`site` 输入输出各限 64 KiB，`outputComplete=false` 时被省略行不视作零。

## 批量回执与恢复

`mcb_ae_install` 返回 `checkpoint`，失败后原样传给同一目标/会话/世界/维度的 `resume`：重读全部目的位，已完成项须仍匹配，已有精确部件跳过，仅对缺项预检安装；冲突、漂移、未加载或 `uncertainIndices` 非空即拒，不强清未知项重试。

`mcb_sequence` 的 `wait`/`assert` 可用 `accepts:["<actionId>"]` 关联后续读回：`assert` 的 `source` 须来自动作之后的 `read`/`wait`（不可引用提交回执或动作前基线），区分 `acknowledged`/`condition_verified`/`outcome_unknown`/`needs_reconciliation`/`not_dispatched`；全部声明条件通过才标 `condition_verified`。任意序列不自动续放，按未执行清单重新绑定新鲜界面组合下段。

## 通用机器操作

按可复用动作组合，不固化专机整链工具。复杂产线先集中查询一次并写任务笔记，按步数/容量拆批：普通放机移动用 `mcb_sequence`（≤32 步），AE 用 `mcb_ae_install`/`mcb_ae_configure`。`path` 按实时双端飞行判定（允许飞行≠正在飞行）。`tp` 接近保留已确认双端空中姿态供上下面安装，落地或证据不一致仍须脚底支撑，搜索预算耗尽属 `partial` 非不可达证明。

无 NBT 创造补料用 `mcb_supply_items`（1..8 种、1..64 且不超堆叠上限）：数量为额外增量（须先扣除已有库存），需当前会话校验与空光标；默认需空背包，`nativeSupplyPreserveInventoryVersion>=1` 时可用 `preserveInventory=true` 预留普通 36 格（副手不计，不同 NBT 不合并，容量不足整批预拒），批次末统一核双端库存；需面板选取见 [NEI 批量取物](nei_zh.md#批量取物与创造背包同步)。ME 批装内部复用请求绑定静态能力发现（仅开窗时关窗），不缓存库存/几何/权限，外层无需重复预检。记录准备到验收总耗时、Agent 调用与内部 RPC。

| 独立操作 | 前置条件与完成依据 |
| --- | --- |
| 观察与变换 | 明确世界/owner/朝向/覆盖；不隐含放置或成型 |
| 移动与接近 | 模式、姿态、身体净空与原生面/射线；保留部分移动 |
| 放/挖/转向 | 手持身份、可达面与原生动作；回读方块/部件/朝向/材料变化 |
| 容器搬运 | 当前窗口/真槽、源身份与空光标；核源/目标/光标与无关物品守恒 |
| GUI/配置 | 新鲜 screenId/widgetId/资源身份；同步或服务端回读确认 |
| 条件等待 | 明确条件、期限与覆盖；超时不重发前步写动作 |

`mcb_sequence` 的 `side`/`button`/`mode` 与 XYZ 均支持 `bind`（须满足 schema）；未知结果不换 ID/延期限重放。`mcb_inventory_moves` 支持 1..16 组互不重叠 0..35 槽整栈无 NBT 搬至空槽，每组须声明精确 `expectedItem`（`registryName`/`metadata`/`count`/`hasTag=false`；开普通背包一次，校验光标与无关完整 NBT，无回滚重放；带 NBT/合并走真槽）。`mcb_plan_visits` 排 1..32 脚底访问点（支持 `after` 依赖、拒环与缺 ID，欧氏估算合并同位访问，不证可达）。读终端用 `mcb_ae`/`mcb_ae_action`，宿主用 `mcb_world_inspect`，当前配方屏用 `mcb_nei_view`。

## 精确交互、步行与有限尾壳

`hitPoint={x,y,z}` 约束方块内点击点，在 `mcb_approach.targets` 声明单 `allowedSide` 与 `targetIdentity` 并同点传入 `mcb_interact`；双端射线与正常 reach 仍须通过，点击成功不证盖板生效。

步行保留全身碰撞、危险与液体校验；薄支撑需平移全程连续接触，起步前等两不同原生 tick 双端静止。小数高度差 <0.125 格不作独立跳落边，非任意地形可达保证。

生存预装输出致外壳补全 `no_progress` 时不重复 `survivalConstruct`：完整 `mcb_blueprint_build` 任务设 `survivalBuild.finishAirTail=true` 可按完整材料/坐标/端口回执预检 ≤16 处真实空气尾壳并用有限玩家材料逐块补齐后独立验成型（不支持 AE 来源）；独立 `mcb_survival_build` 缺完整任务上下文，由调用者显式组合观察与放置，不重跑整机建造接管。

## 主机朝向、旋转与翻转

1. **区分坐标系**：世界 XYZ、StructureLib ABC 与相对控制器世界偏移不同；使用完整公开 `alignment`（direction/rotation/flip，含 UP/DOWN），查 `mcb_world_structure`。
2. **按观察变换**：`mcb_structure_transform` 绑定源/目标控制器、公开 `piece` 与 `expectedAlignment`，变换具名相对 `points` 与包含端点 `bounds`（转 8 角取新 min/max）；拟建 `anchor` 不证目标已放置。
3. **无目标参考主机**：传 `targetAlignment` + `anchor`（需 `structureAlignmentFramesVersion=1`）；`mcb_world_structure(alignmentFrames=true)` 公开 ExtendedFacing 矩阵与源 `getAlignmentLimits`，交叉核对后复查源，允许帧不证新址或模式合法。
4. **区分面号用途**：转换 0..5 世界面时相邻附着面与挂载面常互为反面，分别绑定；6 仅为中心/节点槽，非可点面。
5. **保持世界重力**：转向不旋转地面与玩家身体，变换后重验终端/CPU/驱动器通路与隐藏层世界 Y。面号变换不改 metadata 或原生放机/扳手规则，先放机读服务端朝向再按需独立转向。
6. **核对业务顺序**：变换保留点 ID/顺序，不推仓室角色、`roleIndex` 或槽序，镜像后须单独验收成型与供料。

变换只读（默认 10 秒/上限 60 秒），结束复核源/目的 owner 与朝向；`placementVerified=false`、`reachVerified=false` 明确保留。

## 机器与配方证据

先核 owner、维度、模式、成型、配方与停机原因，再查电压/电流/维护/线圈/玻璃与特条件，不将双普通仓上限推至多安/激光巨机；缺字段为未知，用 `mcb_machine_watch` 观察变化并独立核交付。

源码范围（GT5U **5.09.54.205**）：`MTEMultiBlockBase.runMachine` 有进度时续完当前批，`isAllowedToWork` 控下批启动，`stopMachine` 清进度与待产出（普通 disable≠停机，子类另核）；`ProcessingLogic.validateAndCalculateRecipe` 先 `helper.build` 扣料再进 `applyRecipe`/`onRecipeStart`，钩子失败不保退料；完成时尝试输出后即清待产物，阻塞不保满进度等待。生产验收须有完整身份、十进制 long 数量、实扣、实产、回收与停机证据（进度归零/计数/缓存/Waila/NEI 显示超频均不足）。

拆 AE 同格部件须用兼容扳手潜行右键并绑定 `targetPart`，整格挖会毁同格或后方方块；读剩余部件与带 NBT 掉落物。AE 管资源/样板/收发，机器跑配方；`requestedPending`/`startReady=false` 等原预览不重发 `craft_request`，CPU 取消后分别核 CPU、宿主缓冲、机台与回网。NEI 幽灵标记同步后即释放，生存不得用 give/take 设幽灵槽。其他模组按对应接口核对，不猜未知 API。

## 跨维度加载、物流与连续运行

验证区块加载、跨维度交付与连续运行，见 `mcb_help({"topic":"testing"})` 的[跨维度验收](testing_zh.md#跨维度加载物流与连续运行)。

## PersonalSpace 门户 GUI

PersonalSpace 1.0.41 `GuiEditWorld` 接入 `mcb_gui_widgets`/`mcb_gui_widget_action`：对门户空手潜行右键打开，按当次 `screenId`/`widgetId`/`supportedActions` 操作（`presetEntry` 编预设，开关/昼夜用 `set_selected`，滑条用 `set_value`，`moreSettingsButton`/`backToMainButton` 切页，`save`/`cancel` 收尾）。方块下拉框用 `set_text` 搜索并按 `options` 原 `index` 设 `set_selected`（`addMode=true` 每选增一层勿重提交；先 `activate` 关下拉框再点其他控件；逻辑悬停保 5 秒不移系统鼠标）。

该模组在自然渲染帧解析控件，`commit=true` 延后失焦防覆盖；保存前确认 `pendingNativeFrame=false`，保存后重开读回验持久化。地层行号每帧重建仅只读，用预设文本/添加下拉框编辑；滑条按像素量化需回读。不写维度模型/NBT，未装无硬依赖。

## 实现与版本参考

- MCB 实现：`MachineDataAdapter`、`AeDataAdapter`、`AeWorldAdapter`、NEI 视图适配与受保护工作流。
- 源码依据：GT5U `5.09.54.205` `MTEMultiBlockBase`/`ProcessingLogic`；ServerUtilities `CmdLoad`/`ClaimedChunks`；AE2 `QuantumCluster`/`TileQuantumBridge`/`EntitySingularity`/`WireLessToolHelper`；PersonalSpace `PortalTileEntity`；EnderStorage 原生库存。AE2 1080 / AE2FC 1.5.113 以当前客户端能力与 coverage 为准。
