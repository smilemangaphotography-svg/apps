#!/usr/bin/env python3
from pathlib import Path
import hashlib
import subprocess
import sys

if len(sys.argv) != 2:
    raise SystemExit('usage: patch-shishalove-1.1.80-single-attachment-upload.py <extracted-plugin-dir>')
root = Path(sys.argv[1]).resolve()
php_path = root / 'shishalove-app-bridge.php'
js_path = root / 'assets' / 'merchant.js'
customer_path = root / 'assets' / 'customer.js'
css_path = root / 'assets' / 'bridge.css'
for p in (php_path, js_path, customer_path, css_path):
    if not p.is_file():
        raise SystemExit(f'missing required file: {p}')

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

EXPECTED = {
    'php': '862b02499229063509ea010afa1c8849126f9f5695ba59f7dda81f263f992642',
    'merchant': 'fb2844006cd5cfdd455baac2e507dcf85552f20f30543a6d9ef745413a457680',
    'customer': 'bc3d794decaae688ae97ae3a19ff520b9fc71cefa8c332f8aab0d7372818b5d4',
    'css': '334deb8a9b468b930499a17dcf848c879ffd61231a30e3050f1f0f18f8eb2999',
}
actual = {'php': sha(php_path), 'merchant': sha(js_path), 'customer': sha(customer_path), 'css': sha(css_path)}
if actual != EXPECTED:
    raise SystemExit('baseline hash mismatch: ' + repr(actual))

php = php_path.read_text(encoding='utf-8')
js = js_path.read_text(encoding='utf-8')
if 'Version: 1.1.80' not in php or "define('SLB_VERSION', '1.1.80')" not in php:
    raise SystemExit('Bridge 1.1.80 version lock missing')

old_find = '''function slb_find_merchant_media_by_source_hash($hash, $exclude_id = 0) {
    $hash = strtolower(trim((string) $hash));
    if (!preg_match('/^[a-f0-9]{64}$/', $hash)) { return 0; }
    $args = array(
        'post_type' => 'attachment',
        'post_status' => 'inherit',
        'post_mime_type' => 'image',
        'posts_per_page' => 5,
        'orderby' => 'ID',
        'order' => 'ASC',
        'fields' => 'ids',
        'meta_query' => array(array('key' => '_slb_merchant_source_sha256', 'value' => $hash, 'compare' => '=')),
    );
    if ($exclude_id) { $args['post__not_in'] = array(absint($exclude_id)); }
    $ids = get_posts($args);
    return $ids ? absint($ids[0]) : 0;
}
'''
new_find = '''function slb_merchant_media_is_canonical($id) {
    $id = absint($id);
    if (!$id || get_post_type($id) !== 'attachment' || strpos((string) get_post_mime_type($id), 'image/') !== 0) { return false; }
    if (get_post_meta($id, '_slb_product_artwork_600_watermark', true) !== '1') { return false; }
    $meta = wp_get_attachment_metadata($id);
    return is_array($meta) && (int) ($meta['width'] ?? 0) === 600 && (int) ($meta['height'] ?? 0) === 600;
}

function slb_find_merchant_media_by_source_hash($hash, $exclude_id = 0) {
    $hash = strtolower(trim((string) $hash));
    if (!preg_match('/^[a-f0-9]{64}$/', $hash)) { return 0; }
    $args = array(
        'post_type' => 'attachment',
        'post_status' => 'inherit',
        'post_mime_type' => 'image',
        'posts_per_page' => 20,
        'orderby' => 'ID',
        'order' => 'ASC',
        'fields' => 'ids',
        'meta_query' => array(array('key' => '_slb_merchant_source_sha256', 'value' => $hash, 'compare' => '=')),
    );
    if ($exclude_id) { $args['post__not_in'] = array(absint($exclude_id)); }
    foreach ((array) get_posts($args) as $candidate_id) {
        $candidate_id = absint($candidate_id);
        if ($candidate_id && slb_merchant_media_is_canonical($candidate_id)) { return $candidate_id; }
    }
    return 0;
}

function slb_merchant_media_upload_lock_key($hash) {
    return '_slb_merchant_upload_' . substr(hash('sha256', strtolower((string) $hash)), 0, 40);
}

function slb_acquire_merchant_media_upload_lock($hash) {
    $key = slb_merchant_media_upload_lock_key($hash);
    $started = microtime(true);
    while ((microtime(true) - $started) < 8.0) {
        $existing_id = slb_find_merchant_media_by_source_hash($hash);
        if ($existing_id) { return array('existing_id' => $existing_id); }
        $stamp = (int) get_option($key, 0);
        if ($stamp > 0 && (time() - $stamp) > 45) {
            delete_option($key);
            $stamp = 0;
        }
        if ($stamp <= 0 && add_option($key, (string) time(), '', 'no')) {
            $existing_id = slb_find_merchant_media_by_source_hash($hash);
            if ($existing_id) {
                delete_option($key);
                return array('existing_id' => $existing_id);
            }
            return array('lock_key' => $key);
        }
        usleep(100000);
    }
    $existing_id = slb_find_merchant_media_by_source_hash($hash);
    if ($existing_id) { return array('existing_id' => $existing_id); }
    return new WP_Error('upload_in_progress', 'This image is already being processed. Please try again.', array('status' => 409));
}

function slb_release_merchant_media_upload_lock($key) {
    if ($key !== '') { delete_option($key); }
}
'''
if php.count(old_find) != 1:
    raise SystemExit(f'source-hash helper anchor expected once, got {php.count(old_find)}')
