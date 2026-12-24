<?php
// Общие функции заказов Zodely. Лежит вне /api, снаружи недоступен.
declare(strict_types=1);

const ZD_LANGS = ['es', 'fr', 'el', 'ru'];
const ZD_PRODUCTS = ['natal', 'synastry', 'month', 'year', 'ex', 'career', 'question'];
// Услуги, где в форме есть второй человек.
const ZD_TWO_PEOPLE = ['synastry', 'ex'];

const ORDER_COLS = ['created', 'code', 'lang', 'product', 'price', 'email', 'name', 'birth_date', 'birth_time',
    'birth_place', 'p_name', 'p_birth_date', 'p_birth_time', 'p_birth_place', 'month', 'question', 'ip'];
const PAID_COLS = ['paid_at', 'session', 'code', 'amount', 'currency', 'email', 'lang', 'product'];

function zd_config(): array
{
    static $c = null;
    if ($c === null) {
        $f = __DIR__ . '/../config.php';
        $c = require (is_file($f) ? $f : __DIR__ . '/../config.sample.php');
    }
    return $c;
}

function zd_path(string $name): string
{
    $d = zd_config()['data_dir'];
    if (!is_dir($d)) {
        @mkdir($d, 0700, true);
    }
    return $d . '/' . $name;
}

function zd_secret(string $file): string
{
    $f = zd_config()['secrets_dir'] . '/' . $file;
    return is_readable($f) ? trim((string)file_get_contents($f)) : '';
}

function zd_ip(): string
{
    // За Cloudflare и Caddy: настоящий адрес — CF-Connecting-IP, иначе первый в X-Forwarded-For.
    $ip = $_SERVER['HTTP_CF_CONNECTING_IP'] ?? '';
    if ($ip === '' && !empty($_SERVER['HTTP_X_FORWARDED_FOR'])) {
        $ip = trim(explode(',', $_SERVER['HTTP_X_FORWARDED_FOR'])[0]);
    }
    if ($ip === '') {
        $ip = $_SERVER['REMOTE_ADDR'] ?? '';
    }
    return filter_var($ip, FILTER_VALIDATE_IP) ? $ip : '0.0.0.0';
}

function zd_csv_append(string $file, array $cols, array $row): void
{
    $path = zd_path($file);
    $new = !is_file($path);
    $fh = fopen($path, 'ab');
    if (!$fh) {
        throw new RuntimeException("cannot open $path");
    }
    flock($fh, LOCK_EX);
    if ($new) {
        fputcsv($fh, $cols, ',', '"', '\\');
    }
    $line = [];
    foreach ($cols as $c) {
        $v = (string)($row[$c] ?? '');
        // защита от формул при открытии в Excel
        if ($v !== '' && strpbrk($v[0], "=+-@\t\r") !== false && !preg_match('/^-?\d/', $v)) {
            $v = "'" . $v;
        }
        $line[] = $v;
    }
    fputcsv($fh, $line, ',', '"', '\\');
    fflush($fh);
    flock($fh, LOCK_UN);
    fclose($fh);
    @chmod($path, 0600);
}

function zd_csv_read(string $file): array
{
    $path = zd_path($file);
    if (!is_file($path)) {
        return [];
    }
    $fh = fopen($path, 'rb');
    flock($fh, LOCK_SH);
    $head = fgetcsv($fh, 0, ',', '"', '\\');
    $rows = [];
    while (($r = fgetcsv($fh, 0, ',', '"', '\\')) !== false) {
        if ($head && count($r) === count($head)) {
            $rows[] = array_combine($head, $r);
        }
    }
    flock($fh, LOCK_UN);
    fclose($fh);
    return $rows;
}

function zd_find_order(string $code): ?array
{
    foreach (array_reverse(zd_csv_read('orders.csv')) as $r) {
        if ($r['code'] === $code) {
            return $r;
        }
    }
    return null;
}

function zd_new_code(): string
{
    $abc = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
    $s = '';
    for ($i = 0; $i < 4; $i++) {
        $s .= $abc[random_int(0, strlen($abc) - 1)];
    }
    return 'ZD-' . gmdate('ymd') . '-' . $s;
}

