<?php

namespace App\Registration;

final class RegisterWithPresentation implements RegisterUseCase
{
    public function __construct(private readonly RegisterUseCase $next)
    {
    }

    public function execute(string $meetup, string $attendee): void
    {
        $this->next->execute($meetup, $attendee);
    }
}
