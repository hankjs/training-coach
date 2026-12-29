# 街霸练习 1.8.0

Vue 3 + Vite 训练手册。功能、数据和复习逻辑都在 Web 端，安卓通过 Tauri 2 加载同一个 dist，沿用包名 studio.hank.sf6。

## 常用命令

在仓库根目录运行 `make` 或 `make help` 查看全部命令。首次运行 `make install`，然后用 `make web` 启动开发服务。端口占用时可用 `make web PORT=5175`。用 `make test` 运行测试，`make build` 构建网页，`make preview` 预览构建结果。安卓开发环境配置好后，首次执行 `make android-setup`，之后用 `make android` 打包。

`make clean` 清理 Web、macOS 和 Android 的构建产物，包括项目内的 Rust、Gradle 和 Vite 缓存、生成的招式索引、调试 APK 和旧版 Fenjue 安装包。它保留已安装的依赖、离线动图、下载记录和已安装的应用，不影响线上站点。下次打包需要重新编译 Rust 依赖。

## GitHub Pages 发布

在仓库根目录运行 `make pages`，只将 `footwork-mobile/pages-dist/` 的内容作为站点发布。该命令只生成文件，不推送提交或部署网站。页面脚本和样式使用相对路径，支持项目子目录。

发布版只开放「练习」和「帧数据」，默认进入练习。挑战记录、按键设置和自定义连段保留在练习模块。动图支持 GIF、WebP 和直接访问 `#film/文件名`。本地及安装版仍可使用沙盘、资料和我的。

角色图和应用图标随 Pages 站点发布。仅动图按需从 `https://raw.githubusercontent.com/hankjs/training-coach/main/footwork-mobile/public/` 读取 GIF 和 WebP。发布前确认这些文件与生成资料库的版本已经同步到远端 main。资源随 main 更新，可能有缓存延迟。浏览器需要联网才能读取这些文件。

`make web`、`make build`、`make preview`、Android 和 macOS 保持本地资源路径。发布产物与 Android 使用的 dist 分开存放。

## macOS 桌面版

安装 Node 依赖、Rust、Tauri 2 CLI 和 Xcode 命令行工具后，在 training-coach 目录执行 `make mac` 打包。生成的 `footwork-mobile/src-tauri/target/release/bundle/macos/街霸练习.app` 可直接双击运行，动图随应用打包。运行 `make mac-install` 会先打包并校验，再安装或更新 `/Applications/街霸练习.app`。如果应用正在运行，重新打开后使用新版本。开发时使用 `make mac-dev`，占用本机 5174 端口。

桌面端使用与 Web 相同的首页、导航和响应式布局，可拖动系统窗口边框调整大小。桌面版与浏览器分别保存按键和练习设置。

## Web 开发

在完整仓库的 footwork-mobile 目录使用 Node 22.12+。Web 开发只需 Node 和 npm。

```sh
npm ci
npm run dev
```

访问终端显示的地址。默认首页为 http://localhost:5173/ ，帧数据可直接进入 http://localhost:5173/#film/5hk-053126 。桌面左栏支持按指令或名称搜索，空格播放或暂停，左右方向键逐帧查看。选招后可复制地址保留招式与版本。手机在下拉菜单选招。

```sh
npm run build
npm test
npm run preview
```

dist 可直接作为静态站点根目录提供 HTTP 服务。实录按招式读取，首次打开页面无需下载全部 GIF。浏览器按来源保存记录，换协议、主机名或端口会使用不同的存储空间，安卓与浏览器也各自独立。

焚诀按实战阶段归档。点右上角选择角色，搜索中文招式或数字指令。连段和帧表详情可以相互跳转。「我的」汇总各角色收藏与自录内容，记录仅保存在本机，卸载前请自行留存。

资料生成脚本 library.mjs 在 dev 和 build 前运行，读取上级项目 reframework/data/FootworkCoach/knowledge_pack.json 中的 FAT 快照、英格丽德焚诀、排位复盘和连段索引。需要在完整项目目录内运行。参考数据来自 D4RKONION/FAT，GPL-3.0，见 src/FAT.txt 和上级目录 THIRD_PARTY_NOTICES.md。记录中的中文别名和数字记号用于检索，详情保留原记号。

