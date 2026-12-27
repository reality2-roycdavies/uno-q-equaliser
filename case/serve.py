"""Share only the offline model on the local network until Ctrl+C."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse
import ipaddress
import shutil
import socket
import subprocess

def local_address():
    # Prefer a physical network interface over Docker, VPN and loopback addresses.
    if shutil.which('ip'):
        import json
        links = json.loads(subprocess.check_output(['ip','-j','-4','addr','show','up']))
        for link in links:
            if link['ifname'].startswith(('en','eth','wl')):
                for info in link['addr_info']:
                    if info['scope']=='global':
                        return info['local']
    for addr in socket.gethostbyname_ex(socket.gethostname())[2]:
        if not ipaddress.ip_address(addr).is_loopback:
            return addr
    raise SystemExit('No LAN address found. Use --bind with this computer’s local IPv4 address.')

class Viewer(BaseHTTPRequestHandler):
    def do_HEAD(self):
        if self.path not in ('/', '/UNO-Q-viewer.html'):
            self.send_error(404)
            return False
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(self.server.page)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        return True

    def do_GET(self):
        if self.do_HEAD():
            self.wfile.write(self.server.page)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bind', help='local IPv4 address')
    parser.add_argument('--port', type=int, default=8765)
    args=parser.parse_args()
    addr = ipaddress.IPv4Address(args.bind or local_address())
    if addr.is_unspecified or addr.is_multicast:
        parser.error('Choose one local interface address.')
    with ThreadingHTTPServer((str(addr),args.port), Viewer) as server:
        server.page=Path(__file__).with_name('UNO-Q-viewer.html').read_bytes()
        url=f'http://{addr}:{server.server_port}/'
        print(f'Open {url} on the same network. Press Ctrl+C to stop sharing.',flush=True)
        if shutil.which('qrencode'):
            subprocess.run(['qrencode','-t','ANSIUTF8',url])
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__=='__main__':
    main()
