<?php
// Agent122 C8 verification (local OSS audit only, ephemeral CI DB).
// Adapted from upstream tests/Unit/PermissionsTest.php setUp pattern @40a67c4:
// factories + CompanyUserFactory + CompanyToken, cu.permissions is a JSON string,
// User::hasPermission() reads $this->token()->cu->permissions via stripos().
// Prints only booleans (AGENT122_C8_RESULTS), no secrets/PII.

namespace Tests\Unit;

use App\Factory\CompanyUserFactory;
use App\Models\Account;
use App\Models\Company;
use App\Models\CompanyToken;
use App\Models\CompanyUser;
use App\Models\User;
use Tests\TestCase;

class Agent122PermissionsTest extends TestCase
{
    public User $user;
    public CompanyUser $cu;
    public Company $company;
    public $token;
    private Account $account;

    protected function setUp(): void
    {
        parent::setUp();

        if (\App\Models\Country::count() == 0) {
            \Illuminate\Support\Facades\Artisan::call('db:seed', ['--force' => true]);
        }

        $acc = Account::factory()->create([
            'hosted_client_count' => 1000,
            'hosted_company_count' => 1000,
        ]);
        $acc->num_users = 3;
        $acc->save();

        $this->company = Company::factory()->create(['account_id' => $acc->id]);

        $this->user = User::factory()->create([
            'account_id' => $acc->id,
            'confirmation_code' => '123',
            'email' => uniqid('testuser') . '@gmail.com',
        ]);

        $this->cu = CompanyUserFactory::create($this->user->id, $this->company->id, $acc->id);
        $this->cu->is_owner = false;
        $this->cu->is_admin = false;
        $this->cu->is_locked = false;
        $this->cu->permissions = '["view_client"]';
        $this->cu->save();

        $this->token = \Illuminate\Support\Str::random(64);
        $company_token = new CompanyToken();
        $company_token->user_id = $this->user->id;
        $company_token->company_id = $this->company->id;
        $company_token->account_id = $acc->id;
        $company_token->name = 'test token';
        $company_token->token = $this->token;
        $company_token->is_system = true;
        $company_token->save();

        $this->account = $acc;
    }

    private function setPerms(string $json): void
    {
        $low = CompanyUser::where(['company_id' => $this->company->id, 'user_id' => $this->user->id])->first();
        $low->permissions = $json;
        $low->is_owner = false;
        $low->is_admin = false;
        $low->is_locked = false;
        $low->save();
        $this->cu = $low;
        $this->user->refresh();
    }

    public function testCreateExpenseCategoriesDoesNotGrantCreateExpense()
    {
        // Bug case: only create_expense_categories (real permission, ExpenseCategoryPolicy).
        $this->setPerms('["create_expense_categories"]');
        $catExact = $this->user->hasPermission('create_expense_categories');
        $bareCreate = $this->user->hasPermission('create_expense');
        $bareExact = $this->user->hasExactPermission('create_expense');
        $viewExpense = $this->user->hasPermission('view_expense');

        // Sanity: empty permissions.
        $this->setPerms('[]');
        $emptyCreate = $this->user->hasPermission('create_expense');
        $emptyCat = $this->user->hasPermission('create_expense_categories');

        // Sanity: exact create_expense only (reverse direction must NOT grant _categories).
        $this->setPerms('["create_expense"]');
        $exactCreate = $this->user->hasPermission('create_expense');
        $exactCat = $this->user->hasPermission('create_expense_categories');

        // Sanity: create_all intentionally expands.
        $this->setPerms('["create_all"]');
        $allCreate = $this->user->hasPermission('create_expense');

        $b = fn ($v) => $v ? 1 : 0;
        $line = sprintf(
            'AGENT122_C8_RESULTS cat_perm=%d cat_grants_bare=%d cat_bare_exact=%d cat_grants_view_expense=%d empty_bare=%d empty_cat=%d exact_bare=%d exact_cat=%d all_bare=%d',
            $b($catExact), $b($bareCreate), $b($bareExact), $b($viewExpense),
            $b($emptyCreate), $b($emptyCat), $b($exactCreate), $b($exactCat), $b($allCreate)
        );
        echo "\n{$line}\n";
        if ($f = getenv('AGENT122_RESULTS_FILE')) {
            file_put_contents($f, $line . "\n", FILE_APPEND);
        }

        // Instrumentation/sanity assertions (expected regardless of bug).
        $this->assertTrue($catExact, 'create_expense_categories should grant itself');
        $this->assertFalse($viewExpense, 'create_expense_categories should not grant view_expense');
        $this->assertFalse($emptyCreate, '[] should not grant create_expense');
        $this->assertFalse($emptyCat, '[] should not grant create_expense_categories');
        $this->assertTrue($exactCreate, 'exact create_expense should grant create_expense');
        $this->assertFalse($exactCat, 'exact create_expense should not grant create_expense_categories');
        $this->assertTrue($allCreate, 'create_all should grant create_expense (_all expansion)');

        // C8 prediction: substring match grants the bare permission.
        $this->assertTrue($bareCreate, 'C8: create_expense_categories substring-grants create_expense (bug predicted)');

        $this->account->forceDelete();
    }
}
