# SF6 离线教练 Mod：新 Session 交接

> 本轮执行记录与原件位置见 [实机补采清单](NEXT_SESSION_20261222.md)。下方既往运行状态只用于追溯。

## 2026-12-22　第四轮实战普通技与原生读回

- Deck 开发包 v6 对应策略 717251f。30 名已购角色开放两种操作的普通技候选，新增角色的现代键位取招式资料，隆另有 36 条训练验证。其余现代角色仍需逐项补测。英格丽德专用策略保留。休闲赛、排位赛禁用，对战不回档。
- 经典隆和现代隆通过面板启动，另一次现代隆从首活动帧用 QA 直接启用。三场均为 1P 对离线 8 级肯，18,251 个决策与显示缓冲重算一致。注意绝对与相对输入的区别，以及连续决策段之间延迟变化。证据、复跑和已知限制见第四轮核对。排位下载另开会话。

## 2026-12-22　第三轮实战诊断与排位增量

- Deck 仍为 v5。8da775b 仅离线重放实战决策，对肯前走对蹲下的 48 帧未同时满足双方动作阶段，单独放宽距离无效。优先复现 R1 2505，保留 R1 1540 等待读回作反例。经典 30 人的 540 个基础键映射仅核实指定槽位及朝向，不代表已开放全角色自动攻击。
- c132061 支持简体中文公开对局原始链接。已验证两份新增排位报告，轨迹库为 438 盘、626 个角色名额，英格丽德 21 盘。目录遇 403 已停止新请求。旧 discovery 快照不能直接用作续跑队列，先检查 qa/session-20261222-d3/directory-status.json，重核公开来源可用性和配额。详见 NEXT_SESSION_20261222.md 顶部。

## 2026-12-22　第二轮实战回读与角色覆盖

- 当前开发包 v5 对应 e421067。实战按当帧位置和动作选一条指令，移动判断可用已发出的方向，无需再等两帧。Deck 离线 CPU 8 对肯三回合，7,295 次决策重算一致，7,289 次可比原生回读全符。69 次起手、3 次拆投、1 次反击到达时已被投。首回合中途开启，不计全自动胜率。
- 新增 87 份训练原件。已标定的移动响应在本局未触发，优先补前走对蹲下与防守转投。己方仅英格丽德有自动攻击映射。30 角色对手覆盖和排位计数见外盘 qa/session-20261222-d2/角色覆盖与下载进度.csv。开源同步未见变化，现有可下载队列已清，SFStats 仍返回 403。详见 NEXT_SESSION_20261222.md 顶部。

## 2026-12-22　实战单响应与离线人机回读

- 最新开发包 0.4.0-dev.2 对应 6a574d3。实战按状态发一条指令，读取同帧位置数据。教学仍可多选。继续按用户指定优先优化分析、指令、原生读回与实际动作链路，暂不按胜率评价。
- v4 通过手柄面板启动，离线 8 级肯实测 1,479 次决策，+3 全部吻合。两次补丁前后实战片段均有拆投证据。v4 拆投后连续走 12 帧进入 663，系统键盘 D 同次接管，后 121 帧无自动操作。此次主动中止，独立于整场基线。仅安装包内 45 个 Lua 已部署到 Deck，保留本机数据，尚非正式发布。
- 247 份训练变体单独归档。8 个动作的 856 个异常点已逐项双向双槽核对。优先补齐真实双方移动组合的可用方案。肯 57 条在上述实战片段均无动作状态配对，拆投使用独立训练规则。最终包与逐项证据、D6 形态、D7 前置、排位 403 和余项见 NEXT_SESSION_20261222.md 顶部。

## 2026-12-22　实战入口与补采

- d71e338 已将实战入口与训练暂停、回档权限分离。按用户最新确认，只有排位赛与休闲赛禁用，其他可操作对战包括自定义房间和对战中心允许实战提示与自动操作。测试仅在训练场和离线 8 级人机进行，未实测联网。仅在训练场与录像允许回档。
- 外盘版本 26450656。qa/session-20261222-d1 下存补采变体与闭合回执，不覆盖旧配方。0b95511 复核逐次接触，9414b08 按原件分流动作和矩形，bc163b3 与 ee57621 核查排位增量和逐盘时钟。站点连续三次返回 403，暂停该来源后续请求。
- 现代和经典的攻击键在游戏入口与角色字段间需要转换。两组各 1,000 帧，现代实测延迟 3 帧、经典 2 帧，经典上方向缺乏证据。不得直接将此延迟当成对战模式的固定参数。开发状态，尚未通过正式验收。

## 2026-12-22 15:16　30 角色双测已收尾，正式版仍未验收

- 本节更新下方旧运行状态。Deck 采集、回传和排位下载均已结束，无后台队列在跑。不重启长闲置专项。已移除临时采集脚本，恢复现代英格丽德对经典肯、陪练站立随机格挡。已复核游戏帧推进、教练关闭、暂停释放、自动输入关闭。采集期临时防休眠已结束。
- 外盘 26450656 的 derived/collection-queue.json 中 1,427 组各测两次，1,314 组通过，113 组待复核触发条件，其中英格丽德 21 组。下一步先查命中派生与形态前置条件。仍有 8,647 条定义未观测到原生动作 ID，另有 56 条仅另一侧观测、369 条通用定义待归属。动作索引 6,354 份采集、2,497,898 次观测，战斗索引 6,196 场、10,339 条逐次接触。
- ranked/coverage.json 本轮新增请求 116 个不同 ID，重复下载 0，45 份完整、46 份部分、18 份 HTTP 503、7 份报告尚未就绪。当前可选候选已用完。累计 2,823 个唯一报告索引，474 盘符合配额前条件，按各角色榜单快照前 50 人每人至多 10 盘分配后，436 盘唯一录像计入 624 个角色名额。英格丽德 7 人 19 盘。榜单证据不等于比赛当时排名。
- 0.4.0-dev.2 开发包 17,650,421 字节，SHA256 499fadf324c7b71a52294e0b45aafc2a5c9c8f4e90b4d56b6d1da9d5ddf37c0e。构建检查 1,020 项通过。Deck 的 49 个运行文件有 48 个逐字节相同，knowledge_pack.json 差异为 5 个时间字段。未重装。仍需补齐动作矩形、双侧一致性、反击与接管、8 级 CPU 完整对局及正式包实机验收。


