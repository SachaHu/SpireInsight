"""Loopback-only workbench. Each computation owns a disposable native engine."""
import argparse
import json
import gzip
from pathlib import Path
import multiprocessing as mp
import select
import socket
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .lab import HERE, archive, scan

SLOTS = threading.BoundedSemaphore(2)
FILES = {'/coach-panel.js':'coach-panel.js', '/coach-panel.css':'coach-panel.css',
         '/': 'index.html', '/style.css': 'style.css', '/app.js': 'app.js',
         '/review.js': 'review.js', '/study.js': 'study.js', '/lessons.js':'lessons.js',
         '/study.json': 'study.json', '/timeline.json': 'timeline.json', '/factor.json':'factor.json'}
MIME = {'html': 'text/html', 'js': 'text/javascript', 'css': 'text/css',
        'json': 'application/json'}


def compute(route, params):
    if route == '/ask-coach':
        from .coach_api import ask
        return ask(**params)
    if route == '/recheck':
        from .teach import recheck
        return recheck(**params)
    if route == '/scan':
        return scan(**params)
    if route == '/verify':
        from .timeline import verify
        return verify(**params)
    if route == '/compare':
        from .timeline import compare
        if not all(type(params.get(k)) is int for k in ['a','b','index','n']):
            raise ValueError('请求参数类型错误')
        if not 1 <= params['n'] <= 32 or type(params.get('short',False)) is not bool:
            raise ValueError('无效的样本或时域')
        return compare(**params)
    if route == '/teach':
        from .teach import explain
        return explain(**params)
    raise ValueError('未知任务')


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False).encode()


