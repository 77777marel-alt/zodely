<?php
// Приём заявки с формы услуги → запись в orders.csv → переход на Stripe Payment Link.
declare(strict_types=1);
require __DIR__ . '/../lib/zodely.php';

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    header('Location: /', true, 303);
    exit;
}

$c = zd_config();
$in = fn(string $k, int $max = 200) => mb_substr(trim((string)($_POST[$k] ?? '')), 0, $max);
$lang = in_array($in('lang'), ZD_LANGS, true) ? $in('lang') : 'es';
$product = $in('product');
$T = zd_t($lang);
$back = 'javascript:history.back()';

if (!in_array($product, ZD_PRODUCTS, true)) {
    zd_page($lang, $T['err_title'], [$T['err']['server']], '/' . $lang . '/', 400);
    exit;
}

// Ловушка для ботов: поле, которое человек не видит. Бот получает «спасибо», заявка не пишется.
if ($in('website') !== '') {
    $thanks = ['es' => '/es/gracias/', 'fr' => '/fr/merci/', 'el' => '/el/efcharistoume/', 'ru' => '/ru/spasibo/'][$lang];
    header('Location: ' . $thanks, true, 303);
    exit;
}

// Форма заполнена быстрее, чем может человек (метку ставит скрипт страницы; без скрипта проверки нет).
$ts = $in('t', 20);
if ($ts !== '' && ctype_digit($ts) && (time() * 1000 - (int)$ts) < $c['min_fill_seconds'] * 1000) {
    zd_page($lang, $T['err_title'], [$T['err']['fast']], $back, 400);
    exit;
}

$errors = [];
$person = function (string $p) use ($in, &$errors): array {
    $name = $in($p . 'name', 60);
    $date = $in($p . 'birth_date', 10);
    $unknown = $in($p . 'time_unknown', 1) === '1';
    $time = $unknown ? '' : $in($p . 'birth_time', 5);
    $place = $in($p . 'birth_place', 100);
    if (mb_strlen($name) < 1) {
        $errors['name'] = 1;
    }
    $d = DateTime::createFromFormat('!Y-m-d', $date);
    if (!$d || $d->format('Y-m-d') !== $date || $date < '1900-01-01' || $date > gmdate('Y-m-d', time() + 86400)) {
        $errors['birth_date'] = 1;
    }
    if (!$unknown && !preg_match('/^([01]\d|2[0-3]):[0-5]\d$/', $time)) {
        $errors['birth_time'] = 1;
    }
    if (mb_strlen($place) < 2) {
        $errors['birth_place'] = 1;
    }
    return [$name, $date, $unknown ? '?' : $time, $place];
};

[$name, $bdate, $btime, $bplace] = $person('');
$partner = ['', '', '', ''];
if (in_array($product, ZD_TWO_PEOPLE, true)) {
    $partner = $person('p_');
}

$month = '';
if ($product === 'month') {
    $month = $in('month', 7);
    $allowed = [gmdate('Y-m'), gmdate('Y-m', strtotime('first day of next month'))];
    // на стыке месяцев страница могла быть собрана вчера
    $allowed[] = gmdate('Y-m', strtotime('first day of last month'));
    if (!in_array($month, $allowed, true)) {
        $errors['month'] = 1;
    }
}

$question = $in('question', 600);
if (preg_match_all('~https?://|www\.~i', $question) > 1) {
    $errors['question'] = 1;
}
if ($product === 'question' && mb_strlen(trim($question)) < 5) {
    $errors['question_empty'] = 1;
}
$email = $in('email', 120);
if (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
    $errors['email'] = 1;
}
if ($in('consent', 1) !== '1') {
    $errors['consent'] = 1;
}

if ($errors) {
    zd_page($lang, $T['err_title'], array_map(fn($k) => $T['err'][$k], array_keys($errors)), $back, 422);
    exit;
}

$ip = zd_ip();
if (!zd_rate_ok($ip, (int)$c['max_orders_per_ip_hour'])) {
    zd_page($lang, $T['err_title'], [$T['err']['rate']], null, 429);
    exit;
}

$links = $c['payment_links'][$product] ?? [];
$link = $links[$lang] ?? ($links['*'] ?? '');
if ($link === '' || !str_starts_with($link, 'https://')) {
    zd_page($lang, $T['err_title'], [$T['err']['closed']], null, 503);
    exit;
}

// Повторная отправка той же формы в течение 30 минут — тот же код заказа.
$code = null;
foreach (array_reverse(zd_csv_read('orders.csv')) as $r) {
    if (strtotime($r['created']) < time() - 1800) {
        break;
    }
    if (strcasecmp($r['email'], $email) === 0 && $r['product'] === $product && $r['birth_date'] === $bdate
        && $r['name'] === $name && $r['question'] === $question) {
        $code = $r['code'];
        break;
    }
}

try {
    if ($code === null) {
        $code = zd_new_code();
        zd_csv_append('orders.csv', ORDER_COLS, [
            'created' => gmdate('c'), 'code' => $code, 'lang' => $lang, 'product' => $product,
            'price' => $c['prices'][$product], 'email' => $email, 'name' => $name, 'birth_date' => $bdate,
            'birth_time' => $btime, 'birth_place' => $bplace, 'p_name' => $partner[0], 'p_birth_date' => $partner[1],
            'p_birth_time' => $partner[2], 'p_birth_place' => $partner[3], 'month' => $month,
            'question' => $question, 'ip' => $ip,
        ]);
    }
} catch (Throwable $e) {
    error_log('zodely order: ' . $e->getMessage());
    zd_page($lang, $T['err_title'], [$T['err']['server']], null, 500);
    exit;
}

setcookie('zd_lang', $lang, ['expires' => time() + 86400, 'path' => '/', 'secure' => true, 'httponly' => true, 'samesite' => 'Lax']);
$q = http_build_query(['client_reference_id' => $code, 'prefilled_email' => $email, 'locale' => $lang]);
header('Location: ' . $link . (str_contains($link, '?') ? '&' : '?') . $q, true, 303);
