# 只读招式导出器交接（2026-12-21）

状态：用户准备开新会话，root 要求暂停扩展。产品 exporter **尚未编写、未部署、没有实机原生 dump**。本文件保存已核对的结构和建议接口，不是已实现功能清单。没有 SSH、Reset、输入或修改游戏字段。

## 已完成的相关改动和测试

- `training-coach/tests/workflow_spec.lua`：legacy fixture 适配游戏持有的固定第 4 临时槽、独立 `Time=0` 与 `Work.game.stage_timer`、唯一槽覆盖旧锚点、loaded-pause 包装及后续稳定 tick。真实 Restore 不替换为假成功。
- 最新复跑：`cd training-coach && luajit tests/workflow_spec.lua`，17 passed。这里只证明离线契约，不证明 Deck 恢复／VFX 通过。
- 随后复跑全部 `tests/*_spec.lua`：24 个 Lua suite 全通过；没有修改其他团队成员模块来放宽验证。
- 文档：`docs/训练内容.md` 已改成 0.4 的距离 × 状态 × 应对现状，删除旧 0.3 泛化验收说法；`docs/实机验收-2026-12-21.md`、`docs/0.4-开发状态.md`、`docs/训练场原生临时槽设计-2026-12-21.md` 保留原生槽局部改善及仍未通过项。
- `docs/距离与状态数据审计-2026-12-21.md` 已补充固定源结构、许可边界与 Ingrid × Ken 最小校准方法。
- Root 已为 build／installer 增加 `native_moves` 私有排除与 `footwork.move_geometry.v1` schema 排除，避免本机未验证 dump 被带进通用包。此项 root 所有。

## 建议产品入口（尚未实现）

放置独立模块：`reframework/autorun/FootworkCoach/move_geometry_export.lua`，不能单独放 autorun 根目录，不让 runtime 自动 require，不注册 `re.on_frame`、SDK hook 或输入回调。

拟议调用：

```lua
local Export = require('FootworkCoach/move_geometry_export')
local job = Export.new{
    sdk = sdk,
    adapter = runtime.adapter,
    build_label = runtime.config.build_label,
    -- 必须由 fresh snapshot 与本机枚举核对，不要照抄旧角色常数。
    targets = {{side=1, character_id=observed_id, control_style=observed_style}},
    action_ids = nil, -- 可选，只读当前已加载 FAB 中明确指定的动作
    clock = os.time,
}
job:step(8) -- 一次至多处理8招；不自行常驻调度
-- 完成后纯Lua report；失败保留 readable errors/partial，不写成功文件。
local report = job:report()
Export.write(job, json.dump_file) -- 再查 context/identity，固定私有输出目录
```

如需同步调用，可额外 `Export.capture(options)`，但仍有总项数／深度／字节预算，不能给未限制的反射遍历。接口还可调整，请与 root 离线 compiler 协调。

建议输出 schema：`footwork.move_geometry.v1`；固定目录 `FootworkCoach/native_moves/`，文件名只由已校验 build／character／style／时间戳构成，禁止调用者任意路径。保留旧 dump，不自动覆盖本机证据。

report 至少包含 `complete/errors/warnings`、schema/exporter_version、build_label、采样时间、context mode、双方本机角色和控制方式、battle instance、资源地址身份、原始来源路径、动作计数、未读 key 类别及不支持的语义。
标记 `evidence_level='reference'`、`native_capture_observed=true`、`runtime_verified=false`、`counter_verified=false`；读取真实结构不是对策实测。

## 严格只读与 gate

1. 首次任何 gBattle 玩家／资源读取前，调用 adapter 的 fresh context，要求 `Core.allowed(context)`，未知网络或联机必须拒绝。
2. 每个 batch、写文件前再查 context 和目标玩家／资源／FAB 的身份。不得因先前在训练场就继续读取新联机局面。
3. build_label 不能空或 unverified；fresh snapshot 的角色／style 必须与请求一致，缺身份或字段时 fail readable report。
4. 只用现有静态字段、显式字段 descriptor `get_data` 和已核对集合读取 API。禁止 `set_field`、赋值原生字段、内存写、创建 managed objects、add_ref、Dispose、编辑招式或调用动画／VFX；文件写入仅 JSON 数据目录。
5. 不直接 require MMDK：其构造器会进入音效、VFX、动作编辑及 UI。只借鉴 MIT 的只读路径，若摘用代码保留实际 LICENSE。
6. 不用任意属性／方法全反射序列化。MMDK 的 `convert_to_json_tbl` 会枚举 properties 和方法，其整体不适合直接复用。显式字段 allowlist，集合长度受限，不支持字段写进 errors/unsupported；不要默默跳过并报告完整。

## 已核对的原生读取路径

MMDK 固定提交的 `MMDK.lua`：