def worker(conn, route, params, trace_path=None):
    try:
        if trace_path is not None:
            from . import timeline
            from .batch import digest, encode as compact
            from tempfile import TemporaryDirectory
            scratch=TemporaryDirectory()
            timeline.TRACE=Path(scratch.name)/'timeline.json'
            timeline.TRACE.write_bytes(trace_path.read_bytes())
            if params.pop('trace_sha256',None)!=digest(compact(timeline.timeline())):
                raise ValueError('对局已更换，请刷新报告')
            route=route.replace('/review-','/')
        result=compute(route,params)
        conn.send((200, encode(result)))
    except Exception as exc:
        if route=='/ask-coach':
            from .coach_api import CoachError
            message = str(exc) if isinstance(exc,CoachError) else '分析失败，请刷新复盘并检查本机配置。'
        else:
            message = str(exc)[:300]
        conn.send((422, encode({'error':message})))
    finally:
        if 'scratch' in locals():
            scratch.cleanup()
        conn.close()


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, mime='application/json', compressed=False):
        self.send_response(code)
        self.send_header('Content-Type', mime+'; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        if compressed:
            self.send_header('Content-Encoding','gzip')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        host = self.headers.get('Host')
        return (host in {f'{ip}:{self.server.server_port}' for ip in ('127.0.0.1','localhost')}
                and self.headers.get('Origin') in (None, 'http://'+host))

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        if self.path == '/coach-status':
            from .coach_api import status
            return self.reply(200,encode(status()))
        if self.path == '/archive':
            return self.reply(200, encode(archive()))
        if self.path == '/identity':
            return self.reply(200,encode(self.server.identity))
        if self.path == '/coach':
            if not self.server.report:
                return self.reply(404,encode({'error':'尚未生成整局报告，请运行 SpireInsight.batch'}))
            return self.reply(200,self.server.report,compressed=True)
        if self.path=='/timeline.json' and self.server.directory!=HERE:
            if not self.server.report:
                return self.send_error(404)
            return self.reply(200,encode(json.loads(gzip.decompress(self.server.report))['trace']))
        name = FILES.get(self.path)
        if not name or not (HERE/name).is_file():
            return self.send_error(404)
        if self.path=='/' and getattr(self.server,'directory',HERE)!=HERE:
            html=(HERE/name).read_text('utf8').replace('<body>','<body data-local-run>')
            html=html.replace('>决策实验室</button>','>实验室示例</button>').replace('>策略研究</button>','>研究示例</button>')
            return self.reply(200,html.encode(),MIME['html'])
        self.reply(200, (HERE/name).read_bytes(), MIME[name.split('.')[-1]])

    def do_POST(self):
        if not self.allowed() or self.headers.get_content_type() != 'application/json':
            return self.send_error(403)
        if self.path=='/ask-coach' and self.headers.get('Origin')!='http://'+self.headers['Host']:
            return self.reply(403,encode({'error':'需要从本机工作台发起提问。'}))
        if self.path not in ('/ask-coach','/scan','/compare','/teach','/verify','/recheck','/review-compare','/review-verify'):
            return self.send_error(404)
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not 1 <= size <= (49152 if self.path=='/ask-coach' else 2048):
                raise ValueError
            params = json.loads(self.rfile.read(size))
            if type(params) is not dict:
                raise ValueError
        except (ValueError, RecursionError):
            return self.reply(400, encode({'error':'参数格式错误'}))
        if not SLOTS.acquire(timeout=1):
            return self.reply(429, encode({'error':'本机计算繁忙，请稍后重试'}))
        try:
            self.run_job(params)
        finally:
            SLOTS.release()

    def run_job(self, params):
        receiver, sender = mp.Pipe(duplex=False)
        trace_path=self.server.directory/'timeline.json' if self.path.startswith('/review-') or self.path=='/ask-coach' else None
        job = mp.Process(target=worker, args=(sender,self.path,params,trace_path),daemon=True)
        job.start()
        sender.close()
        try:
            deadline = time.monotonic()+(150 if self.path=='/ask-coach' else 900)
            while not receiver.poll(.1):
                if select.select([self.connection],[],[],0)[0] and not self.connection.recv(1,socket.MSG_PEEK):
                    return
                if time.monotonic() > deadline:
                    message = '教练分析超时，已停止。' if self.path=='/ask-coach' else '计算超过 15 分钟，请减少样本'
                    return self.reply(504,encode({'error':message}))
            self.reply(*receiver.recv())
        except EOFError:
            self.reply(500,encode({'error':'引擎意外退出，未取得结果'}))
        except ConnectionError:
            pass
        finally:
            receiver.close()
            if job.is_alive():
                job.terminate()
            job.join()


def review_payload(directory):
    from .coach import load
    from .notebook import lessons
    from .batch import digest
    directory=Path(directory).resolve()
    trace,report=load(directory)
    notes={}
    from . import brief
    guide=brief.compile_guide(trace,report)
    if directory==HERE:
        from . import horizon
        try:
            archive=horizon.archived(report)
            notes=lessons(trace,report,archive)
            guide['extended']=archive['extended']
        except (OSError,ValueError,KeyError,TypeError,IndexError):
            guide['warning']='展示局研究附件无法核对，已隐藏笔记及缺乏证据的战后比较。'
        brief.enrich(guide,trace,report)
    else:
        from . import import_guide
        import_guide.attach(guide,directory,trace,report)
    from .alignment import check
    from . import batch
    extended=guide.setdefault('extended',{})
    # The view has its own checksum, separate from the unchanged source archive.
    report['archive_checksum']=report.pop('checksum')
    for entry in report['longer']['results']:
        key=str(entry['index'])
        embedded=entry.pop('alignment',None)
        if key not in extended:
            extended[key]=embedded or check(entry)
        entry['summary']['endpoint_hp']=extended[key]['hp']
    report['checksum']=digest(batch.encode(report))
    identity=digest(encode([report['checksum'],notes,guide]))
    body=encode(dict(trace={**trace,'seed':str(trace['seed'])},report=report,notes=notes,guide=guide))
    return identity,gzip.compress(body,compresslevel=3)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--open', action='store_true')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--review-dir',type=Path,default=HERE)
    args = parser.parse_args()
    try:
        service = ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    except OSError:
        if not args.open or args.review_dir!=HERE:
            raise
        from http.client import HTTPConnection
        existing = HTTPConnection('127.0.0.1',args.port,timeout=2)
        existing.request('GET','/')
        response = existing.getresponse()
        if response.status != 200 or response.read(65536) != (HERE/'index.html').read_bytes():
            raise
        existing.request('GET','/identity')
        response=existing.getresponse()
        if response.status==200 and json.loads(response.read())==review_payload(HERE)[0]:
            webbrowser.open(f'http://127.0.0.1:{args.port}/#replay')
            raise SystemExit
        print('旧工作台仍在使用原端口，本次改用本机空闲端口。')
        service=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    with service as server:
        server.directory=args.review_dir.resolve()
        server.report=None
        server.identity=None
        if (server.directory/'coach.json.gz').is_file():
            server.identity,server.report=review_payload(server.directory)
        elif server.directory!=HERE:
            parser.error('找不到指定对局的 coach.json.gz')
        url = f'http://127.0.0.1:{server.server_port}/#replay'
        print(url, flush=True)
        if args.open:
            webbrowser.open(url)
        server.serve_forever()