/** Не больше N заявок с одного IP за час. Возвращает false, если лимит превышен. */
function zd_rate_ok(string $ip, int $max): bool
{
    $path = zd_path('ratelimit.json');
    $fh = fopen($path, 'c+b');
    if (!$fh) {
        return true;
    }
    flock($fh, LOCK_EX);
    $data = json_decode((string)stream_get_contents($fh), true) ?: [];
    $now = time();
    foreach ($data as $k => $list) {
        $data[$k] = array_values(array_filter($list, fn($t) => $t > $now - 3600));
        if (!$data[$k]) {
            unset($data[$k]);
        }
    }
    $key = hash('sha256', $ip);
    $ok = count($data[$key] ?? []) < $max;
    if ($ok) {
        $data[$key][] = $now;
    }
    ftruncate($fh, 0);
    rewind($fh);
    fwrite($fh, json_encode($data));
    flock($fh, LOCK_UN);
    fclose($fh);
    @chmod($path, 0600);
    return $ok;
}

/** Отправка письма через Resend (не с IP сервера: Fornex бывает в чёрных списках Microsoft). */
function zd_mail(string $to, string $subject, string $text, array $headers = []): bool
{
    $key = zd_secret('resend-key.txt');
    if ($key === '') {
        error_log('zodely: resend-key.txt is empty, mail not sent: ' . $subject);
        return false;
    }
    $c = zd_config();
    $body = ['from' => $c['from'], 'to' => [$to], 'reply_to' => $c['reply_to'], 'subject' => $subject,
        'text' => $text, 'html' => zd_text_to_html($text)];
    if ($headers) {
        $body['headers'] = $headers;
    }
    $ch = curl_init('https://api.resend.com/emails');
    curl_setopt_array($ch, [
        CURLOPT_POST => true,
        CURLOPT_HTTPHEADER => ['Authorization: Bearer ' . $key, 'Content-Type: application/json'],
        CURLOPT_POSTFIELDS => json_encode($body, JSON_UNESCAPED_UNICODE),
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT => 15,
    ]);
    $res = curl_exec($ch);
    $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);
    if ($code < 200 || $code >= 300) {
        error_log("zodely: resend error $code: " . substr((string)$res, 0, 300));
        return false;
    }
    return true;
}

function zd_text_to_html(string $text): string
{
    $h = htmlspecialchars($text, ENT_QUOTES, 'UTF-8');
    $h = preg_replace('~(https://[^\s<]+)~', '<a href="$1">$1</a>', $h);
    $paras = array_map(fn($p) => '<p>' . nl2br($p) . '</p>', preg_split("/\n{2,}/", $h));
    return '<div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.55;color:#1C1A17;max-width:560px">'
        . implode('', $paras) . '</div>';
}

function zd_unsub_token(string $email): string
{
    $key = zd_secret('unsub-key.txt');
    return substr(hash_hmac('sha256', strtolower($email), $key !== '' ? $key : 'zodely'), 0, 20);
}

function zd_unsub_url(string $email, string $lang): string
{
    return zd_config()['site'] . '/api/unsubscribe.php?l=' . $lang . '&e=' . rawurlencode($email)
        . '&t=' . zd_unsub_token($email);
}

function zd_is_unsubscribed(string $email): bool
{
    $e = strtolower($email);
    foreach (zd_csv_read('unsubscribed.csv') as $r) {
        if (strtolower($r['email']) === $e) {
            return true;
        }
    }
    return false;
}

