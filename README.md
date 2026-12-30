# TileTrack | USB 摄像头地砖循迹与十字识别

从小车的前视画面中找出纵缝、计算偏差、定位十字并统计通过次数。适合浅色地面上的深色砖缝，支持光洁地砖、水磨石和记号笔加粗的十字。项目只处理视觉数据，运行示例不会驱动电机。

**[▶ 在线演示 · 实拍逐帧对照](https://kexuanlin8.github.io/TileTrack/)**　|　[摄像头与支架文件](#摄像头安装参考)　|　[直接查看识别算法](usb_seams.py)

## 车载摄像头实拍

在水磨石地面上手推小车，分别录制原生砖缝和记号笔加粗的十字。六段共 **2,183 帧**，保留了运动模糊、反光、转弯丢线和损坏帧。下图左右两侧来自同一帧。蓝线标车体中心，绿线标纵缝，红点标交点，橙框是计数区。

[![加粗十字第 160 帧，点击查看实拍回放](assets/replay.png)](https://kexuanlin8.github.io/TileTrack/?clip=marked-two&frame=160)

**在线查看**　打开[实拍回放](https://kexuanlin8.github.io/TileTrack/)后点播放，或直接跳到[第一次入框](https://kexuanlin8.github.io/TileTrack/?clip=marked-two&frame=160)、[第二次入框](https://kexuanlin8.github.io/TileTrack/?clip=marked-two&frame=275)。默认略去停车后的静止画面。勾选「完整片段」可检查全部帧，原始编号和 CSV 保持一致。

**[下载含实拍数据的完整 ZIP](https://github.com/KexuanLin8/TileTrack/archive/refs/heads/main.zip)**，解压后双击 `example/index.html` 即可离线播放，无需安装 Python。右上角可切换片段，左右方向键逐帧查看，点击“路口”跳至对应入框帧。GitHub 网页直接打开 HTML 文件只会显示源码。

| 实拍场景 | 摄像头原图 | 检测结果 |
|---|---|---|
| 原缝直线 · 第 110 帧 | ![原缝直线](example/natural-straight/raw/000110.jpg) | ![纵缝拟合](assets/natural-straight-110.jpg) |
| 原缝十字 · 第 145 帧 | ![原缝十字](example/natural-two/raw/000145.jpg) | ![原缝交点](assets/natural-two-145.jpg) |
| 加粗十字 · 第 275 帧 | ![第二个路口](example/marked-two/raw/000275.jpg) | ![第二次计数](assets/marked-two-275.jpg) |
| 左转前 · 第 107 帧 | ![左转前十字](example/marked-left/raw/000107.jpg) | ![转弯前入框](assets/marked-left-107.jpg) |

### 摄像头安装参考

[车载 USB 摄像头（淘宝）](https://e.tb.cn/h.jA5U83S39gUkVze?tk=cbHp6sBxrmi) 装在六孔支架上，镜头光轴向前下倾 **60°**。立杆采用外径 **10 mm** 的成品杆，从车板上表面到杆顶高 **26 cm**，中心线距车头前缘 **9 cm**。

| 安装尺寸 | 六孔支架装配示意 |
|:---:|:---:|
| <img src="assets/camera-60.png" width="320" alt="摄像头安装侧视图，光轴下倾 60 度"> | <img src="hardware/assembly.png" width="470" alt="摄像头与立杆的装配位置"> |

[安装图 SVG](assets/camera-60.svg) · [支架 STL](hardware/camera-mount-60.STL) · [STEP](hardware/camera-mount-60.STEP) · [SolidWorks 零件](hardware/camera-mount-60.SLDPRT) · [六孔尺寸与建模源码](hardware/)

## 1. 先在电脑上跑通

在解压后的 TileTrack 目录打开终端，使用 Python 3.9 或更新版本。只依赖 Pillow，无需 OpenCV、NumPy、GPIO 库或模型权重。

~~~bash
python -m pip install -r requirements.txt
python selftest.py
~~~

自测默认使用加粗十字的实拍序列，第 160、275 帧各计一次。第 337、369、433 帧在原始采集时已损坏，程序标记为 BAD_IMAGE 并跳过。自测在临时目录运行。需要保存一份新的回放时执行以下命令，再打开 `review_real/index.html`。

~~~bash
python demo.py example/marked-two/raw --mode field --out review_real
~~~

在 Ubuntu 香橙派上也可以直接用系统包，后续命令中的 python 换为 /usr/bin/python3。

~~~bash
sudo apt install python3-pil v4l-utils
/usr/bin/python3 selftest.py
~~~

## 2. 选择自己的输入

### 有一张照片或一段录像帧

~~~bash
python demo.py floor.jpg --mode field --out review_photo
python demo.py frames --mode normal --out review_normal
python demo.py frames --mode field --center 80 --box 65 80 101 98 --out review_field
~~~

- field 是默认的水磨石模式。普通细缝与加粗十字使用同一个检测器。normal 适合光洁砖面。
- frames 是解压后的目录，支持 JPG、JPEG、PNG。若有 frames.csv，至少提供 frame 和 seconds 两列，文件名在同一目录内，时间以秒为单位严格递增。兼容小车的手推录像和运行录像。
- 没有 CSV 时按文件名字典顺序处理，请用 000001.jpg 这样的等宽编号，按实际采集帧率指定 --fps 20 等参数。默认 30。MP4 和 H.265 需先导出为图片序列。
- 输出目录中有 index.html、标注图片和 results.csv。可用 --csv-only 只生成表格。单张照片可以检出交点，不能证明车已经从远处驶入，所以计数可以是 0。
- 对整圈录像建议按转弯拆成直行段分别处理。示例不会根据录像自动推断转弯状态。

### 香橙派直接接 USB 摄像头

相机需支持 640×480 MJPG。先关闭会占用同一相机的预览或控制程序，确认当前用户有设备访问权限。

~~~bash
v4l2-ctl --list-devices
v4l2-ctl -d /dev/video0 --list-formats-ext
/usr/bin/python3 demo.py --live --device /dev/video0 --fps 30 --mode field
~~~

如果有桌面，在香橙派浏览器打开 http://127.0.0.1:8091/ 。无屏调试时，在电脑的另一个终端用 SSH 转发端口，将 USER 和 BOARD_IP 换为自己的用户名和地址。

~~~bash
ssh -N -L 8091:127.0.0.1:8091 USER@BOARD_IP
~~~

电脑打开 http://127.0.0.1:8091/ 即可。默认只监听本机。预览页没有登录验证，请勿在公共网络开放。Ctrl+C 退出。网页刷新频率约为每秒 10 次，识别在采集端独立运行。

### 已有摄像头预览服务

如果能打开单张 JPEG 接口，可在同一台机器复用它，不再打开摄像头。也可以在电脑上把地址换成香橙派的地址。接口应每次返回最新 JPEG，支持可选的 X-Frame-Id 去重。不要传入 HTML 主页或持续输出的 MJPEG 流。

~~~bash
python demo.py --live --url http://127.0.0.1:8090/frame.jpg --port 8091
~~~

### 手推录制再回放

先断开电机电源。保持摄像头安装姿态和光线一致，在横缝进入视野之前开始推，经过两处十字后再多推一小段。另录一段全程无十字的直线，用来查误报。

~~~bash
/usr/bin/python3 demo.py --live --record record_two --seconds 20
/usr/bin/python3 demo.py record_two --out review_two
~~~

录制保存采集到的原始 JPEG 和时间戳。请使用新目录并留出足够磁盘空间。录制时长从收到第一帧开始按来帧时间计算，若设备卡住可按 Ctrl+C。建议检查原图后再对外分享。

## 3. 接入自己的代码

只需要复制 [usb_seams.py](usb_seams.py)。以下示例的 photo 是 PIL.Image。使用 OpenCV 时可以用 Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)) 转换。

~~~python
import time
from PIL import Image
from usb_seams import FieldDetector, JunctionCounter, detect

detector = FieldDetector()  # 光洁砖面改成 detector = detect
counter = JunctionCounter((65, 80, 101, 98))

def process(photo, stamp):
    line, cross = detector(photo)
    hit = counter.update(line, cross, stamp)
    error = None
    if line is not None:
        x78, slope = line
        error = x78 + (90 - 78) * slope - 80
    return error, cross, hit, counter.count

# 每收到一帧就调用一次。离线回放请改用录像时间戳。
with Image.open("floor.jpg") as photo:
    print(process(photo, time.monotonic()))
~~~

每段直行使用同一个检测器和计数器，不能逐帧创建。转向结束、换摄像头或切换录像后重新创建。连续直穿路口时保留二者。检测不到时仍应调用 update。只关心纵向循迹时可调用 detector(photo, use_box=False)。

| 输出 | 读法 |
|---|---|
| line | (x78, slope)，表示 y=78 处的横坐标和斜率 dx/dy。未检出为 None |
| error90 | y=90 处纵缝相对车体中心的横向偏差。未镜像画面中，正值表示缝在右侧 |
| cross | (x, y) 或 None。原点在左上角，向右为 X 正方向，向下为 Y 正方向 |
| hit | 新路口确认入框的那一帧为 1，其余为 0。下游用它触发一次动作 |
| count / locked | 当前累计次数和防重复计数锁定状态 |
| status | OK 表示检出纵缝，NO_LINE 未检出纵缝，BAD_IMAGE 图像损坏 |

所有位置统一用 **160×120** 坐标。640×480 原图坐标需要乘 4。内部在 320×240 上处理。建议保持 4:3 画幅，更换画幅或视角时需要重新标定。

## 4. 识别原理与标定顺序

1. **先校准中心。** 让车身平行且居中压在纵缝上，记录连续静止帧的 x78 和 error90。按实际安装偏移调整 --center，蓝线应接近绿线。检查是否镜像。
2. **再看纵缝。** 光洁砖模式分条取暗点，按斜率中位数排除离群点并拟合。水磨石模式尝试一组斜率，将条带对齐后做灰度投影，比较暗槽与两侧亮度，优先采用靠近上一帧的可信候选。
3. **验证横缝。** 普通横缝用强度或连续靠近趋势确认。加粗标记还会检查交点左右两侧是否有足够多的暗点。强反光、模糊、很粗的胶带、单侧断线都可能造成漏检。先看原图，再调阈值。
4. **最后调计数框。** --box X0 Y0 X1 Y1。十字从远到近时 Y 增大，提高 Y0 一般会更晚触发。默认先看到 Y≤70，再到 X=65～101、Y=80～98 才计数。首次看到就已经在框内时不会直接计数。
5. **检查解锁。** 计数后继续看到下移的交点，默认到 Y≥88，再连续约 0.45 秒看到纵缝且没有交点，才能重新计数。若始终没有确认离开，计数器会保持锁定。检查录像末段和真实帧率，避免把同一处路口重复计数。

水磨石模式常用参数集中在 usb_seams.py 文件开头。每次改一个值，用同一组录像对比。

| 问题 | 优先检查 |
|---|---|
| 纵缝时有时无 | 曝光、拖影、纵缝是否在搜索范围。适当降低 LINE_MIN，同时检查无缝地面误报 |
| 水磨石花纹被识别成横缝 | 回看 cross_y 的变化，尝试提高 CROSS_MIN，检查真实细缝是否受影响 |
| 加粗十字不稳定 | 检查 MARKED_LINE、ARM_CONTRAST、ARM_SAMPLES。左右臂都要有支持点 |
| 红点出现但没有计数 | 首次出现是否过晚，交点的 X 是否越界，上一处路口是否还锁定 |
| 想单独处理终点 | FinishApproach.observe(stamp, cross) 可判断连续接近且横向稍超框的终点。只在路线已确认进入最后一段时按需调用，示例默认不启用 |

### 实拍数据与逐帧结果

每段独立运行一次 `field` 检测器，中心为 80，计数框为 (65, 80, 101, 98)。原图目录中的 `frames.csv` 保存相对时间和文件名，`results.csv` 记录算法输出，帧号从 0 开始。回放页从 `samples.js` 读取相同数值，在原图上绘制检测结果。

| 原始序列 | 帧数 | 纵缝未检出 | 坏图 | 入框帧号 | 逐帧结果 |
|---|---:|---:|---:|---|---|
| [原缝 · 两个路口](example/natural-two/raw) | 450 | 1 | 0 | 145、268 | [CSV](example/natural-two/results.csv) |
| [原缝 · 直线](example/natural-straight/raw) | 241 | 0 | 0 | 无 | [CSV](example/natural-straight/results.csv) |
| [原缝 · 左转](example/natural-left/raw) | 401 | 29 | 0 | 81 | [CSV](example/natural-left/results.csv) |
| [加粗 · 两个路口](example/marked-two/raw) | 501 | 0 | 3 | 160、275 | [CSV](example/marked-two/results.csv) |
| [加粗场地 · 直线](example/marked-straight/raw) | 241 | 0 | 0 | 无 | [CSV](example/marked-straight/results.csv) |
| [加粗 · 左转](example/marked-left/raw) | 349 | 22 | 0 | 107 | [CSV](example/marked-left/results.csv) |

左转片段包含原地旋转阶段。纵缝未检出表示图像可解码但算法没有返回纵线。以上结果没有逐帧人工标注，不能据此推算定位准确率。左转片段的计数只用于观察入弯过程。

## 5. 文件和许可

- usb_seams.py　核心算法、路口计数与可选终点判断。
- camera.py　Linux MJPEG 取流和 HTTP 单帧接口。
- demo.py、viewer.html　实时调试、录制、离线回放与 CSV。
- example/　六段手推实拍原图、时间戳、逐帧输出及对照回放。
- assets/　实拍检测图、摄像头安装示意图。
- hardware/　六孔支架的打印文件、设计文件和建模源码。
- selftest.py　计数器检查及实拍数据回归测试。
- requirements.txt、LICENSE　Python 依赖和 MIT 许可。分发代码时请保留许可与版权声明。

本项目不含整车控制、路线规划、姿态传感器、供电和电机驱动代码。将视觉结果用于实车时，需要另行处理丢线、画面超时和停车保护。
