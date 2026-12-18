# 虚拟物品植入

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
