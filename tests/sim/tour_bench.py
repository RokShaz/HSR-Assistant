"""很多張隨機地圖：照官方座標開不開得完、要多久。python tour_bench.py 起 迄 [hard] [誤差]"""
import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import sys; sys.path.insert(0,HERE)
from test_tour import *
import math
def crates(g, land, seed, n=60):
    """小地圖和官方地圖上都看不到的箱子、欄杆；不會把路完全堵死。"""
    from maze import passable
    rng=random.Random(seed); w=g.world; old=w.free; keep=[(a[0]*3+1.5,a[1]*3+1.5) for a in land.anchors+[b['spot'] for b in land.chests]]
    boxes=[(rng.uniform(3,len(land.rows[0])*3),rng.uniform(3,len(land.rows)*3),rng.uniform(.5,1.0)) for _ in range(n*8)]; boxes=[b for b in boxes if old(b[0],b[1]) and all(math.hypot(b[0]-x,b[1]-y)>3.5 for x,y in keep)][:n]
    free=lambda x,y: old(x,y) and all(math.hypot(x-a,y-b)>r+.35 for a,b,r in boxes); ends=land.anchors+[b['spot'] for b in land.chests]
    while boxes and not all(passable(free,land.anchors[0],e) for e in ends): boxes.pop()
    land.free=free; return len(boxes)
if __name__=='__main__':
    hard='hard' in sys.argv; a=[x for x in sys.argv[1:] if x!='hard']; wrong=float(a[2]) if len(a)>2 else 5
    for seed in range(int(a[0]),int(a[1])):
        land_=wide(seed, size=(random.Random(seed).randint(40,80), random.Random(seed+99).randint(26,48))); t0=time.time(); clk,g,run,body,said,t,o=start([land_],wrong=wrong); k=0
        if hard:
            k=crates(g,land_,seed); was=g.travel
            g.world.free=land_.free
            import game as G; new=G.World.__init__
        run.stopped=limit(clk,1500)
        try: t.play(20)
        except BaseException as e: print('  ',type(e).__name__,e)
        got=opened(g); bad=[x for x in run.events if x[1] in ('走不過去','寶箱') and (x[1]!='寶箱' or x[2][2]!='open')]
        print(f'{seed:3d} 開 {len(got)}/10 最後一個 {got[-1][0] if got else 0:.0f} 秒 共 {clk.t-1000:.0f} 秒 傳送 {sum(x[1]=="傳送" for x in g.log)} 箱子 {k} 實際 {time.time()-t0:.0f} 秒', [b[2] for b in bad][:6], [b for _,b in said if '認不出' in b or '對不起' in b or '走不到' in b], flush=True)