## 2026-12-22 14:51　长时间闲置不列为专项采集

- 用户明确长时间闲置的动作不必专项测试。已取消待机专测队列，保留艾莲娜既有证据。两段各约 30 秒是采样长度，不能据此设置精确触发时刻。正常对战动作、实时矩形和实测起点校验维持不变。


## 2026-12-22 14:46　按角色并发的排位配额与艾莲娜待机复测

- 已确认口径覆盖下文旧的每角 100 盘目标。已购角色分别核实世界角色榜前 50 名，每位选手最多 10 盘完整排位，最多 500 盘。对手不限，公开资料不足按实有量，不挪用其他选手名额。榜单快照不能推断比赛当时名次。两侧分别符合条件可共用原件，镜像按增广路径只分配一次。逐帧记录仍须全程连续。目录和候选不能计作合格。启动方式见 docs/排位样本库.md。保留回执，不重启旧混合批次。
- 14:26 实库基线有 2,732 份有效报告，437 盘通过排位、账号与完整源轨迹核验，限额后 400 盘、579 条角色引用，英格丽德 18 盘 6 人。2,731 份旧网页冷解析 361 秒。跨次解析缓存 5,236,673 字节，两次加载 0.16 秒、4.10 秒，独立核验全部原件 165 秒。并行读写影响用时。原件路径与 SHA 仍要验证。测时脚本误持读事务导致旧批导入中断，已换成内存元数据快照，23 份回执全部本地恢复，14 份逐帧完整。生产计划使用同样的短读快照。406 项 Python 测试通过。独立复核结果及配额说明见排位文档。
- 在真实 Deck 的现代英格丽德 1P 对经典艾莲娜 2P 两次各采 1,790 个连续原生帧，双方绝对与相对输入全 0、无回放、无攻击框。2P FOOTWORK 动作 3 的 X 固定 1.5，动作 2 实测 1.123958588 到 1.871867676，面向左的受击框前沿随身体等量移动，X 偏移 −0.4。两次共同的动作帧 0 到 909 每帧 X 和所有受击框完全一致，形状相对身体不变。动作 2 的完整 1,132 帧仅首轮覆盖。按动作帧记录偏移，不能在已含实际位置的帧上二次叠加。证据在外置卷 26450656/qa/idle/elena-idle.json、同目录压缩原件及 probe 回执。未验证换侧、现代艾莲娜、实际接触或其他角色，不能推断此前有人触碰设备。
- 新排位日志 /tmp/quota03.log、/tmp/pages21.log、/tmp/profiles4.log。实机在 29 号角色待机位移时因起点保护中止，复测后已等待精确中立再续跑。当前 /tmp/streamsp3.log、/tmp/pump4.log、/tmp/side-latest.log、/tmp/queue4.log。任务仍在运行，禁止重复派发实机输入。14:45 特殊技双测通过 1,196/1,427。结束后按下文恢复陪练设置、移除 QA、核验暂停及自动输入和防休眠状态。仍未达到正式发布。


## 2026-12-22 14:07 采集吞吐与榜单

- 已购 30 个角色的 SFStats 世界 Master 榜首页已校验并写入 600 条快照名次。命令和限制见 docs/排位样本库.md。后续页若为 stored 只作候选，不合并成世界榜。当前 ranked/leaderboard-summary.json 为阶段性报告，全部页面落盘后重跑。第 12 批结束合格 352 盘。第 13 至 17 批合并采集期间的第一次刷新有 435 盘、672 条角色引用、英格丽德 21 盘 6 人，早于新榜单入库。不能把此次增长归功于新榜单。
- 第 12 批首轮 439 次请求耗时 25.2 分钟，之后间隔 265 秒才发出 1 次同组请求，再过 281 秒完成汇总。已启用 --gzip 和 --preparse，合并 2,109 个公开链接，按 ID 去重。2,409 份来源的隔离快照首次解析 230.36 秒，重验复用 59.88 秒，两次 17 个候选及顺序相同。原件仍核验 SHA。阶段耗时见 ranked/collection-timing.json、ranked/transfer-13-17.jsonl，合并回执完成后看 ranked/public-batches-13-17.json，只统计一次。刷新锁会阻塞入库，下载可继续。
- Deck 在特瑞切换时菜单未打开，保护检查中断。重新确认实机在训练场后已验证最后 5 份回执，从 26 号角色续跑。避免另派第二份输入。当前进程日志在 /tmp/streamsp2.log、/tmp/pump3.log、/tmp/side3.log、/tmp/queue3.log 与 /tmp/public13.log。14:06 特殊技双测通过 1008/1427，训练场与排位仍在运行。恢复及清理遵循下文。364 项 Python 测试通过。正式验收仍未完成。


## 2026-12-22 分流采集与特殊框复核

