"""离线检查计数逻辑和实拍双路口序列，无需摄像头。"""
import csv
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from PIL import Image

from usb_seams import FieldDetector, JunctionCounter, detect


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
    source = Path(__file__).resolve().parent / "example" / "marked-two" / "raw"
    with TemporaryDirectory() as tmp:
        dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tmp) / "review"
        subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("demo.py")),
                        str(source), "--out", str(dest)], check=True)
        with (dest/"results.csv").open(encoding="utf-8-sig") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 501
        assert [int(r["frame"]) for r in rows if r["hit"] == "1"] == [160, 275]
        assert [int(r["frame"]) for r in rows if r["status"] == "BAD_IMAGE"] == [337, 369, 433]
        assert not any(r["status"] == "NO_LINE" for r in rows)
        print("实拍双路口自测通过")
        if len(sys.argv) > 1:
            print((dest/"index.html").resolve())


if __name__ == "__main__":
    main()
