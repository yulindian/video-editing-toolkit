import argparse, hashlib, json, subprocess as sp
from fractions import Fraction
from pathlib import Path
from contextlib import ExitStack
import cv2
from lighting import Lighting, estimate
import numpy as np
from PIL import Image, ImageOps

MODEL = Path.home()/".cache/talking-head-backgrounds/rvm.onnx"
SHA = "88d4531297118f595bf2fd60f6f566aec2e559393802d1f436c380f0cbbd2828"
FF = ["ffmpeg","-v","error","-nostdin","-n"]

def require(ok, msg):
    if not ok:
        raise SystemExit(msg)

def plate(path, size):
    with Image.open(path) as im:
        return np.asarray(ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), size, Image.Resampling.LANCZOS))


# Coordinates measured on the 16:9 plates. Re-estimate after substantial cropping.
PRESETS = {
    "01": ("暖木书房", .38, [[.977,.35,.06,.59],[.045,.706,.91,.52]]),
    "02": ("窗边客厅", .04, [[.934,.31,-.12,.96]]),
    "04": ("科技工作室", -.19, [[.774,.394,.86,.86],[.078,.51,-.96,.72],[.978,.18,-.65,.39]]),
    "06": ("日光浅木工作区", .02, [[.167,.32,-.11,.94],[.962,.48,-.68,.31]]),
    "07": ("黑胶影音角", .31, [[.945,.464,.84,.82],[.267,.54,.98,.55]]),
    "10": ("森林屏与绿植", .57, [[.48,.535,.95,.72],[.196,.232,.78,.56],[.71,.422,-.12,.31]]),
}
ASSETS = Path(__file__).resolve().parents[1]/"assets"/"backgrounds"


def resolve_plate(data, folder, name, size):
    key = str(name)
    if not key.startswith("builtin:"):
        return (folder/data["images"][key]).resolve(strict=True), {}
    number = key.split(":", 1)[1].zfill(2)
    require(number in PRESETS, "可用内置编号 " + ", ".join(PRESETS))
    title, ambient, sources = PRESETS[number]
    path = ASSETS/(number+".webp")
    require(path.is_file(), f"缺少内置背景 {path}")
    w, h = size
    calibrated = abs(w/h-16/9) < .01
    print(number, title, "16:9" if calibrated else "按裁切重新估光")
    return path, ({"ambient": ambient, "sources": sources} if calibrated else {})


def demo(numbers, interval):
    step = Fraction(interval)
    require(step > 0, "切换间隔必须大于 0")
    ids = [str(n).zfill(2) for n in (numbers or PRESETS)]
    require(all(i in PRESETS for i in ids), "可用内置编号 " + ", ".join(PRESETS))
    return [[str(i*step), "builtin:"+key] for i, key in enumerate(ids)]


