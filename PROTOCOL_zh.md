# BridgeNH 协议 v1：中文说明

[English](PROTOCOL.md) | [简体中文](PROTOCOL_zh.md)

本文件供人工理解和审核说明性约束。Agent 读取英文协议；实际 operation、字段、schema 和调用示例保留[英文主协议](PROTOCOL.md)及源码定义，不另造中文接口。目标为 Minecraft 1.7.10 Forge / GT New Horizons。

## MCP 入口与回执

默认 `MCB_TOOL_MODE=compact`。直接管理入口为 `mcb_clients`、`mcb_connection` 和 `mcb_backend`。其余固定入口为 `mcb_policy`、`mcb_help`、`mcb_state`、`mcb_observe`、`mcb_move`、`mcb_interact`、`mcb_gui`、`mcb_inventory`、`mcb_nei`、`mcb_ae`、`mcb_dialogue`、`mcb_task` 和 `mcb_call`。`mcb_compaction_cursor` 保持独立。`legacy` 显式公开原工具目录和原回执。下文沿用业务原名。

`mcb_help()` 返回快速入门。指定 `topic` 获取索引，按 `section` 读取正文。`topic="tools"` 按当前策略列出操作，未绑定时标记 `unfiltered`。指定 `tool` 或目标的 `tool` 与 `op` 获取字段提示与限制。大型业务 schema 需指定 `detail="full"`，指定 `capability` 获取说明。使用 `nextOffset` 续页。绑定、策略或目录改变后重新查询。

原生目标的参数与 `op` 同级。兼容动作通过 `args` 携带原参数。二级调用通过 `mcb_observe`（限只读）或 `mcb_call` 传入 `tool` 和 `args`。前端随请求传递对话、绑定代次与目录指纹。管理工具和钩子直接调用。旧式 `mcb_sequence.call` 仅在 `legacy` 中使用。

`mcb_nei` 的 `op=bookmarks` 需要当前界面的 `args.screenId`。`mcb_ae` 的 `op=order` 使用 `args.action=start` 时提供已观察的终端、物品、数量和新请求 ID。使用 `args.action=resume` 时沿用原 ID、会话、世界和维度，省略前三项启动字段。参数提示保留此嵌套层级，示例占位值不计入恢复标识。

`targetRef`、`windowRef` 和 `stackRef` 与 `args` 同级。引用限于当前绑定、会话、世界、维度、策略修订及交还控制权代次，最长 90 秒，单个 worker 保存最近 512 项。仅对具备完整身份的无标签物品栈签发物品引用。`bridge.health.referenceEpoch` 跟踪客户端世界对象变化。客户端在原有 `/v1/call` 队列内检查可选 `referenceGuard` 的上下文与目标。收到 `stale_reference` 时重新观察。

`detail="full"` 或 `debug=true` 请求完整业务结果。`mcb_state(op="receipt",receiptId=...)` 读取同对话和客户端留存的详情。过大的记录可能仅保留摘要、恢复标识及哈希。普通日志和知识提炼异步执行。错误、部分完成、未知效果与订单记录在返回前写入本地。`auditUnavailable` 表示留存失败。`playerHandoff` 和 `policyChange` 随发现变化的调用返回。效果未知时按原标识核对，禁止自动重放。

当前作用域的 `mcb_policy` 设置或重载成功、或查询时观察到策略变化后，紧凑回执提供 `data.discovery`。可选的 `added` 与 `changed` 分别列举新增可见工具和参数限制变化的工具，否则可用 `visible` 提示当前工具。`more` 指向过滤后的目录。提示复用已观察的策略，不增加 RPC，也不授予执行权限。

### 原生目标 v1

`bridge.health.nativeGoalVersion=1` 表示已实现原生目标。沿用带认证的 `/v1/call`。适配器按对话、绑定代次与会话附加 `owner` 和 `session`，目标请求携带 `referenceGuard` 及交还控制权计数。当前版本限单机集成服务器。使用旧版客户端时选择原业务入口。参数提示在同一绑定和运行会话内复用最近观察到的策略修订号。外部变更后使用 `mcb_policy` 刷新。客户端在执行时重新裁决。查询核心工具时省略 `op` 可获取可用操作及示例。查询与核心工具同名的兼容接口参数时，指定对应 `op`。

- `goal.v1.read` 支持 `observe.at`、`inventory.slots`、`gui.window` 和 `ae.host`。读取 ME 配置需要高效生存或更高的机器观察权限。GUI 的 `supportedScopes` 按界面列出可读范围，`cpu` 和 `requests` 分别要求 CPU 窗口和请求终端。
- `goal.v1.run` 以业务 `requestId` 标识写入，最多等待 5 秒。`goal.v1.submit` 对应 `defer=true`，接收后立即返回。`taskId` 沿用业务请求号，独立于 HTTP 请求号。单次任务限 120 秒。只读策略禁止这些写入。
- `goal.v1.control` 使用 `mcb_task`。按 `taskId` 查询 `progress` 或停止 `stop`。`wait` 按 `revision` 等待变化，`waitMs` 上限 4000。`insert` 用独立请求号追加一个 `next`，其中 `goal` 为完整目标名，其余为同级业务字段。最多追加 8 步，执行前复核策略。禁止嵌套控制、身份字段和依赖原窗口的步骤。`handoff` 交还控制权。停止或交还后，已提交的合成仍需核对。

