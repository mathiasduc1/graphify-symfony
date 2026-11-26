<?php

namespace App\Registration;

final class RegistrationConfirmed
{
    public function __construct(public readonly string $attendee)
    {
    }
}
