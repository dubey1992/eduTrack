<?php

namespace App\Providers;

use Illuminate\Support\ServiceProvider;

/**
 * Laravel's own bootstrap expects one application provider. The API is the
 * Python backend (backend-python/); this Laravel install exists only to run
 * the database migrations, so there is nothing to register here.
 */
class AppServiceProvider extends ServiceProvider
{
    public function register(): void
    {
    }

    public function boot(): void
    {
    }
}