def render(config, out, plan, presets=None, interval="3"):
    if presets is None:
        data = json.loads(config.read_text(encoding="utf-8-sig"),parse_float=str)
    else:
        data = {"video": config.name, "cuts": demo(presets, interval)}
    src = (config.parent/data["video"]).resolve(strict=True)
    streams = json.loads(sp.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(src)]))["streams"]
    v = next(s for s in streams if s["codec_type"]=="video")
    fps = Fraction(data.get("fps",v["avg_frame_rate"]))
    require(0 < fps <= 240, "请指定有效帧率 fps")
    if presets is not None and "duration" in v:
        data["cuts"] = [(t, k) for t, k in data["cuts"] if Fraction(t) < Fraction(v["duration"])]
    w,h = v["width"],v["height"]
    if any(int(x.get("rotation",0))%180 for x in v.get("side_data_list",[])):
        w,h = h,w
    w,h = w+w%2,h+h%2
    require(v.get("color_transfer") not in ("smpte2084","arib-std-b67"),"HDR 请先转 SDR 工作副本")
    duration = data.get("duration")
    limit = []
    if duration is not None:
        require(float(duration)>0,"无效时长")
        limit = ["-t",str(float(duration))]
    cv2.setNumThreads(2)
    mode = data.get("lighting", "auto")
    require(mode in ("auto", "off"), "lighting must be auto or off")
    overrides = data.get("lights", {})
    profiles = {}
    analyzed = {}
    cues = {}
    for sec,name in data["cuts"]:
        t = Fraction(sec)
        n = -(-(t*fps).numerator//(t*fps).denominator)
        require(t>=0 and n not in cues, f"时间为负或同帧冲突 {sec}")
        if "duration" in v:
            require(t<Fraction(v["duration"]), f"切点超出视频 {sec}")
        require(duration is None or t<Fraction(duration),"切点超出样片")
        if name=="original":
            cues[n]=None
            continue
        path, defaults = resolve_plate(data, config.parent, name, (w,h))
        if path not in analyzed:
            analyzed[path] = estimate(plate(path, (w, h)))
        profile = {**analyzed[path], **defaults}
        settings = overrides.get(str(name), {})
        if "sources" in settings:
            profile["sources"] = [list(map(float, row)) for row in settings["sources"]]
        profile["ambient"] = float(settings.get("ambient", profile["ambient"]))
        require(-1 <= profile["ambient"] <= 1 and all(
            0 <= u <= 1 and 0 <= v <= 1 and -1 <= tone <= 1 and 0 <= power <= 1
            for u,v,tone,power in profile["sources"]), "Invalid light settings")
        profiles[n] = profile
        print("lighting", name, mode, json.dumps(profile))
        cues[n] = path
    require(0 in cues, "需要指定开场图片")
    print(w,h,fps,[(n,round(float(n/fps),5),str(cues[n])) for n in sorted(cues)])
    if plan:
        return
    require(out and out.suffix.lower()==".mp4" and not out.exists(),"请提供未占用的 MP4 输出路径")
    with src.open("rb") as f:
        key = hashlib.file_digest(f,"sha256").hexdigest()[:20]
    len_suffix = "-"+str(float(duration)) if duration is not None else ""
    cache = config.parent/f"mask-{key}-{w}x{h}-{fps.numerator}-{fps.denominator}{len_suffix}-v1.mkv"
    reuse = cache.is_file()
    if not reuse:
        import onnxruntime as ort
        require(MODEL.exists() and hashlib.sha256(MODEL.read_bytes()).hexdigest()==SHA,"请检查 RVM 模型文件")
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = 3
        net = ort.InferenceSession(str(MODEL),sess_options=opt,providers=["CPUExecutionProvider"])
        state = [np.zeros((1,1,1,1),np.float32)]*4
        ratio = np.array([min(1,512/max(w,h))],np.float32)
    import uuid
    tmp = uuid.uuid4().hex
    part = out.with_name(tmp+".mp4")
    maskpart = cache.with_name(tmp+".mkv")
    raw = ["-f","rawvideo","-s",f"{w}x{h}","-r",str(fps),"-pix_fmt"]
    audio = next((s for s in streams if s["codec_type"]=="audio"),{})
    offset = float(audio.get("start_time",0))-float(v.get("start_time",0))
    encode = FF+raw+["rgb24","-i","-","-itsoffset",str(offset),"-i",str(src),"-map","0:v","-map","1:a:0?",
                     "-c:a","copy" if audio.get("codec_name")=="aac" else "aac","-c:v","libx264","-crf","17","-pix_fmt","yuv420p","-movflags","+faststart"]+limit+[str(part)]
    decode = FF+["-i",str(src),"-map","0:v:0"]+limit+["-vf",f"setpts=PTS-STARTPTS,fps={fps},scale={w}:{h}","-pix_fmt","rgb24","-f","rawvideo","-"]
    try:
        with ExitStack() as stack:
            def pipe(args,reading):
                p = stack.enter_context(sp.Popen(args,stdout=sp.PIPE if reading else None,stdin=None if reading else sp.PIPE))
                stack.callback(p.kill)
                return p
            dec = pipe(decode,True)
            enc = pipe(encode,False)
            mask = pipe(FF+["-i",str(cache),"-pix_fmt","gray","-f","rawvideo","-"] if reuse else
                        FF+raw+["gray","-i","-","-c:v","ffv1",str(maskpart)],reuse)
            count = 0
            while True:
                buf = dec.stdout.read(w*h*3)
                if not buf:
                    break
                if count in cues:
                    bg = lights = None
                    if cues[count] is not None:
                        bg = plate(cues[count], (w,h))
                        if mode == "auto":
                            lights = Lighting(w,h,profiles[count])
                            bg = cv2.GaussianBlur(bg,(0,0),max(w,h)/550)
                frame = np.frombuffer(buf,np.uint8).reshape(h,w,3)
                if reuse:
                    alpha = np.frombuffer(mask.stdout.read(w*h),np.uint8).reshape(h,w)
                else:
                    inputs = [frame.transpose(2,0,1)[None].astype(np.float32)/255,*state,ratio]
                    _,a,*state = net.run(None,dict(zip([i.name for i in net.get_inputs()],inputs)))
                    alpha = (np.clip(a[0,0],0,1)*255+0.5).astype(np.uint8)
                    mask.stdin.write(alpha.tobytes())
                weight = alpha.astype(np.float32)/255
                if lights is not None:
                    frame = lights.apply(frame, weight)
                enc.stdin.write(buf if bg is None else cv2.blendLinear(frame,bg,weight,1-weight).tobytes())
                count += 1
            enc.stdin.close()
            if reuse:
                require(not mask.stdout.read(1),"蒙版帧数过多")
            else:
                mask.stdin.close()
            require(all(p.wait()==0 for p in (dec,mask,enc)) and count>max(cues),"处理失败或末尾切点没有对应画面")
        if not reuse:
            maskpart.rename(cache)
        part.rename(out)
        print(count,"frames", "reused" if reuse else "created",cache)
    finally:
        for p in (part,maskpart):
            p.unlink(missing_ok=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("config",type=Path)
    ap.add_argument("out",type=Path,nargs="?")
    ap.add_argument("--plan",action="store_true")
    ap.add_argument("--presets", nargs="*", metavar="ID",
                    help="直接输入视频，依次使用内置编号。省略编号时使用全部背景")
    ap.add_argument("--interval", default="3", help="内置背景切换间隔（秒）")
    args=ap.parse_args()
    render(args.config.resolve(),args.out,args.plan,args.presets,args.interval)