- 13:12 时仍在采集。先看最新 derived/collection-queue.json、derived/motion-index.json 和 ranked/progress.json。训练场、原件回传、离线整理和公开排位下载可并行。重启前先查 streamsp、pump-sp、batches-next、profilelinks 等进程，避免向已运行的 Deck 派第二份指令。实机仅限获准的离线训练场，结束复原见下文。
- 采集资料处理顺序、增量导入、清理与恢复见 docs/排位样本库.md。已建立明确的 P1/P2 证据复用和待核清单，禁止仅按相同动作编号复制形态。发布中有 .special-import-pending.json 时保留原件重跑，完成后再刷新侧别和队列。
- 碰撞分层修正已应用。卢克 977 与玛丽莎 14 个动作先前共 780 项差异，修正普通受击投影后同一批原件重算差异为零。638 组任务、940581 条距离窗口已按新模型重建。首次 atemi-audit 核对 198 份原件、17199 条特殊框样本，原生条件未知 30 条。尚未验证接触触发。几何索引已更新为 geometry-8ca40c7b565ecb66.sqlite3。
- 排位清单按实际双方和角色匹配原件，明确非排位才排除。第十批结束及补排名后首次刷新有 318 盘、502 条角色引用，英格丽德 13 盘 6 人。未到每角 300 盘，未完成原生时钟映射或 CPU8 验收。327 项 Python 测试通过。


## 正式版验收清单（2026-12-22 续）

目标是已购 30 位角色含镜像的离线训练教练正式版。未购买角色暂缓。原始证据仅在移动硬盘，开发包不带完整资料库。训练及已确认的原生回放按既有权限运行，普通对战和联网对战禁用教练与自动输入。

- [ ] 角色动作、逐帧攻受框和变体有可追溯来源、实机验证、适用条件与差异记录。命令表和矩形投影不单独作为实测。
- [ ] 英格丽德对全部已购角色的打防、打肉、抢招、打康、确反康、相杀及后续、投拆、起身、取消、资源和距离边界可复核。按逐次接触核对双方状态。
- [ ] 高分排位真实决策、完整 8 级 CPU 对局独立验证。训练场片段与汇总统计不替代对局。
- [ ] 1P 与 2P、左右位置、经典与现代指令、方向按键图示、原生回放接管、恢复和输入交接通过真实入口测试。
- [ ] 最新正式包构建、安装、完整 Deck 验收、清理及文档同步。无变更安全边界或持久化结构的授权需求时直接推进。

当前执行顺序为模拟帧采集、英格丽德双操作对照、按角色补全和逐次接触核验。开发阶段还需核对参考指令缺失与条件派生，不能把 1,306 个地面指令计划当作已发动招式。更早的进度仅代表当时状态。

## 2026-12-22 并发采集与离线复核

- 原始来源与派生清单均在外置卷。按 docs/排位样本库.md 的 ranked_listings、ranked_pipeline 和 collection_queue 流程操作，先复用证据，再对未采项目排队。只有本地训练场执行串行，传输、离线验真、排位采集无需等 Deck。训练 QA 连续运行时禁止另一个脚本并行写入该训练场。
- 11:57 快照为 119 盘、190 条角色引用，英格丽德 11 盘。第八批写锁冲突后已离线恢复，额外请求 0。公开目录 30 个已购角色加两页总览，去重 819 个编号，其中 716 个新链接入队。目录、下载成功与合格盘数分开。持续更新见 ranked/progress.json，资格要求和回合外缺口处理沿用下节。
- 现代与经典普通技已核对 10 组完整动作计时与角色矩形，现代侧含 424 份有效观察。站重脚对应 H 36 帧，蹲重脚对应 3+H 37 帧。地面特殊按法 63 组对应 21 个起手编号，另有 1 个冲突。重复按法成立但矩形有变体时，单独保留每个来源的哈希，禁止标为矩形一致。英格丽德对站立肯分别在间距约 1.2963、0.7793 双次读到 670→671（700+800）、674→675（800+800），不代表连续命中保证或最远距离。
- 11:55 归档 4,252 份采集、1,345,364 条逐帧观察、4,094 条战斗、4,741 次接触。该批归档 752 份特殊试验，331 组双测候选一致，尚有 9,761 个 2P 口径定义无实测帧。derived/collection-queue.json 单列待整理、待采、条件异常和已完成，另列原生缺口、排位待核及资格。未完成项目按最新清单刷新。
- 实验期间 Deck 接电、离线训练，临时防休眠单元 sf6-coach-awake-next 随采集心跳运行。若重启会话先查活动进程、游戏界面和设备状态。结束采集后应复原陪练设置并卸载临时 QA、清理重复原件和临时截图，再确认无自动输入和暂停。早期结束检查不能当作当前状态。

## 2026-12-22 排位样本与双操作实测

