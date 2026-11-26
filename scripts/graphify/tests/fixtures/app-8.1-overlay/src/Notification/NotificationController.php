<?php

namespace App\Notification;

use Symfony\Component\DependencyInjection\Attribute\AutowireIterator;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\HttpKernel\Attribute\AsController;

#[AsController]
final class NotificationController
{
    /** @param iterable<Notifier> $notifiers */
    public function __construct(#[AutowireIterator('app.notifier')] private readonly iterable $notifiers)
    {
    }

    public function __invoke(): Response
    {
        foreach ($this->notifiers as $notifier) {
            $notifier->notify('registered');
        }

        return new Response('', Response::HTTP_ACCEPTED);
    }
}
