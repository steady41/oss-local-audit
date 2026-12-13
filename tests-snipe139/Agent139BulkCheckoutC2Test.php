<?php

namespace Tests\Feature\Checkouts\Ui;

use App\Models\Asset;
use App\Models\Company;
use App\Models\User;
use Illuminate\Support\Facades\Mail;
use Tests\TestCase;

class Agent139BulkCheckoutC2Test extends TestCase
{
    public function test_agent139_bulk_checkout_c2_null_first_floater(): void
    {
        Mail::fake();
        $yn = fn ($b) => $b ? 'yes' : 'no';

        [$companyA, $companyB] = Company::factory()->count(2)->create();

        // Primary assets: null-company FIRST (lowest id), then company-A.
        $nullAsset = Asset::factory()->create(['company_id' => null]);
        $assetA = Asset::factory()->for($companyA)->create();

        // Control assets: company-A FIRST (lowest id), then null-company.
        $assetA2 = Asset::factory()->for($companyA)->create();
        $nullAsset2 = Asset::factory()->create(['company_id' => null]);

        // Actor: multi-company (A+B pivot) non-superuser with assets.checkout.
        $actor = User::factory()->checkoutAssets()->viewAssets()->create();
        $actor->companies()->sync([$companyA->id, $companyB->id]);

        // Target: B-only user.
        $targetB = User::factory()->create();
        $targetB->companies()->sync([$companyB->id]);

        // FMCS on + floater on (agent108 C2a prerequisites), after seeding.
        $this->settings->enableFloaterMode();
        Company::flushCompanyIdsCache();
        Company::flushUserVisibilityCache();

        $this->actingAs($actor);

        // Pre-checks (deterministic setup sanity, printed as booleans).
        $nullCanToB = $nullAsset->canCheckoutTo($targetB);
        $aCanToB = $assetA->canCheckoutTo($targetB);
        $a2CanToB = $assetA2->canCheckoutTo($targetB);
        $null2CanToB = $nullAsset2->canCheckoutTo($targetB);
        $actorIsSuper = $actor->isSuperUser();

        // Ordering hinge: what does Asset::findOrFail(ids) return first()?
        $primaryFirstId = null;
        $primaryFirstCompany = 'none';
        try {
            $found = Asset::findOrFail([$nullAsset->id, $assetA->id]);
            $primaryFirstId = $found->first()?->id;
            $primaryFirstCompany = $found->first()?->company_id === null ? 'null' : (string) $found->first()?->company_id;
        } catch (\Throwable $e) {
            $primaryFirstCompany = 'error:'.$e->getMessage();
        }
        $controlFirstId = null;
        $controlFirstCompany = 'none';
        try {
            $found2 = Asset::findOrFail([$assetA2->id, $nullAsset2->id]);
            $controlFirstId = $found2->first()?->id;
            $controlFirstCompany = $found2->first()?->company_id === null ? 'null' : (string) $found2->first()?->company_id;
        } catch (\Throwable $e) {
            $controlFirstCompany = 'error:'.$e->getMessage();
        }

        $captureFlash = function ($resp) {
            $err = '';
            $suc = '';
            try { $err = (string) (session('error') ?? ''); } catch (\Throwable $e) {}
            try { $suc = (string) (session('success') ?? ''); } catch (\Throwable $e) {}
            if ($err === '') { try { $err = (string) $resp->getSession()->get('error', ''); } catch (\Throwable $e) {} }
            if ($suc === '') { try { $suc = (string) $resp->getSession()->get('success', ''); } catch (\Throwable $e) {} }
            $loc = '';
            try { $loc = (string) $resp->headers->get('Location', ''); } catch (\Throwable $e) {}
            // Strip URL host, keep path only for log brevity.
            $locPath = $loc !== '' ? (parse_url($loc, PHP_URL_PATH) ?: $loc) : '';
            return [$resp->getStatusCode(), $locPath, trim($err), trim($suc)];
        };

        // --- Primary: [nullAsset, assetA] -> B target ---
        $resp1 = $this->actingAs($actor)->post(route('hardware.bulkcheckout.store'), [
            'selected_assets' => [$nullAsset->id, $assetA->id],
            'checkout_to_type' => 'user',
            'assigned_user' => $targetB->id,
        ]);
        [$st1, $loc1, $err1, $suc1] = $captureFlash($resp1);
        $nullAfter1 = $nullAsset->fresh();
        $aAfter1 = $assetA->fresh();
        $otherCheckedOut = ($aAfter1 && (int) $aAfter1->assigned_to === (int) $targetB->id);
        $nullCheckedOut = ($nullAfter1 && (int) $nullAfter1->assigned_to === (int) $targetB->id);
        $aAssignedType1 = (string) ($aAfter1?->assigned_type ?? 'none');
        $nullAssignedType1 = (string) ($nullAfter1?->assigned_type ?? 'none');

        // --- Control: [assetA2, nullAsset2] -> B target (A first in list AND lowest id) ---
        $resp2 = $this->actingAs($actor)->post(route('hardware.bulkcheckout.store'), [
            'selected_assets' => [$assetA2->id, $nullAsset2->id],
            'checkout_to_type' => 'user',
            'assigned_user' => $targetB->id,
        ]);
        [$st2, $loc2, $err2, $suc2] = $captureFlash($resp2);
        $a2After = $assetA2->fresh();
        $null2After = $nullAsset2->fresh();
        $controlOtherCheckedOut = ($a2After && (int) $a2After->assigned_to === (int) $targetB->id);
        $controlNullCheckedOut = ($null2After && (int) $null2After->assigned_to === (int) $targetB->id);

        $san = fn ($s) => str_replace([' ', "\n", '|'], ['_', '_', '/'], (string) $s);

        $line = "\nAGENT139_RESULTS"
            ." other_company_asset_checked_out=".$yn($otherCheckedOut)
            ." null_asset_checked_out=".$yn($nullCheckedOut)
            ." null_asset_result=".($nullCheckedOut ? 'checked_out_to_B' : 'not_checked_out')
            ." control_other_company_asset_checked_out=".$yn($controlOtherCheckedOut)
            ." control_null_asset_checked_out=".$yn($controlNullCheckedOut)
            ." primary_status=".$st1." primary_location=".$san($loc1)
            ." primary_error=".$san($err1 !== '' ? $err1 : 'none')
            ." primary_success=".$san($suc1 !== '' ? $suc1 : 'none')
            ." control_status=".$st2." control_location=".$san($loc2)
            ." control_error=".$san($err2 !== '' ? $err2 : 'none')
            ." control_success=".$san($suc2 !== '' ? $suc2 : 'none')
            ." null_can_checkout_to_B=".$yn($nullCanToB)." a_can_checkout_to_B=".$yn($aCanToB)
            ." a2_can_checkout_to_B=".$yn($a2CanToB)." null2_can_checkout_to_B=".$yn($null2CanToB)
            ." actor_is_superuser=".$yn($actorIsSuper)
            ." companyA_id=".$companyA->id." companyB_id=".$companyB->id
            ." targetB_id=".$targetB->id
            ." null_id=".$nullAsset->id." a_id=".$assetA->id." a2_id=".$assetA2->id." null2_id=".$nullAsset2->id
            ." null_company=".($nullAsset->company_id === null ? 'null' : $nullAsset->company_id)
            ." a_company=".$assetA->company_id
            ." primary_first_id=".$primaryFirstId." primary_first_company=".$primaryFirstCompany
            ." control_first_id=".$controlFirstId." control_first_company=".$controlFirstCompany
            ." a_assigned_to=".($aAfter1?->assigned_to ?? 'none')." a_assigned_type=".$san($aAssignedType1)
            ." null_assigned_to=".($nullAfter1?->assigned_to ?? 'none')." null_assigned_type=".$san($nullAssignedType1)
            ." a2_assigned_to=".($a2After?->assigned_to ?? 'none')
            ." null2_assigned_to=".($null2After?->assigned_to ?? 'none');
        fwrite(STDERR, $line."\n");
        fwrite(STDOUT, $line."\n");
        @file_put_contents(storage_path('logs/agent139-results.log'), $line."\n", FILE_APPEND);

        // Sanity controls only (hypothesis boolean reported, not asserted,
        // so CI passes whether vulnerable or fixed).
        $this->assertTrue($nullAsset->id < $assetA->id, 'Primary null asset must have lowest id');
        $this->assertTrue($assetA2->id < $nullAsset2->id, 'Control A asset must have lowest id');
        $this->assertFalse($actorIsSuper, 'Actor must be multi-company non-superuser');
        $this->assertTrue($nullCanToB, 'Setup: null asset canCheckoutTo B under floater');
        $this->assertFalse($aCanToB, 'Setup: company-A asset cannot checkout to B-only user');
        $this->assertFalse($a2CanToB, 'Setup: control A asset cannot checkout to B-only user');
        $this->assertTrue($null2CanToB, 'Setup: control null asset canCheckoutTo B under floater');
    }
}