- 每位已购角色首批 300 盘，至少 15 位不同选手，单人优先控制在 10% 以内。角色世界前 50，不限制对手。需可复核的真实排位及双方逐帧来源。过期榜单只作线索，榜单时点与比赛日期单独记录。当前保留全程连续门槛，回合外断缝也归部分报告。未验证原生对齐、游戏版本或可执行反击。
- 统一档案见 docs/排位样本库.md。重复 ID 只存一份双人源轨迹。第五批清点 75 盘，30 位角色有合格引用，126 条角色引用，英格丽德 10 盘 5 人。首批 28 链接正反两次合并为 28 个编号，20 份直接复用、6 份保留部分、2 份失败缓存，无再次请求和写原件。每次增量以后复跑 ranked_tracks 并看移动硬盘 ranked/progress.json，实时数优先。
- 排位按法索引见 ranked/controls.sqlite3。第五批 17,896 条已购角色事件含对手背景，6,321 条双模式候选（含 2,942 条 FAT 参考补缺），8,418 条共享状态，849 条经典专用候选，2,308 条待核。只统计合格侧时使用 qualified=1。不得直接转作自动执行。
- 实机归档至古烈累计 4,062 份采集、1,258,342 条观察。特殊指令 562 份，其中 245 组双次候选一致。无实测动作帧的定义余 9,838，按 derived/hurt-audit.json 更新。
- 经典与现代共用动作观察，源按键、强度、派生条件、简易输入、资源和伤害分别保留。运行 python3 -m tools.control_evidence ../coach-evidence/26450656。首次 51 组地面按法对应 17 个起手编号，另有 1 项明确冲突。986 在该设置实测为经典 214+MP，214+MP+HP 实测 1003。动作 1218→1219 对肯同为 144 帧 SUPER，现代 214214+M 掉血 1600，4+SP+H 掉血 1280。旧动作编号延续到 FOOTWORK，不能据此推算硬直或取消窗口。
- 经典英格丽德 49 组双测，41 组目标一致、7 组待暗形态复核，1 组无候选编号。现代新增 79 组双测，69 组读到候选且一致。其余 9 组派生需要命中条件，670 对站立肯可先测距离 1.3，674 可先测 0.8，655 先测空对空。长按 SP 24 帧为 904→901，不能填为 905。1287 仍须延长尾段覆盖 CATCH 结束。
- 以上均为离线研究进度，未完成正式版或 CPU 8 完整对局。实机子任务运行时须核对当前训练场、暂停、自动输入与防休眠状态，历史结束截图不代表实时状态。

最后更新：2026-12-21，Asia/Taipei；已收齐本轮三个代理最终回报，并补充 Git 初始化结果。用户主动要求整理现状以开启新 session、切换模型；这是暂停交接，不是完整交付。请先读本文件，再检查 live 文件与 Deck 状态；不要重新从零设计，也不要把尚未通过的项目写成已完成。

## Git 初始化补充

用户交接后要求为 Mod 初始化 Git。独立仓库位于 `/Users/admin/projects/hank/sf6-download/training-coach`，分支 `main`。当前源码、测试、离线参考数据及三份交接记录纳入版本管理；dist、缓存、本机配置、运行日志、native_moves 与临时 QA 被忽略。只建立本地仓库，没有配置远端或推送。

初始提交：`3949ad8` — `初始化 SF6 离线教练模组`，共173个文件。初始化完成时工作区干净；这次提交仅保存当前开发基线，不表示完整成品或最新 Deck 验收通过。后续以 `git status`、`git log` 的实际输出为准。

仓库内维护入口：`docs/handoff/SESSION_HANDOFF.md`；专项交接：`docs/handoff/RESTORE_HANDOFF_20261221.md`、`docs/handoff/EXPORTER_HANDOFF.md`。父工作区 `SESSION_HANDOFF.md` 已同步本次内容。后续优先维护仓库内版本；原 `.work` 下证据仍在父工作区，未删除，也未被一并提交。

## 工作目录、权限与协作偏好

- 工作目录：`/Users/admin/projects/hank/sf6-download`；产品与独立 Git 仓库在 `training-coach/`，分支 `main`。父目录自身没有 Git。用户交接后要求初始化 Git，现已纳管当前源码；后续先查 git status/log。
- 用户已授权继续开发、并行开发、SSH Steam Deck 安装/测试和验收，无需重复请求这类许可。最新要求是先交接。
- 本地文件交付：默认给绝对路径，每个路径单独放纯文本代码块；不要生成会打开预览的链接，除非用户要求。
- 提交说明默认一行简洁标题；验证与过程记录写文档，不放多行提交说明。
- 开发应持续推进到实用成品，不要只给计划或每做一点就停止。不要把 mock 通过、资料覆盖或一次命中称为全对策已验证。
- 本轮已有子代理：coach_demo（原生保存/复原/演示）、topic_rules（距离状态规则）、lesson_profiles（资料、文档、原生只读导出研究）。交接时已通知停止扩展。新 session 不要依赖旧代理仍活着，应依据磁盘文件接续。

## 用户最终产品目标

1. SF6 游戏内离线教练，无 LLM；最初六场录像已删除，Mod 不依赖它们。先以英格丽德对全角色的对策为交付目标，继续增强通用性。
2. 只在确认的本地训练场、游戏原生回放/接管生效；线上对战、普通对战及未知场景必须禁用提示/自动输入。当前有严格 context gate，不能为了测试绕开。
3. 主交互只选“教练 / 练习”，再多选十种训练主题；自动代入英格丽德（镜像默认 1P），可指定 1P/2P。
4. 普通 Xbox 手柄，优先原生 Func+方向键；不能验证 Func 就 View+方向键。View+↑开关面板，View+↓停止。A执行/切换，B收起。执行开始操作后控制面板自动收起。
5. 左侧血条下独立透明无背景选项窗，控制面板收起时仍保留；文字已经调到 CJK 26px。
6. 一个暂停点有多个方案时全部显示，不先选菜单，按实际输入自动匹配；有共同起手的路线保留歧义直到后续区分。
7. 练习时任意新战斗输入恢复，第一拍仍生效（包括 236 的最初 Down）。已按住、放开、管理快捷键和暂停蓄力不算新输入。
8. 一整段连段/互动结束后才出下一题；漏接可提示但不暂停。未知动作/物件/后续不能凭任意超时强行切段。
9. 教练模式在同一暂停点逐项演示，再复原给玩家练。用户同意复原必要，要求优先游戏原生“记录状态/复原状态”；手动设置点是备用，不能退回默认繁琐准备流程。
10. 不改动画/特效/角色招式。只读状态、原生暂停、原生存档和训练输入接口；此前金球消失必须复查，不能靠改 VFX flags 掩盖。
11. 后台每次游戏启动尝试更新公共资料；成功原子载入、失败用内置离线数据。同步脚本可指定 since/until 并保存本次和之前下载时间。已实现，发布安装服务默认开启。