```text
sdk.find_type_definition('gBattle')
  .get_field('Resource').get_data(nil).Data[side0]
    .FAB.StyleDict[style_index].ActionList
    .Rect.RectList
    .FAB.PlData
  .get_field('Player').get_data(nil)
    .mPlayerType[side0].mValue
    .mpLoadHitDataAddress[side0]
  .get_field('Command').get_data(nil)
    .get_mUserEngine()[side0].GetTrigger()
    .mpBCMResource[side0].pTrgGrp
    .mpBCMResource[side0].pCommand
```

旧代码的 common 在 `Resource.Data[6]`，**本机索引未核对，不得直接假定**。第一版可明确 common 未导出，不能让缺失公共 idle／跳跃的导出报告完整未来轨迹。

字典旧结构：`_entries` 的 `key/value`；过滤空／已删除项并核对有效 count，不把容量当有效长度。
序列旧结构：`_items` 或 `mItems`、`get_elements()`／`get_Count/get_Item`。必须尊重 List 逻辑 size，不能遍历 backing-array 全容量。
FAB keys 是 key-list 的数组，key 类型由具体实例 `get_type_definition():get_name()` 判断；`StyleDict` 不等同于用户 classic／modern 控制方式，要分别保存。

## 原始记录字段

动作：`ActionID`、`ActionFrame.{MainFrame,FollowFrame,MarginFrame}`、`Frame`、`Category`、`Inherit`、`Projectile.DataIndex`；原 `fab_style_id` 与控制方式并存。

每个 key：`type`、`source_index`、`start_frame/end_frame`、`fields_raw`。同时检测 `_StartFrame/_EndFrame` 和公开 `StartFrame/EndFrame`；原值全部保留。区间终点先标 `unknown`，不要自行加减一帧。

攻击 key：`CollisionType/Kind`、`BoxList`、`AttackDataListIndex`、`Condition`、`RootOffset`、`HitOffset`、`GuardBit`、`KindFlag`、`PlaceFG/SteerFG`、`_ValidStyle` 与 `_Rect*Id`。
受击 key：`HeadList/BodyList/LegList/ThrowList`、`RootOffset`、`TypeFlag`、`Immune`、`Condition`、`AtemiDataListIndex` 与 `_RectHurtId/_RectHurtThrowId`。
Push、Other、Gimmick 应保留原类型，不能全部归类普通打击。

Rect 按 `rect_list_id/rect_id` 索引，保存 `OffsetX/OffsetY/SizeX/SizeY`。
MMDK 旧版普通 hurt list 为 8；PsychoDrive 的 throw hurt 为 7。先保留本机引用与原表，连接规则须经过本机验证，不能统一写死成8。

数值编码建议：普通 number 原样保存；确认为 fixed 且有 `v` 原始字段的值保存 `{encoding='fixed16_raw',raw=v,scale=65536}`，不要无证据把任意 int 统一当 fixed。
运行时 player pos 使用 `v/6553600`；PsychoDrive Fixed 内部用 `v/65536`。这不是 FAT 射程的通用换算证明。
RootOffset、朝向、Place、pushbox、骨骼与条件依赖未核实时，局部矩形不得直接当世界坐标范围。

位移：`PlaceKey.{PosList,Axis,Ratio,OptionFlag}`，逐帧列表原始索引和值；`SteerKey/DriveSteerKey.{OperationType,ValueType,FixValue,FixTargetOffsetX,FixTargetOffsetY,TargetType,CalcValueFrame,MultiValueType,Param,_ShotCategory}`。
BonePlaceKey、BGPlaceKey、惯性继承与跳跃前序轨迹单列 `unsupported`，不补零位移假装支持。

取消：`TriggerKey.{TriggerGroup,ConditionFlag,_Condition,_State,_Input,_Other,_ValidStyle}` 原文、帧区间；组到 trigger index、trigger.action_id 与条件原文。`BranchKey.Action`、`ShotKey.ActionId` 是不同边类型。
MMDK 用 `pTrgGrp[id].Flag:BitArray()` 解析组，是否可无分配只读取得本机数组须 QA；不能调用编辑接口或无限重试。没有可读组时保留组号而不杜撰目的动作。
目的动作存在只算候选；条件未知、取消状态未知就不认证可取消。

Hit：按碰撞 key 引用的 `AttackDataListIndex` 导出 `Player.mpLoadHitDataAddress[side0]` 内真实条目，不需一口气遍历全 hit 表。字段结构须本机或只读公开 schema 核对；有限字段导出要记录未覆盖属性，不能报告完整无敌／护甲／判定模拟。

## 固定来源与本地审计文件

以下源码仅下载后阅读，没有执行：

