<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Agents and commission, phase AG5 (docs/agents.md, decided 2026-11-30).
 *
 * agent_payout_requests: an agent asking to be paid from their available
 * commission in one currency. The commission it holds is the lines whose
 * payout_request_id points here (reserved oldest first, the last one split
 * when it is bigger than what is left - see school/agents/payouts.py).
 *
 * - code: "PR-000001"
 * - status: requested -> approved -> paid; requested -> rejected (reason
 *   required) or cancelled (by the agent, before approval). Rejected and
 *   cancelled release the commission again.
 * - balance_at_request: what the agent had available when they asked
 * - decided_by / decided_at: who approved or rejected, and when
 * - paid_on, payment_mode, payment_reference, paid_by: how it was paid
 *
 * agent_commissions.payout_request_id (added as a plain column in AG2) now
 * gets its foreign key. Written by the Python backend only; never deleted.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('agent_payout_requests', function (Blueprint $table) {
            $table->id();
            $table->string('code', 20)->unique();
            $table->foreignId('agent_id')->constrained();
            $table->decimal('amount', 12, 2);
            $table->string('currency_code', 3);
            $table->decimal('balance_at_request', 12, 2);
            $table->string('remarks', 500)->nullable();
            $table->string('status', 20)->default('requested');
            $table->foreignId('decided_by')->nullable()->constrained('users');
            $table->timestamp('decided_at')->nullable();
            $table->string('rejection_reason', 500)->nullable();
            $table->date('paid_on')->nullable();
            $table->string('payment_mode', 20)->nullable();
            $table->string('payment_reference', 100)->nullable();
            $table->foreignId('paid_by')->nullable()->constrained('users');
            $table->timestamp('paid_at')->nullable();
            $table->timestamps();

            $table->index(['agent_id', 'status']);
            $table->index('status');
        });

        Schema::table('agent_commissions', function (Blueprint $table) {
            $table->foreign('payout_request_id')->references('id')->on('agent_payout_requests');
            $table->index('payout_request_id');
        });
    }

    public function down(): void
    {
        Schema::table('agent_commissions', function (Blueprint $table) {
            $table->dropForeign(['payout_request_id']);
            $table->dropIndex(['payout_request_id']);
        });
        Schema::dropIfExists('agent_payout_requests');
    }
};