坐标目标使用 `x/y/z`，方块目标可用 `targetRef`。`move.arrive` 使用脚部坐标。`interact.open` 可指定 `stand`。到位和开箱流程要求 `movement=tp` 与实际传送权限。`inventory.deliver` 依次从 1 至 8 个 `sources` 取出共 `take` 件，向不同的 `to` 单箱存入 `amount` 件。源箱和目标箱均须为普通 27 槽单箱。用 `item` 和 `meta` 指定无标签物品，或沿用首箱的 `stackRef`。取物前客户端执行常规槽位输入准备。拆栈的中间预测一致时，可在同一回调内继续点击。每组最后一次点击或预测不符时，须核对双端槽位与光标。集成服确认变更符合预期但客户端尚未同步时，可针对该次点击重发一次当前容器和光标状态，不重新提交点击。`clientCursor` 与 `serverCursor` 表示光标持有的目标物品数量，0 表示空，-1 表示其他物品，缺失表示未知。`cursorSynchronized` 要求两端数量已知且相同，`inventorySynchronized` 还要求槽位一致。只有 `inventorySynchronized` 和 `cursorEmpty` 均为真时才可关闭窗口。超时后停止任务，禁止重放。中断时 `partialObservation`（紧凑回执的 `observed`）可包含当前窗口、点击细节、数量和已确认进度。完整回执保留最近 64 次点击。取消时窗口可能已经打开。兼容接口 `gui.chest_transfer` 在客户端尚未读到变化时返回 `unknown`。

`ae.setup` 按坐标应用 `settings` 和 `priority`，`gui.set` 使用已观察 ME 窗口的 `windowRef`。修改后重开并核对服务端优先级。`gui.dismiss` 按窗口引用关闭界面。`ae.craft` 要求放置的终端、`item`、`meta` 和 1 至 64 的 `amount`。单个挂载终端自动选择。遇到 `ambiguous_part` 时通过 `observe.at` 读取并指定 `part`（`side`、`registryName`、`metadata`）。方块引用保留已观察的挂载面，普通开窗也可通过 `part` 指定挂载面。仅接受无标签物品。按原生订单标识核对交付。可见库存差额仅反映当前终端视图，其他网络操作也可改变数量。配置流程复核后关闭窗口。配置或取货完成时，`screenOpen` 表示最终界面状态。对仍与玩家容器匹配的窗口，使用本次回执中的 `windowRef`。若引用缺失，先重新观察窗口。

`nei.recipe` 接受本地化产物名 `name`，或注册名 `item` 与可选的 `meta`。优先精确匹配，其次按不区分大小写的子串匹配。唯一匹配的无标签物品可打开配方。仅精确名称或明确的物品身份可添加书签。出现 `selectionRequired` 时核对 `itemCandidates`、`itemCount` 和 `omitted`。带标签的候选需改用保留 NBT 的物品栈来源。省略 `machine` 可获取有限数量的处理器候选，也可指定唯一的处理器名称、ID 或 GT 配方池键。客户端读取匹配页面的首条配方。`bookmark=true` 时先核实处理器实例、原始配方索引和可见控件，再返回临时配方组的 `groupRef`，供 `nei.remove` 整组清理。

`guiChanged` 表示界面变化，`bookmarksWritten` 表示书签写入。派发书签操作前若未找到物品、配方或处理器，返回 `not_found` 并明确未写入。写入结果不确定时按原任务核对 `bookmarkState` 和 `newEntryIds`。紧凑 NEI 视图分页保留 `contextToken`，`nextOffset` 只推进实际返回的行数，`omitted` 表示本页裁剪行数。单项超过紧凑预算时使用 `detail="full"`。

删除最后一批条目后，客户端在原生保存前调用 NEI 整理重复空页。仅在当前空页后为未配置的空白占位页时执行，保留现有条目、自定义分组和页面设置。`nativeSaveRequested` 表示已请求 NEI 保存，磁盘写入结果需另行核对。

在集成服的创造模式中，服务端核对目标方块及背包未变。继续操作前检查 `serverConfirmed`。界面或策略变化后重新获取窗口和物品引用。计时按四种 `goal.v1.*` 操作分别统计。

`running` 时继续查询原任务。出现 `unknown`、`cancelled`、策略变化或人工交还时停止后续动作，核对已有结果。每个客户端会话最多保留 1024 个主任务身份和最近 32 个任务的完整结果。`resultExpired` 表示仅保留身份与状态。相同请求号和声明只查询原记录，冲突请求被拒绝。丢失回执后禁止自动重放。

## 传输、取消与绑定

本机 HTTP 绑定 127.0.0.1，默认端口 25671，可配置。POST /v1/call 使用 JSON 与 Bearer 会话令牌，请求包含 requestId、operation、args；响应保留 requestId，成功提供 data，失败提供 error.code/message。所有接触游戏的读取/动作都在所属游戏线程执行，请求、队列、返回、时长和扫描体积均有界。不得记录令牌或写入 MCP 标准输出。

