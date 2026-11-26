<?php

namespace App\Registration;

final class RegisterWithAudit implements RegisterUseCase
{
    public function __construct(private readonly RegisterUseCase $inner)
    {
    }

    public function execute(string $meetup, string $attendee): void
    {
        $this->inner->execute($meetup, $attendee);
    }
}
