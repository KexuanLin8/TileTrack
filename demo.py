"""TileTrack 命令行入口，离线回放与实时调试共用同一识别流程。"""
import argparse
import csv
import json
import math
import threading
import time
from contextlib import closing, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from camera import capture, preview_frames
from usb_seams import FieldDetector, JunctionCounter, detect

HERE = Path(__file__).resolve().parent
COLUMNS = ("frame", "seconds", "x78", "slope", "error90", "cross_x",
           "cross_y", "hit", "count", "locked", "status")


def annotated(image, line, cross, args):
    """保留原始图像，单独在副本上画框。"""
    canvas = image.convert("RGB").resize((640, 480))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle(tuple(4*v for v in args.box), outline="#ff9d00", width=3)
    draw.line((4*args.center, 0, 4*args.center, 479), fill="#00cffe", width=2)
    if line:
        x, slope = line
        draw.line([(4*(x+(y-78)*slope), 4*y) for y in (0, 120)], "#15ff72", 3)
    if cross:
        x, y = (4*v for v in cross)
        draw.ellipse((x-7, y-7, x+7, y+7), fill="#ff2945", outline="white", width=2)
    result = BytesIO()
    canvas.save(result, "JPEG", quality=88)
    return result.getvalue()


class Pipeline:
    def __init__(self, args):
        self.args = args
        self.detector = FieldDetector() if args.mode == "field" else detect
        self.counter = JunctionCounter(args.box)

    def process(self, index, stamp, data):
        line = point = picture = None
        hit = False
        status = "OK"
        try:
            image = Image.open(BytesIO(data))
            image.load()
        except (OSError, Image.DecompressionBombError):
            status = "BAD_IMAGE"
        else:
            with image:
                line, point = self.detector(image)
                hit = self.counter.update(line, point, stamp)
                if not line:
                    status = "NO_LINE"
                if not self.args.csv_only:
                    picture = annotated(image, line, point, self.args)
        x, slope = line or (None, None)
        error = x + 12*slope - self.args.center if line else None
        row = [index, round(stamp, 6), x, slope, error, *(point or (None, None)),
               int(hit), self.counter.count, int(self.counter.locked), status]
        if hit:
            print(f"入框 #{self.counter.count} | 帧 {index} | {stamp:.3f} s | "
                  f"X={point[0]:.1f} Y={point[1]:.1f}", flush=True)
        return row, picture


