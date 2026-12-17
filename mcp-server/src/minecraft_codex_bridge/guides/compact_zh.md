# BridgeNH 操作入口

先用 `mcb_connection` 核对对话。用 `mcb_clients` 列出 Prism 实例，明确绑定后读取 `mcb_state` 和 `mcb_policy`。授权、实际游戏模式与操作策略分别生效。切换实例、存档或策略后重新观察。

## 目标与参数

核心工具用 `op` 选择目标，原生参数放入 `args`。优先使用一次到达并交互、批量设置、库存移动和 AE 订单。用 `mcb_help(tool="mcb_inventory",op="chest")` 直接查询目标参数，或用 `mcb_help(topic="tools",query="chest")` 检索业务名。只读业务工具可用 `mcb_observe`，其他工具用 `mcb_call`。批次不嵌套调用入口。

示例：`mcb_observe({"op":"block","args":{"x":8,"y":64,"z":8}})` 读取目标。`mcb_gui({})` 返回窗口与物品引用。`mcb_state({"op":"receipt","receiptId":"<id>"})` 读取原回执。`mcb_backend` 处理后台状态与热重启。指南中的原工具名用作二级调用参数，例如 `mcb_observe({"tool":"mcb_window"})`。

## 引用与恢复

短引用仅用于当前目标，失效后重新观察。窗口槽位和玩家背包索引不可互换。使用 `detail="full"` 获取完整结果。失败时用能力 ID 查询帮助，凭回执 ID 查询留存详情。部分完成、效果未知或人工交还时停止后续写入。订单沿用原请求号核对。仅在缺少语义接口时使用虚拟鼠标，必须使用桌面输入时立即报告并登记缺口。
