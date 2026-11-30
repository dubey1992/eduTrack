<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Agents and commission, phase AG2 (docs/agents.md, decided 2026-11-30).
 *
 * - agent_school_assignments: which agent has a school, at what rate, from
 *   when until when. ends_at null = the current one. A change of agent or
 *   of rate ends one period and starts the next, so history is never
 *   rewritten. One open period per school, kept by the service under a lock
 *   on the school row (works the same on PostgreSQL and MySQL).
 * - agent_commissions: one line per change in what a payment earns the
 *   agent. kind earned (plus) or reversal (minus); amounts are signed so an
 *   agent's figures are sums. status pending -> available (the day in
 *   available_on, by the daily release_agent_commission job) -> requested
 *   -> paid. received_total is the amount the school had paid when the
 *   line was worked out. payout_request_id and split_from_id are used from
 *   AG5. Never deleted.
 *
 * Written by the Python backend only.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('agent_school_assignments', function (Blueprint $table) {
            $table->id();
            $table->foreignId('agent_id')->constrained();
            $table->foreignId('school_id')->constrained();
            $table->decimal('commission_rate', 5, 2);
            $table->timestamp('starts_at');
            $table->timestamp('ends_at')->nullable();
            $table->string('end_reason', 500)->nullable();
            $table->foreignId('created_by')->nullable()->constrained('users');
            $table->foreignId('ended_by')->nullable()->constrained('users');
            $table->timestamps();

            $table->index(['school_id', 'ends_at']);
            $table->index('agent_id');
        });

        Schema::create('agent_commissions', function (Blueprint $table) {
            $table->id();
            $table->foreignId('agent_id')->constrained();
            $table->foreignId('school_id')->constrained();
            $table->foreignId('payment_id')->constrained();
            $table->foreignId('assignment_id')->constrained('agent_school_assignments');
            $table->string('kind', 20);
            $table->string('billing_cycle', 10)->nullable();
            $table->string('payment_type', 40);
            $table->decimal('received_total', 12, 2);
            $table->decimal('base_amount', 12, 2);
            $table->decimal('rate', 5, 2);
            $table->decimal('amount', 12, 2);
            $table->string('currency_code', 3);
            $table->string('status', 20);
            $table->date('available_on');
            $table->unsignedBigInteger('payout_request_id')->nullable();
            $table->foreignId('split_from_id')->nullable()->constrained('agent_commissions');
            $table->timestamps();

            $table->index(['agent_id', 'status', 'currency_code']);
            $table->index('school_id');
            $table->index('payment_id');
            $table->index(['status', 'available_on']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('agent_commissions');
        Schema::dropIfExists('agent_school_assignments');
    }
};
