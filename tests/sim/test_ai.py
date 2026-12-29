import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import base64, io, json, threading, sys; sys.path.insert(0, HERE)
from http.server import BaseHTTPRequestHandler, HTTPServer
from story import *
from test_quest import make, limit
from bot.ai import Helper
from bot.quest import Quests


def test_ai_solves_puzzle():
    """兩種介面格式都用真的 HTTP 走一遍：第一次回怪東西、第二次走路、第三次點機關。"""
    for path in ('', '/v1'):
        clk, g, run, body, said = make(); main, cat = demo(g); run.stopped = limit(clk, 900); seen = []
        steps = iter(['我看看……', '好的 {"action":"walk","angle":0,"seconds":1,"note":"靠近一點"}', json.dumps(dict(action='tap', x=500, y=200, note='按下機關'))])
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers['Content-Length']))); seen.append((self.path, dict(self.headers), b)); t = next(steps, '{"action":"player"}')
                part = b['messages'][0]['content'][0]['source']['data'] if not path else b['messages'][1]['content'][1]['image_url']['url'].split(',')[1]
                im = Image.open(io.BytesIO(base64.b64decode(part))); assert im.size == (1120, 504), im.size
                if 'tap' in t: main.next()
                r = json.dumps({'content': [{'type': 'thinking', 'thinking': ''}, {'type': 'text', 'text': t}]} if not path else {'choices': [{'message': {'content': t}}]}).encode()
                self.send_response(200); self.send_header('Content-Length', str(len(r))); self.end_headers(); self.wfile.write(r)
        s = HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
        helper = Helper('key-123', 'test-model', f'http://127.0.0.1:{s.server_port}{path}' if path else '')
        if not path:
            import bot.ai; bot.ai.CLAUDE = f'http://127.0.0.1:{s.server_port}/messages'
        # 直接跳到機關那一步
        main.tracked = True; g.quest = main; main.i = 3; g.world = World(MAP, at(6, 2), 0)
        q = Quests(body, helper); q.kind = 'main'
        for n in range(400):                       # 會先在附近走一圈，找不到能互動的才問 AI
            v = body.look(); k = q.respond.step(v)
            if k is None:
                try: q._world(v)
                except Exception as e: print(said[-8:], type(e), seen and len(seen), g.world.x, g.world.y, main.i); raise
            if main.i > 3: break
        print([b for _, b in said][-6:]); assert main.i == 4 and len(seen) == 3
        h = {k.lower(): v for k, v in seen[0][1].items()}; assert h.get('authorization') == 'Bearer key-123' and bool(h.get('anthropic-version')) == (not path)
        s.shutdown()


def test_ai_bad_key():
    import urllib.error
    clk, g, run, body, said = make(); demo(g)
    def send(*a): raise urllib.error.HTTPError('u', 401, 'x', {}, None)
    assert Helper('k', send=send).solve(body, __import__('bot.respond', fromlist=['x']).Responder(body), 'x', lambda v: False) is False and '金鑰不對' in said[-1][1]


def test_ai_cannot_spend():
    from bot.agent import Agent; from bot import words as W
    for text, out in (('確定要花費星瓊購買嗎？', True), ('是否消耗160星瓊兌換1張星軌專票？', True), ('星瓊不足，是否前往儲值？', True), ('是否使用1個燃料恢復開拓力', True), ('NT$ 490 立即購買', True),
                      ('是否消耗歡慶旋律兌換星瓊？', False), ('使用活動代幣換取星瓊x20', False), ('完成後可獲得星瓊x100，是否開始挑戰？', False)): assert W.spends(W.fold(text)) == out, text
    clk, g, run, body, said = make(); demo(g); out = []
    g.popup = Popup('確定要花費星瓊購買嗎？', lambda: out.append('買'), lambda: (out.append('取消'), setattr(g, 'popup', None)))
    v = body.look(); yes = body.button(v, W.CONFIRM); a = Agent(body, Helper('k', send=lambda *x: {'content': [{'type': 'text', 'text': '{"do":[{"a":"tap","id":%d}]}' % (1+[t.text for t in v.texts].index(yes.text))}]})); a.start('x', 'x')
    print(a.turn(v), a.past); assert out == ['取消'] and '已經改按取消' in a.past[0]


def test_ai_says_why():
    """AI 那邊不接受的時候要說得出原因，而且金鑰不會被寫出來；再試也沒用的就不再問。"""
    from bot.ai import reason, Refused
    for code, text, want, stop in ((400, 'Your credit balance is too low to access the Anthropic API.', '餘額不夠', True), (400, 'API key not valid. Please pass a valid API key.', '金鑰不對', True), (404, 'model: claude-x', '模型名稱不對', True),
                                   (400, 'This model does not support image input', '看不懂圖', True), (429, 'rate limited', '太忙', False), (529, 'Overloaded', '暫時出問題', False), (400, 'max_tokens: must be positive', 'max_tokens', True), (402, '', '付款', True)):
        say, useless = reason(Refused(code, text)); assert want in say and useless is stop, (code, text, say, useless)
    answers = {'/bad/chat/completions': (400, [{'error': {'code': 400, 'message': 'API key not valid. Please pass a valid API key.', 'status': 'INVALID_ARGUMENT'}}]), '/low/chat/completions': (400, {'type': 'error', 'error': {'type': 'invalid_request_error', 'message': 'Your credit balance is too low'}}),
               '/odd/chat/completions': (400, 'not json'), '/ok/chat/completions': (200, {'choices': [{'message': {'content': 'OK'}}]})}
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            b = json.loads(self.rfile.read(int(self.headers['Content-Length']))); im = Image.open(io.BytesIO(base64.b64decode(b['messages'][1]['content'][1]['image_url']['url'].split(',')[1]))); im.load(); code, r = answers[self.path]; r = (r if isinstance(r, str) else json.dumps(r)).encode()
            self.send_response(code); self.send_header('Content-Length', str(len(r))); self.end_headers(); self.wfile.write(r)
    s = HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=s.serve_forever, daemon=True).start(); at = lambda p: Helper('sk-secret', 'm', f'http://127.0.0.1:{s.server_port}/{p}').test()
    assert at('ok') == '' and '金鑰不對' in at('bad') and '餘額' in at('low') and 'not json' in at('odd')
    clk, g, run, body, said = make(); demo(g); h = Helper('sk-secret', 'm', f'http://127.0.0.1:{s.server_port}/low'); assert h.solve(body, __import__('bot.respond', fromlist=['x']).Responder(body), 'x', lambda v: False) is False
    assert h.used == 1 and not h.ready and any('餘額' in b for _, b in said) and not any('sk-secret' in str(x) for x in (*said, *run.events)); s.shutdown()


def test_ai_workspace():
    """整個組織共用的 Claude 金鑰要說是哪個工作區：接在金鑰後面填就好；沒填的話錯誤訊息要教怎麼填。"""
    from bot.ai import reason, Refused
    heads = []; send = lambda url, head, body: (heads.append(head), {'content': [{'type': 'text', 'text': 'OK'}]})[1]
    for typed in ('sk-ant-abc wrkspc_01AbC', 'sk-ant-abc', ' sk-ant-abc  wrkspc_01AbC '): assert Helper(typed, send=send).test() == ''
    assert [h['authorization'] for h in heads] == ['Bearer sk-ant-abc']*3 and [h.get('anthropic-workspace-id') for h in heads] == ['wrkspc_01AbC', None, 'wrkspc_01AbC']
    say, useless = reason(Refused(400, 'anthropic-workspace-id: header is required for organization-scoped API keys')); assert useless and 'wrkspc_' in say