- MMDK：`831564f1993926a9fff834108f24767748d40c06`，MIT，实际 LICENSE 已保存到本目录 `MMDK/LICENSE`；https://github.com/alphazolam/MMDK/tree/831564f1993926a9fff834108f24767748d40c06
- PsychoDrive：`9d9e3c40e1ee3bfeb35d9467f40ac36e3b30a169`，未找到明确许可；https://github.com/PsychoDrive-Dictator/psychodrive/tree/9d9e3c40e1ee3bfeb35d9467f40ac36e3b30a169
- sf6_sim：`71ac1bfddad7c12ef7f36a922f205c1e13bd765c`，未找到明确许可，2023早期，无 Ingrid；https://github.com/WistfulHopes/sf6_sim/tree/71ac1bfddad7c12ef7f36a922f205c1e13bd765c

仓库 tree／许可／提交元数据存在本目录各自 `.json`；已读的 `.lua/.cpp/.hpp/README` 在各子目录。PsychoDrive `ingrid55_moves.json` 约16MB，只用于核对结构，不可进发布包。其 42/43/50/51/53/55 后缀按类别向旧版本回退，不是 Steam build。

另外浏览到 GPL-3.0 `colefoster/sf6-remake` 的分帧几何、位移和取消提取路线，但尚未固定其提交或深入核对；不要表述成已研究通过或直接复制可用。`sf6boxes.com` 的 Ingrid／录入状态由 root 浏览，未得到本 agent 独立读取；不引用为完整数据库。

## 下一步最小本机 QA（需 root 协调，不能抢暂停实验）

1. 本地训练场暂停，只读当前实际 Ingrid／Ken 身份、FAB style 字典 count、一个轻拳 action 的 ActionID、key 类型、帧区间和 referenced rect。报告缺字段，不做 Reset／输入／保存游戏状态。
2. 比较同一个 key 的固定点／整数编码、RootOffset 与当前 Collision.Infos；确认 frame 区间端点、朝向以及 FAB 局部盒如何映射。先不作最大射程结论。
3. 存一份私有 JSON，在主机做 schema／范围／引用校验；测试缺字段、容量空洞、网络 gate 转变、玩家换角、build/style 不一致和字节预算，不允许失效 gate 后继续写成功文件。
4. 在可靠原生同点还原通过后，做 Ingrid 普通攻击 26项覆盖清单，先从地面12招对 Ken 站／蹲、双向开始。记录每项可达性与真实动作；Modern 不可达或需派生前置时分开处理。
5. 使用真实移动构造距离，粗扫全部变化区间再夹逼边界，至少保留重复命中／落空样本和精确上下文。几何预测 reference 与实机 observed 分开；限定条件重复通过后才生成 game_verified response，不能靠 native dump 自动升级。

产品 reader 未实现；离线 compiler／几何查询由 root 拟接入，topic_rules 维护 feasibility／adviser。不要重叠修改 UI/rules/restore/runtime。

## 2026-12-21 续接实测（优先于上文的建议）

已实现 move_geometry_export.lua，显式单侧调用。先独立创建 adapter（用当前 lesson_config），避免修改运行中 adapter 的时钟。当前只接受本地训练、可核对的 Steam build、FAB style 0、指定的一侧与闭区间内的现有动作。不要在 autorun 常驻。写入前确认私有目录存在。

```lua
local E=require('FootworkCoach/move_geometry_export')
local a=require('FootworkCoach/adapter').new(sdk,json.load_file('FootworkCoach/lesson_config.json'))
local j=E.new{adapter=a,sdk=sdk,build_label=a.config.build_label,
    side=1,character_id=32,control_style='modern',first=600,last=699}
-- 每次调用一步，错误时停止并查看 report，完成后只写一次
if j:step(4) then local path,err=E.write(j) end
```

Ken 参数 side=2,character_id=10,control_style='classic',first=0,last=99。complete 仅代表选定范围的有限字段采集完成。未解析的位置轨迹、HitOffset、公共动作、条件取消、伤害数据等不能作为已知。实机 Keys 用 get_Count，帧端点用 get_StartFrame/get_EndFrame，BoxList 为装箱 Int32，ThrowList 存在 -1，不能当索引。_ValidStyle 是数组。原始导出只留私有目录。

在仓库根目录核对 6 个连续实机样本：

```sh
d=../.work/distance-source-audit/native_moves
python3 tools/check_move_geometry.py "$d"/*5120.json "$d"/*5149.json "$d"/jab-*.json
```

5120 为 P1 英格丽德 35 动作、275 矩形，5149 为 P2 Ken 24 动作、249 矩形。5087 首次写后路径检测失败，勿当独立样本。jab 文件名只是采集代号，U 键输入 mask 16，Modern 站弱动作 612。每次 56 连续帧，按实机每帧位置投影，表 0 和表 8、局部 (Offset+RootOffset)/100、半尺寸 Size/100、攻击帧 [4,7) 均符合这批样本。命中后不再拿对方受创框当站立框。此工具仅对照已经观察到的坐标和框，不预测位移。距离 1.233095 起始动作 11/1 减血 300，1.573795 为 11/2 落空。5 次未减血与 1 次减血的起点不等价，未做边界重复，禁止外推或生成 response。下一步固定同一起始状态并补蹲姿、反向和时间对照。