php = php.replace(old_find, new_find, 1)

start = php.index('function slb_upload_merchant_media($request) {')
brace = php.index('{', start)
depth = 0
end = None
for i in range(brace, len(php)):
    if php[i] == '{': depth += 1
    elif php[i] == '}':
        depth -= 1
        if depth == 0:
            end = i + 1
            break
if end is None:
    raise SystemExit('upload function end not found')
new_upload = '''function slb_upload_merchant_media($request) {
    if (empty($_FILES['file']) || !is_array($_FILES['file'])) {
        return new WP_Error('missing_file', 'No image was supplied', array('status' => 400));
    }
    $tmp = isset($_FILES['file']['tmp_name']) ? (string) $_FILES['file']['tmp_name'] : '';
    $source_hash = slb_merchant_media_source_hash($tmp);
    $lock_key = '';

    if ($source_hash !== '') {
        $existing_id = slb_find_merchant_media_by_source_hash($source_hash);
        if ($existing_id) {
            $existing = slb_merchant_media_payload($existing_id);
            if ($existing) { $existing['deduplicated'] = true; return $existing; }
        }
        $lock = slb_acquire_merchant_media_upload_lock($source_hash);
        if (is_wp_error($lock)) { return $lock; }
        if (!empty($lock['existing_id'])) {
            $existing = slb_merchant_media_payload(absint($lock['existing_id']));
            if ($existing) { $existing['deduplicated'] = true; return $existing; }
        }
        $lock_key = isset($lock['lock_key']) ? (string) $lock['lock_key'] : '';
    }

    try {
        require_once ABSPATH . 'wp-admin/includes/file.php';
        require_once ABSPATH . 'wp-admin/includes/media.php';
        require_once ABSPATH . 'wp-admin/includes/image.php';
        $id = media_handle_upload('file', 0, array(), array('test_form' => false));
        if (is_wp_error($id)) { return $id; }
        $id = absint($id);
        if ($source_hash !== '') { update_post_meta($id, '_slb_merchant_source_sha256', $source_hash); }
        if (!slb_prepare_product_artwork($id)) {
            wp_delete_attachment($id, true);
            return new WP_Error('watermark_failed', 'The ShishaLove watermark could not be applied', array('status' => 500));
        }
        if ($source_hash !== '') {
            $canonical_id = slb_find_merchant_media_by_source_hash($source_hash);
            if ($canonical_id && $canonical_id !== $id) {
                wp_delete_attachment($id, true);
                $existing = slb_merchant_media_payload($canonical_id);
                if ($existing) { $existing['deduplicated'] = true; return $existing; }
            }
        }
        $row = slb_merchant_media_payload($id);
        if (!$row) {
            wp_delete_attachment($id, true);
            return new WP_Error('media_payload_failed', 'Uploaded media could not be loaded', array('status' => 500));
        }
        $row['watermarked'] = true;
        $row['deduplicated'] = false;
        return $row;
    } finally {
        slb_release_merchant_media_upload_lock($lock_key);
    }
}'''
php = php[:start] + new_upload + php[end:]