/** Тексты для страниц ошибок и писем. */
function zd_t(string $lang): array
{
    $hours = zd_config()['deadline_hours'];
    $T = [
        'es' => [
            'names' => ['natal' => 'Carta natal', 'synastry' => 'Compatibilidad de pareja', 'month' => 'Previsión mensual personal', 'year' => 'Previsión anual personal', 'ex' => 'Tu ex y tú', 'career' => 'Carrera y dinero', 'question' => 'Una pregunta a tu carta'],
            'err_title' => 'Revisa el formulario',
            'err_back' => 'Volver al formulario',
            'err' => [
                'name' => 'Escribe el nombre.', 'birth_date' => 'La fecha de nacimiento no es válida.',
                'birth_time' => 'Escribe la hora de nacimiento o marca «No sé la hora exacta».',
                'birth_place' => 'Escribe el lugar de nacimiento.', 'email' => 'El email no es válido.',
                'consent' => 'Para continuar, acepta las condiciones.', 'month' => 'Elige el mes.',
                'question' => 'La pregunta es demasiado larga o contiene enlaces.',
                'question_empty' => 'Escribe tu pregunta.',
                'rate' => 'Demasiados pedidos desde tu conexión. Inténtalo de nuevo en una hora.',
                'fast' => 'El formulario se envió demasiado rápido. Vuelve atrás e inténtalo otra vez.',
                'closed' => 'Los pagos se abrirán muy pronto. Escríbenos a info@zodely.com y te avisaremos.',
                'server' => 'Algo ha fallado en nuestro servidor. Inténtalo de nuevo o escríbenos a info@zodely.com.',
            ],
            'p_partner' => 'Otra persona: ',
            'confirm_subject' => 'Pedido {code} confirmado: {product}',
            'confirm' => "Hola, {name}:\n\nHemos recibido el pago de tu pedido {code} ({product}, {amount}).\n\nTu informe se prepara a mano y llegará a este email en {hours} horas como máximo. Si no lo ves, revisa la carpeta de spam.\n\nSi algún dato de nacimiento es incorrecto, responde a este email cuanto antes.\n\nGracias por confiar en Zodely.\nhttps://zodely.com/es/",
            'followup_subject' => 'Un mes después: −20 % en tu próximo informe',
            'followup' => "Hola, {name}:\n\nHace un mes recibiste tu {product}. Esperamos que te haya sido útil.\n\nSi quieres seguir, tienes un −20 % en cualquier informe con el código {coupon} (lo escribes en la página de pago).\n\nInformes: https://zodely.com/es/servicios/\n\nEste es el único email de este tipo que te enviaremos. Para no recibir más: {unsub}",
            'unsub_done' => 'Listo: no volverás a recibir emails promocionales de Zodely.',
            'unsub_bad' => 'El enlace no es válido.',
        ],
        'fr' => [
            'names' => ['natal' => 'Thème astral', 'synastry' => 'Compatibilité amoureuse', 'month' => 'Prévisions personnelles du mois', 'year' => 'Prévisions annuelles personnelles', 'ex' => 'Votre ex et vous', 'career' => 'Carrière et argent', 'question' => 'Une question à votre thème'],
            'err_title' => 'Vérifiez le formulaire',
            'err_back' => 'Retour au formulaire',
            'err' => [
                'name' => 'Indiquez le prénom.', 'birth_date' => "La date de naissance n'est pas valide.",
                'birth_time' => "Indiquez l'heure de naissance ou cochez « Je ne connais pas l'heure exacte ».",
                'birth_place' => 'Indiquez le lieu de naissance.', 'email' => "L'adresse e-mail n'est pas valide.",
                'consent' => 'Pour continuer, acceptez les conditions.', 'month' => 'Choisissez le mois.',
                'question' => 'La question est trop longue ou contient des liens.',
                'question_empty' => 'Écrivez votre question.',
                'rate' => 'Trop de commandes depuis votre connexion. Réessayez dans une heure.',
                'fast' => 'Le formulaire a été envoyé trop vite. Revenez en arrière et réessayez.',
                'closed' => 'Le paiement ouvre très bientôt. Écrivez-nous à info@zodely.com et nous vous préviendrons.',
                'server' => 'Un problème est survenu sur notre serveur. Réessayez ou écrivez-nous à info@zodely.com.',
            ],
            'p_partner' => 'Autre personne : ',
            'confirm_subject' => 'Commande {code} confirmée : {product}',
            'confirm' => "Bonjour {name},\n\nNous avons bien reçu le paiement de votre commande {code} ({product}, {amount}).\n\nVotre étude est rédigée à la main et arrivera à cette adresse en {hours} heures au plus tard. Si vous ne la voyez pas, regardez vos spams.\n\nSi une donnée de naissance est fausse, répondez vite à cet e-mail.\n\nMerci de votre confiance.\nhttps://zodely.com/fr/",
            'followup_subject' => 'Un mois plus tard : −20 % sur votre prochaine étude',
            'followup' => "Bonjour {name},\n\nIl y a un mois, vous avez reçu votre étude « {product} ». Nous espérons qu'elle vous a été utile.\n\nPour aller plus loin, profitez de −20 % sur toutes les études avec le code {coupon} (à saisir sur la page de paiement).\n\nLes études : https://zodely.com/fr/services/\n\nC'est le seul e-mail de ce type que nous vous enverrons. Pour ne plus en recevoir : {unsub}",
            'unsub_done' => "C'est fait : vous ne recevrez plus d'e-mails promotionnels de Zodely.",
            'unsub_bad' => "Ce lien n'est pas valide.",
        ],
        'el' => [
            'names' => ['natal' => 'Γενέθλιο θέμα', 'synastry' => 'Αστρολογική συμβατότητα', 'month' => 'Προσωπική μηνιαία πρόβλεψη', 'year' => 'Προσωπική ετήσια πρόβλεψη', 'ex' => 'Ο πρώην ή η πρώην σου κι εσύ', 'career' => 'Καριέρα και χρήματα', 'question' => 'Μία ερώτηση στον χάρτη σου'],
            'err_title' => 'Έλεγξε τη φόρμα',
            'err_back' => 'Πίσω στη φόρμα',
            'err' => [
                'name' => 'Γράψε το όνομα.', 'birth_date' => 'Η ημερομηνία γέννησης δεν είναι σωστή.',
                'birth_time' => 'Γράψε την ώρα γέννησης ή τσέκαρε «Δεν ξέρω την ακριβή ώρα».',
                'birth_place' => 'Γράψε τον τόπο γέννησης.', 'email' => 'Το email δεν είναι σωστό.',
                'consent' => 'Για να συνεχίσεις, αποδέξου τους όρους.', 'month' => 'Διάλεξε μήνα.',
                'question' => 'Η ερώτηση είναι πολύ μεγάλη ή έχει συνδέσμους.',
                'question_empty' => 'Γράψε την ερώτησή σου.',
                'rate' => 'Πάρα πολλές παραγγελίες από τη σύνδεσή σου. Δοκίμασε ξανά σε μία ώρα.',
                'fast' => 'Η φόρμα στάλθηκε πολύ γρήγορα. Γύρνα πίσω και δοκίμασε ξανά.',
                'closed' => 'Οι πληρωμές ανοίγουν πολύ σύντομα. Γράψε μας στο info@zodely.com και θα σε ενημερώσουμε.',
                'server' => 'Κάτι πήγε στραβά στον διακομιστή μας. Δοκίμασε ξανά ή γράψε μας στο info@zodely.com.',
            ],
            'p_partner' => 'Άλλο άτομο: ',
            'confirm_subject' => 'Η παραγγελία {code} επιβεβαιώθηκε: {product}',
            'confirm' => "Γεια σου {name},\n\nΛάβαμε την πληρωμή για την παραγγελία {code} ({product}, {amount}).\n\nΗ ανάλυσή σου γράφεται με το χέρι και θα φτάσει σε αυτό το email μέσα σε {hours} ώρες το αργότερο. Αν δεν τη βλέπεις, έλεγξε τα ανεπιθύμητα.\n\nΑν κάποιο στοιχείο γέννησης είναι λάθος, απάντησε σε αυτό το email το συντομότερο.\n\nΕυχαριστούμε για την εμπιστοσύνη.\nhttps://zodely.com/el/",
            'followup_subject' => 'Έναν μήνα μετά: −20 % στην επόμενη ανάλυσή σου',
            'followup' => "Γεια σου {name},\n\nΠριν από έναν μήνα έλαβες την ανάλυση «{product}». Ελπίζουμε να σου φάνηκε χρήσιμη.\n\nΑν θέλεις να συνεχίσεις, έχεις −20 % σε κάθε ανάλυση με τον κωδικό {coupon} (τον γράφεις στη σελίδα πληρωμής).\n\nΟι αναλύσεις: https://zodely.com/el/ypiresies/\n\nΕίναι το μόνο τέτοιο email που θα σου στείλουμε. Για να μη λαμβάνεις άλλα: {unsub}",
            'unsub_done' => 'Έγινε: δεν θα λαμβάνεις πια διαφημιστικά email από το Zodely.',
            'unsub_bad' => 'Ο σύνδεσμος δεν είναι έγκυρος.',
        ],
        'ru' => [
            'names' => ['natal' => 'Натальная карта', 'synastry' => 'Совместимость пары', 'month' => 'Личный прогноз на месяц', 'year' => 'Личный прогноз на год', 'ex' => 'Ты и бывший партнёр', 'career' => 'Карьера и деньги', 'question' => 'Один вопрос к твоей карте'],
            'err_title' => 'Проверь форму',
            'err_back' => 'Вернуться к форме',
            'err' => [
                'name' => 'Укажи имя.', 'birth_date' => 'Дата рождения указана неверно.',
                'birth_time' => 'Укажи время рождения или отметь «Я не знаю точного времени».',
                'birth_place' => 'Укажи место рождения.', 'email' => 'Адрес электронной почты указан неверно.',
                'consent' => 'Чтобы продолжить, прими условия.', 'month' => 'Выбери месяц.',
                'question' => 'Вопрос слишком длинный или содержит ссылки.',
                'question_empty' => 'Напиши свой вопрос.',
                'rate' => 'Слишком много заказов с твоего подключения. Попробуй снова через час.',
                'fast' => 'Форма отправлена слишком быстро. Вернись назад и попробуй снова.',
                'closed' => 'Оплата откроется совсем скоро. Напиши нам на info@zodely.com, и мы сообщим тебе.',
                'server' => 'На нашем сервере возникла проблема. Попробуй снова или напиши нам на info@zodely.com.',
            ],
            'p_partner' => 'Второй человек: ',
            'confirm_subject' => 'Заказ {code} подтверждён: {product}',
            'confirm' => "Здравствуй, {name}!\n\nМы получили оплату твоего заказа {code} ({product}, {amount}).\n\nТвой разбор пишется вручную и придёт на этот адрес не позднее чем через {hours} ч. Если ты его не видишь, загляни в папку «Спам».\n\nЕсли какие-то данные рождения указаны неверно, скорее ответь на это письмо.\n\nСпасибо за доверие.\nhttps://zodely.com/ru/",
            'followup_subject' => 'Через месяц: −20 % на твой следующий разбор',
            'followup' => "Здравствуй, {name}!\n\nМесяц назад к тебе пришёл разбор «{product}». Надеемся, он был тебе полезен.\n\nЧтобы пойти дальше, воспользуйся скидкой −20 % на все разборы по коду {coupon} (введи его на странице оплаты).\n\nРазборы: https://zodely.com/ru/uslugi/\n\nЭто единственное письмо такого рода, которое мы тебе отправим. Чтобы больше их не получать: {unsub}",
            'unsub_done' => 'Готово: ты больше не будешь получать рекламные письма от Zodely.',
            'unsub_bad' => 'Эта ссылка недействительна.',
        ],
    ];
    $t = $T[in_array($lang, ZD_LANGS, true) ? $lang : 'es'];
    $t['hours'] = $hours;
    return $t;
}

