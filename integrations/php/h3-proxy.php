<?php
/**
 * H3 Gateway — proxy server-side untuk hosting PHP (cPanel, Laravel public/, WordPress, dll).
 *
 * Gunanya:
 *  1. API key gateway TIDAK pernah dikirim ke browser.
 *  2. Web Anda (HTTPS) bisa memanggil gateway Vast yang hanya HTTP (server-ke-server, tanpa mixed-content).
 *  3. Tempat Anda menambah login/kuota/billing pengguna sendiri (lihat fungsi authorize_user()).
 *
 * Pasang: salin file ini ke web Anda, mis. https://web-anda.com/h3-proxy.php
 *   Platform/SDK cukup diarahkan ke baseUrl = "https://web-anda.com/h3-proxy.php"
 *   (path diteruskan lewat PATH_INFO, mis. /h3-proxy.php/v1/video).
 * Konfigurasi lewat environment variable atau ubah konstanta di bawah.
 */

$GATEWAY_URL = getenv('H3_GATEWAY_URL') ?: 'http://IP_VAST:PORT';   // URL gateway (tanpa / di akhir)
$GATEWAY_KEY = getenv('H3_GATEWAY_KEY') ?: 'ISI_API_KEY_GATEWAY';
$ALLOWED_ORIGIN = getenv('H3_ALLOWED_ORIGIN') ?: '*';               // mis. https://web-anda.com
$ALLOWED_PATHS = '#^/(health|files/[^/]+|v1/(models|video|image/edit|image/generate|jobs(/[A-Za-z0-9_]+)?))$#';

function authorize_user(): bool {
    // TODO: cek sesi login / kuota pengguna Anda di sini. Kembalikan false untuk menolak.
    return true;
}

header('Access-Control-Allow-Origin: ' . $ALLOWED_ORIGIN);
header('Access-Control-Allow-Headers: Content-Type, Authorization');
header('Access-Control-Allow-Methods: GET, POST, DELETE, OPTIONS');
if ($_SERVER['REQUEST_METHOD'] === 'OPTIONS') { http_response_code(204); exit; }

$path = $_SERVER['PATH_INFO'] ?? ($_GET['path'] ?? '/health');
if (!preg_match($ALLOWED_PATHS, $path)) { http_response_code(404); echo json_encode(['error' => 'path tidak diizinkan']); exit; }
if (!authorize_user()) { http_response_code(403); echo json_encode(['error' => 'tidak diizinkan']); exit; }

$query = $_GET; unset($query['path']);
$url = $GATEWAY_URL . $path . ($query ? '?' . http_build_query($query) : '');
$method = $_SERVER['REQUEST_METHOD'];
$ch = curl_init($url);
$headers = ['X-API-Key: ' . $GATEWAY_KEY];

if ($method === 'POST') {
    $ctype = $_SERVER['CONTENT_TYPE'] ?? '';
    if (stripos($ctype, 'multipart/form-data') !== false) {
        $fields = $_POST;
        foreach ($_FILES as $name => $f) {
            if (is_array($f['tmp_name'])) {
                foreach ($f['tmp_name'] as $i => $tmp) {
                    if ($f['error'][$i] === UPLOAD_ERR_OK) $fields["{$name}[{$i}]"] = new CURLFile($tmp, $f['type'][$i], $f['name'][$i]);
                }
            } elseif ($f['error'] === UPLOAD_ERR_OK) {
                $fields[$name] = new CURLFile($f['tmp_name'], $f['type'], $f['name']);
            }
        }
        curl_setopt($ch, CURLOPT_POSTFIELDS, build_multipart($fields, $headers));
    } else {
        $headers[] = 'Content-Type: application/json';
        curl_setopt($ch, CURLOPT_POSTFIELDS, file_get_contents('php://input'));
    }
}
curl_setopt_array($ch, [
    CURLOPT_CUSTOMREQUEST => $method, CURLOPT_HTTPHEADER => $headers, CURLOPT_RETURNTRANSFER => true,
    CURLOPT_HEADER => true, CURLOPT_TIMEOUT => 600, CURLOPT_CONNECTTIMEOUT => 10,
]);
$resp = curl_exec($ch);
if ($resp === false) { http_response_code(502); echo json_encode(['error' => 'gateway tidak bisa dihubungi: ' . curl_error($ch)]); exit; }
$status = curl_getinfo($ch, CURLINFO_HTTP_CODE);
$hsize = curl_getinfo($ch, CURLINFO_HEADER_SIZE);
$rawHeaders = substr($resp, 0, $hsize);
$body = substr($resp, $hsize);
curl_close($ch);

http_response_code($status);
foreach (explode("\r\n", $rawHeaders) as $h) {
    if (preg_match('/^(content-type|content-disposition|cache-control):/i', $h)) header($h);
}
// URL hasil (…/files/xxx?exp=&sig=) diarahkan lewat proxy ini agar web HTTPS tetap aman
$self = (isset($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off' ? 'https' : 'http') . '://' . $_SERVER['HTTP_HOST'] . $_SERVER['SCRIPT_NAME'];
if (stripos($rawHeaders, 'application/json') !== false) {
    $body = preg_replace('#https?://[^"\s]+?/files/#', $self . '/files/', $body);
}
echo $body;

/** Multipart manual agar field berulang ("images" beberapa kali) didukung. */
function build_multipart(array $fields, array &$headers): string {
    $b = '----h3' . bin2hex(random_bytes(8));
    $out = '';
    foreach ($fields as $k => $v) {
        $name = preg_replace('/\[\d+\]$/', '', $k);
        $out .= "--$b\r\n";
        if ($v instanceof CURLFile) {
            $out .= "Content-Disposition: form-data; name=\"$name\"; filename=\"" . basename($v->getPostFilename()) . "\"\r\n";
            $out .= "Content-Type: " . ($v->getMimeType() ?: 'application/octet-stream') . "\r\n\r\n" . file_get_contents($v->getFilename()) . "\r\n";
        } else {
            $out .= "Content-Disposition: form-data; name=\"$name\"\r\n\r\n$v\r\n";
        }
    }
    $headers[] = "Content-Type: multipart/form-data; boundary=$b";
    return $out . "--$b--\r\n";
}