## 经典操作连段挑战

从「资料 → 连段 → 连段挑战」或「练习 → 连段挑战」进入。左侧勾选记录各角色、各难度的完成进度。「参考与自录」保留 FAT 连段和自己的记录。挑战指令可离线查看，经典操作的 32 名角色共 754 关均可计时。现代操作只对已有按键映射的项目开放计时。

`src/trials.json` 按角色保存初级、中级和高级三个数组，数组下标加一对应游戏关卡号。待补指令用 `null` 占位，补录时按原关号填写，以免影响本机进度。数字记号按右向输入，P、K 未指定强度，~ 表示派生。简记可能省略蓄力时长、站位、资源、命中状态或收招时机，请以对应游戏版本为准。

首发 18 人共 402 关，按 [Street Fighter 6 Command and Combo List](https://www.docdroid.net/file/download/FyFJ9qB/street-fighter-6-command-and-combo-list-pdf.pdf) 的早期挑战记录及本地招式表换算。首发角色的高级末关另参考了 [hanhans 的挑战攻略](https://hanhans.hatenablog.com/entry/2023/11/29/165842)。追加角色另参考下列通关演示及攻略。「官方」指游戏内挑战，数字简记由本项目整理。

关号和示范输入来自 Steam Deck 本机安装版本的经典操作挑战，共 32 名角色 754 关，初级 243、中级 363、高级 148。蒂法在该版本中没有挑战索引。按角色、难度、关号关联每关的示范记录，核对攻略并补全缺失指令。指令按角色朝右的方向简写，换边、资源准备或派生可能导致简记和实际按键不完全对应。

`src/trialTimes.json` 与指令数组按相同顺序排列，每项为相对首个拳脚键的帧偏移与按键组合。只保留拳脚按下事件，前后相差不超过 2 帧的按键按首帧分组。方向输入、松键及按住时长不在该表中。示范间隔包含命中停顿等时间，不能据此推断取消窗口。练习页和挑战记录均可展开「示范按键时点」。

| 角色 | 初级已录 / 总关数 | 中级已录 / 总关数 | 高级已录 / 总关数 | 核对来源 |
| --- | --- | --- | --- | --- |
| Rashid | 8 / 8 | 15 / 15 | 4 / 4 | [演示 1](https://www.youtube.com/watch?v=t6wEXYrpfnE)、[演示 2](https://www.youtube.com/watch?v=RDYlNbwHEis)、[攻略](https://hanhans.hatenablog.com/entry/2023/07/25/221653) |
| A.K.I. | 9 / 9 | 13 / 13 | 9 / 9 | [演示 1](https://www.youtube.com/watch?v=-DqV3_WawWI)、[演示 2](https://www.youtube.com/watch?v=kLEDg4wdWxs)、[攻略](https://hanhans.hatenablog.com/entry/2024/06/16/221558) |
| Ed | 10 / 10 | 14 / 14 | 6 / 6 | [演示 1](https://www.youtube.com/watch?v=sFEJRvyiJsg)、[攻略](https://hanhans.hatenablog.com/entry/2024/03/02/000017) |
| Akuma | 8 / 8 | 11 / 11 | 5 / 5 | [演示 1](https://www.youtube.com/watch?v=UXsMwCN-iXA)、[攻略](https://hanhans.hatenablog.com/entry/2024/06/05/132019) |
| M.Bison | 7 / 7 | 11 / 11 | 5 / 5 | [演示 1](https://www.youtube.com/watch?v=wVNPp6cNs6E)、[演示 2](https://www.youtube.com/watch?v=M4oYhxGBH10)、[攻略](https://hanhans.hatenablog.com/entry/2024/06/27/211327) |
| Terry | 8 / 8 | 12 / 12 | 5 / 5 | [演示 1](https://www.youtube.com/watch?v=nvWNbScpmpc)、[攻略](https://hanhans.hatenablog.com/entry/2024/09/25/214617) |
| Mai | 7 / 7 | 9 / 9 | 6 / 6 | [演示 1](https://www.youtube.com/watch?v=3L1FXA1hwm0)、[攻略](https://hanhans.hatenablog.com/entry/2025/02/16/214306) |
| Elena | 8 / 8 | 11 / 11 | 4 / 4 | [演示 1](https://www.youtube.com/watch?v=mALVftm4Z1s)、[攻略](https://hanhans.hatenablog.com/entry/2025/06/07/211946) |
| Sagat | 7 / 7 | 9 / 9 | 3 / 3 | [演示 1](https://www.youtube.com/watch?v=ds7TRikq4BE)、[演示 2](https://www.youtube.com/watch?v=o90O2uu1-_g)、[攻略](https://hanhans.hatenablog.com/entry/2025/08/06/222707) |
| C.Viper | 5 / 5 | 9 / 9 | 7 / 7 | [演示 1](https://www.youtube.com/watch?v=iZX9SKfdkZA)、[攻略](https://hanhans.hatenablog.com/entry/2025/10/15/232248) |
| Alex | 9 / 9 | 12 / 12 | 7 / 7 | [演示 1](https://www.youtube.com/watch?v=LLpA9RL_zjA)、[攻略](https://hanhans.hatenablog.com/entry/2026/03/18/205233) |
| Ingrid | 8 / 8 | 13 / 13 | 7 / 7 | [演示 1](https://www.youtube.com/watch?v=LbJ_tFN7q0Q)、[攻略](https://hanhans.hatenablog.com/entry/2026/06/14/204438)、[经典演示](https://www.youtube.com/watch?v=-Fwfd7OxgLs)、[高级笔记](https://note.com/m_kasai1659/n/n482a21c1eaec) |
| Yasmine | 8 / 8 | 10 / 10 | 5 / 5 | [演示 1](https://www.youtube.com/watch?v=JoVeu86ff8k)、[攻略](https://hanhans.hatenablog.com/entry/2026/08/07/211010) |
| Arjun | 8 / 8 | 14 / 14 | 6 / 6 | [演示 1](https://www.youtube.com/watch?v=YQuavZTzWMg)、[攻略](https://hanhans.hatenablog.com/entry/2026/10/19/220941) |

## 连段输入练习

拳脚、方向及现代操作图标使用 [CAPCOM 官网指令表](https://www.streetfighter.com/6/zh-hans/character/ryu/movelist) 的标记，保存在 src/commands 中，随应用离线加载。

启动直接进入连段练习，自动恢复上次练习的角色和队列。切换角色时加载该角色自己的连段。底栏「帧数据」独立提供帧表与判定动图。底栏「练习」跟随当前角色，点「选择连段」打开弹窗，勾选官方、排位数据和自定义连段。可按来源、初中高级、关键词和是否支持计时过滤。官方沿用挑战等级，排位和自定义按指令步数估级，3 步以内为初级，4 至 5 步为中级，6 步及以上为高级。当前排位实录只覆盖英格丽德。FAT 连段仍从「资料 → 连段 → 参考与自录」进入。

在练习页「自定义」左侧选择模式。顺序练完一轮即停，随机每轮重排且多选时跨轮不连抽同一套，循环按勾选顺序重复，重复只重练当前一套，多选时点「下一套」直接切换到队列下一条，末尾手动切换会进入下一轮。打开「选择连段」自动定位当前项。点「练这个」从指定项开始，未勾选的项目会加入队首，保留其他勾选和练习模式。计时通过后自动切换，失败留在当前套。对照练习可查看图标和输入历史，点「完成本套」继续。勾选、模式、当前连段和随机队列顺序按角色和操作类型保存在本机。恢复时从该连段起手重新开始。计时通过或点「完成本套」会标记已完成，示范、跳转和失败不会。选择列表显示完成标记。经典和现代共用同一角色的完成记录，官方关卡可在挑战记录里手动修改。

点「自定义」可添加、编辑、删除或直接练习当前角色的 2 到 12 步计时连段。资料页的自录内容仍在资料页管理。支持有对应示范的跳攻起手、蹲姿与站姿普通技、DRC 和以 214 或 236 加单个攻击键收尾的地面必杀技。资料库中可解析的连段也有练习入口。

跳攻起手接受 `j.HP`、`9HP` 或 `8HP` 等写法。先按 ↗ 或 ↑，再按空中攻击键，方向可松开。训练用 `src/jumpTimings.js` 中相同角色及前两招的示范间隔，分别对起跳到空中攻击、空中攻击到落地技给出 ±4F 容差。例如英格丽德初级 1 示范为起跳后 32F 按 HP，再过 25F 按 2HK。该练习未模拟跳跃高度、距离和碰撞，估算范围仅用于练节奏。

经典挑战优先使用已有帧数规则，另有 678 关使用游戏示范节奏。`src/trialBeats.json` 与 `src/trials.json` 的角色、难度和关卡顺序对应，每一步记录距上一步的帧数和指令，包含移动。`~` 标记派生，`:N` 标记示范按住时长（最多记录 40F）。一般按示范间隔 ±4F 判定，标有「TC 可预输入」的普通技派生从前一键后第 1F 起接受，后续动作仍按原节奏开放。例如英格丽德初级 2 可按住后方向，按 MK 后 1–19F 按 HP。示范仍在 15F 按 HP。这里的窗口是练习估算，未逐招还原游戏取消窗口。双键允许相差 2F，方向蓄力通常为 30F。

练习仅保存在当前浏览器。

- 在练习页点「经典 · 按键」可更改操作。经典、现代各有一个默认方案和四个自定义方案，分别记住选中的编号。每个方案可单独设置键盘和标准手柄，冲突时自动互换。「恢复默认」仅重置当前方案，点「保存并使用」后生效。旧版共享自定义方案按原来的操作模式和编号自动迁移。
- 现代操作默认 U、I、O 为轻中重攻击，J 为必杀，K 为辅助，空格为绿冲。按住辅助再按攻击键。按角色 FAT 的现代指令筛选可用连段，仍需逐步输入，不模拟自动连段。经典和现代分开记忆所选连段。
- 经典默认 WASD 或方向键控制方向。U、I、O 对应轻中重拳，J、K、L 对应轻中重脚。R 重试。绿冲取消可以按前前，或在回中、前方向时按空格或 MP + MK。支持标准映射手柄及触屏多点输入。
- 以面向右、近身普通命中和资源充足为前提。按 60F/s 计算，可调到 0.5× 或 0.75×。节奏示范显示相邻按键间隔，不计成绩。实际练习按下起手键即开始，超时、按错和过早都会中断本次练习。
- 连段面板以每招实际执行为 0F。目押窗口从总帧数加命中停顿前 4F 开始，额外时间取命中帧差减下一招发生。提前缓冲不会让后续动作提前开始。绿冲后普通技追加 4F 优势。动态帧条则按上次按键显示剩余时间。
- 标有 ≈ 的取消和绿冲窗口为训练估算。取 FAT 的首个命中帧、命中停顿、确认窗口、硬直及绿冲后帧差，轻攻击连打另参考持续时间。输入方向采用严格顺序。尚未逐招实机标定，未模拟推远、浮空、特殊架势、命中位置和游戏全部输入宽容规则。SUCCESS 只表示这次指令通过练习判定。

## 沙盘

沙盘从本地原始训练场记录提取可核对动作编号的地面普通技，共 30 角色 359 组，C.Viper 缺少可核对的 2HK。横距 100 等于 1 游戏单位。双方可准备 0–30F 后接一招或原地站蹲。矩阵以当前设置为中心，改变初始横距和其中一方的准备时间。仅首次攻击框与受击框有正面积交集时停止，最晚到双方最后一个有效攻击帧或准备结束。前后走用默认帧表速度和站姿框。对手背靠版边只限制原点后移。未复原推挤、防御、判定优先级、卡肉和伤害，未继承原局硬直或绿冲。记入焚诀可在资料或我的中恢复实验参数。

更新原始训练场或排位资料后，运行以下检查。

```sh
node coach-index.mjs
node --test *.test.js
```

## 训练场实测回放

从「资料 → 逐帧实测」进入。30 个角色各有 18 组普通技输入和 10 组移动输入，按采集计划名称定位。输入分段不能证明招式成功发动，实际动作以游戏动作编号为准。双人采集可搜索动作号，1P 为英格丽德，2P 为所选角色。来源为本机训练场 Build 26450656，共 6,354 条双人记录、1,248,949 个采集时间点。录像时间轴保留双方的动作帧、卡肉、硬直、输入和资源。固定镜头按整段边界取景，使用世界坐标，角色局部坐标按朝向还原。数据存储保留整数精度，显示值保留四位小数。

画面仅绘制玩家自身攻击框和受击框，人偶可单独隐藏。默认显示人偶和攻击框，受击框可手动打开。点普通技或移动按钮从头播放。

动作人偶使用原创关节模型。站姿宽高参考默认架势的待机受击框，根部世界坐标、朝向和动作时钟取自采集。髋、膝、肩、肘与手脚位置用本地规则估算。攻击框间的姿态插值只改变人偶，红蓝框、伤害和硬直保持原值。通用示意在多框并存时只选取一处引导动作。英格丽德的站、蹲、跳共 18 个普通技另用 motionTracks.js 内置原创人偶关键姿势，按采集动作编号和动作帧插值。动作类别参考 https://lowekeyflexin.github.io/sf6-moves/ingrid/ ，该站跳招为前跳，本机样本为垂直跳。未打包站点图片或动图。普通技缺少名称映射时会参考输入分段，特殊动作可能只显示基础姿态。

未包含独立飞行道具、投技专用框、推挤框或原始骨骼。训练场采集、SFStats 排位轨迹和游戏原生回放属于不同来源。「招式框体与移动」可查看普通技和移动数据。

刷新实测资料时，在本目录执行以下命令。

```sh
python3 export_native.py ../本机资料/coach-evidence/26450656/motion*6e8*
python3 verify_native.py ../本机资料/coach-evidence/26450656/motion*6e8*
node --test *.test.js
```

界面图标统一经 UiIcon.vue 按需引入 @lucide/vue。许可文本见 src/Lucide.txt 及应用的资料来源页。

## 旧版资料

招式页可选架势和原始动作，红色时间条显示普通打击区间。内部区间从零开始、右端不含，显示帧数加一。脚下竖线是局部原点。角色没有移动轨迹时，人偶只表现相对姿势。移动页单独展示步行、前后冲刺与跳跃。自由走位是简化练习，可从中进入旧题库。

## 实验室离线快照

在本目录执行以下命令刷新本地资料。构建直接读取 public/lab 内的导出文件，平时无需接入外置盘。

```sh
node library.mjs
python3 export_lab.py ../本机资料/coach-evidence/26450656
node index-lab.mjs
node --test *.test.js
```

- 角色资料取自知识包的 FAT 条目和指令对应关系，32 人有移动参数。动作匹配依赖指令，变体和派生需核对编号。30 人共 48 组架势有本地几何数据。雅丝敏、阿琼缺少框体，蒂法仅有选角资料。
- geometry 索引按进攻方向归一，受击框导出时反转横轴。忽略缺失和有条件的框，不能据此判断无敌。数据表示普通打击框及受击框，不覆盖投技、推挤、飞行道具和完整动画骨骼。
- 457 场 SFStats 来源轨迹仅保留回放编号、角色、回合、横坐标、血量、动作、空中和硬直区间。未导出玩家名和账户。未确认身份的角色沿用来源编号。重播推定框默认关闭。
- 实战选择筛选按普通技前至少 18 个来源帧内双方都处于地面基础动作的片段。试招固定我方横坐标，在有效帧上对照对方原轨迹的基础受击框，显示水平余量最大的一帧。走位变化、动作位移、时钟差异和对手改选都能改变结果。原局回看与假设分支分开展示。对手后续动作不满足条件时，只比较暂停瞬间的静止距离，并明确标记。
- 快照有 1,398 个候选片段，其中 618 个至少有一招可用原轨迹估算，714 个只可比较静止距离，66 个无法比较。英格丽德的 25 段分别为 7、15、3。导出按可估算招数降序排列，未确认身份的 ID 34 有 13 个候选片段，不作为可选角色。

排位题取自上级目录的《英格丽德排位复盘/绿冲站重脚逐次复盘.csv》，保留回放编号、回合与 5HK 起始帧。对手习惯及练习目标由题目设定，记录结果不代表唯一正确选择。原创角色动作与距离为示意，不用于判定游戏真实帧数和碰撞箱。答题记录保存在当前浏览器或安卓 WebView，清除应用数据会重置。

## 可选的安卓封装

使用 Node 22.12+、Rust、cargo-tauri 2、JDK 17、Android SDK 36 和 NDK 29.0.13846066。配置 ANDROID_HOME、JAVA_HOME 后在此目录运行以下命令。仓库已有安卓工程，请保留其中的 Gradle 和窗口适配配置。

```sh
export NDK_HOME="$ANDROID_HOME/ndk/29.0.13846066"
rustup target add aarch64-linux-android
npm ci
node library.mjs
node --test *.test.js
npm run android
```

调试签名 APK 位于 `src-tauri/gen/android/app/build/outputs/apk/universal/debug/app-universal-debug.apk`，构建目标仅包含 arm64-v8a。

## 图标来源

英格丽德的静态头像出自 [CAPCOM 官方公告](https://store.steampowered.com/news/app/1364780/view/520870654839357869)，© CAPCOM。原图地址见 icon.mjs，素材权利归 CAPCOM。使用 node icon.mjs 生成应用图标和页面头像，Android 自适应图标另在 mipmap-anydpi-v26/ic_launcher.xml 中设置安全边距。

## 官网角色卡片

1.2.0 使用 [CAPCOM 简体中文官网选角页](https://www.streetfighter.com/6/zh-hans/character) 角色顺序及其 [样式表](https://www.streetfighter.com/6/_next/static/css/a51206b3bbbf9b35.css) 引用的 PNG。原图目录为 https://www.streetfighter.com/6/assets/images/character/ 。网页与 CSS 通过 Jina Reader 读取，图片通过 wsrv.nl 图像缓存获取。图像版权归 CAPCOM 及相应权利人所有，非项目开源许可内容。App 运行时仅加载 public/cards 下的本地文件。

src/roster.js 对应官网序号及中文区文件名。默认态为 select_characterN.png，激活态为 select_characterN_over.png，22 和 23 采用 22_gouki 及 23_vega。当前 33 位角色均可选择和自录。FAT 快照含 32 位，暂无蒂法。更新官网资源时需同时核对两种状态、顺序和名称，生成 library.json 后运行 node --test *.test.js。

## 帧数据

1.8.0 离线收录 [LoweKeyFlexin/sf6-moves](https://github.com/LoweKeyFlexin/sf6-moves/tree/02afbf24c158b04d5a6a6ac77afeef85bfb2a95e/ingrid) 的 66 段英格丽德 GIF，映射到 61 个帧表条目。素材 © CAPCOM，仅供非商业参考。原始声明及解码器许可在 public/sf6-moves 下。

其他角色的动图来自 Fight Data Arena，保留原始动态 WebP 格式。应用只读取 public/fight-data 和 public/sf6-moves 中的本地文件。各角色收录情况见上级目录 docs/判定动图来源核对.md。

在仓库根目录执行 `make films` 可重新校验并补下载 src/fight-data.json 中缺失或损坏的 WebP。需要 Python 3、Pillow、curl 和 Node.js。每批最多 3 个，批次启动间隔至少 10 秒。下载结束后自动刷新招式索引。缺失或无法解码的资源记录在 .film-cache/failures.json。正常启动 `make web` 不下载动图。

底栏 → 帧数据可连续换招，搜索「动图」可筛选带演示的招式。点击画面暂停，拖动或单步查帧。左右方向键可逐帧查看，1× 采用动图的原始延时。画面包含准备和收尾，不能用片段长度计算招式总帧。判定框已录入画面，无法单独隐藏或提取精确坐标。发生、持续、收招和帧差沿用 FAT。原站独有的两条重激光未填入其他版本的数据。

更新时把原 GIF 放入 public/sf6-moves，按文件名（省略扩展名）、帧表指令、原站指令、版本说明维护 src/gallery.json。前跳 9 系列挂在跳跃 8 系列下，画面保留原指令。重新运行 node library.mjs 和 node --test *.test.js。解码依赖首帧完整且后续保留上一帧，新增素材须检查 GIF disposal。

官方经典挑战的预输入、放帧、逐关例外与维护方法见[连段判定规则](../docs/官方连段/规则.md)和[逐关索引](../docs/官方连段/逐关索引.md)。
