"""Linux USB 摄像头取流。支持 v4l2-ctl 或已运行的 /frame.jpg 预览服务。"""
import subprocess
import time
from urllib.request import urlopen


def jpeg_frames(stream):
    """Extract complete MJPEG pictures from bounded v4l2-ctl stdout."""
    buffer = bytearray()
    while chunk := stream.read(16384):
        buffer.extend(chunk)
        while buffer:
            start = buffer.find(b"\xff\xd8")
            if start < 0:
                del buffer[:-1]
                break
            if start:
                del buffer[:start]
            end = buffer.find(b"\xff\xd9", 2)
            if end < 0:
                if len(buffer) > 2 * 1024 * 1024:
                    del buffer[:-1]
                break
            # UVC can emit a truncated quantization table followed by EOI.
            # Never publish such a packet as a fresh frame. A prolonged outage
            # still trips the reader's existing frame-age watchdog.
            if buffer.find(b"\xff\xda", 2, end) >= 0:
                yield bytes(buffer[:end + 2])
            del buffer[:end + 2]



def capture(device, fps):
    """单独使用摄像头时调用。退出时回收子进程。"""
    cmd = ["v4l2-ctl", "-d", device,
           "--set-fmt-video=width=640,height=480,pixelformat=MJPG",
           f"--set-parm={fps}", "--stream-mmap=3", "--stream-to=-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=0) as process:
        try:
            for jpeg in jpeg_frames(process.stdout):
                yield time.monotonic(), jpeg
            raise RuntimeError("取流中断，请检查设备占用和 MJPG 格式")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()


def preview_frames(url):
    """复用已有的预览服务。使用 X-Frame-Id 时间戳避免重复处理。"""
    previous = None
    while True:
        with urlopen(url, timeout=3) as response:
            frame_id = response.headers.get("X-Frame-Id")
            data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("JPEG 超过 2 MB")
        if frame_id is not None and frame_id == previous:
            time.sleep(.015)
            continue
        previous = frame_id
        yield time.monotonic(), data
        time.sleep(.01)