POST /v1/cancel 使用同样认证，仅提交原 requestId，返回 cancelled/already_running/not_found。取消与队列启动之间必须原子协调；短时取消标记避免取消先到而请求后执行。已经开始的动作不会因取消回滚。超时后的尽力取消没有确认时仍是未知效果，不允许静默重试修改。

模组在游戏目录 config/codexbridge/runtime.json 写入协议版本、本机 URL 和每次启动随机生成的令牌。受管理的聊天 MCP 启动时**未绑定**，必须以实际对话 ID、当前代数及 prismRoot/instanceName 或已列出的 clientId 显式绑定；profile 和发现记录只是清单。状态及 health 的 mcpConnection 报告真实绑定。

旧独立进程内适配器保留 MCB_RUNTIME_FILE、MCB_INSTANCE_PATH、发现目录变量及 URL/TOKEN 入口，其省略/auto 发现仍可能选最新运行记录；这不是聊天绑定策略。独立调用应明确固定目标，旧环境变量不会重定向运行中的聊天。运行文件和凭据不纳入版本控制。

## 远端空间观测与地面行走

Forge 握手通过 `spatialObservationVersion=1` 声明支持 `world.spatial`，通过 `groundWalkVersion=1` 声明支持 `world.walk_probe` 和兼容旧客户端的 `world.walk_plan`。服务端逐次核对玩家、连接、维度和 OP 等级。探测回传脚部位置、当前通行空间及目标方块的可见面。

适配器为受支持的独立 `mcb_navigate` 和 `mcb_approach` 调用选择 `player.remote_walk`。有效策略声明 `clientGroundPlanVersion=1` 时，客户端按游戏刻分摊搜索，每刻规划预算为 2 毫秒，在可中断处让出。碰撞检查、移动输入、有界重算及设施通行均由客户端处理。协商后的预览（`clientPreview=true`）返回 `source=client_world_tick`，服务端探测次数为零。旧适配器预览会核验一次起点。服务端声明 `walkArrivalVersion=1` 时，一次 `world.walk_arrival` 请求即可在两个不同的服务端刻确认停稳，最多采样八次。坐标目标只核实脚部位置和着地状态。旧服务端最多探测终点四次。回执记录 `plannerSource`、`planningSlices`、`maximumPlanningSliceMicros`、`replans`、`serverProbes` 和双端到达位置。指定方块交互时，`interaction.accepted` 表示原生点击的回执，容器或世界变化需另行核实。

## 服务端运行信息读取

生存操作 `survival.food` 从实际快捷栏单次使用食物或选中治愈之斧。可通过新版服务端的 `server.observe(kind=self)` 独立读取 `food` 和 `foodSaturation`。[食物与回执](mcp-server/src/minecraft_codex_bridge/guides/food_zh.md)

`server.observe` / `mcb_server_observe` 在既有读取中增加 `kind=logs|diagnostics|mods`，均要求当前 `expectedSessionId`、`expectedConnectionId` 和 `dimension`。客户端应用增强观察策略；服务端独立核验实际玩家、连接、维度及 OP 2 级权限，异步日志读取完成后仍需再次核验。握手声明 `serverLogsVersion=1`、`serverDiagnosticsVersion=1`、`serverModsVersion=1` 并扩充 `readOperations`。仅更新客户端不会使旧服务端获得这些能力。

`logs` 仅接受 `log=latest|fml-server-latest`，默认 latest；`level=ANY|WARN|ERROR`，默认 WARN；最多 256 字符、不区分大小写的字面 `query`；以及 1..128 的 `limit`，默认 128。只读取服务端进程目录内 `logs/latest.log` 或 `logs/fml-server-latest.log`，拒绝重定向路径及非普通文件。文件不存在或不可读时返回 `log_unavailable`。每次最多读取 65,536 字节，丢弃首个不完整行，敏感行在查询匹配前脱敏；每行最多 2,048 个 UTF-16 字符，JSON 数据最多 24,000 个 UTF-8 字节，并受 28,672 字节的 Forge 响应上限约束。ANY 保留未标注级别的堆栈行，WARN 包含 ERROR/FATAL，ERROR 包含 FATAL。

日志 I/O 使用一个后台线程，最多排队 16 项。`readSource=server_process_log_file`、`capturedOutsideGameThread=true` 标识文件采集；`source=remote_server_tick` 标识经过核验的结果交付。返回文件大小及修改时间、读取字节数及时间戳、脱敏及裁剪数量、`truncated`、`byteLimited` 和非原子历史覆盖说明。返回结果不能证明更早或并发写入的内容不存在。内置服务端设置 `sharedClientServerLog=true`，其 JVM 信息和 FML 清单也属于与客户端共享的进程。

