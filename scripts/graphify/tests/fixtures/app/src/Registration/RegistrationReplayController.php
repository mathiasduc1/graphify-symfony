<?php

namespace App\Registration;

use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\HttpKernel\Attribute\AsController;

#[AsController]
final class RegistrationReplayController
{
    public function __construct(
        private readonly RegisterUseCase $replay,
        private readonly RegisterUseCase $import,
    ) {
    }

    public function __invoke(): Response
    {
        $this->replay->execute('meetup', 'attendee');
        $this->import->execute('meetup', 'attendee');

        return new Response('', Response::HTTP_ACCEPTED);
    }
}
