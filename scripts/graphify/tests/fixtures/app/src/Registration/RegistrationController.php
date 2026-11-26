<?php

namespace App\Registration;

use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\HttpKernel\Attribute\AsController;

#[AsController]
final class RegistrationController
{
    public function __construct(private readonly RegisterUseCase $useCase)
    {
    }

    public function __invoke(): Response
    {
        $this->useCase->execute('meetup', 'attendee');

        return new Response('', Response::HTTP_CREATED);
    }
}