`diagnostics` 不接受额外参数，返回版本、品牌、构建指纹、玩家及模组数量、JVM 内存及运行时长、最多 100 个已有 tick 耗时样本、有限的已加载世界信息和日志读取队列数量。世界数组最多检查 256 项、返回 64 行；计数不完整时为 null 并设置 `worldCountComplete=false`，省略行时设置 `worldsTruncated=true`。不遍历世界或实体、不新增持续采样。`estimatedTpsIfSustained` 根据不含休眠的执行耗时估算，并非实测 TPS；暂停或停滞时样本可能陈旧。`jvm.uptimeMillis` 是 JVM 运行时长，不是世界或服务器运行时长。

`mods` 分页读取已加载 FML 模组的 ID、名称及版本，不扫描 JAR。`offset` 为 0..10000，默认 0；`limit` 为 1..64，默认 16。按 `nextOffset`/`hasMore` 继续，检查 `byteLimited` 和每行的 `fieldsTruncated`。日志过滤、offset 和 limit 仅由各自适用的 kind 接受；未知字段会被拒绝。`samplingMillis` 与日志的 `backgroundReadMillis` 报告单次请求耗时。

## 内置解释与结果含义

相关结果可以附带 source=mcb_builtin 的固定 feedback，最多四条去重说明，包含稳定 id、回执位置、含义与下一步；说明省略会显式标记。它不依赖历史知识或额外 RPC，不改原始结果、错误、图像与验收证据，不授予权限或执行回退。

仅已知代码获得明确解释，未知代码不猜根因。未知效果优先；outcome_unknown=false 不等于从未执行，sideEffectsPossible=true 也不必然是未知。只有明确未派发或队列取消确认，才能证明该请求未执行，不能证明之前动作已回滚。submitted、scheduled、completed、真实状态验收各有区别。只读部分覆盖、分页、Waila 显示缓存也不能合并成完整证据。

`player.mine` 使用选中的真实工具采掘一个准星目标方块。`player.entity_interact` 绑定观察到的可见实体 UUID 和维度。`gui.chest_transfer` 执行一次原生箱子 Shift 点击并报告客户端库存增减。三者均接受 `expectedSessionId` 和当前的 `lifecycleTarget.expectedWorld`。`mcb_action_chain` 在原生世界和维度校验下执行各步骤组，插入内容从下一未开始的组生效。见[生存操作与验收](mcp-server/src/minecraft_codex_bridge/guides/survival_zh.md)。

## 有界组合操作

`mcb_survival_order` 在绑定实例中保存当前对话的物料工单。`open` 指定精确物品、数量和仓位。`advance` 校验当前会话、世界、维度和工单修订号。worker 在变动物品前写入意向，按实物回执另行提交数量。`status` 读取持久化修订。`reconcile` 核对同一角色、存档及待确认操作；证据不足时保留待核对状态。补料时 `remaining` 为目标仓的库存差额，采集时为尚待交付的数量。见[生存物料工单](mcp-server/src/minecraft_codex_bridge/guides/survival_zh.md)。

`mcb_plan_production` 读取绑定实例的 NEI 索引，根据目标、库存、机台配置和时间窗口调用本地求解器。可通过 `expectedRevision` 固定 NEI 修订。结果包含批次顺序、中间产物、回流物料、缺口、炉温要求和用电估算。离线规划的 `productionVerified` 和 `liveStateObserved` 均为 false。见[产线规划指南](mcp-server/src/minecraft_codex_bridge/guides/planner_zh.md)。

