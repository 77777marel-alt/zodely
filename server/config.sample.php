<?php
// Настройки заказов Zodely. Скопировать в config.php рядом с этим файлом и заполнить.
// config.php в git не хранится.
return [
    // Папки вне сайта. Пользователь PHP-FPM должен иметь право писать в data/.
    'data_dir'    => '/srv/zodely/data',
    'secrets_dir' => '/srv/zodely/secrets',   // stripe-webhook-secret.txt, resend-key.txt, unsub-key.txt (права 0600)

    'site'        => 'https://zodely.com',
    'from'        => 'Zodely <info@zodely.com>',
    'reply_to'    => 'info@zodely.com',
    'owner_email' => 'info@zodely.com',      // куда приходит письмо «ОПЛАЧЕН ЗАКАЗ»

    // Цены — только для писем и проверки суммы. Цену на оплате задаёт ссылка Stripe.
    'prices'      => ['natal' => 19, 'synastry' => 39, 'month' => 19, 'year' => 39, 'ex' => 39, 'career' => 29, 'question' => 9],
    'deadline_hours' => 24,

    // Stripe Payment Links, аккаунт Stripe «Zodely» (acct_1Uk5I6EIFNEtnNh7), созданы 07.12.2026 (ru — 21.12.2026).
    // По ссылке на язык: название услуги на странице оплаты на языке клиента, после оплаты — «спасибо» этого языка.
    'payment_links' => [
        'natal'    => ['es' => 'https://buy.stripe.com/00waEXaYi0VW4La8IccQU00',
                       'fr' => 'https://buy.stripe.com/fZubJ10jEbAAfpO9MgcQU04',
                       'el' => 'https://buy.stripe.com/5kQ14n8Qa0VWa5u3nScQU08',
                       'ru' => 'https://buy.stripe.com/bJefZhfey4882D28IccQU0c'],
        'synastry' => ['es' => 'https://buy.stripe.com/bJe5kD2rM344b9yf6AcQU01',
                       'fr' => 'https://buy.stripe.com/aFa9ATc2mdIIcdCe2wcQU05',
                       'el' => 'https://buy.stripe.com/aFa3cv8QacEE5Pe5w0cQU09',
                       'ru' => 'https://buy.stripe.com/dRm6oH4zU6ggfpO8IccQU0d'],
        'month'    => ['es' => 'https://buy.stripe.com/fZu9AT6I27kkfpO2jOcQU02',
                       'fr' => 'https://buy.stripe.com/cNicN5d6q5ccgtS9MgcQU06',
                       'el' => 'https://buy.stripe.com/3cI8wP7M65cc2D24rWcQU0a',
                       'ru' => 'https://buy.stripe.com/dRm7sLfeyeMMa5uaQkcQU0e'],
        'year'     => ['es' => 'https://buy.stripe.com/7sY7sL9UegUU1yYbUocQU03',
                       'fr' => 'https://buy.stripe.com/7sY28rd6q0VWelK0bGcQU07',
                       'el' => 'https://buy.stripe.com/3cI00j6I29ss1yY6A4cQU0b',
                       'ru' => 'https://buy.stripe.com/bJe8wPd6qdII0uU4rWcQU0f'],
    ],

    // Письмо через 30 дней: промокод −20 % из Stripe (Coupons → Promotion code).
    'followup_code' => 'ZODELY20',
    'followup_days' => [30, 37],

    // Защита формы
    'max_orders_per_ip_hour' => 5,
    'min_fill_seconds' => 3,
];
