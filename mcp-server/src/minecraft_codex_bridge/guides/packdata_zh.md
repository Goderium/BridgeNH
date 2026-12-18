# 执行数据库

`mcb_packdata` 离线检索项目库或当前对话绑定的 Prism 实例库。Windows 默认将本机注册信息和实例索引存入 `%LOCALAPPDATA%/MinecraftCodexBridge/packdata`。自定义目录时，导入器和适配器使用相同的 `MCB_PACKDATA_ROOT`。

## 选择数据来源

| 用途 | 来源 |
| --- | --- |
| 生存用料、查找配方、任务定义和手册 | 查询已发布索引，按记录的版本重复规划。规划有限批次时，将实测库存和可用机器交给[产线规划器](planner_zh.md)。 |
| 玩家当前进度、库存、供电、机器成型及交付 | 读取绑定客户端或获准的服务端观察。继续订单前核对实际消耗与产出。 |
| 配方改动、GUI 处理器、修饰键提示或数据不一致 | 在受影响的客户端上按实际脚本、语言和处理器查看[实时 NEI](nei_zh.md)，再采集新版本供后续查询。 |
| 创造与模组开发 | 比较修改前后的导出，并在指定世界验证受影响的行为。创造供给与测试夹具沿用原有的显式策略和角色要求。 |

## 检索记录

`status` 显示各数据集版本、源文件哈希、处理器覆盖及最近一次实例文件检查。传入上次的 `knownUpdateId` 可查看此后最近五次发布，包括不同数据集的变更。出现 `hasMore` 或编号未知时，可分页查看更新历史。`update_status` 列出已提交的更新，`changes` 可按更新编号、记录种类或变更类型读取前后摘要。完整的变更记录见 JSONL 审计文件。首次基线列出已有覆盖；某个处理器或可选数据源停止返回内容时，需要单独核实。

```json
{"action":"search","kind":"quest","query":"Motors","limit":5}
{"action":"related","resource":"gregtech:gt.blockmachines","metadata":201,"limit":3}
{"action":"search","kind":"recipe","handler":"gt.recipe.alloysmelter","resource":"gregtech:gt.metaitem.01","metadata":11300,"direction":"output"}
```

`related` 按物品身份关联处理器、配方、任务目标和奖励、指南图标与物品列表、结构控制器与材料、凿刻组、方块、提示文本以及已有的 RecEx 记录。取得处理器 ID 后，用 `search(kind="recipe", handler=...)` 查看该组配方。仅在正文中提到而没有结构化物品引用的记录，可另行按文字搜索。`get(kind,id,expectedRevision)` 读取完整记录；长记录及搜索结果用 `nextOffset` 翻页。对单类关联结果翻页时，可将返回的数据集版本传入 `expectedRevisions`。

配方检索接受注册名、`fluid:<name>` 或 `ore:<key>`。按物品查询 NEI 输入时，也检索已知矿辞成员和导出的替代项。数量、概率、零数量催化物和处理器专用条件以原记录为准。RecEx 的 `registry_recipe` 保留独立导出器中的注册表记录、来源类别和机器名称；其收录范围可能与 NEI 不同。

## 批量预览配方

使用 `action="preview"` 直接按 `inputs`、`outputs` 或一批配方 `ids` 检索。多项条件须同时满足。每个物品或流体占一个槽，同一槽的互选项不能算作两份原料。用 `exactInputs=true` 排除需要其他原料的方案，单独用 `circuit` 指定零消耗电路的配置值。

```json
{"action":"preview","inputs":["fluid:hydrochloricacid_gt5u","fluid:nitricacid"],"outputs":["fluid:aqua regia"],"exactInputs":true}
{"action":"preview","outputs":["fluid:aqua regia"],"prefer":"small"}
{"action":"preview","outputs":["fluid:aqua regia"],"handler":"gt.recipe.mixer"}
```

优先使用 `注册名@元数据` 和 `fluid:注册键`。也可输入快照内唯一的物品或流体全名、流体注册键或带元数据的 NEI 流体展示栈。同名候选需指定准确键。跨版本查询重新确认显示名与流体编号。按资源搜索返回的 `previewArgs` 可与原项目和版本选择参数组合使用。

