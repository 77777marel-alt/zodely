<?php
// Stripe сообщает об оплате: письмо клиенту «заказ принят», письмо Максиму с данными заказа.
// Секрет whsec_… лежит в secrets/stripe-webhook-secret.txt (0600), его вставляет Максим.
declare(strict_types=1);
require __DIR__ . '/../lib/zodely.php';

$secret = zd_secret('stripe-webhook-secret.txt');
if ($secret === '') {
    http_response_code(500);
    exit('secret missing');
}

$payload = (string)file_get_contents('php://input');
$sig = $_SERVER['HTTP_STRIPE_SIGNATURE'] ?? '';

// Проверка подписи Stripe (схема v1, HMAC-SHA256 от "t.payload", допуск 5 минут).
$t = null;
$v1 = [];
foreach (explode(',', $sig) as $part) {
    [$k, $v] = array_pad(explode('=', trim($part), 2), 2, '');
    if ($k === 't') {
        $t = (int)$v;
    } elseif ($k === 'v1') {
        $v1[] = $v;
    }
}
$expected = hash_hmac('sha256', $t . '.' . $payload, $secret);
$valid = $t !== null && abs(time() - $t) <= 300;
if ($valid) {
    $valid = false;
    foreach ($v1 as $s) {
        if (hash_equals($expected, $s)) {
            $valid = true;
        }
    }
}
if (!$valid) {
    http_response_code(400);
    exit('signature');
}

$event = json_decode($payload, true);
$type = $event['type'] ?? '';
if (!in_array($type, ['checkout.session.completed', 'checkout.session.async_payment_succeeded'], true)) {
    http_response_code(200);
    exit('ignored');
}
$s = $event['data']['object'] ?? [];
if (($s['payment_status'] ?? '') !== 'paid') {
    http_response_code(200);
    exit('not paid yet');
}

$sessionId = (string)($s['id'] ?? '');
foreach (zd_csv_read('paid.csv') as $r) {
    if ($r['session'] === $sessionId) {
        http_response_code(200);
        exit('duplicate');
    }
}

$code = (string)($s['client_reference_id'] ?? '');
$order = preg_match('/^ZD-\d{6}-[A-Z0-9]{4}$/', $code) ? zd_find_order($code) : null;
$email = (string)($s['customer_details']['email'] ?? ($order['email'] ?? ''));
$amountNum = ((int)($s['amount_total'] ?? 0)) / 100;
$currency = strtoupper((string)($s['currency'] ?? 'eur'));
$amount = number_format($amountNum, 2, ',', ' ') . ' ' . ($currency === 'EUR' ? '€' : $currency);
$lang = $order['lang'] ?? 'es';
$product = $order['product'] ?? '';

zd_csv_append('paid.csv', PAID_COLS, [
    'paid_at' => gmdate('c'), 'session' => $sessionId, 'code' => $code, 'amount' => $amountNum,
    'currency' => $currency, 'email' => $email, 'lang' => $lang, 'product' => $product,
]);

$T = zd_t($lang);
$pname = $T['names'][$product] ?? $product;

// Письмо клиенту
if ($order && $email !== '') {
    $v = ['code' => $code, 'product' => $pname, 'amount' => $amount, 'name' => $order['name'], 'hours' => $T['hours']];
    zd_mail($email, zd_fill($T['confirm_subject'], $v), zd_fill($T['confirm'], $v));
}

// Письмо Максиму: всё, что нужно для работы, одним письмом
$c = zd_config();
$deadline = gmdate('d.m.Y H:i', time() + $c['deadline_hours'] * 3600) . ' UTC';
if ($order) {
    $lines = [
        "ОПЛАЧЕН ЗАКАЗ $code — $amount",
        "Услуга: " . zd_t('es')['names'][$product] . " ($product), язык: $lang",
        "Сдать до: $deadline",
        "",
        "Email клиента: $email",
        "Имя: {$order['name']}",
        "Рождение: {$order['birth_date']}, время {$order['birth_time']}, место: {$order['birth_place']}",
    ];
    if (in_array($product, ZD_TWO_PEOPLE, true)) {
        $lines[] = "Партнёр: {$order['p_name']}, {$order['p_birth_date']}, время {$order['p_birth_time']}, место: {$order['p_birth_place']}";
    }
    if ($order['month'] !== '') {
        $lines[] = "Месяц прогноза: {$order['month']}";
    }
    $lines[] = "Вопрос: " . ($order['question'] !== '' ? $order['question'] : '—');
    $lines[] = "";
    $lines[] = "Время «?» — клиент не знает точного часа рождения.";
    $lines[] = "Отчёт отправить с info@zodely.com на языке клиента.";
} else {
    $lines = ["ОПЛАТА БЕЗ ЗАЯВКИ — $amount", "Код: " . ($code ?: '—') . ", email: $email, сессия Stripe: $sessionId",
        "Заявка с данными рождения не найдена. Напишите клиенту и попросите данные."];
}
zd_mail($c['owner_email'], "ОПЛАЧЕН $code — $amount", implode("\n", $lines));

http_response_code(200);
echo 'ok';
