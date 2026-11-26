<?php

namespace App\Notification;

use Symfony\Component\DependencyInjection\Attribute\AutoconfigureTag;

#[AutoconfigureTag('app.notifier')]
final class EmailNotifier implements Notifier
{
    public function notify(string $message): void
    {
    }
}
