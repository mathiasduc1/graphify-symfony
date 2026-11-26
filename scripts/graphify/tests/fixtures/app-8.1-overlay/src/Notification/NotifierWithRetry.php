<?php

namespace App\Notification;

final class NotifierWithRetry implements Notifier
{
    public function __construct(private readonly Notifier $inner)
    {
    }

    public function notify(string $message): void
    {
        $this->inner->notify($message);
    }
}
