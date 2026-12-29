"""小鳥相鄰交換。只解能看清整盤顏色的規則棋盤，畫面不完整就不出手。"""
import numpy as np


def _bright(rgb):
    r, g, b = np.moveaxis(rgb, -1, 0)
    high = np.maximum(np.maximum(r, g), b)
    low = np.minimum(np.minimum(r, g), b)
    return (high >= 135) & (high - low >= 65)


def _axis(counts, height):
    """從彩色區域的投影推估各格中心。整條軸只能有一組完整的等距排列。"""
    filled = counts > height * .14
    if not filled.size or filled[0] or filled[-1]:
        return None                      # 邊緣的半格不能當成雜訊丟掉
    edges = np.flatnonzero(np.diff(np.r_[False, filled, False]))
    spans = edges.reshape(-1, 2)
    spans = spans[np.diff(spans, axis=1)[:, 0] >= height * .025]
    if not 6 <= len(spans) <= 10:
        return None
    centers = (spans.sum(axis=1) - 1) / 2
    steps = np.diff(centers)
    pitch = np.median(steps)
    widths = spans[:, 1] - spans[:, 0]
    if not (height * .05 <= pitch <= height * .15 and
            np.all(abs(steps - pitch) <= pitch * .10) and
            np.all((widths > pitch * .40) & (widths < pitch * .98)) and
            pitch * .48 < centers[0] and centers[-1] < len(counts) - pitch * .48):
        return None
    return centers, pitch


def _colors(rgb, x, y, pitch):
    """取每格中央多個樣本，扣除白光和亮度。顏色太接近或分群矛盾就放棄。"""
    offsets = np.linspace(-.29, .29, 9) * pitch
    xx = np.rint(x[:, None] + offsets).astype(int)
    yy = np.rint(y[:, None] + offsets).astype(int)
    samples = rgb[yy[:, None, :, None], xx[None, :, None, :]].reshape(len(x) * len(y), -1, 3)
    bright = _bright(samples)
    if np.any(bright.mean(axis=1) < .70):
        return None
    chroma = samples.astype(np.float32)
    chroma -= chroma.min(axis=2, keepdims=True)
    chroma /= np.maximum(1, chroma.max(axis=2, keepdims=True))
    chroma[~bright] = np.nan
    colors = np.nanmedian(chroma, axis=1)
    stable = np.max(abs(chroma - colors[:, None]), axis=2) < .19
    if np.any(stable.mean(axis=1) < .65):
        return None
    distance = abs(colors[:, None] - colors).max(axis=2)
    same = distance < .16
    labels = same.argmax(axis=1)
    if np.any(~same & (distance < .28)) or not np.array_equal(same, labels[:, None] == labels):
        return None
    _, counts = np.unique(labels, return_counts=True)
    if 4 <= len(counts) <= 7 and counts.min() >= 2:
        return labels.reshape(len(y), len(x))
    return None


def _matches(boards):
    """同一格同時消去橫排與直排時只計一次。"""
    marked = np.zeros_like(boards, dtype=bool)
    for grid, out in ((boards, marked), (boards.swapaxes(-1, -2), marked.swapaxes(-1, -2))):
        equal = grid[..., :-1] == grid[..., 1:]
        triples = equal[..., :-1] & equal[..., 1:]
        for i in range(3):
            out[..., i:i + triples.shape[-1]] |= triples
    return marked


def analyze(view):
    """回傳規則棋盤的分群和建議交換。分群可核對兩幀是否同一盤，無需保存圖片。"""
    image = view.image
    height = image.shape[0]
    stride = max(1, height // 320)
    mask = _bright(image[::stride, ::stride])
    columns = _axis(mask.sum(axis=0), len(mask))
    rows = _axis(mask.sum(axis=1), len(mask))
    if columns is None or rows is None:
        return None
    xs, dx = columns
    ys, dy = rows
    if abs(dx - dy) > .08 * min(dx, dy):
        return None
    xs, ys = xs * stride, ys * stride
    grid = _colors(image, xs, ys, min(dx, dy) * stride)
    if grid is None or _matches(grid).any():
        return None

    # 每格只與右方、下方交換各試一次，最多 180 種。
    index = np.arange(grid.size).reshape(grid.shape)
    a = np.r_[index[:, :-1].ravel(), index[:-1].ravel()]
    b = np.r_[index[:, 1:].ravel(), index[1:].ravel()]
    trials = np.tile(grid.ravel(), (len(a), 1))
    k = np.arange(len(a))
    trials[k, a], trials[k, b] = trials[k, b], trials[k, a]
    scores = _matches(trials.reshape(-1, *grid.shape)).sum(axis=(1, 2))
    best = scores.argmax()
    if not scores[best]:
        return None

    def center(i):
        row, col = divmod(int(i), len(xs))
        return round(float(xs[col])), round(float(ys[row]))

    return grid.shape, grid.tobytes(), (center(a[best]), center(b[best]))


def find_swap(view):
    """回傳能立即消除最多格的一對相鄰中心，或 None。"""
    result = analyze(view)
    return result[-1] if result else None