化学反应釜、搅拌机、离心机、电解机和脱水机的大小机型默认优先列出大机器。前期可用 `prefer="small"` 优先列出小机器。两种排序都保留其他机型的方案。限定可用设备时使用 `handler`。只有导出条件完全一致的对应记录才共用预览，`also` 列出另一机型的真实配方 ID。流体与单元、用量、电路、概率、耗时和功耗不同的方案分别列出。`expand=true` 按原记录逐条显示。

输入和输出槽依次列出资源键、数量、可用的显示名、概率、连续相同概率槽的数量。流体量以 mB 计。紧凑模式按 `nextOffset` 续查，批量查看时可在外层指定 `detail="full"`。预览标记 `detailsRequired` 时按配方 ID 读取原记录，核对互选项或附加条件。

## 配方分组与追溯

浏览配方时，匠魂部件、伪装板、外观变体、工具组合、回收和说明页等重复记录默认分组。矿石加工仅合并除输入矿石身份外条件一致的变体。熔炉与高炉的相同配方按设备配对，指定设备时分别列出。物品保留独立记录。

- 分组提供 `groupId`、`family` 和成员数 `count`。将 `groupId` 传入同一库的配方搜索以展开该组，或用 `expand=true` 查看全部匹配明细。翻页沿用原筛选条件和 `expectedRevision`。组号失效时重新搜索。
- 按 `resource`、`origin`、`delta` 筛选或使用 `related` 时直接返回真实记录 ID。按产物查找时排除说明页和燃料示意产物。指定处理器可查看这些页面。
- 读取配方时，`upstream` 最多列出三个直接输入的候选来源，并附可容纳的配方。长记录按 ID 读取。需要全部路线时，用原料的注册名、元数据或流体键配合 `direction="output"` 查询。物品标签、概率及机器条件需另行核对。

```json
{"action":"search","kind":"recipe","groupId":"0123456789abcdef0123456789abcdef","limit":3}
{"action":"search","kind":"recipe","resource":"minecraft:fireworks","metadata":0,"direction":"output"}
```

## 维护数据库

