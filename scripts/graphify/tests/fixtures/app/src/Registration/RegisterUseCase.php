<?php

namespace App\Registration;

interface RegisterUseCase
{
    public function execute(string $meetup, string $attendee): void;
}
