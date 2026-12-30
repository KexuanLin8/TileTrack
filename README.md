# TileTrack | USB 摄像头地砖循迹与十字识别

从小车的前视画面中找出纵缝、计算偏差、定位十字并统计通过次数。适合浅色地面上的深色砖缝，支持光洁地砖、水磨石和记号笔加粗的十字。项目只处理视觉数据，运行示例不会驱动电机。

**第一次打开**　解压整个文件夹，双击 [example/index.html](example/index.html)。这是 84 帧合成示例，可直接播放，用左右键逐帧查看，点击“路口”跳到入框帧。绿线是拟合的纵缝，蓝线是车体中心，红点是识别出的交点，橙框是计数区。

![合成示例，第一次入框](example/000023.jpg)

## 1. 先在电脑上跑通

在解压后的 TileTrack 目录打开终端，使用 Python 3.9 或更新版本。只依赖 Pillow，无需 OpenCV、NumPy、GPIO 库或模型权重。

~~~bash
python -m pip install -r requirements.txt
python selftest.py
~~~

自测会临时生成两处十字，预期在第 23、65 帧附近各计一次。打开新生成的 sample_review/index.html 对照结果。再次运行需使用新目录，例如 python selftest.py sample_review_2。若已有结果，程序不会覆盖。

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

### 实测范围

对照同一批手推录像，独立版与车上视觉模块的纵线、交点坐标和计数逐帧一致。以下为本项目场地结果，不能代替换相机后的标定。

| 水磨石录像 | 帧数 | 纵缝未检出 | 坏图 | 入框帧号，从 0 开始 |
|---|---:|---:|---:|---|
| 原缝，两个路口 | 450 | 1 | 0 | 145、268 |
| 原缝，直线 | 241 | 0 | 0 | 无 |
| 原缝，左转 | 401 | 29 | 0 | 81 |
| 加粗，两个路口 | 501 | 0 | 3 | 160、275 |
| 加粗，直线 | 241 | 0 | 0 | 无 |
| 加粗，左转 | 349 | 22 | 0 | 107 |

左转统计包含原地旋转阶段。这里的未检出指算法返回空值，不能据此推算每帧定位准确率。分享包只含合成示例。

## 5. 文件和许可

- usb_seams.py　核心算法、路口计数与可选终点判断。
- camera.py　Linux MJPEG 取流和 HTTP 单帧接口。
- demo.py、viewer.html　实时调试、录制、离线回放与 CSV。
- selftest.py、example/　生成合成测试和直接可看的回放。
- requirements.txt、LICENSE　Python 依赖和 MIT 许可。分发代码时请保留许可与版权声明。

本项目不含整车控制、路线规划、姿态传感器、供电和电机驱动代码。将视觉结果用于实车时，需要另行处理丢线、画面超时和停车保护。
