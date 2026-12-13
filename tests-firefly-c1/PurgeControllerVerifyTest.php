<?php
declare(strict_types=1);

namespace Tests\integration\Api\Data;

use FireflyIII\Enums\AccountTypeEnum;
use FireflyIII\Models\Account;
use FireflyIII\Models\GroupMembership;
use FireflyIII\Models\Note;
use FireflyIII\Models\UserGroup;
use FireflyIII\Models\UserRole;
use FireflyIII\User;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Override;
use Tests\integration\TestCase;

final class PurgeControllerVerifyTest extends TestCase
{
    use RefreshDatabase;

    private function createSecondUser(string $email): User
    {
        $group = UserGroup::create(['title' => $email]);
        $role  = UserRole::query()->where('title', 'owner')->first();
        $user  = User::create(['email' => $email, 'password' => 'password', 'user_group_id' => $group->id]);
        GroupMembership::create(['user_id' => $user->id, 'user_group_id' => $group->id, 'user_role_id' => $role->id]);

        return $user;
    }

    public function testAttackerPurgeDoesNotDeleteVictimTrashedNote(): void
    {
        // Victim: upstream helper (own group, owner role -> FULL overrule).
        $victim = $this->createAuthenticatedUser();
        // Attacker: separate user + separate group, owner role (per agent119 C1: own-group owner passes FULL).
        $attacker = $this->createSecondUser('attacker@example.com');

        $victimAccount = Account::factory()->for($victim)->withType(AccountTypeEnum::ASSET)->create();
        $attackerAccount = Account::factory()->for($attacker)->withType(AccountTypeEnum::ASSET)->create();

        $victimNote = Note::create([
            'title' => 'victim-note', 'text' => 'victim',
            'noteable_id' => $victimAccount->id, 'noteable_type' => Account::class,
        ]);
        $victimNote->delete();

        $attackerNote = Note::create([
            'title' => 'attacker-note', 'text' => 'attacker',
            'noteable_id' => $attackerAccount->id, 'noteable_type' => Account::class,
        ]);
        $attackerNote->delete();

        // Preconditions: both notes exist only as trashed.
        $this->assertNotNull(Note::withTrashed()->find($victimNote->id));
        $this->assertNotNull(Note::withTrashed()->find($attackerNote->id));
        $this->assertTrue(Note::onlyTrashed()->whereKey($victimNote->id)->exists());
        $this->assertTrue(Note::onlyTrashed()->whereKey($attackerNote->id)->exists());

        $this->actingAs($attacker);
        $this->actingAs($attacker, 'api');

        $response = $this->deleteJson(route('api.v1.data.purge'));
        $status = $response->getStatusCode();

        $victimExists = Note::withTrashed()->find($victimNote->id) !== null;
        $attackerExists = Note::withTrashed()->find($attackerNote->id) !== null;

        fwrite(STDERR, sprintf(
            "AGENT132_RESULTS status=%d victim_note_exists_after=%s attacker_note_exists_after=%s\n",
            $status,
            $victimExists ? 'true' : 'false',
            $attackerExists ? 'true' : 'false'
        ));

        // Control assertions only: purge endpoint worked for the attacker's own note.
        // Victim boolean is printed for verdict determination (not asserted here).
        $this->assertSame(204, $status);
        $this->assertFalse($attackerExists);
    }
}