old_decl = 'var merchantMediaUploads={};'
new_decl = "var merchantMediaUploads=typeof WeakMap==='function'?new WeakMap():null;"
if js.count(old_decl) != 1:
    raise SystemExit(f'client upload map anchor expected once, got {js.count(old_decl)}')
js = js.replace(old_decl, new_decl, 1)
old_js = "function uploadMerchantMedia(file){var key=[file&&file.name||'',file&&file.size||0,file&&file.lastModified||0,file&&file.type||''].join('|');if(merchantMediaUploads[key])return merchantMediaUploads[key];var fd=new FormData();fd.append('file',file,file.name||'product-image.jpg');var h={};if(CFG.restNonce)h['X-WP-Nonce']=CFG.restNonce;var req=fetch(CFG.rest+'merchant/media',{method:'POST',credentials:'same-origin',headers:h,body:fd}).then(function(r){if(!r.ok)return r.text().then(function(raw){var d={};try{d=raw?JSON.parse(raw):{};}catch(e){}var er=new Error(d&&d.message?d.message:('Media HTTP '+r.status));er.status=r.status;throw er;});return r.json();});merchantMediaUploads[key]=req;return req.then(function(v){delete merchantMediaUploads[key];return v;},function(e){delete merchantMediaUploads[key];throw e;});}"
new_js = "function uploadMerchantMedia(file){if(merchantMediaUploads&&file&&merchantMediaUploads.has(file))return merchantMediaUploads.get(file);var fd=new FormData();fd.append('file',file,file.name||'product-image.jpg');var h={};if(CFG.restNonce)h['X-WP-Nonce']=CFG.restNonce;var req=fetch(CFG.rest+'merchant/media',{method:'POST',credentials:'same-origin',headers:h,body:fd}).then(function(r){if(!r.ok)return r.text().then(function(raw){var d={};try{d=raw?JSON.parse(raw):{};}catch(e){}var er=new Error(d&&d.message?d.message:('Media HTTP '+r.status));er.status=r.status;throw er;});return r.json();});if(merchantMediaUploads&&file)merchantMediaUploads.set(file,req);return req.then(function(v){if(merchantMediaUploads&&file)merchantMediaUploads.delete(file);return v;},function(e){if(merchantMediaUploads&&file)merchantMediaUploads.delete(file);throw e;});}"
if js.count(old_js) != 1:
    raise SystemExit(f'client upload function anchor expected once, got {js.count(old_js)}')
js = js.replace(old_js, new_js, 1)

php_path.write_text(php, encoding='utf-8')
js_path.write_text(js, encoding='utf-8')

OUTPUT = {
    'php': '32ba4cbd907f167661eb5f62543d50a77e007424a24c94e435da4ee0c2ac7183',
    'merchant': 'ddd8be050e59d0b1cde9fb7117667230fdf40e886ad5d33e504ed6526feb144a',
    'customer': EXPECTED['customer'],
    'css': EXPECTED['css'],
}
actual_out = {'php': sha(php_path), 'merchant': sha(js_path), 'customer': sha(customer_path), 'css': sha(css_path)}
if actual_out != OUTPUT:
    raise SystemExit('output hash mismatch: ' + repr(actual_out))
subprocess.check_call(['php', '-l', str(php_path)])
subprocess.check_call(['node', '--check', str(js_path)])
print('Bridge 1.1.80 single-attachment media upload patch PASS')
