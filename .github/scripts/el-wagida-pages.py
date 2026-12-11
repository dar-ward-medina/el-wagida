#!/usr/bin/env python3
"""El Wagida: prepare a Pages upload copy and test the served files."""
import argparse, concurrent.futures, re, subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

BEACON = re.compile(rb"<!-- Cloudflare Pages Analytics --><script defer src='https://static\.cloudflareinsights\.com/beacon\.min\.js' data-cf-beacon='\{[^']+\}'></script><!-- Cloudflare Pages Analytics -->")
RULES = {'_headers', '_redirects'}

def source_files():
    return [Path(p) for p in subprocess.check_output(['git','ls-files','-z']).decode().split('\0') if p and (Path(p).suffix.lower() in {'.html','.png','.jpg','.jpeg','.webp','.svg','.ico','.gif','.avif','.css','.js','.woff2'} and not p.startswith('.') and '__pycache__' not in p or p in RULES | {'robots.txt','sitemap.xml'})]

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def read(url):
    req = Request(url, headers={'User-Agent':'Mozilla/5.0', 'Accept':'*/*'})
    try:
        result = build_opener(NoRedirect()).open(req, timeout=15)
    except HTTPError as err:
        result = err
    with result:
        return result.status, result.headers, result.read()

def path_for(p):
    path = p.as_posix()
    if path.endswith('/index.html') or path == 'index.html':
        path = path[:-len('index.html')]
    elif path.endswith('.html'):
        path = path[:-len('.html')]
    return '/' + quote(path)

def prepare(files, out):
    if out.exists():
        raise SystemExit('Output directory already exists. Use a new empty path.')
    for p in files:
        data = p.read_bytes()
        if p.suffix == '.html':
            data, blocks = BEACON.subn(b'', data, count=1)
            if blocks != 1:
                raise SystemExit(f'{p}: missing the expected Pages Analytics block. Review intended HTML before publishing.')
        dest = out / p
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    print(f'Prepared {len(files)} files in {out}')

def verify(files, host):
    host = host.rstrip('/')
    def check(p):
        u = path_for(p)
        status, headers, data = read(host+u)
        if status != 200 or data != p.read_bytes() or p.suffix == '.html' and headers.get('Content-Type') != 'text/html; charset=utf-8':
            return f'{u}: HTTP {status}, expected exact file bytes and HTML Content-Type'
    def redirect(line):
        src, dst, code = line.split()
        status, headers, _ = read(host+src)
        if status != int(code) or urlsplit(headers.get('Location','')).path != dst:
            return f'{src}: expected {code} to {dst}'
    public = [p for p in files if p.as_posix() not in RULES]
    redirects = [s for s in Path('_redirects').read_text().splitlines() if s.strip() and not s.lstrip().startswith('#')]
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        failures = [x for x in [*pool.map(check, public), *pool.map(redirect, redirects)] if x]
    for u in ('/api/count','/el-wagida-parity-does-not-exist'):
        status, headers, data = read(host+u)
        if (status, headers.get('Content-Type'), data) != (200,'text/html; charset=utf-8',Path('index.html').read_bytes()):
            failures.append(f'{u}: not the existing homepage fallback behavior')
    if failures:
        raise SystemExit('\n'.join(failures))
    print(f'Passed: {len(public)} response bodies; {len(redirects)} redirects; counter and missing-path behavior.')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare','verify'))
    parser.add_argument('target')
    args = parser.parse_args()
    files = source_files()
    if not {'index.html','sitemap.xml','_headers','_redirects'}.issubset({str(p) for p in files}):
        raise SystemExit('Required El Wagida site and routing files are missing.')
    if args.mode == 'prepare':
        prepare(files, Path(args.target))
    else:
        verify(files, args.target)