## 用户最新反馈：核心缺口是距离 × 对方状态 × 选项

用户看到隔得很远的轻脚演示，明确要求“在什么距离，对面什么状态，能有什么选择”。

已查明两层问题：
- 临时 QA cue 原来直接调用 normal_options(me, 8)，只为验证输入和复原，完全不检查距离。已把 QA 标题改成“接口测试：不按距离推荐”，不能把它当正常教练或距离验收。
- 正常 adviser 原来也只按 startup≤动画余量、dash≤6F 筛普通技，射程和状态条件未接入；source options 虽标 conditional 仍可演示。当前正在改真正的逻辑，不是只改 QA 文案。

当前设计/代码：
- `lesson_feasibility.lua` 新增逐方案适用性；本机 response 契约绑定版本、双方角色、控制方式、起始动作/状态、敌方动作/阶段/帧区间、双方高度、移动趋势、朝向、资源、物件数、距离区间，以及输入+移动+发生时间预算。
- `point.options` 只放本点可用的响应或观察/防守；其他来源分支移到 `point.knowledge_options`，清 plan、不参与匹配/演示。未测不会补成零耗时/无限射程。
- `option.feasibility` 包括 status/summary/reason、距离区间、input/travel/startup、needed/window/slack、profile_id。中立双方可动不称保证确反；所有结果仍保留 counter_verified=false。
- 首次发现机会到真正原生暂停有几帧延迟，必须在实际暂停点再次 revalidate，重新计算距离/窗口；过期就撤题继续观察。root 已接入 runtime 与 lesson.refresh_paused，不能继续用暂停前旧方案。
- UI 已加当前间距（游戏单位，根坐标水平差，不是判定框间隙）、敌我状态、对手招式/阶段、动画余量、逐方案简要条件；排除方案只在面板说明原因。
- 首响应动作限制到本机测试的 exact own_action_id，加实际接触条件；来源别名/Modern 变体不能混认。复合来源后续不因首招成立自动通过。
- 没有可执行 options、只有知识说明的题允许看知识并直接开始自己练，不假演示或假动作匹配。
- 尚无真实 response 数据库。仅建严格门控并不会自动补出可用对策；下一步必须补本机几何/时序采集与实测，不能把“全隐藏只剩停步”说成解决用户需求。

相关说明：
- `training-coach/docs/距离与状态推荐-2026-12-21.md`
- `training-coach/docs/距离与状态数据审计-2026-12-21.md`
- `training-coach/docs/训练内容.md` 已从旧 0.3 文案改成 0.4 现状。

## 已完成且有实机证据

### 性能

旧 Mod 观察中约 34–36 FPS，shutdown 后约60。已去除每帧额外全量读取/重日志等，优化后 Mod 观察 59–60 FPS，移动/跳/攻击采样均60。用户说如果只是验收工具导致的卡顿不必过度优化；重点是只运行 Mod 不掉帧。

证据 `.work/steamdeck-v04/`：
- `perf-baseline.json`、`perf-suspended.json`
- `perf-optimized-2.json`（10次约59.9平均）
- `perf-moving.json`（9次60）
- 最新原生六演示有临时 native trace 时56–60，关 trace 轻 QA 58–60；不是新距离版最终无 QA 性能验收。

### 输入 / UI

View↑、View↓、A开始自动收起、管理 A 不漏入战斗已实测。暂停后40ms Down 原样交接、236输入 2→10→24 到预期动作已实测。第一版新 UI 26px、透明窗独立已实机观察。

证据：`perf-panel-open/start.json`、`perf-first-down-3.json`、`perf-first-236.json`、`perf-demo-human.json`。最新距离/状态 UI 是本地实现和单测，尚未整体部署验收。

### 原生第4临时槽 / 多方案演示 / 发波回归

旧私有快照路径疑似 Time 使用、直接低层 load 及 Dispose 生命周期共同有问题；不能断言单一根因。

重要历史：曾修 training LocalSnapShot.Time 后6轮+一次发波正常，随后 stop/forget/Reset 又复现缺球；已撤回“Time 已彻底修好”的错误结论。旧样本是反证，不可重新引用为通过。

新路径：
- `LocalStorages` 从3扩4，固定索引3给教练；原3槽对象/内容保留，不扩菜单、不处理其他 Mod 冲突（用户说不用管）。
- 原生数组持有快照，native_owned 的槽绝不由 Mod Dispose。保存保持原生 Time=0，另用 Work.game.stage_timer 核对保存帧。
- 自动 capture 调原生 noarg SaveSnapShot；短借 Save SlotID=3 后归还。
- 原生 loaded-pause：`FuncData.SnapShotLoad(true,true,false,nil)`，接完整 `OtherSetting.LoadSnapShot()`；核对 NextStorage 是slot3后同步归还 Load SlotID。
- 等 IsSnapShotLoad/IsSnapShotLoadNext busy 完成，并且仍 exact target，调用原生 `SetPause(true,false,0,false,false)`→`SetPause(false,false,0,false,false)`，再 owned PauseManager kind8 rearm。下一tick仍精确同点才 verified。
- 单独 requestPause(true,8) 或 Load 返回立即 false→true 都不足以维持原生暂停；不可恢复这些失败写法。
- IsSnapShotLoadedPause 字段在已正常释放后仍可能 true，不能把它当全局“当前已暂停”判据。
- 不写 GameData/VFX/动画 flags；所有操作走原生公共流程。