`mcb_action_recovery` 是 worker 本地恢复接口，不是新的 HTTP 修改操作。`list` 离线读取保留的动作 ID；`inspect` 和 `reconcile` 复用已有的受保护 `baubles.inspect`、`world.inspect_many` 读取。核对要求当前会话、原始准确存档目录参数及维度、重复一致的客户端/服务器完整 NBT 背包与方块证据，以及明确确认。回执只解除所选创造模式放置的重放保护，历史结果仍为未知，新放置必须另行请求，其他未知动作继续受保护。详见[适用范围和流程](mcp-server/src/minecraft_codex_bridge/guides/maintenance_zh.md#核对已有回执的创造模式放置)。

观察、序列、条件等待、接近、建造、配方及 AE 等组合复用既有原语、锁、当前身份和统一期限。详细字段、白名单和具体上限保留在英文协议和当前工具 schema。组合不意味着跨 tick 原子快照，也不意味着后续动作失败时能撤回先前效果。`mcb_operation_check` 组合机器、AE 或 NEI 的只读检查。`mcb_wait_for` 只重复允许的读取。`mcb_machine_watch` 用于观察变化，`mcb_machine_work` 是受策略限制的控制操作。

动作可包含 `after:{id,tool,args?,bind?,condition?,timeout_ms?,interval_ms?,fields?,omitEmptySlots?}`：未指定 condition 时读一次，指定时只重复读取并等待条件成立，自动关联父动作的验收。后续步骤可引用该 id。展开后的步骤统一预校验，并计入 32 步上限；等待期间不重发动作。 在支持原生容器同步的开发连接中，`after.tool=mcb_gui` 与 `after.args.waitFor` 组合后只发出一次原生等待。需等待的条件写在 `waitFor.conditions`。外层 `after.condition` 可选，仅对同步结果核验一次。超时、条件不符或回执不完整时停止后续步骤。

未加载世界时使用 `menuScreenId` 代替 `expectedWorld`，仅允许 health、GUI、控件读取和 widget/key 动作及断言。入口在接管前校验屏幕，且必须具备 `contextRpc.unloadedMenuVersion>=1`。`includeContext.menuOnly=true` 在客户端所属线程检查 `worldLoaded=false`、`unloadedMenu=true`，后者要求无玩家、无集成服务器、无待处理生命周期任务且存在界面。每次读取也检查后置上下文。进入世界或上下文失效后停止剩余步骤，已发生的按钮效果不回滚。此模式不能包含世界操作或机器清理；旧客户端在动作前拒绝。

GUI、NEI、AE 动作明确返回部分完成、拒绝、未确认或未知结果时，以 `ACTION_NOT_CONFIRMED` 停止序列，保留实际回执和未执行步骤。控件结果默认保留 `after`、目标匹配及相关原生回读字段；本地控件值不代表服务端效果。

序列绑定来自此前完整观察；动态屏幕、窗口、真实槽、虚拟资源不得混用。动作之后的实际读取才能作为效果验收，提交回执或动作前基线不能证明完成。默认不自动翻遍所有页，不重放动作或消费过的游标。返回预算省略和元数据覆盖必须保留未知，不从短 NBT、图标或浮点近似重建身份/数量。

机器、产线、访问路线和坐标由当前任务组合，不能把一位用户的整套布局固化为通用接口。规划、目录候选、nativeDone、recipe count 或 QA testPassed 均不能单独证明结构成立、原料消耗、产物交付和停止。

## 界面虚拟鼠标

虚拟鼠标在界面完成目标坐标的绘制后，通过界面的原生输入循环投递事件。此路径支持 ModularUI2 在 Forge Pre 阶段完成的绘制。原版 `GuiSlot` 列表可在自身绘制阶段读取滚轮，每格投递一次。交还控制时，客户端终止滑块拖动，丢弃接管期间积压的实体界面鼠标事件，并清除 Agent 在原版容器中的双击记录。交还后的玩家输入正常处理。实体键盘事件留待正常输入循环处理。`player.input` 的首次攻击或使用按键由当前输入任务持有。任务结束时清除尚未消费的 Agent 按键，并保留玩家待处理的按键。

`client.compaction_cursor` 接受 `expectedSessionId`、按绑定和回合派生的 UUID `key` 及布尔值 `active`。接管期间，当前 GUI 指示器或世界 HUD 标志显示忙碌状态，不派发输入。结束事件仅清除对应信号。交还手动控制、切换界面或十分钟未收到结束事件时，客户端清除相应信号。

`gui.virtual_mouse` 由已加载且支持虚拟输入的 lwjgl3ify 鼠标后端声明。需要完整后台接管、当前 `expectedSessionId`、`screenId` 和缩放后的 GUI 坐标 `x/y`。动作包括 `move`、`click`、`press`、`release`、`drag` 和 `scroll`。按住时返回绑定当前界面的 `gestureId`，用于后续移动和松开。持有期为 15 秒，按住期间每次完成移动可续期。移动可从当前位置分 1 至 32 步到达目标。拖拽使用 `toX/toY` 和 1 至 32 个插值步，滚轮可向任一方向滚动 1 至 16 格。客户端最多等待 5 秒完成自然帧更新和原生事件派发。`eventsDispatched` 统计客户端原生输入循环已取出的事件，包括取出后回调报错的事件，操作效果以控件、光标物品或游戏同步状态为准。单击按下后打开其他界面时，返回 `screen_changed_after_press` 并记录已派发的一个事件。

`gui.inspect.virtualMouse.active` 表示 GUI 鼠标是否可用。手势、按住鼠标键、坐标点击的短暂反馈及 `gui.pointer` 悬停租期内，`displayMode` 为 `pointer`，指针位于实际操作点。其余接管时间为 `status`。独立的 Codex 标志显示在屏幕中心下方，即世界准星下方。交还手动控制或 F1 隐藏世界 HUD 时为 `hidden`。GUI 鼠标状态还包括当前坐标、`heldButton` 和 `appearance`（`normal`、`pressed`、`text` 或 `busy`）。忙碌优先于文本，文本优先于按下。

`indicate_thinking` 接受当前界面和会话 ID 及 `durationMillis`（0 至 120000），显示忙碌状态，不会切换为指针显示。派发的输入事件数为 0，`thinkingRemainingMillis` 为剩余时长。普通模式下按住鼠标键会显示按下外观，各模式均可通过 `heldButton` 读取实际按键状态。中断前可能已派发部分事件。

## GUI、NEI 与 AE

MUI2 的控件概览和坐标提示查询跳过已禁用或失效父控件的子树。MUI2 滚动区域通过 `scrollAxes` 报告可用轴、当前偏移、最大偏移及动画目标。`scroll` 接受 `axis=vertical|horizontal` 和 `direction=up|down`，每次滚动一格。`drag_scrollbar` 接受同一轴及 `percent=0..100`。行按钮的 `activate` 根据布局变换后的边界和面板原生事件顺序命中，允许事件穿过可透传的文字和布局子控件。点击后可读取选中行或详情。命令方块可编辑字段标记为 `command_block_input`，单行上限为 16,384 个 UTF-16 单元、16,368 个 UTF-8 字节，并受原生字段限制。`expectedText` 和 `localTextMatchesRequested` 均比较完整文本。另行点击“完成”后，再核对命令的实际效果。

原版 `GuiCreateWorld` 的游戏模式、世界类型、更多选项页面、地图特性、作弊及奖励箱按钮提供 `kind=choice`、`setting`、`selected`、`value` 和 `options[].index/value`。`set_selected` 按观察到的选项索引调用原生按钮回调，直至回读目标值。已满足目标时不调用按钮，当前隐藏但仍可读取值的选项也适用。世界类型取自当前可创建的注册项，索引可能不连续。游戏模式对作弊默认值的影响，以及切换世界类型时清空自定义生成参数等原生行为均保留。

仅在此菜单中，`set_selected_many` 接受 `selections:[{widgetId,selected}]`，包含 1..8 个不同的当前控件，不使用顶层 widgetId。修改前统一核对身份和目标选项，再按明确的页面顺序执行，例如游戏模式、更多选项页面、世界类型。需要修改隐藏选项时，应先通过前一步切换到所在页面。创建、取消和任意按钮不属于批量选择范围。单项最多执行 32 次原生切换，并检查 25 ms 协作式预算；批量在各项之间检查 100 ms 预算。状态不变或异常、控件禁用、页面改变或回调失败时停止，保留已发生的变化，不回滚、不自动重放。

以 `localSelectionMatched=true` 确认菜单目标。单项提供 `after` 和包含回调次数及前后菜单状态的 `nativeSelection`；批量提供各项回执及最终 `afterState`，必须与所有请求值一致。这些是尚未创建世界的本地菜单设置，不是存档创建、配置持久化或服务器确认。

GUI 读取只覆盖支持的公开按钮/槽位/控件，先检查 coverage。真实 ItemStack 提示优先于无 NBT 模板；高级提示不模拟实体修饰键，逻辑悬停不移动系统鼠标。每次界面/控件变化后重新取得身份。菜单/设置保存沿用原生完成路径，必要时重新打开验收。使用 `mcb_gui_widgets` 核对可见控件，`mcb_gui_widget_action` 调用受支持的原生操作，`mcb_gui_key` 处理界面按键。可用 `mcb_gui(waitFor={})` 等待初始同步。`mcb_capture` 的视觉证据不能替代槽位读回。

NEI 读取当前 handler/原始配方引用及实际 PositionedStack，分页是当前可见引用而非全局配方图。配方原始消耗、概率、条件和显示超频分别记录；截断前尚未访问的输出不能视为空。语义查询、整方收藏、overlay 和面板操作必须使用各自支持参数；整方 bookmark 不等于物品级收藏。

`nei.export` 在 `neiExportVersion=1` 时支持 `{action,exportId,expectedSessionId?,mode?,handlers?}`，用于启动、查询或取消当前客户端的 NEI 采集。详见[项目数据库](mcp-server/src/minecraft_codex_bridge/guides/packdata_zh.md)。

`nei.bookmarks` 只读当前书签页、分组、可见行、精确条目及保留状态；`nei.bookmark_action` 在匹配 `screenId/contextToken` 后调用 NEI 原生方法，完成增删、分组、排序、调量、页面选择及跨页任务清理。配方书签按同组、同一命名空间中的整份配方删除，包含输入、输出和关联物品，不扩展到其他位置的独立收藏。观察上限为 64 页/4096 项，单页最多返回 128 项，单次删除最多 512 项。以 `taskId` 与 temporary/permanent/future 记录临时、永久和待用归属；自动清理保护未登记或保留项及其关联配方。明确不再需要保留项后，显式删除使用 `releaseRetained=true`。客户端/世界/原生对象重载后丢失归属的条目保持未知并保留。只请求原生保存，不以内存回读代替磁盘持久化验收；部分失败先核对，不重放。具体参数见[原生书签管理](mcp-server/src/minecraft_codex_bridge/guides/nei_zh.md#原生书签管理)。

AE 真实物品槽、网络 resourceId、VirtualMESlot 和幽灵样板各自独立。数量保持十进制 long 字符串，动作解析保留完整实际 NBT。取存、样板编辑、预览、启动、CPU 管理和远端接口操作使用正常容器/网络路径；提交后等待同步再读。订单续查沿用同一身份；服务端已交付但客户端未同步时只等待，不再次取货。CPU 取消不证明接口缓存和机器已经清空。兼容工具 `mcb_ae_configure`、`mcb_ae_install` 和 `mcb_ae_order` 分别处理配置、部件安装与可续查订单。

完整使用说明见[NEI](mcp-server/src/minecraft_codex_bridge/guides/nei_zh.md)、[AE](mcp-server/src/minecraft_codex_bridge/guides/ae_zh.md)及[通用操作](mcp-server/src/minecraft_codex_bridge/guides/operations_zh.md)。

## BetterQuesting 本人任务

`quest.progress` 按完整 UUID 或资料库旧版十六进制 ID 读取本人任务状态、子任务完成情况和领奖条件。服务端回执包含当前世界、维度、连接和队伍指纹。仅有客户端同步数据时，回执注明来源并标记队伍未经验证。

`quest.step` 依据进度回执执行一次原生检测提交、勾选或领奖。参数为 `{questId,action,expectedSessionId,worldFolder,dimension,expectedConnectionId?,taskId?,partyConfirmation?}`。远端须匹配连接，勾选须匹配子任务编号。服务端在同一回调中验证参与者，涉及多人队伍时须显式确认当前队伍指纹。检测可能消耗实际物品。全局任务和强制选择奖励不支持写入，回执不明时先重读进度。

## 世界、结构、移动及开发操作

扫描只读已加载范围，返回有界页及真实访问覆盖，未加载/未访问不等于空气。游标会过期和消费，空页可能仍有进展；续页使用实际返回值，不自行按条数推算。缓存不代替实时库存、碰撞或最终验收，也不加载新区块。`mcb_scan_config` 管理会话扫描默认值，`mcb_world_scan` 按页返回结果。

结构规划只使用公开接口。缺少控制器偏移时只能返回 piece-origin 几何，不提供猜测世界坐标。piece/variant/alignment、分页、元素候选和实际 observed 各有边界；候选不等于完整接受规则，规划不等于结构成立。布局需要覆盖整体体积、地板、空气、附属设备和访问空间。

移动依实际步行/飞行/TP 策略、游戏授权及执行后端。允许飞行不等于实际飞行；跨维度后重绑并重新取得必要的双端姿态。原生距离、身体空间、支撑、危险和射线检查保留；临时避障高度不等于抵达。开发读取、物资生成、直接后台修改及 QA 有各自能力/权限，详见[玩家权限组与操作策略](docs/PERMISSIONS_zh.md)。

### 世界滚轮、准星选取与按坐标复制

`player.world_mouse` 在关闭 GUI 后使用当前玩家视角。`wheel` 向 Forge 发送一格滚轮事件，`sneaking=true` 在派发期间按住当前绑定的潜行键。模组可消费事件，其余情况执行原生快捷栏滚动。回执包含 `eventCanceled`、`slotBefore`、`selectedSlot` 和 `item`。`pick_block` 调用准星所指方块的 Forge 选取逻辑，已有匹配物品时只切换快捷栏选择。创造模式生成新物品时，通过该快捷栏索引实际绑定的容器槽位同步，回执包含 `creativeSlotPacketSent` 和 `nativeContainerSlotId`。

`inventory.copy_block` 要求当前会话、自有集成世界、实际创造模式及创造补给权限。提供维度、坐标、已观察到的方块注册名和元数据，以及索引为 0..35 的背包空槽。先关闭容器并清空光标。GT 机器及管道另需 `expectedMetaTileId`，副本保留物品形式的覆盖板及机器自行导出的设置和子类型标记。其他方块采用原生 Forge 选取结果，`side` 为 0..5，默认顶面。源方块保留在原位。无物品形态或物品标签超限时，操作在写入前结束。`serverSlotConfirmed` 表示服务端槽位回读结果，`tagPreview` 是有界预览。回执不确定时，先检查指定槽位。

## 生命周期与后台控制

每次按下紧急交还热键，当前客户端会话的 `background.emergencyReleaseCount` 增加一次。同一次 MCP 工具调用内，控制 RPC 在请求信封的 `expectedEmergencyReleaseCount` 字段携带首次观测到的计数。计数变化时，待执行的控制步骤以 `manual_override` 终止。新的工具调用读取当前计数。工具结果的 `playerHandoff` 字段向 Agent 提示新观测到的交还事件。

`clientWindowControlsVersion=2` 增加 `minimize` 与 `resize`；后者要求 `width=256..8192`、`height=144..8192`，其他动作不接受尺寸参数。Windows 下的窗口尺寸调整、最大化及还原通过临时原生保护保留焦点及窗口层级，操作后仍可手动激活。最小化当前活动窗口时，Windows 正常选择其他前台窗口。全屏切换仍须明确请求。`confirmed` 表示原生状态或尺寸回读，客户端及帧缓冲尺寸可能在后续正常事件中更新；未知结果不得重放。`foregroundPreserved` 比较操作前后的前台窗口，用户同时切换窗口也可能使其为 false。

启动参数 `windowMode` 可为 `minimized`（默认，最小化到任务栏且不激活）、`background`（显示但不激活）或 `normal`（普通启动）。启动器在排除重复客户端后、发送启动命令前，将偏好原子写入所选游戏目录的 `config/codexbridge/window-startup.txt`。该偏好也适用于后续手动 Prism 启动；下一次 MCP 启动省略参数时重新选择最小化到任务栏。状态查询不修改偏好。旧版客户端 JAR 不支持此策略，须安装带窗口控制 v2 的版本。`windowModeRequested` 与 `windowModeConfirmed=false` 仅表示启动意图；就绪后读取 `mcb_window`。窗口的 `startupMode`、`startupModeApplied` 表示早期策略，`focused`、`minimized` 表示当前状态，不等于启动全过程的焦点证明。

该模式只控制游戏窗口；Prism 启动前的对话框仍可能取得键盘焦点。窗口未置顶不能证明输入没有中断。启动器侧边界见[原生控制缺口](docs/NATIVE_CONTROL_GAPS_zh.md)。

启动、进程诊断、加载、连接、保存退出、关闭和原生窗口控制具有不同的完成证据。Java 进程存在不代表桥接或世界就绪，启动未知时只续查同一客户端，不自动再次启动。生命周期使用明确目标和当前会话/世界；不能作用于其他聊天的客户端。用 `mcb_launch(action=status)` 续查启动状态，`mcb_health` 核对绑定和会话，`mcb_logs` 读取客户端日志。`mcb_worlds` 列出存档，`mcb_load_world` 使用实际文件夹名加载。`mcb_leave_world` 保存退出至主菜单，`mcb_exit` 关闭客户端。

控制动作按需建立物理鼠标保护及失焦运行，失败则不执行原动作；只读操作不自动接管。手动恢复鼠标后，下一次控制仍可能接管，交还人工前先停止控制任务。直接 HTTP 生命周期调用方须满足对应保护，MCP 可复用既有预处理。原生生命周期和窗口接口不需要 Computer Use；其他未覆盖界面必须如实记录缺口。`mcb_background` 管理联合接管，`mcb_mouse` 与 `mcb_unfocused` 分别控制鼠标保护和失焦暂停。

## 实例运行日志

Adapter 在固定客户端的 `.minecraft/agent-runtime-logs/normal/` 自动记录有界类型化回执，不额外发送游戏 RPC；原始 HTTP 和私有推理不在此记录范围。回执保留时间、工具、允许的事实、会话摘要、环境和适配耗时，不保存原始参数/响应、命令聊天、图像、完整库存/NBT 或凭据。

| mcb_run_log 动作 | 说明 |
| --- | --- |
| status | 路径、限制及未审核/已审核/延期/已解决计数；候选不等于当前已确认缺陷 |
| read | 有界读取普通回执或问题，保留分页/部分覆盖；普通时间戳不是唯一游标 |
| report | 新增或补充观察、预期、复现及建议，关联实际事件；仍是 Agent 报告，不自动成为根因或验收 |
| resolve | 按存在的精确问题 ID 和解决说明关闭，可关联实际相关问题；复发可以重新打开 |
| defer | 明确延期原因和恢复条件，不创建调度或自动恢复 |
| configure | 有界热调节日志开关、大小、天数和慢操作阈值，不改变游戏结果 |
| export | 本地导出有界 report.md/report.json ZIP，不上传、不接受任意输出路径 |

普通段按 4 MiB 轮换，默认总预算 64 MiB/30 天；可配置范围和其他精确上限见英文协议。错误、未知和失败工作流形成问题，部分结果/慢操作仅作为优化候选。相同信号合并；已确认原生 AE 续查超时和正常前进的只读分页不自动当错误。旧记录不自动重新分类。

问题库独立使用 256 MiB SQLite 上限，未解决摘要不随普通日志清理丢弃；满、忙或不可用均明确报告，不覆盖游戏结果或重试动作。导出另有 64 MiB 轮换。日志耗时是 Adapter 观察，不是模型计划、审批、CPU 或整项任务耗时。

## 操作知识

共享经验层独立于外部知识库。health 和相关结果可带最多两条适用的 operatingLessons 及内置说明，不新增强制查询、截图或自动脚本。确定性归纳只读取有界相关历史，重复信号不证明因果或修复，GUI/到达验收不能升级成生产验收。`mcb_knowledge` 管理本地操作经验。

lessons/query 检索；learn 记录有证据的 procedure/recovery/pitfall；review 核对适用范围；retire 停止推荐但保留记录；精确 forget 可删除记录并使依赖证据失效。evidenceIds 必须真实存在、同工具/当前绑定且未过期，不能复制示例编号。已过期、反例或退役状态需明确，不自动推荐。

Agent 撰写的经验保持 agent_reported/interpretationVerified=false，不因重复回执自动成为已证实因果。推广候选用于标记值得工程审核的重复观察；该 API 不生成 Java/Python 代码、不改变策略、不重放动作或授予权限。结合[工作区指南](mcp-server/src/minecraft_codex_bridge/guides/workspace_zh.md)维护可复用知识和恢复记录。

## 被动录制与反馈

被动录制记录支持的玩家/界面/移动/槽位/方块或部件变化，不接管、不回放，也不默认保存截图。summary/list/events 读取固定客户端的历史，live 查看当前状态。检查事件序号缺口、载荷省略、半行和截断；重复观察不等于动作次数，缺少停止标记不等于正常结束。`mcb_recording` 查询当前客户端保留的录制记录。

无法通过原生接口完成必要读取或动作时，记录期望、实际、复现、覆盖、部分效果、恢复和原生验收条件。Computer Use、外部输入或人工补做不能作为原生通过，详见[能力缺口登记](docs/NATIVE_CONTROL_GAPS_zh.md)。
