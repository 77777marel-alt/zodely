<?php
// Отписка от письма через 30 дней (одна ссылка, без входа).
declare(strict_types=1);
require __DIR__ . '/../lib/zodely.php';

$lang = in_array($_GET['l'] ?? '', ZD_LANGS, true) ? $_GET['l'] : 'es';
$email = mb_substr(trim((string)($_GET['e'] ?? '')), 0, 120);
$token = (string)($_GET['t'] ?? '');
$T = zd_t($lang);
if (!filter_var($email, FILTER_VALIDATE_EMAIL) || !hash_equals(zd_unsub_token($email), $token)) {
    zd_page($lang, 'Zodely', [$T['unsub_bad']], null, 400);
    exit;
}
if (!zd_is_unsubscribed($email)) {
    zd_csv_append('unsubscribed.csv', ['at', 'email'], ['at' => gmdate('c'), 'email' => strtolower($email)]);
}
zd_page($lang, 'Zodely', [$T['unsub_done']]);
