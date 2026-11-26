<?php

namespace App\Notification;

interface Notifier
{
    public function notify(string $message): void;
}
