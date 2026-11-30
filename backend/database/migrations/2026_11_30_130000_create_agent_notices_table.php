<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Agents and commission, phase AG6 (docs/agents.md, decision 8).
 *
 * agent_notices: what an agent - or the Super Admin - is told, once per
 * event. Each row is shown in the Agent Portal (agent_id set) and emailed;
 * Super Admin notices (agent_id null, recipient super_admin) are emailed to
 * every active Super Admin.
 *
 * - event: school_assigned, commission_available, payout_received,
 *   payout_approved, payout_rejected, payout_paid, account_disabled,
 *   account_deactivated, payout_requested (Super Admin), payouts_waiting
 *   (Super Admin, daily)
 * - event_key: unique - the same event never makes a second notice, so a
 *   retried job or a repeated run tells nobody twice
 * - emailed_at: set once the email went; a retry after that sends nothing
 *
 * Written by the Python backend only.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('agent_notices', function (Blueprint $table) {
            $table->id();
            $table->foreignId('agent_id')->nullable()->constrained();
            $table->string('recipient', 20)->default('agent');
            $table->string('event', 40);
            $table->string('event_key', 120)->unique();
            $table->string('title', 200);
            $table->string('body', 1000);
            $table->string('link', 200)->nullable();
            $table->timestamp('read_at')->nullable();
            $table->timestamp('emailed_at')->nullable();
            $table->timestamps();

            $table->index(['agent_id', 'read_at']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('agent_notices');
    }
};
