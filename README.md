# 视频局部编辑工具箱 · Video Editing Toolkit

在 Codex 中使用 `$video-editing-toolkit` 调用。升级旧版时，请将技能安装目录改名为 `video-editing-toolkit`，并更新本地调用指令。

支持四种视频编辑操作。可以直接对 Codex 描述需求，也可以在本机运行 Python 脚本。

1. **换背景**。提供 [6 张内置背景](#内置背景)，也可以给人物换一张背景图，或按时间切换多张图。每次换图都先估算光源方向和冷暖，再给人物匹配光影。默认不加椅子。
   > 前 3 秒保留原景，之后每 3 秒换一张背景，依次用图 1、图 2、图 3。
2. **指定内容消失与出现**。让固定机位下的静止物品按秒消失、出现或反复切换。只替换选中的区域，其他区域继续播放，保留原声。
   > 第 5 秒让桌上的鼠标消失，第 7 秒再出现。开头 2 秒拍了空桌面。
3. **物品替换**。先根据原物品的投影和画面亮区判断光源，再自动调整新物品的明暗、环境反光、接触阴影和投影。支持轻微运镜。
   > 第 3 秒把桌上的鼠标换成红苹果，跟着镜头移动，保留原声。
4. **虚拟物品植入**。在桌面等平面上加入新物品，保留原有物体，自动匹配光影，支持按秒撤下和轻微运镜。
   > 在鼠标旁边放一个苹果，6 秒后撤下。

## 安装

### 下载 Skill 安装包

在 [GitHub Releases](https://github.com/yulindian/video-editing-toolkit/releases/latest) 下载 video-editing-toolkit.zip 和同名 .sha256 校验文件。解压到 ~/.codex/skills/，确保 SKILL.md 直接位于 ~/.codex/skills/video-editing-toolkit/。安装包提供脚本、操作说明和六张背景。Python、FFmpeg、依赖库和人像模型需单独安装。

在技能目录执行以下命令。仅编辑局部物品可跳过最后两行。安装后在新对话中调用。

~~~sh
python -m pip install -r requirements.txt
python scripts/toolkit.py doctor
python scripts/fetch_model.py
python scripts/toolkit.py doctor --background
~~~

### 从源代码安装

需要 Python 3.11+，以及可从终端调用的 ffmpeg 和 ffprobe（需支持 libx264 和 FFV1）。建议在独立 Python 虚拟环境中安装。

~~~sh
git clone https://github.com/yulindian/video-editing-toolkit.git
cd video-editing-toolkit
python -m pip install -r requirements.txt
~~~

只有换背景需要再下载人像模型。

~~~sh
python scripts/fetch_model.py
~~~

作为 Codex Skill 使用时，把仓库克隆到 ~/.codex/skills/video-editing-toolkit，按需安装依赖后，在新对话中调用。

> 用 $video-editing-toolkit 把口播换成书房背景，6 秒切到窗边，12 秒切回书房。按每张图匹配光影。

> 用 $video-editing-toolkit 让桌上的杯子在第 5 秒消失，7 秒恢复。

## 统一命令入口

从仓库目录运行。只做局部显隐、替换或植入时用 doctor 检查基础环境。换背景时再用 doctor --background 检查模型、编码器和内置背景。检查命令不会下载模型。

~~~sh
python scripts/toolkit.py doctor
python scripts/toolkit.py doctor --background
python scripts/toolkit.py plan job.json
python scripts/toolkit.py render job.json output.mp4
~~~

job.json 使用下方任一功能的配置示例，素材路径相对配置文件。cuts 进入背景流程，events 进入局部编辑流程。两者同时出现时会提示分步处理。plan 检查配置、切点和参考素材，不生成成片。render 在临时文件上核对输出尺寸、帧数、时长和音轨，再交付新文件。复杂遮挡、光影和同步效果还需看片确认。原有 switch.py、visibility.py 和 --presets 仍可使用。

## 1. 换背景

### 内置背景

完成安装后，给一段视频就能试用。直接说“用内置 04 科技工作室”，或“把六张内置背景每 3 秒换一张”。背景均为 AI 生成的无人空景，随仓库提供，保留原素材编号。

| 01 暖木书房 | 02 窗边客厅 |
| --- | --- |
| ![暖木书房](assets/backgrounds/01.webp) | ![窗边客厅](assets/backgrounds/02.webp) |
| 右侧柔光，左侧暖台灯 | 右侧大窗自然光 |
| **04 科技工作室** | **06 日光浅木工作区** |
| ![科技工作室](assets/backgrounds/04.webp) | ![日光浅木工作区](assets/backgrounds/06.webp) |
| 右侧暖灯，左侧蓝屏 | 左侧窗光，右侧冷色屏幕 |
| **07 黑胶影音角** | **10 森林屏与绿植** |
| ![黑胶影音角](assets/backgrounds/07.webp) | ![森林屏与绿植](assets/backgrounds/10.webp) |
| 右侧落地灯，左侧层架灯 | 左侧暖墙反光，中间偏左小灯，右侧森林屏 |

第一条命令使用 04，第二条每 3 秒轮换全部，第三条按指定顺序每 2 秒切换。片尾前尚未到达的切点会跳过，最后一张保持至片尾。

~~~sh
python scripts/switch.py talk.mp4 studio.mp4 --presets 04
python scripts/switch.py talk.mp4 demo.mp4 --presets
python scripts/switch.py talk.mp4 mix.mp4 --presets 10 01 06 --interval 2
~~~

16:9 横屏使用逐图校准的光源位置。其他比例居中裁切后重新估光，竖屏可能裁掉两侧灯具。可加 --plan 查看灯位。配置中使用 "builtin:04" 引用内置图，可与自带图片混用，例如 "cuts": [[0,"builtin:04"],[5,1],[9,"builtin:10"]]。手动校正时 lights 使用同一名称作为键。

### 使用自己的背景图

在视频和图片所在目录创建 scene.json，文件路径相对该配置。

~~~json
{
  "video": "talk.mp4",
  "images": {"1":"study.jpg","2":"window.png"},
  "cuts": [[0,1],[6,2],[12,1]]
}
~~~

从仓库目录执行，替换实际路径。上述示例要求原片长于 12 秒。单张图用 "cuts": [[0,1]]。

~~~sh
python scripts/switch.py scene.json --plan
python scripts/switch.py scene.json result.mp4
python -m unittest discover -s tests -v
~~~

- 切点使用秒，支持小数。到下一切点前持续显示，最后一张保持到片尾。用 [0,"original"] 保留原始开场，再用后续切点换图。
- 可选顶层字段包括 fps（例如 25）、duration（片头预览秒数）和 lighting（默认 auto，off 关闭光影匹配和虚化）。输出为恒定帧率 SDR MP4，保留首条音轨，AAC 直接复制，其他格式转 AAC。
- 首次运行在配置目录生成 mask-*.mkv，后续相同片源、尺寸、帧率和时长可以复用。该文件含人物轮廓，请按私人素材管理。输出文件须使用新名称。

### 光影怎么匹配

程序先按视频比例居中裁图，分析亮度峰值、局部对比度和相对色温。最多选取三个亮区作为候选光源。每帧用人像蒙版估计轮廓朝向，朝向光源的一侧获得较强反光。场景切换时同时替换光照参数。原始场景直接通过。

这是二维近似，无法从单张照片确定真实灯位或重建面部三维阴影。浅色墙壁、反光和大窗户可能导致误判。使用 --plan 查看估计值，必要时给 scene.json 增加顶层字段，例如：

~~~json
{
  "lights": {
    "1": {"ambient": 0.45, "sources": [[0.25,0.3,0.85,0.7],[0.8,0.4,-0.4,0.35]]}
  }
}
~~~

每个光源依次填写水平位置、垂直位置、冷暖、强度。位置从裁切后画面左上角开始，位置和强度为 0 到 1。冷暖和 ambient 从 -1（冷）到 1（暖）。空 sources 关闭方向性反光。请检查实际成片中的头发、手势、眼镜及前景道具。适合固定机位、静态背景和单人画面。

## 2. 指定内容消失与出现

**怎么拍**？固定相机，锁定曝光、白平衡和对焦。先录 2–3 秒空桌面，再放好物品，等手离开后继续录。保持灯光和物品位置稳定。拍摄时让物品和影子都远离人物活动范围。

**怎么切换**？假设第 1 秒是空桌面，第 4 秒已放好鼠标，原片长于 11 秒。在视频旁保存 object.json。

~~~json
{
  "video": "desk.mp4",
  "polygon": [[0.38,0.46],[0.73,0.46],[0.73,0.88],[0.38,0.88]],
  "empty": 1,
  "visible": 4,
  "events": [[5,"hide"],[7,"original"],[9,"hide"],[11,"show"]]
}
~~~

| 时间 | 操作 | 画面效果 |
| --- | --- | --- |
| 0 到 5 秒前 | 默认 | 播放原片 |
| 第 5 秒 | hide | 用第 1 秒的空桌面盖住鼠标 |
| 第 7 秒 | original | 恢复实时原片，鼠标仍在桌上就会重新出现 |
| 第 9 秒 | hide | 再次隐藏鼠标 |
| 第 11 秒至片尾 | show | 显示第 4 秒的鼠标，即使原片此时已把它拿走 |

只用 hide 和 original 时可以省略 visible。只用 show 和 original 时可以省略 empty。参考画面也可用同机位、同尺寸且对齐的图片，例如 "empty": {"image":"empty.png"}。路径相对配置文件。

polygon 按轮廓顺序填写至少三个 [x,y] 点。左上角是 [0,0]，右下角是 [1,1]。示例坐标需要按实拍位置调整，圈住物品、阴影和反光，并留出向内柔化的边缘（feather 默认 6 像素）。每次处理一个固定区域。

~~~sh
python scripts/visibility.py object.json --plan
python scripts/visibility.py object.json result.mp4
~~~

切点按秒填写，取不早于指定时间的第一帧，状态持续到下个切点。输出为恒定帧率 SDR MP4，保留第一条音轨。请使用新文件名。

**适用范围**。hide 和 show 会固定选区内的画面。手从选区经过时也会被盖住。移动物体、镜头晃动或光线变化明显的镜头需要另做跟踪或遮挡处理，脚本不会自动跟踪。

## 3. 物品替换

**先匹配拍摄角度，再匹配光影。** 俯拍、平视和侧拍都可以做替换，每个机位需要对应角度的物品图。例如俯拍咖啡杯能看到杯中的液面，平视时主要看到杯身。单张图片无法还原被遮挡的部分。若拍摄中切换机位，请分镜头准备素材，连续绕拍需要多视角或三维素材。

准备一段视频、一张与拍摄角度相符的透明底物品图，以及与替换起点对齐的空景。透明图请去掉原有投影，避免出现双重阴影。下面的示例用第 1 秒的空桌面修复原物品占据的区域，从第 3 秒换成苹果，第 7 秒恢复原片。视频需长于 7 秒。若要保持到片尾，删去第二个切点。

将配置保存为 replace.json。下列参数按实际画面调整。

~~~json
{
  "video": "desk.mp4",
  "empty": 1,
  "polygon": [[0.26,0.18],[0.76,0.18],[0.76,0.92],[0.26,0.92]],
  "events": [[3,"replace"],[7,"original"]],
  "replacement": {
    "image": "apple.png",
    "anchor": [0.52,0.76],
    "width": 0.22,
    "track": false
  }
}
~~~

~~~sh
python scripts/visibility.py replace.json --plan
python scripts/visibility.py replace.json replaced.mp4
~~~

- **位置和比例**。anchor 是新物品底边中心在整帧中的位置，width 是物品占画面宽度的比例。polygon 要容纳原物品、新物品和两者的阴影。所有坐标从画面左上角起算。
- **自动光影**。每个 replace 切点先对照空景寻找原投影，找不到可靠方向时参考画面亮区。再调节受光面和背光面，模拟环境反光、底部接触阴影和背向主光的投影。--plan 输出估计方向，横向正值向右，纵向正值向下。反光或深色物品可能干扰判断，可在 replacement 中加入 "light": [0.85,0.15] 指定画面右上方光源。
- **镜头移动**。固定机位保持 track 为 false。轻微平移、旋转或缩放时可设为 true，按首帧选区中的特征跟踪物品和阴影。此时建议用 "empty": {"image":"clean.png"} 提供与替换首帧严格对齐的等尺寸空景。每个 replace 切点独立启动跟踪。多段共用一份空景和起始落点，若机位已变，需重新对齐并分段处理。
- **适用范围**。这是二维近似，适合光线稳定、物品静置在平面上的镜头。大幅视角变化、手部遮挡、强反光或灯光变化需要分段或单独处理。脚本不会自动生成商品素材或重建被遮挡的桌面。

## 4. 虚拟物品植入

> 第 1 秒在鼠标左边放一个苹果，第 6 秒撤掉。保留鼠标和原声。

用 insert 将透明底物品图叠加到原视频的空位。无需 empty 空景或 visible 参考帧。桌面和原有物品继续播放，阴影随画面叠加。若原物品也要消失，请用 replace。

~~~json
{
  "video": "desk.mp4",
  "polygon": [[0.08,0.27],[0.68,0.27],[0.68,0.95],[0.08,0.95]],
  "events": [[1,"insert"],[6,"original"]],
  "insertion": {
    "image": "apple.png",
    "anchor": [0.30,0.76],
    "width": 0.16,
    "track": false
  }
}
~~~

1. 检查入点、运动最快处和结束帧。选一个始终空着的平面位置，准备视角相符、无投影的透明 PNG 或 WebP。按实际位置修改示例，视频需长于最后一个切点。
2. anchor 是物品底边中心，width 是物品宽度占整帧宽度的比例。polygon 至少三个点，覆盖物品和完整投影，留出羽化余量。坐标以画面左上角为 [0,0]、右下角为 [1,1]。
3. 每个 insert 切点按画面亮区估计主光，匹配明暗、环境反光、接触阴影和投影。先看 plan 输出的方向（右、下为正）。若屏幕或彩灯干扰判断，参考相邻实物的阴影，在 insertion 内加 "light": [0.85,0.14] 指定右上方光源。
4. 固定机位用 track 为 false。轻微运镜可改成 true，选区需要包含随桌面一起移动的纹理或静物。每次 insert 从同一配置位置重新开始跟踪。original 撤下物品，省略时保持至下一事件或片尾。
5. 手经过物品前方时会被图层覆盖。强反光、光线突变或大幅绕拍需分段处理。逐段检查落点、阴影截断、比例、跟踪漂移和遮挡。

~~~sh
python scripts/toolkit.py plan insert.json
python scripts/toolkit.py render insert.json inserted.mp4
~~~

## 开发与验证

- SKILL.md 负责选择流程和交付检查，references 目录存放四种操作的规则和例子。
- scripts/toolkit.py 负责命令分发，scripts/media.py 共用配置解析、探测、切点换算、编码参数和导出检查。
- switch.py 与 lighting.py 处理人像，visibility.py 与 replacement.py 处理局部合成。
- 运行 python -m unittest discover -s tests -v。自动测试使用合成素材，需要 FFmpeg 和 ffprobe，无需下载人像模型。改动抠图流程时，还应使用本机样片实测首次渲染和缓存复用。

### 构建发布包

在仓库根目录运行 python tools/package_skill.py dist/v1.0.0。使用新目录避免覆盖。脚本按公开文件清单生成可重复构建的 ZIP 和 SHA-256 文件，排除测试视频、用户配置、模型、缓存和开发工具。新增运行时模块或素材时同步更新 tools/package_skill.py 的 FILES。

渲染局部操作时，透明物品图按操作类型预处理一次，静态参考素材复用。开始新区间时使用当前帧重新估光并初始化跟踪。plan 仍会单独抽取切点帧用于预检。

## 许可和依赖

本仓库原创代码和说明使用 MIT 许可。仓库不包含模型权重、FFmpeg 二进制或示例人物素材。人像蒙版使用 [Robust Video Matting](https://github.com/PeterL1n/RobustVideoMatting) 的 MobileNetV3 ONNX 模型。下载脚本从上游 v1.0.0 发布页获取并校验 SHA-256。上游项目标注 GPL-3.0，使用或分发第三方组件时请查阅各自的许可。
