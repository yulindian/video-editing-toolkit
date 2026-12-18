# 口播背景切换 · Talking Head Backgrounds

给固定机位口播换一张或多张背景图。每张图先估算光源位置和冷暖，再根据人物轮廓匹配光影。默认不添加椅子或其他道具。支持 Codex Skill 和独立 Python 命令行，素材在本机处理。

## 安装

需要 Python 3.11+，以及可从终端调用的 ffmpeg 和 ffprobe（需支持 libx264 和 FFV1）。建议在独立 Python 虚拟环境中安装。

~~~sh
git clone https://github.com/yulindian/talking-head-backgrounds.git
cd talking-head-backgrounds
python -m pip install -r requirements.txt
python scripts/fetch_model.py
~~~

作为 Codex Skill 使用时，把仓库克隆到 ~/.codex/skills/talking-head-backgrounds，完成上述依赖和模型安装后，在新对话中调用：

> 用 $talking-head-backgrounds 把口播换成书房背景，6 秒切到窗边，12 秒切回书房。按每张图匹配光影。

## 不使用 Codex 也可以运行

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

## 光影怎么匹配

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

## 许可和依赖

本仓库原创代码和说明使用 MIT 许可。仓库不包含模型权重、FFmpeg 二进制或示例人物素材。人像蒙版使用 [Robust Video Matting](https://github.com/PeterL1n/RobustVideoMatting) 的 MobileNetV3 ONNX 模型。下载脚本从上游 v1.0.0 发布页获取并校验 SHA-256。上游项目标注 GPL-3.0，使用或分发第三方组件时请查阅各自的许可。
