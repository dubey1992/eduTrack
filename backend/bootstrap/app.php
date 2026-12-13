<?php

use Illuminate\Foundation\Application;
use Illuminate\Foundation\Configuration\Exceptions;
use Illuminate\Foundation\Configuration\Middleware;

// This Laravel install only runs the database migrations (`php artisan
// migrate`). The API itself is the Python backend in backend-python/, so no
// HTTP routes are registered here. The empty middleware and exception
// blocks still have to be called: they bind the kernel and the exception
// handler that Artisan needs to start at all.
return Application::configure(basePath: dirname(__DIR__))
    ->withRouting(
        commands: __DIR__.'/../routes/console.php',
    )
    ->withMiddleware(function (Middleware $middleware): void {
        //
    })
    ->withExceptions(function (Exceptions $exceptions): void {
        //
    })->create();
