"""地砖缝线与十字检测。只依赖 Pillow，输入 PIL.Image，输出统一为 160×120 坐标。

detect 适合光洁砖面，FieldDetector 适合纹理复杂的水磨石。
每个连续直行段使用独立的检测器和计数器，切换相机或转向结束后重建。
"""
from collections import deque
from statistics import median

from PIL import Image, ImageChops


# 现场模式阈值，单位为灰度对比度。先用原值跑回放，再逐个调整。
LINE_MIN = 11         # 纵缝最低分
MARKED_LINE = 45      # 纵缝达到这个强度时检查加粗墨线
CROSS_MIN = 7.5       # 横缝候选最低分
ARM_CONTRAST = 16     # 横缝相对上下两侧的最低亮度差
ARM_SAMPLES = 5       # 每侧至少通过多少个采样点
CLEAR_SECONDS = 0.45  # 确认离开后，持续看到纵线且无交点的解锁时间


def ridge_points(image):
    """纵向分条求均值，寻找同时比左右两侧更暗的局部峰值。"""
    # Average along the seam while retaining two samples per control pixel across it.
    box = getattr(Image, "Resampling", Image).BOX
    strips = image.resize((image.width, image.height // 10), box)
    banks = ImageChops.darker(ImageChops.offset(strips, -5, 0),
                               ImageChops.offset(strips, 5, 0))
    contrast = ImageChops.subtract(banks, strips).tobytes()
    points = []
    for i in range(strips.height):
        start = i * strips.width
        row = contrast[start+6:start+strips.width-6]
        peak = max(row)
        if peak >= 12:
            points.append((i*10+5, row.index(peak)+6.5))
    return points


def fit(points, origin, minimum, max_slope):
    """斜率中位数初筛，剔除离群点后对保留点做最小二乘拟合。"""
    if len(points) < minimum:
        return None
    # Use separated pairs for a robust initial direction, then refit inliers.
    slopes = [(b-a)/(v-u) for i,(u,a) in enumerate(points)
              for v,b in points[i+1:] if v-u >= 60]
    if not slopes:
        return None
    slope = median(slopes)
    offset = median(y-slope*(x-origin) for x,y in points)
    good = [(x,y) for x,y in points if abs(y-offset-slope*(x-origin)) <= 4]
    if len(good) < minimum:
        return None
    mx = sum(x for x,y in good)/len(good)
    my = sum(y for x,y in good)/len(good)
    slope = sum((x-mx)*(y-my) for x,y in good)/sum((x-mx)**2 for x,y in good)
    if abs(slope) > max_slope:
        return None
    return my+slope*(origin-mx), slope, good


def wide_horizontal(transposed):
    """Look for a shallow, motion-blurred trough common to many column bands."""
    box = getattr(Image, "Resampling", Image).BOX
    strips = transposed.resize((240, 16), box)
    # Average adjacent samples along the direction of travel to reduce JPEG noise.
    smooth = ImageChops.blend(ImageChops.offset(strips, 1, 0), strips, .5)
    banks = ImageChops.darker(ImageChops.offset(smooth, -10, 0),
                               ImageChops.offset(smooth, 10, 0))
    scores = ImageChops.subtract(banks, smooth)
    profile = scores.resize((240, 1), box).tobytes()
    peak = max(profile[12:228])
    if peak < 4:
        return None
    center = profile.index(peak, 12, 228)
    data = scores.tobytes()
    points = []
    for i in range(16):
        start = i*240 + center
        window = data[start-5:start+6]
        strength = max(window)
        if strength >= 5:
            points.append((20*i+10, center-5+window.index(strength)))
    return fit(points, 160, 11, .12)


def detect(photo, use_box=True):
    """光洁砖面。返回 ((x78, dx_dy), (交点x, 交点y))，缺失项为 None。"""
    box = getattr(Image, "Resampling", Image).BOX
    gray = photo.convert("L").resize((320, 240), box)
    vertical = fit(ridge_points(gray), 156, 10, .55)
    if not vertical:
        return None, None
    x, dx, support = vertical
    line = (x/2, dx)
    if not use_box:
        return line, None
    transpose = getattr(Image, "Transpose", Image).TRANSPOSE
    transposed = gray.transpose(transpose)
    horizontal = fit(ridge_points(transposed), 160, 13, .4)
    spacing = 10
    if not horizontal:
        horizontal = wide_horizontal(transposed)
        spacing = 20
    if not horizontal:
        return line, None
    y, dy, across = horizontal
    ix = (x+dx*(y-156-160*dy))/(1-dx*dy)
    iy = y+dy*(ix-160)
    if not (10 <= iy <= 230 and abs(dx+dy) < .28):
        return line, None
    # Wide ridges use 20-pixel bands. At an off-centre junction fewer
    # bands physically fit on the short side. Still require both arms.
    for side, width in ((-1, ix), (1, 320-ix)):
        required = max(3, min(5, int((width-8)/spacing)))
        if sum((u-ix)*side > 8 for u,v in across) < required:
            return line, None
    if not (support[0][0] < iy-3 and support[-1][0] > iy+3):
        return line, None
    # A ribbed vertical surface above a dark edge can mimic a continuation.
    band = gray.crop((16, max(0,int(iy)-12), 304, int(iy)-6))
    pixels = band.tobytes()
    if sum(abs(a-b) for a,b in zip(pixels,pixels[1:])) > 10*len(pixels):
        return line, None
    return line, (ix/2, iy/2)


def field_projection(image, vertical, prior=None, marked=False):
    """尝试多种斜率，把分条图像对齐后投影，按暗槽与两侧的对比度打分。"""
    box = getattr(Image, "Resampling", Image).BOX
    affine = getattr(Image, "Transform", Image).AFFINE
    width, height = image.size
    bands = height // 20
    strips = image.resize((width, bands), box)
    best = (0, 0, 0)
    nearby = (0, 0, 0)
    limit = 10 if vertical and (prior is None or abs(prior[1]) >= .125) else 6
    for step in range(-limit, limit+1):
        slope = step * .025
        aligned = strips.transform(strips.size, affine,
                                   (1, slope*20, -slope*height/2, 0, 1, 0))
        profile = aligned.resize((width, 1), box).tobytes()
        margin = 64 if vertical else max(9 if marked else 12, int(abs(slope)*height/2)+9)
        if prior is not None:
            expected = 2*prior[0]-36*slope-.5
        for i in range(margin, width-margin):
            left = profile[i-6]+profile[i-8]
            right = profile[i+6]+profile[i+8]
            score = (left+right+2*min(left,right))/8-profile[i]
            if (prior is not None and score > nearby[0] and abs(i-expected) <= 14
                    and abs(slope-prior[1]) <= .1):
                nearby = score, i+.5, slope
            if score > best[0]:
                best = score, i+.5, slope
    # Prefer a comparable seam close to the last track over a distant texture.
    if nearby[0] >= max(LINE_MIN, best[0]*.85):
        return nearby
    return best


def marked_arms(gray, ix, iy, slope):
    """Verify dark ink against local floor brightness on both sides of the seam."""
    pix = gray.load()
    for sign in (-1, 1):
        good = 0
        for distance in range(12, 85, 8):
            x = int(ix + sign*distance)
            y = int(iy + slope*(x-ix))
            if not (2 <= x < gray.width-2 and 8 <= y < gray.height-8):
                continue
            def band(row):
                return sum(pix[col, row] for col in range(x-2, x+3))
            center = min(band(row) for row in range(y-2, y+3))
            if min(band(y-8), band(y+8)) - center >= 5*ARM_CONTRAST:
                good += 1
        if good < ARM_SAMPLES:
            return False
    return True


class FieldDetector:
    """水磨石现场模式。连续调用同一实例，以纵缝先验和横缝靠近趋势抑制噪声。"""
    def __init__(self):
        self.previous = None
        self.weak_frames = 0
        self.track = []
        self.frame = 0
        self.vertical = None
        self.vertical_frame = 0

    def approaching(self, ix, iy, dy, score):
        # Coordinates here are 320x240. Allow one missed observation.
        if self.track:
            t, x, y, slope, _ = self.track[-1]
            gap = self.frame - t
            if (gap > 2 or abs(ix-x) > 12 or abs(dy-slope) > .051
                    or not -2 <= iy-y <= 20*gap):
                self.track.clear()
        self.track.append((self.frame, ix, iy, dy, score))
        self.track = self.track[-6:]
        # Repeated texture peaks alternating between two rows are not motion.
        return (len(self.track) >= 4 and iy-self.track[0][2] >= 10
                and sum(b[2]-a[2] >= 2 for a,b in zip(self.track,self.track[1:])) >= 2
                and sum(p[4] >= 10.5 for p in self.track) >= 2)

    def __call__(self, photo, use_box=True):
        self.frame += 1
        box = getattr(Image, "Resampling", Image).BOX
        gray = photo.convert("L").resize((320, 240), box)
        prior = self.vertical if self.frame-self.vertical_frame <= 3 else None
        strength, x, dx = field_projection(gray, True, prior)
        self.weak_frames += 1
        if strength < LINE_MIN:
            return None, None
        line = ((x+36*dx)/2, dx)
        self.vertical, self.vertical_frame = line, self.frame
        if not use_box:
            return line, None
        transpose = getattr(Image, "Transpose", Image).TRANSPOSE
        score, y, dy = field_projection(gray.transpose(transpose), False, marked=strength >= MARKED_LINE)
        ix = (x+dx*(y-120-160*dy))/(1-dx*dy)
        iy = y+dy*(ix-160)
        if abs(dx+dy) > .19 or score < CROSS_MIN:
            return line, None
        moving = self.approaching(ix, iy, dy, score)
        ink = strength >= MARKED_LINE and score >= 13 and marked_arms(gray, ix, iy, dy)
        if ink or (moving and score >= 10) or (strength < MARKED_LINE and score >= 16):
            self.weak_frames = 0
        elif (score < 10 or self.previous is None or self.weak_frames > 6
              or abs(ix-self.previous[0]) > 24 or not -8 <= iy-self.previous[1] <= 46):
            return line, None
        self.previous = ix, iy
        return line, (ix/2, iy/2)


class JunctionCounter:
    """交点从远处进入计数框时触发一次，离开且持续净空后才允许下一次触发。"""
    def __init__(self, bounds=(65, 80, 101, 98)):
        self.bounds = bounds
        self.count = 0
        self.locked = False
        self.departed = False
        self.clear_since = None
        self.first_y = None
        self.last = None

    def update(self, line, point, stamp):
        """stamp 是单调递增的秒数。未检出时也要调用，只有新入框的那一帧返回 True。"""
        x0, y0, x1, y1 = self.bounds
        if self.locked:
            if point and point[1] >= min(110, y0 + 8):
                self.departed = True
            if not line or point or not self.departed:
                self.clear_since = None
            elif self.clear_since is None:
                self.clear_since = stamp
            elif stamp-self.clear_since >= CLEAR_SECONDS:
                self.locked = self.departed = False
                self.last = self.first_y = self.clear_since = None
            return False
        if not point:
            return False
        x, y = point
        if (self.last is None or stamp-self.last[0] > .5
                or abs(x-self.last[1]) > 18 or y < self.last[2]-8):
            self.first_y = y
        self.last = stamp, x, y
        if self.first_y <= y0-10 and x0 <= x <= x1 and y0 <= y <= y1:
            self.count += 1
            self.locked = True
            return True
        return False


class FinishApproach:
    """可选的终点辅助判断，仅对连续接近且稍超出普通框左右边缘的实测交点生效。"""
    def __init__(self, bounds, center):
        self.bounds = bounds
        self.center = center
        self.seen = deque(maxlen=12)
        self.limited = False

    def observe(self, stamp, point):
        if self.seen and stamp-self.seen[-1][0] > .18:
            self.seen.clear()
        if point is None:
            return False
        x, y = point
        if self.seen:
            t, px, py = self.seen[-1]
            if stamp <= t or abs(x-px) > 6 or not -2 <= y-py <= 20:
                self.seen.clear()
        self.seen.append((stamp, x, y))
        x0, y0, x1, y1 = self.bounds
        travel = y-self.seen[0][2]
        if len(self.seen) >= 3 and travel >= 4 and abs(x-self.center) <= 30:
            self.limited = True
        return (len(self.seen) >= 4 and travel >= 12 and self.seen[0][2] <= y0-10
                and y0 <= y <= y1 and abs(x-self.center) <= 27
                and (x0-6 <= x < x0 or x1 < x <= x1+6)
                and max(abs(x-r[1]) for r in list(self.seen)[-4:]) <= 6)