新路径实机通过：连续6方案→6次 verified→completed/prompt，最终 source34436 精确回同一点；第一拍人工 RB 发波正常；stop+ResetScripts 后再 RB 发波仍正常。原3槽帧0,0,2331及selectors Save2/Load2/Menu0/0保留，slot3=34436。2331是本轮干净重开后原本空的用户槽2，由 QA 保存的基线，没有覆盖已有用户存档。

证据：
- `native-loadedpause-flags-ab.json`
- `native-loadedpause-owned-handoff.json`
- `native-pool-complete-handoff-run.json`
- `native-pool-complete-human-shot.png`（第33F金球可见）
- `native-pool-complete-after-reset-shot.png`（第36F金球可见，HUD消失，人工游戏正常）
- 原始错误/失败对照：`native-pool-demo-run.json`、`native-pool-demo-rearmed.json`、`production-projectile-flight.png`、`production-stopped-projectile.png`。

未完成重要边界：LoadNext仍busy的极窄窗口取消/Reset。立即 SetPause toggle 会被后处理再次暂停；另一个纯native A/B证明同slot3再发无暂停 `SnapShotLoad(true,false,false,nil)`+完整Load后自然走帧/loadedpause=false，但此取消路径尚未集成产品。真实 on_script_reset 发生相位是否可能碰 busy 尚未实测；不要把此项写通过，也不要直接引入复杂持久lease。

原生参考：LL5271/SF6Mods more_save_states（见文档链接）扩原生数组让游戏持有快照，没有显式 Dispose；这是实现参考而非我们版本兼容证明。

## 未完成 / 不能宣称的事情

- 英格丽德对全角色“全对策”远未完成。当前全角色来源资料≠可验证对策库。
- 原生回放观看/1P或2P接管/任意接管点完整复原、VFX与输入历史仍须独立验收；训练场通过不能直接泛化到回放。
- 真实距离与时序响应 profile 目前0；测试 fixture 明示 TEST_FIXTURE_ONLY，绝不能安装为实机数据。
- 中立/步行进入已测距离 cell 的 spacing 触发已实现并通过合成单测，但真实 response=0，尚无实机入区推荐验收；大规模重叠 cell、can_offer 关闭期间去抖边界仍待覆盖。
- 部分 Modern 招式目录如601/612、623/624/635上下文歧义未完全解决，不能强行等同。
- 新本地代码整体 build/打包/Deck全量安装尚未做。旧 dist zip、validation报告已过时。

## 数据实际覆盖与下一条补数路线

FAT 固定快照32角色、2572招式/状态/变体；命令目录31角色、3079动作，缺Arjun。可靠counter pairs=0。
FAT range：1109数值、959文本/条件、504缺失；Ingrid73行中30数值、27文本、16缺失。不能把range直接当 native_x 或对所有姿态的最大射程。
原始来源已保留下载/上次下载时间、revision/SHA，sync_data支持时间参数；仍离线运行、不接模型。

当前碰撞盒读取只说明本帧 strike/hurt 的矩形间距/重叠；未来未出招射程、未来受击盒、轨迹、无敌/护甲和取消不由当前框推导。

已找到更实用的只读导出路线：
- MMDK：`https://github.com/alphazolam/MMDK`，固定831564f1993926a9fff834108f24767748d40c06，MIT，最后push2024-12-06。只参考 getter/字段结构，不安装moveset编辑、动作hook或写游戏字段。
- PsychoDrive：`https://github.com/PsychoDrive-Dictator/psychodrive`，固定9d9e3c40e1ee3bfeb35d9467f40ac36e3b30a169，2026-12-19，有Ingrid42..55 moves/hit/rects/triggers/charinfo。未声明许可，不直接捆其代码/dump；可参考结构和交叉验证。
- `https://github.com/WistfulHopes/sf6_sim` 旧2023版本，不是当前Ingrid数据库。
- `https://sf6boxes.com/` 有Ingrid但称仍在录入，不是全覆盖认证。

只读 exporter 尚未实现到产品目录。研究已保存到 `.work/distance-source-audit/EXPORTER_HANDOFF.md`，下一session先读它。
最新建议接口（未实现，可调整）：显式 require `move_geometry_export.lua`，`Export.new(options)` 创建分批只读 job，`job:step(8)`、`job:report()`，可另提供同步 capture；schema `footwork.move_geometry.v1`。write 只在完整、context/identity仍一致时写私有 `FootworkCoach/native_moves/`，保留旧证据；不autoload、不注册常驻hooks、绝不改角色/动画。具体字段、预算与校准方法以 exporter handoff 为准。

已核对字段：
- rect OffsetX/OffsetY/SizeX/SizeY；碰撞key _StartFrame/_EndFrame、RootOffset{X,Y}、CollisionType/Condition/BoxList/AttackDataListIndex。
- Damage Head/Body/Leg/ThrowList 的rect list不能硬猜统一（旧MMDK hurt=8、PsychoDrive throw=7），保留_RectHurtId/_RectHurtThrowId等原始引用。
- PlaceKey.PosList逐帧源位移+Axis/Ratio/OptionFlag；SteerKey OperationType/ValueType/FixValue/FixTargetOffsetX/Y/TargetType/Param。
- BonePlace/BGPlace暂unsupported。fixed值保留encoding=fixed16_raw/raw/scale65536，普通int不假装fixed。
- runtime pos /6553600 不能直接证明FAB局部矩形或FAT同尺度；Start/End是否半开区间需实际观察确认。

