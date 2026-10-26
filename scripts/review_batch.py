#!/usr/bin/env python3
"""Serve the shared local session-review page on its own."""
import argparse
import json
import mimetypes
import sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fbn.companion.batch_review import Batch, ReviewService, DEFAULT_FOLDER, PAGE


def make_server(batch, port):
    service = ReviewService(batch)
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, value, mime='application/json'):
            data = json.dumps(value).encode() if mime == 'application/json' else value
            self.send_response(status)
            self.send_header('Content-Type', mime + '; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(data)

        def authorized(self):
            return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'

        def do_GET(self):
            if not self.authorized():
                return self.reply(403, {'error': 'Local access only.'})
            try:
                assets = {'/': PAGE, **{'/batch-review/'+n: PAGE.parent/n for n in ('review.js', 'review.css', 'panel.html', 'standalone.js')}}
                if self.path in assets:
                    path = assets[self.path]
                    return self.reply(200, path.read_bytes(), mimetypes.guess_type(path)[0])
                self.reply(200, service.get(self.path))
            except (KeyError, ValueError, OSError) as exc:
                self.reply(400, {'error': str(exc)})

        def do_POST(self):
            if not self.authorized() or self.headers.get('X-Review-Token') != service.token:
                return self.reply(403, {'error': 'Reload this local review page.'})
            try:
                size = int(self.headers.get('Content-Length', 0))
                if not 0 < size < 10000:
                    raise ValueError('Invalid request size')
                self.reply(200, service.post(self.path, json.loads(self.rfile.read(size))))
            except (KeyError, ValueError, OSError, TypeError) as exc:
                self.reply(400, {'error': str(exc)})
    return HTTPServer(('127.0.0.1', port), Handler)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, nargs='?', default=DEFAULT_FOLDER)
    parser.add_argument('--port', type=int, default=8786)
    args = parser.parse_args()
    server = make_server(Batch(args.folder), args.port)
    print(f'Batch review: http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
