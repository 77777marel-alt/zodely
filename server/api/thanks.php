<?php
// Сюда Stripe возвращает покупателя после оплаты (одна ссылка на все языки).
// Язык берём из cookie, которую ставит order.php, и отправляем на страницу «спасибо» этого языка.
declare(strict_types=1);
$pages = ['es' => '/es/gracias/', 'fr' => '/fr/merci/', 'el' => '/el/efcharistoume/', 'ru' => '/ru/spasibo/'];
$lang = $_COOKIE['zd_lang'] ?? 'es';
header('Location: ' . ($pages[$lang] ?? $pages['es']), true, 303);
