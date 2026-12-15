import http.server, sys
port = int(sys.argv[1]) if len(sys.argv) > 1 else 8712
logpath = sys.argv[2] if len(sys.argv) > 2 else "/tmp/agent247-fixture.log"
open(logpath, "w").close()
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.path
        with open(logpath, "a") as f:
            f.write(self.path + "\n")
        body = b'{"ok":true}'
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass
http.server.HTTPServer(('127.0.0.1', port), H).serve_forever()
