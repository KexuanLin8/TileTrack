"""生成两次过路口的模拟图序列，测试离线回放，不需要摄像头。"""
import csv
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from usb_seams import FieldDetector, JunctionCounter, detect


def generate(folder):
    with (folder/"frames.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["frame", "seconds"])
        for i in range(84):
            name = f"{i:06d}.jpg"
            image = Image.new("L", (640, 480), 205)
            draw = ImageDraw.Draw(image)
            draw.line((326, 0, 314, 480), fill=32, width=7)
            y = (i % 42 - 6)*5
            if 0 < y < 120:
                draw.line((0, y*4, 640, y*4), fill=32, width=7)
            image.save(folder/name, quality=95)
            writer.writerow([name, i/20])


def main():
    for detector in (detect, FieldDetector()):
        assert detector(Image.new("L", (640, 480), 170)) == (None, None)
    c = JunctionCounter()
    line = (80, 0)
    assert not c.update(line, (80,55), 0)
    assert c.update(line, (80,82), .1)
    assert not c.update(line, None, .15)
    assert not c.update(line, (80,92), .2)
    assert c.count == 1
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        generate(folder)
        dest = Path(sys.argv[1]) if len(sys.argv)>1 else Path("sample_review")
        subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("demo.py")),
                        str(folder), "--out", str(dest)], check=True)
        with (dest/"results.csv").open(encoding="utf-8-sig") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 84 and sum(int(r["hit"]) for r in rows) == 2
        assert all(r["status"] == "OK" for r in rows)
        print("自测通过，打开", (dest/"index.html").resolve())


if __name__ == "__main__":
    main()
