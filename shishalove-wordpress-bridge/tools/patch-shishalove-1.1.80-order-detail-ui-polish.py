#!/usr/bin/env python3
from pathlib import Path
import hashlib
import sys

if len(sys.argv) != 2:
    raise SystemExit('usage: patch-shishalove-1.1.80-order-detail-ui-polish.py <extracted-plugin-dir>')

root = Path(sys.argv[1]).resolve()
php_path = root / 'shishalove-app-bridge.php'
merchant_path = root / 'assets' / 'merchant.js'
customer_path = root / 'assets' / 'customer.js'
css_path = root / 'assets' / 'bridge.css'

for p in (php_path, merchant_path, customer_path, css_path):
    if not p.is_file():
        raise SystemExit(f'missing required file: {p}')

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

EXPECTED = {
    'php': '27f4529184855a16adb10f4821ddd7ce711e616f39fbbc95facd98af65f9576d',
    'merchant': '75199eb14e4425ab106abf89dafe62a888aed0efa979a866e21286025a42ed87',
    'customer': 'bc3d794decaae688ae97ae3a19ff520b9fc71cefa8c332f8aab0d7372818b5d4',
    'css': '334deb8a9b468b930499a17dcf848c879ffd61231a30e3050f1f0f18f8eb2999',
}
actual = {
    'php': sha(php_path),
    'merchant': sha(merchant_path),
    'customer': sha(customer_path),
    'css': sha(css_path),
}
if actual != EXPECTED:
    raise SystemExit('baseline hash mismatch: ' + repr(actual))

php = php_path.read_text(encoding='utf-8')
if 'Version: 1.1.80' not in php or "define('SLB_VERSION', '1.1.80')" not in php:
    raise SystemExit('Bridge 1.1.80 version lock missing')

css = css_path.read_text(encoding='utf-8')

old_back = '.slm-order-panel-head button{border:0;background:#fff;font-size:30px;text-align:left}.slm-order-panel-head h2{margin:0;text-align:center;font-size:22px}'
new_back = '.slm-order-panel-head button{border:0;background:#fff;font-size:30px;text-align:left}.slm-order-panel-head button[data-act="close-order"]{width:48px;height:48px;min-width:48px;min-height:48px;padding:0;border-radius:12px;background:#f3f3f4;color:#111;display:flex;align-items:center;justify-content:center;font-size:38px;font-weight:900;line-height:1;text-align:center}.slm-order-panel-head h2{margin:0;text-align:center;font-size:22px}'
if css.count(old_back) != 1:
    raise SystemExit(f'back-arrow anchor expected once, got {css.count(old_back)}')
css = css.replace(old_back, new_back, 1)

old_line = '.slm-order-line{display:grid;grid-template-columns:54px 1fr;gap:12px;align-items:center;padding:11px 0;border-bottom:1px solid #eee}.slm-order-line img{width:54px;height:54px;object-fit:contain}.slm-order-total'
new_line = '.slm-order-line{display:grid;grid-template-columns:54px 1fr;gap:12px;align-items:center;padding:11px 0;border-bottom:1px solid #eee}.slm-order-line img{width:54px;height:54px;object-fit:contain}.slm-order-line>div>b{display:block;font-size:17px;line-height:1.3;font-weight:900;color:#111}.slm-order-line>div>.slm-muted{margin-top:4px;font-size:16px;line-height:1.35;font-weight:800;color:#505054}.slm-order-total'
if css.count(old_line) != 1:
    raise SystemExit(f'order-item anchor expected once, got {css.count(old_line)}')
css = css.replace(old_line, new_line, 1)

css_path.write_text(css, encoding='utf-8')

OUTPUT = {
    'php': EXPECTED['php'],
    'merchant': EXPECTED['merchant'],
    'customer': EXPECTED['customer'],
    'css': '0bafc63455757abc263e27e800705b442cd8563570c139c21d0389624516a708',
}
actual_out = {
    'php': sha(php_path),
    'merchant': sha(merchant_path),
    'customer': sha(customer_path),
    'css': sha(css_path),
}
if actual_out != OUTPUT:
    raise SystemExit('output hash mismatch: ' + repr(actual_out))

print('Bridge 1.1.80 Order Detail UI polish PASS')