最小实测管线应先做“英格丽德全部普攻 × Ken 当前站/蹲/收招状态”，核对native坐标、逐帧框/移动、动作映射、首可动帧、正反例，再扩全角色。
本机 response 最低证据：同点起始binding和连续位置/状态/输入；敌最早可动帧用不出招对照测（不能用被命中打断后的动画推算）；距离区间两端与内部、最晚可行帧和下一帧失败、至少3次重复；单一同点重复只声明距离min=max，不外推区间。

## 当前主要代码与本轮更改

- `reframework/autorun/FootworkCoach/restore.lua`、`pause.lua`：原生pool/loadedpause/owned pause桥接与严格readback。
- `lesson_demo.lua`：多方案闭环，knowledge_only/unknown/unavailable即使有plan也不能执行。
- `lesson_feasibility.lua`（新）、`lesson_adviser.lua`、`lesson_profiles.lua`、`lesson_routes.lua`：条件推荐、response schema、索引、来源知识分流、暂停重评。
- `lesson_runtime.lua`：confirm_lesson_pause实际paused snapshot重评；失败撤题释放lesson pause，不漏旧方案。
- `lesson.lua`：知识-only课题、refresh_paused、拒绝primary知识/明确不可用、结果记录situation与offered/pause frame。
- `lesson_ui.lua`：距/状态/条件展示，知识列表与实际方案分离，合并条件含feasibility。
- `tools/build.py`：撤回Time六轮即完全修好文案；dist仍development candidate；排除native_moves及footwork.move_geometry.v1原生未验证dump。
- `tools/install_steamdeck.py`：同样排除native_moves/原生dump schema，不覆盖本机证据。
- 最新测试结果见下节与文末；本轮没有完成最新全量 build/打包。

## 测试与打包注意

root本轮已跑通过：lesson_ui11、live_lesson27、lesson_runtime26、test_build4。最终代理回报：全部24个Lua suite合计530项通过；距离相关feasibility21/adviser52/profiles19/routes13共105项；原生相关pause21/nativeSlot23/restore34/demo26/runtime26/workflow17共147项。这些子集合有重叠，不要相加当总数。未跑本轮最新完整build的Python/JS/打包全链路。
旧完整build曾556 tests/59 Lua语法通过，但这是新pool与距离规则之前，不能当本轮最终验证。
运行：在 `training-coach/` 执行 `python3 tools/build.py`（离线，不主动抓远端）。它会import/compile、全Lua/JS/Python测试、生成glyph_ranges、privacy审计、打包与manifest。等待代理停止写文件后再跑，修真实失败，不伪造通过。
现有 `dist/SF6-Training-Coach-0.4.0-dev.2.zip` 和 `-source.zip` 约17MB，但已经陈旧，不要直接交付或装成最新。

## Steam Deck / SSH 实机操作资料

- SSH host `steamdeck`，user deck，IP172.16.64.141，BatchMode已配钥匙可用。
- 游戏目录 `/home/deck/.local/share/Steam/steamapps/common/Street Fighter 6`
- SF6 Steam build26450656，title2.0510.001；官方REFramework v1.5.9.1+757-d8f215ac。
- 本轮干净重开SF6 PID215918（重连后重新查，不盲用旧PID）。Display=:1，SF6 window37748737，游戏1280×720，桌面1280×800。
- 当前训练：英格丽德Modern1P vs KenClassic2P。菜单closed，ScriptRunner expanded。
- Deck当前是旧production基础 + 最新restore/pause/demo模块热更新；新距离adviser/UI/runtime尚未整体同步。不要把local=Deck=zip当成一致。
- 用户配置校准须保留，不覆盖非空lesson_config/input_calibration/profiles。
- 最新root虚拟Xbox进程session82228已发送exit并退出，无残留虚拟手柄会话。新session如需要，用 `.work/steamdeck-v04/pad.py` 对应远端 `/home/deck/sf6-coach-test/pad.py` 重新开PTY；先确认脚本实际路径存在。

临时QA：
- local `.work/steamdeck-v04/AAA_FootworkCoachQA.lua`
- remote 已改名 `GAME/reframework/autorun/AAA_FootworkCoachQA.lua.disabled`，下次Reset不再autoload；当前已载入的只读采样回调到下次Reset才消失。重新QA时需有意恢复文件名。
- `.work/steamdeck-acceptance/qa.py`：qa.status()/qa.command(op,...)/qa.ssh(...)。
- QA commands：action(action='start'/'stop')；config(key='mode',value='coach')（不是直接mode字段）；cue（合成接口测试，不是距离课题）；native_restore_state；native_restore_trace；probe；describe(name='...')；suspend；native_state_request。
- QA command在LateUpdate读，status1秒写。正常生产必须最终移除QA脚本和qa-*.json，不能把诊断工具成本算成Mod正常性能。
- 当前QA trace全关、runtime stopped+suspended；仅剩1Hz只读采样回调。本次未额外Reset，不声称已完成最终生产清理。最终live状态见后续补充。

截图：`python3 .work/steamdeck-v04/capture.py NAME`；写远端 `/home/deck/sf6-coach-v04/NAME.png` 并scp本地。若PNG复制太早不完整，重scp再看。
RB=Modern SP Sun Shot904；普通键自定义映射A弱/B中/X招架/Y投。虚拟Xbox JSON例子 `{"buttons":["BTN_TR"],"hold":0.04}`；DpadY下=1、上=-1，DpadX左右=-1/+1，View BTN_SELECT。重复同按钮先中立一次。
快速发波截图：先中立120ms，RB40ms；write_stdin yield最短实际250ms后，再等0.2s启动capture，常在33–36F拍到飞行金球。

