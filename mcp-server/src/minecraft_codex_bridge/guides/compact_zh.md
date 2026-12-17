# BridgeNH 操作入口

用 `mcb_connection` 核对对话，`mcb_clients` 列出实例。明确绑定后读取 `mcb_state` 和 `mcb_policy`。切换策略后按 `discovery` 查找工具。授权、游戏模式和策略分别生效。切换实例、存档或策略后重新观察。

## 目标与参数

核心目标直接使用同级字段。每次写入指定唯一 `requestId`。例如 `mcb_interact({"op":"open","requestId":"open-1","x":8,"y":64,"z":8})` 到位、交互并核对槽位。已观察方块可用 `targetRef` 代替坐标。需要指定站位时增加 `stand`。

- `mcb_inventory` 的 `deliver` 从 `sources` 合计取出 `take` 件，将其中 `amount` 件存入 `to`，其余留在背包。限单机普通单箱和无标签物品。
- `mcb_ae` 的 `setup` 按坐标批量应用 `settings` 和 `priority`，重开核对。当前 ME 窗口可用 `mcb_gui` 的 `set` 和 `windowRef`。终端按 `craft` 下单并取货。单个终端省略 `part`，多面歧义时从 `observe.at` 选择 `side`、`registryName` 和 `metadata`。按窗口的 `supportedScopes` 选择查询。配置或取货后检查 `screenOpen`。若窗口仍开，使用回执中的新 `windowRef`。
- 使用 `mcb_nei` 的 `recipe`，传入本地化产物名 `name`，或指定 `item` 和 `meta`。省略 `machine` 可获取处理器。产物和机器明确时设置 `bookmark=true`，核对 `bookmarksWritten`，保留 `groupRef` 供 `remove` 清理整组。有多个候选时按注册名和元数据选定。
- 长任务指定 `defer=true`。返回 `running` 时用 `mcb_task` 的 `wait` 传回 `taskId` 和 `revision`。用 `insert` 追加步骤，`stop` 停止后续动作，`handoff` 交还控制权。已提交的订单需单独核对。

兼容操作用 `op` 和 `args`，二级工具用 `mcb_observe` 或 `mcb_call`。先用 `mcb_help(tool="mcb_inventory")` 查看可用操作。按需用 `mcb_help(tool="mcb_inventory",op="deliver")` 读取参数提示。用 `mcb_state({"op":"receipt","receiptId":"<id>"})` 读取原回执。

## 引用与恢复

短引用仅用于当前目标，失效后重新观察。窗口槽位和玩家背包索引不可互换。使用 `detail="full"` 获取完整结果。失败时用能力 ID 查询帮助，凭回执 ID 查询留存详情。部分完成、效果未知或人工交还时停止后续写入。订单沿用原请求号核对。仅在缺少语义接口时使用虚拟鼠标，必须使用桌面输入时立即报告并登记缺口。

策略或窗口变化后重新读取目标与 `windowRef`。交付中断后核对 `observed` 的 `clientCursor` 和 `serverCursor`。双端库存未确认一致或任一光标未确认为空时，保持窗口打开。禁止重放点击。
