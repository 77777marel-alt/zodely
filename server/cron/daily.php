<?php
// Запуск раз в час из cron (php /srv/zodely/app/server/cron/daily.php). Только из командной строки.
// 1) Письмо через 30 дней с промокодом −20 % (одно на заказ, только после 9:00 по Афинам).
// 2) Удаление неоплаченных заявок старше 30 дней (данные рождения без оплаты не храним).
declare(strict_types=1);
if (PHP_SAPI !== 'cli') {
    http_response_code(404);
    exit;
}
require __DIR__ . '/../lib/zodely.php';
$c = zd_config();

$hour = (int)(new DateTime('now', new DateTimeZone('Europe/Athens')))->format('G');
$sent = 0;
if ($hour >= 9 && $hour < 21) {
    $done = array_column(zd_csv_read('followups.csv'), 'code');
    [$dmin, $dmax] = $c['followup_days'];
    foreach (zd_csv_read('paid.csv') as $p) {
        $age = (time() - strtotime($p['paid_at'])) / 86400;
        if ($age < $dmin || $age > $dmax || $p['code'] === '' || in_array($p['code'], $done, true)) {
            continue;
        }
        $o = zd_find_order($p['code']);
        if (!$o || zd_is_unsubscribed($o['email'])) {
            zd_csv_append('followups.csv', ['at', 'code', 'status'], ['at' => gmdate('c'), 'code' => $p['code'], 'status' => 'skipped']);
            continue;
        }
        $T = zd_t($o['lang']);
        $unsub = zd_unsub_url($o['email'], $o['lang']);
        $v = ['name' => $o['name'], 'product' => $T['names'][$o['product']] ?? '', 'coupon' => $c['followup_code'], 'unsub' => $unsub];
        $ok = zd_mail($o['email'], zd_fill($T['followup_subject'], $v), zd_fill($T['followup'], $v),
            ['List-Unsubscribe' => '<' . $unsub . '>']);
        if (!$ok) {
            continue;   // попробуем в следующий час
        }
        zd_csv_append('followups.csv', ['at', 'code', 'status'], ['at' => gmdate('c'), 'code' => $p['code'], 'status' => 'sent']);
        $done[] = $p['code'];
        $sent++;
    }
}

// Неоплаченные заявки старше 30 дней — удалить.
$paid = array_flip(array_column(zd_csv_read('paid.csv'), 'code'));
$path = zd_path('orders.csv');
$removed = 0;
if (is_file($path)) {
    // Переписываем на месте под той же блокировкой, что и order.php: заявка не потеряется.
    $fh = fopen($path, 'r+b');
    flock($fh, LOCK_EX);
    $head = fgetcsv($fh, 0, ',', '"', '\\');
    $keep = [];
    while (($r = fgetcsv($fh, 0, ',', '"', '\\')) !== false) {
        if (!$head || count($r) !== count($head)) { continue; }
        $row = array_combine($head, $r);
        if (strtotime($row['created']) < time() - 30 * 86400 && !isset($paid[$row['code']])) { $removed++; continue; }
        $keep[] = $r;
    }
    if ($removed) {
        ftruncate($fh, 0);
        rewind($fh);
        fputcsv($fh, $head, ',', '"', '\\');
        foreach ($keep as $r) { fputcsv($fh, $r, ',', '"', '\\'); }
        fflush($fh);
    }
    flock($fh, LOCK_UN);
    fclose($fh);
}
echo gmdate('c') . " followups sent: $sent, unpaid removed: $removed\n";