在源码或安装包解压目录的根目录中，使用适配器的 Python 环境运行脚本。任务书与 GuideNH 使用固定版本的 [Alu 导出器](https://github.com/aruru-project/alu_gtnh_aiplayer/blob/2abfae1a423f407f36cd9f73c0ede81a01e9a706/tools/make-packdata.py)。比较或发布已有导出时，传入已完成的导出目录。更新仅替换选中的数据集。

```text
python scripts/update_packdata.py fetch --instance "<instance>" --exporter "<checkout>/tools/make-packdata.py" --language zh_CN --out "<workspace>/books" --no-publish
python scripts/update_packdata.py compare --instance "<instance>" --books "<workspace>/books"
python scripts/update_packdata.py update --instance "<instance>" --books "<workspace>/books"
python scripts/update_packdata.py get --instance "<instance>"
python scripts/update_packdata.py check --instance "<instance>" --nei "<export>"
python scripts/update_packdata.py compare --instance "<instance>" --nei "<export>" --audit-jsonl "<workspace>/preview.jsonl"
python scripts/update_packdata.py update --instance "<instance>" --nei "<export>" --audit-jsonl "<workspace>/changes.jsonl"
python scripts/update_packdata.py check-inputs --instance "<instance>" --datasets nei quests guide
```

最后一条命令按需计算实例静态输入文件的哈希，与采集时的输入清单比较，记录新增、删除及修改。缺少采集清单的旧导出显示为未经核实。NEI 检查覆盖模组 JAR、脚本、指定的 GT 配置和 Prism 组件信息。服务端覆盖项及动态配方需要实时核对。例如，已记录的输入相同时，AE2 外观板处理器在不同启动中仍可能返回不同数量的展示配方。调整产线计划前，应先比对涉及的处理器和具体配方。常规查询只读取上次检查结果。

旧版 `fetch-nei` 采集方式需要已关闭的独立 Windows Prism 实例、目标整合包、支持 `javac --release 8` 的 JDK，以及含有 `alu.aiplayer.export.NeiExport` 的 Alu 游戏运行版 JAR。采集器的构建方法见[固定版本的上游导出说明](https://github.com/aruru-project/alu_gtnh_aiplayer/blob/2abfae1a423f407f36cd9f73c0ede81a01e9a706/docs/PACKDATA.md)。脚本启动指定实例，加载临时世界，采集已注册的配方处理器，并在退出后归档临时世界。每次采集使用新目录。若需先审核差异，再更新数据库，可运行以下命令。

```text
python scripts/update_packdata.py fetch-nei --instance "<instance>" --provider-jar "<alu-exporter.jar>" --out "<workspace>/nei-new" --no-publish
python scripts/update_packdata.py fetch-tooltips --instance "<instance>" --nei-base "<workspace>/nei-new" --tooltip-item "gregtech:gt.blockmachines@140" --out "<workspace>/nei-sampled" --no-publish
python scripts/update_packdata.py compare --instance "<instance>" --nei "<workspace>/nei-sampled" --audit-jsonl "<workspace>/samples-preview.jsonl"
python scripts/update_packdata.py update --instance "<instance>" --nei "<workspace>/nei-sampled"
```

`fetch-nei` 可在同一次启动中接收多个 `--tooltip-item` 参数。`fetch-tooltips` 在实例和安装输入仍相符的完整基线上补采。每次最多指定 32 个带元数据的物品注册名，默认采集客户端当前语言下的普通、Shift、Ctrl 三种视图，并列出无法读取的视图。原有的其他物品与视图会保留。导出中包含的结构、凿刻和方块数据一并纳入索引。若启动回执不明确，保留输出目录。待目标实例退出后，用 `finish-nei --instance <instance> --out <output> --no-publish` 核验并整理已完成的导出。若导出未完成，使用相同选择参数运行 `cleanup-nei`，清理该轮临时文件并恢复设置。

临时采集世界在窗口失焦时继续运行。如果窗口始终在后台，采集器可关闭一次初始的原版暂停菜单。将窗口切到前台后，后续暂停菜单由玩家控制。退出时采集器恢复失焦设置。采集中断后，待目标客户端退出，`cleanup-nei` 会恢复备份的游戏选项和窗口模式。

要导入独立的 [RecEx](https://github.com/GTNewHorizons/RecEx) 数据，安装适配器的 `recex` 可选依赖并指定已完成的 JSON 文件。

```text
python -m minecraft_codex_bridge.recex_packdata --instance "<instance>" --source "<export>/recipes.json" --mode compare
python -m minecraft_codex_bridge.recex_packdata --instance "<instance>" --source "<export>/recipes.json" --mode update
```

## 项目 NEI 数据库

在游戏目录外选择项目目录。使用适配器的 Python 环境，从源码或安装包解压目录运行以下命令。每台计算机首次使用时注册项目。采集前进入目标客户端的世界，等待 NEI 加载完成。

```text
python scripts/update_packdata.py project-init --project "<project>"
python scripts/update_packdata.py project-nei --project "<project>" --gtnh 2.9.2 --pack-zip "<official-prism.zip>" --instance "<instance>"
python scripts/update_packdata.py project-get --project "<project>" --gtnh 2.9.2
```

`project-init` 返回 `database/bridgenh.json` 中的项目编号。在紧凑模式下通过 `mcb_call` 指定该编号。项目离线检索无需绑定游戏客户端。物品名称精确匹配项优先显示，同名物品按注册名和元数据区分。读取长配方和审计记录时，在外层调用指定 `detail="full"`。

```json
{"tool":"mcb_packdata","args":{"projectId":"0123456789abcdef0123456789abcdef","gtnh":"2.9.2","action":"search","kind":"item","query":"铁板","limit":3}}
```

原版库位于 `database/GTNH/<version>/base`。同一检索入口接受 `addon="ID@version"`，对应同级的 `addons/<ID>/<version>` 独立库。省略扩展模组时仅查询原版。唯一版本可省略 `gtnh`，存在多个版本时先查 `status` 选择版本。指定的库缺失时不会回退到其他版本或已绑定实例。

`project-nei` 默认发布原版库。提供对应版本的 Prism 正式 ZIP。导入器比对模组和脚本哈希，允许 BridgeNH、与 IC2 内嵌库一致的依赖，以及缺少 CraftPresence、defaultserverlist 和 darkerer。采集记录包含原包哈希、客户端模组版本、语言及静态输入哈希。请使用原包配置，服务端覆盖项和运行时变更需另行核实。

命令启动采集时输出 `exportId`。默认后台模式分多个客户端刻执行。专用采集客户端可用 `--mode dedicated` 增加每刻预算。采集期间保持世界、策略及语言不变。若调用端停止等待，使用 `mcb_nei_export` 的 `action="status"` 和同一编号查询状态，使用 `cancel` 取消当前任务。完成后在原命令中附加 `--export-id <id>` 即可直接导入。单独启动的采集仅在导入时核实输入。

按需选取处理器时，调用 `mcb_nei_export`，指定 `action="start"`、新生成的 32 位小写十六进制 `exportId`、`expectedSessionId` 和最多 64 个精确的 `handlers` 键。客户端写入 `config/codexbridge/tmp/nei/<exportId>`。只有全量采集可替换项目库。每次发布均保存 SQLite 索引、变更摘要、NEI 原始记录与分类副本。校验通过后，查询通过 `current.json` 读取新版本。

新采集自动建立分组索引。已有项目可离线运行 `python scripts/update_packdata.py project-fold --project "<project>" --gtnh 2.9.2`，扩展库另加 `--addon TST@0.8.6`。首次转换保留旧快照与原始导出，切换到新索引。用 `status` 完整回执中的 `datasets.nei.neiFolding` 查看分组数、成员数与默认显示项数。

## 单扩展模组归属

使用独立采集客户端，保留原包、BridgeNH 和一个额外模组 JAR。若需记录 GT 注册来源，在启动前将 `config/GregTech/Client.cfg` 中的两项设置为 `B:NEIRecipeOwner=true` 和 `B:NEIRecipeOwnerStackTrace=true`。这两项在配方注册时生效，会增加内存占用和导出体积。缺失的调用栈保留为未知。

```text
python scripts/update_packdata.py project-nei --project "<project>" --instance "<instance>" --pack-zip "<official-prism.zip>" --gtnh 2.9.2 --addon TST@0.8.6 --mode dedicated
```

扩展选择器接受 Forge ID 或其中的大写字母缩写，后接版本号。导入器核对 `mcmod.info` 的唯一模组条目、已安装 JAR 和实际加载的模组清单。检索时沿用建库时的写法。扩展库包含装入该模组后可见的整包记录。一次采集即可建库，已有兼容原版库时会同时进行离线比对。指定 `--no-base` 可跳过比对。

```json
{"tool":"mcb_packdata","args":{"projectId":"0123456789abcdef0123456789abcdef","gtnh":"2.9.2","addon":"TST@0.8.6","action":"search","kind":"recipe","origin":"addon","limit":3}}
```

检索物品、处理器和配方时，`origin` 与 `delta` 可单独或组合使用。用 `get` 查看证据，用完整模式的 `status` 查看统计和原版快照编号。快照中的 `attribution.jsonl` 列出有归属线索或需要核查的差异记录，略过缺少归属线索且仅显示名变化的物品。配方原始行号从 1 开始。

| 字段 | 含义 |
| --- | --- |
| `origin=addon` | 物品注册命名空间、处理器实现类或 GT 注册栈中的类指向该模组。排除其他已安装模组包中同名的类。栈帧证明参与注册，也可能来自回调或配方复制。 |
| `origin=display` | GT 显示归属或处理器标注了该模组，未匹配到对应的注册栈帧或处理器实现类。 |
| `origin=related` | 机器、处理器、物品或模组语言文件中唯一匹配的名称键提供了关联线索，无法单独据此确定注册方。 |
| `origin=unknown` | 未发现扩展来源证据。通用处理器和共用注册名可能缺少实际贡献方信息。 |
| `delta` | `added` 为未匹配的记录，`changed` 为同一 ID 内容变化的物品或处理器，`renamed` 为仅显示名变化的物品，`matched` 为与原版匹配，`ambiguous` 为重复记录增加且无法区分具体副本，`unchecked` 为未比对。 |

配方比较保留重复次数，忽略归属诊断、熔炉轮换示例和已有流体注册键对应的显示名，保留流体用量和互选项。自动生成的替代项或展示变化也会产生差异。认定注册方前请核对原始记录及注册证据。
