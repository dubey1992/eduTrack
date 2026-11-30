<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Agents and commission, phase AG1 (docs/agents.md, decided 2026-11-30).
 *
 * - agents: the people who sign schools up for School365AI. Each signs in as
 *   a user with the AGENT role (users.role); name, email and mobile live on
 *   that user. code = "AG-0001". status: active | disabled | deactivated -
 *   disabled is temporary (keeps earning), deactivated is permanent.
 *   default_commission_rate is copied to each school assignment (AG2).
 * - agent_settings: one row, the platform's commission rules - how many
 *   days commission is held before it can be asked for, and the smallest
 *   payout request.
 * - schools.billing_cycle: monthly | annual, null until the Super Admin
 *   sets it. A label for how often a school pays maintenance - it never
 *   decides whether a school can use the product (CLAUDE.md rule 4).
 *
 * Written by the Python backend only.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('agents', function (Blueprint $table) {
            $table->id();
            $table->foreignId('user_id')->unique()->constrained();
            $table->string('code', 20)->unique();
            $table->string('address', 500)->nullable();
            $table->date('joined_on');
            $table->decimal('default_commission_rate', 5, 2);
            $table->string('status', 20)->default('active');
            $table->string('notes', 1000)->nullable();
            $table->foreignId('created_by')->nullable()->constrained('users');
            $table->timestamps();

            $table->index('status');
        });

        Schema::create('agent_settings', function (Blueprint $table) {
            $table->id();
            $table->unsignedSmallInteger('commission_hold_days')->default(30);
            $table->decimal('payout_minimum', 12, 2)->default(100);
            $table->foreignId('updated_by')->nullable()->constrained('users');
            $table->timestamps();
        });

        Schema::table('schools', function (Blueprint $table) {
            $table->string('billing_cycle', 10)->nullable();
        });
    }

    public function down(): void
    {
        Schema::table('schools', function (Blueprint $table) {
            $table->dropColumn('billing_cycle');
        });
        Schema::dropIfExists('agent_settings');
        Schema::dropIfExists('agents');
    }
};
