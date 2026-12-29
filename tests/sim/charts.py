"""假的官方互動地圖：照假遊戲的地區畫出半透明的地圖圖片、傳送點和寶箱座標，用假網址提供。畫法照真的官方圖：地板不透明的深灰、白線是牆、底圖半透明。"""
import io, json, random, urllib.parse
from PIL import Image, ImageDraw, ImageFilter

Q, EDGE = 7, 70        # 一格（3 公尺）畫幾個像素、四周留多少
LABELS = {'普通戰利品': (659, '普通战利品', 656), '豐厚戰利品': (660, '丰厚战利品', 656), '貴重戰利品': (661, '贵重战利品', 656), '次元撲滿': (662, '次元扑满', 656), '藏起來': (669, '普通战利品', 657), '解謎': (665, '普通战利品', 658), '敵人': (85, '魔阴身士卒', 21)}


def picture(rows, seed=1):
    """一個地區的地圖圖片（RGBA）。"""
    r = random.Random(seed); h, w = len(rows), max(map(len, rows)); size = w*Q+2*EDGE, h*Q+2*EDGE; im = Image.new('RGBA', size, (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.polygon([(EDGE-40, EDGE-35), (size[0]-EDGE+30, EDGE-45), (size[0]-EDGE+45, size[1]-EDGE+30), (EDGE-30, size[1]-EDGE+42)], fill=(105, 105, 105, 100), outline=(90, 90, 90, 255))
    for _ in range(60): x, y = r.uniform(EDGE, size[0]-EDGE), r.uniform(EDGE, size[1]-EDGE); d.rectangle((x, y, x+r.uniform(4, 30), y+r.uniform(4, 30)), fill=(88, 88, 88, 115), outline=(80, 80, 80, 130))
    at = lambda i, j: (EDGE+i*Q, EDGE+j*Q); solid = lambda i, j: not (0 <= j < h and 0 <= i < len(rows[j])) or rows[j][i] == '#'
    for j in range(h):
        for i in range(len(rows[j])):
            if not solid(i, j): x, y = at(i, j); v = 58+r.randint(-3, 5); d.rectangle((x, y, x+Q-1, y+Q-1), fill=(v, v, v, 255))
    for j in range(h):
        for i in range(len(rows[j])):
            if solid(i, j): continue
            x, y = at(i, j)
            for wall, line in ((solid(i-1, j), (x-1, y-1, x-1, y+Q)), (solid(i+1, j), (x+Q, y-1, x+Q, y+Q)), (solid(i, j-1), (x-1, y-1, x+Q, y-1)), (solid(i, j+1), (x-1, y+Q, x+Q, y+Q))):
                if wall: d.line(line, fill=(255, 255, 255, 255), width=2)
    return im


def spot(cell): return EDGE+(cell[0]+.5)*Q, EDGE+(cell[1]+.5)*Q


class Official:
    """lands 是假遊戲的地區；off=True 當作沒有網路。wrong：座標標得多不準（像素）。"""
    def __init__(self, lands, wrong=5, seed=3):
        self.lands, self.off, self.asked, self.wrong = lands, False, [], wrong; r = random.Random(seed); self.ids, self.areas = {}, {}; self.shift = {}
        for k, l in enumerate(lands): self.ids[500+k] = l; self.areas.setdefault((l.world, l.name), []).append(500+k)
        for l in lands:
            for b in [*l.chests, *getattr(l, 'foes', ())]: self.shift[id(b)] = (r.uniform(-wrong, wrong), r.uniform(-wrong, wrong))
        self.origin = (-37, 81); self.dead = set()
    def tree(self):
        worlds = {}
        for k, ((w, a), ids) in enumerate(self.areas.items()):
            floors = [{'id': n, 'name': self.storey(self.ids[n], a), 'node_type': 2, 'children': []} for n in ids]
            worlds.setdefault(w, []).append({'id': 100+k, 'name': a.replace('鎮', '镇').replace('鉚釘', '铆钉').replace('艙', '舱'), 'node_type': 1, 'is_hide': False, 'children': floors})
        return {'tree': [{'id': n, 'name': w.replace('雅利洛-Ⅵ', '雅利洛-VI'), 'children': c} for n, (w, c) in enumerate(worlds.items())]}
    @staticmethod
    def storey(l, a): s = getattr(l, 'storey', None); return a if not s else (f'{s[1:]}层' if s[0] == 'F' else f'-{s[1:]}层')
    def points(self, n):
        l, out, o = self.ids[n], [], self.origin
        for k, a in enumerate(l.anchors): x, y = spot(a); out.append({'id': n*100+k, 'label_id': 24, 'x_pos': x-o[0]-4, 'y_pos': y-o[1]-6})
        for k, b in enumerate(l.chests): x, y = spot(b['spot']); dx, dy = self.shift[id(b)]; out.append({'id': n*100+50+k, 'label_id': LABELS[b.get('how') or b['kind']][0], 'x_pos': x+dx-o[0], 'y_pos': y+dy-o[1]})
        for k, f in enumerate(getattr(l, 'foes', ())): x, y = spot(f['spot']); dx, dy = self.shift[id(f)]; out.append({'id': n*100+30+k, 'label_id': 85, 'x_pos': x+dx-o[0], 'y_pos': y+dy-o[1]})
        out.append({'id': n*100+99, 'label_id': 950, 'x_pos': 1, 'y_pos': 1})
        return {'point_list': out, 'label_list': [{'id': i, 'name': name, 'parent_id': p} for i, name, p in LABELS.values()]+[{'id': 24, 'name': '界域定锚', 'parent_id': 2}, {'id': 950, 'name': '公告栏', 'parent_id': 3}]}
    def __call__(self, url):
        if self.off: raise OSError('沒有網路')
        u = urllib.parse.urlsplit(url); q = dict(urllib.parse.parse_qsl(u.query)); self.asked.append(u.path.split('/')[-1]+':'+str(q.get('map_id', q.get('point_id', ''))))
        if u.path.endswith('.png'):
            b = io.BytesIO(); picture(self.ids[int(u.path.split('/')[-1][:-4])].rows).save(b, 'PNG'); return b.getvalue()
        if u.path.endswith('map/tree'): data = self.tree()
        elif u.path.endswith('point/list'): data = self.points(int(q['map_id']))
        elif u.path.endswith('point/info'):
            n = int(q['point_id']); b = self.ids[n//100].chests[n % 100-50]; data = {'info': {'content': b.get('note', '位于此处角落。')}}
        elif u.path.endswith('map/info'):
            n = int(q['map_id']); im = picture(self.ids[n].rows); data = {'info': {'id': n, 'detail': json.dumps({'slices': [[{'url': f'https://example.test/{n}.png'}]], 'origin': self.origin, 'total_size': im.size, 'padding': [0, 0]})}}
        return json.dumps({'retcode': 0, 'message': 'OK', 'data': data}).encode()