function zd_fill(string $s, array $v): string
{
    return strtr($s, array_combine(array_map(fn($k) => '{' . $k . '}', array_keys($v)), array_values($v)));
}

/** Простая страница в стиле сайта (ошибки формы, отписка). */
function zd_page(string $lang, string $title, array $lines, ?string $back = null, int $status = 200): void
{
    http_response_code($status);
    header('Content-Type: text/html; charset=utf-8');
    header('X-Robots-Tag: noindex');
    $e = fn($s) => htmlspecialchars($s, ENT_QUOTES, 'UTF-8');
    echo '<!doctype html><html lang="' . $e($lang) . '"><head><meta charset="utf-8">'
        . '<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">'
        . '<title>' . $e($title) . ' | Zodely</title><link rel="stylesheet" href="/static/fonts.css">'
        . '<link rel="stylesheet" href="/static/site.css"></head><body>'
        . '<header class="top"><a class="logo" href="/' . $e($lang) . '/">Zodely</a></header>'
        . '<main><article class="day legal"><h1>' . $e($title) . '</h1>';
    foreach ($lines as $l) {
        echo '<p>' . $e($l) . '</p>';
    }
    if ($back) {
        echo '<a class="btn" href="' . $e($back) . '">' . $e(zd_t($lang)['err_back']) . '</a>';
    }
    echo '</article></main></body></html>';
}