def sources(path, fps):
    if path.is_file():
        yield 0., path.read_bytes()
        return
    manifest = path / "frames.csv"
    if manifest.exists():
        with manifest.open(encoding="utf-8-sig", newline="") as stream:
            last = -1.
            for row in csv.DictReader(stream):
                t = float(row["seconds"])
                file = (path / row["frame"]).resolve()
                if file.parent != path.resolve() or file.suffix.lower() not in (".jpg",".jpeg",".png"):
                    raise ValueError("frames.csv 只能引用同目录图片")
                if not math.isfinite(t) or t < 0 or t <= last:
                    raise ValueError("frames.csv 的 seconds 必须递增")
                last = t
                yield t, file.read_bytes() if file.is_file() else b""
    else:
        files = sorted(f for f in path.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png"))
        for i, file in enumerate(files):
            yield i/fps, file.read_bytes()


def offline(args, folder):
    pipeline = Pipeline(args)
    rows = []
    with (folder/"results.csv").open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.writer(out)
        writer.writerow(COLUMNS)
        for i, (stamp, data) in enumerate(sources(args.source, args.fps)):
            row, picture = pipeline.process(i, stamp, data)
            rows.append(row)
            writer.writerow(row)
            if picture:
                (folder/f"{i:06d}.jpg").write_bytes(picture)
    if not rows:
        raise ValueError("未找到图片，请选择解压后含帧序列的目录")
    if not args.csv_only:
        page = (HERE/"viewer.html").read_text(encoding="utf8")
        (folder/"index.html").write_text(page.replace("/*ROWS*/null", json.dumps(rows)), encoding="utf8")
    print(f"共 {len(rows)} 帧，坏图 {sum(r[-1]=='BAD_IMAGE' for r in rows)}，"
          f"纵缝未检出 {sum(r[-1]=='NO_LINE' for r in rows)}，累计入框 {pipeline.counter.count}")
    print(folder.resolve())


def live(args):
    pipeline = Pipeline(args)
    latest = None
    page = (HERE/"viewer.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            sample = latest
            if self.path == "/":
                mime, data = "text/html; charset=utf-8", page
            elif self.path == "/latest" and sample and time.monotonic()-sample[0] < 2:
                mime, data = "image/jpeg", sample[2]
            else:
                self.send_error(503 if self.path == "/latest" else 404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            if self.path == "/latest":
                self.send_header("X-Result", json.dumps(sample[1]))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *_):
            pass

    source = preview_frames(args.url) if args.url else capture(args.device, args.fps)
    if args.record:
        args.record.mkdir(parents=True, exist_ok=False)
    manifest = (args.record/"frames.csv").open("w", newline="", encoding="utf8") if args.record else nullcontext()
    with manifest as out, ThreadingHTTPServer((args.host, args.port), Handler) as server, closing(source):
        if out:
            writer = csv.writer(out)
            writer.writerow(["frame", "seconds"])
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"调试页 http://{args.host}:{server.server_port}/  Ctrl+C 结束", flush=True)
        try:
            for i, (t, data) in enumerate(source):
                if not i:
                    start = t
                if args.seconds and t-start >= args.seconds:
                    break
                if out:
                    name = f"{i:06d}.jpg"
                    (args.record/name).write_bytes(data)
                    writer.writerow([name, f"{t-start:.9f}"])
                row, picture = pipeline.process(i, t-start, data)
                if picture:
                    latest = (t, row, picture)
                if i % 20 == 0:
                    print(f"帧 {i}  {row[-1]}  X={row[2]}  N={row[8]}", flush=True)
        finally:
            server.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, help="图片或已解压的帧目录")
    parser.add_argument("--mode", choices=("field", "normal"), default="field")
    parser.add_argument("--box", type=int, nargs=4, default=(65,80,101,98), metavar=("X0","Y0","X1","Y1"))
    parser.add_argument("--center", type=int, default=80)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--out", type=Path, help="离线输出目录，必须是新目录")
    parser.add_argument("--csv-only", action="store_true", help="离线仅输出数据")
    parser.add_argument("--live", action="store_true", help="实时预览")
    parser.add_argument("--device", default="/dev/video0")
    parser.add_argument("--url", help="复用已有的 HTTP 单帧 JPEG 接口")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8091)
    parser.add_argument("--record", type=Path, help="实时模式保存原始图，必须使用新目录")
    parser.add_argument("--seconds", type=int, help="限制实时采集时长")
    args = parser.parse_args()
    x0,y0,x1,y1 = args.box
    if not (0 <= x0 < args.center < x1 < 160 and 10 <= y0 < y1 < 120 and 1 <= args.fps <= 120):
        parser.error("请检查 160×120 内的计数框、中心与帧率")
    if args.live:
        if args.source or args.csv_only or args.out or args.seconds is not None and args.seconds <= 0:
            parser.error("实时模式不能指定离线输入或输出，录制时长需为正数")
        if args.url and not args.url.startswith(("http://","https://")):
            parser.error("--url 需要 HTTP 或 HTTPS 图片地址")
        live(args)
    elif args.source and not (args.record or args.seconds is not None or args.url):
        folder = args.out or Path(time.strftime("review_%Y%m%d_%H%M%S"))
        folder.mkdir(parents=True, exist_ok=False)
        offline(args, folder)
    else:
        parser.error("请指定图片、目录或 --live")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("已结束")
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        raise SystemExit(str(exc))