REFramework Reset Scripts：
- `.work/steamdeck-v04/reset.py`，前置菜单closed且ScriptRunner expanded。
- helper用Insert打开、xdotool移动250,605，再临时evdev UInput鼠标左击、Insert关闭；普通XTest click无效。
- fresh game ScriptRunner collapsed，需先在100,572用真实evdev mouse展开。不要盲点。
- 不要在另一人正在验收或发波取图时并发Reset。

游戏如需重启：kill实际游戏PID，不是Steam包装进程；等Steam清状态再 `env DISPLAY=:0 /home/deck/.local/share/Steam/steamrt64/steam -applaunch 1364780`。启动可能2–3分钟，离线网络错误50100-20011可A确认，再选离线YesA；FG hub用X快捷→YesA可回记忆训练场。没有必要就别重启。

后台更新：
- support `/home/deck/.local/share/sf6-training-coach`
- user systemd `sf6-coach-update.service`（Nice10，默认安装启动）。按真实game PID+starttime每次启动抓一次公共数据、原子换包、失败回落。
- 旧完整生产安装记录 `.work/steamdeck-v04/production-install.json`；backup `/home/deck/.local/state/sf6-training-coach/backups/20261221-220310-443570`。
- `production-verification.json`是较早时点QA已删的记录；当前后来恢复QA了，不能当live清洁证明。

## 建议下一 Session 的顺序

1. 在training-coach仓库先读git status/log，再读本文件最后补充及docs/handoff内两份专项交接；检查本地是否停止写文件、SSH状态与native pause是否已清。用户未要求重新确认方案。
2. 完成/审查最新距离规则与revalidate，跑相关focused tests，再full build。不要把测试fixture装进本机profiles。
3. 优先真正补距×状态数据：实现只读FAB exporter，先Ingrid普攻×Ken几何/时序校准，形成可重用离线模型/本机条件记录。未知项保留unknown，但不能把全隐藏当交付完成。
4. 覆盖中立进退入区、打空收招、防后推开距离、输入/移动时间、姿态/朝向变化、多选项同时成立，真实游戏验收。
5. 解决/验证原生复原取消/Reset边界，补训练离开重进与回放/接管独立验收。
6. 最新整体build/reinstall；QA停止，config disabled/practice，移除QA后Reset；用真实控制再验UI、首拍与发波、正常性能；核对manifest/glyph/updater，再最终交付。此前不能说全角色教练已完成。

## 交接时最后状态与代理回报（下面追加）

### 最终实机清理（已执行）

- root已向虚拟手柄session82228发送exit并退出，SSH PTY exit_code=0；无残留自动输入会话。
- coach_demo执行现有QA stop+suspend，最终native源帧40735→40807，60FPS；IsPause/IsSnapShotLoad/IsSnapShotLoadNext/IsSnapShotLoadedPause全false。
- config.enabled=false、pause owners空、input status=script_reset、无armed demo/queued input。游戏留在训练场正常运行。
- 远端QA已改名`.lua.disabled`，trace全关；当前只读1Hz sampler到下次Reset消失。本次没有为清理再发Reset，避免额外引入未测边界。
- 最终证据：`.work/steamdeck-v04/native-final-suspended-cleanup.json`。
- restore.lua、pause.lua、lesson_demo.lua本地与Deck SHA256一致；最新版距离adviser/UI/runtime未全量部署。dist压缩包仍陈旧。

### 三份最终交接

1. 本文件：整体产品要求、权限、现状、下一步优先级。
2. `docs/handoff/RESTORE_HANDOFF_20261221.md`：原生临时槽、完整加载/暂停交接、6演示与发波证据、哈希、147项测试、未完成Reset窗口。原文件保留在父工作区`.work/steamdeck-v04/`。
3. `docs/handoff/EXPORTER_HANDOFF.md`：只读导出器尚未实现，保留new/step/report/write建议接口、原生读取路径/字段、单位与许可限制、Ingrid26项普通攻击×Ken校准路线。原文件保留在父工作区`.work/distance-source-audit/`。

### 距离规则最终收口

- 已实现中立spacing cell入区触发：response topic=spacing、phase=neutral、window=none；reload静态interval-tree以精确build/双方action+state等绑定索引，单次最多32重叠候选，只构造索引profile指向的option_id。
- 入区一次，停留不重复，离开重入或敌新occurrence生成新题ID。已通过合成入/出/新occurrence测试；4000条无关profile索引性能回归通过。
- revalidate(point,s)已精确build绑定，runtime实际暂停后重新核对条件；首响应计划标plan_scope=first_response_only，不认证未实测后续。
- 最新相关105项通过（feasibility21/adviser52/profiles19/routes13）。真实response=0，tests/fixtures/response_contract.json仍仅TEST_FIXTURE_ONLY，严禁安装。
- 全24个Lua suite合计530项通过是最终代理复跑报告；并非全量build或真实距离/全角色验收。
- 全体代理已停止扩展，用户可在新session直接基于磁盘接续。

### 可直接复制给新 Session

先读取 /Users/admin/projects/hank/sf6-download/training-coach/docs/handoff/SESSION_HANDOFF.md，以及同目录两份专项交接，沿用现有产品与授权继续开发。在training-coach仓库检查git status/log；初始代码基线为3949ad8，之后的文档或代码提交以实际日志为准。先核对最新源码和Deck差异，不安装陈旧dist；优先补真实距离×状态数据、只读导出与英格丽德对Ken的校准，再扩全角色。不要把QA接口演示、合成测试或资料目录当真实对策验收。用户要求最终完成整体部署并由你负责验收。
