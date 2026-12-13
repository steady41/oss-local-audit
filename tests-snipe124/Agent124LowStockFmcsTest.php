<?php

namespace Tests\Feature\Helpers;

use App\Helpers\Helper;
use App\Models\Accessory;
use App\Models\Company;
use App\Models\User;
use Tests\TestCase;

class Agent124LowStockFmcsTest extends TestCase
{
    public function test_agent124_low_stock_fmcs_company_scoping(): void
    {
        [$companyA, $companyB] = Company::factory()->count(2)->create();

        $userA = User::factory()->forCompany($companyA)->viewAccessories()->viewAssets()->create();
        $userB = User::factory()->forCompany($companyB)->viewAccessories()->create();

        // Company B low-stock accessory (marker) and Company A low-stock control.
        $accessoryB = Accessory::factory()->for($companyB)->create([
            'name' => 'ZZMARKER-124',
            'qty' => 0,
            'min_amt' => 5,
        ]);
        $accessoryA = Accessory::factory()->for($companyA)->create([
            'name' => 'ZZCONTROL-124-A',
            'qty' => 0,
            'min_amt' => 5,
        ]);

        // Enable FMCS (strict, floater off) after seeding companies/rows.
        $this->settings->enableMultipleFullCompanySupport();
        $this->settings->set(['alert_threshold' => 0, 'null_company_is_floater' => 0]);
        Company::flushCompanyIdsCache();
        Company::flushUserVisibilityCache();

        $yn = fn ($b) => $b ? 'yes' : 'no';

        // --- Helper as UA (company A) ---
        $this->actingAs($userA);
        $helperAsA = Helper::checkLowInventory();
        $accNamesAsA = collect($helperAsA)->where('type', 'accessories')->pluck('name')->values()->all();
        $bInA = in_array('ZZMARKER-124', $accNamesAsA, true);
        $aInA = in_array('ZZCONTROL-124-A', $accNamesAsA, true);

        // --- SQL-level evidence: replicate accessories fromSub as UA ---
        $sqlHasCompany = 'unknown';
        $sqlLine = '';
        $bindingsLine = '';
        try {
            $sub = Accessory::select('id', 'name', 'qty', 'min_amt')
                ->withCount('checkouts as checkouts_count')
                ->whereNotNull('min_amt')
                ->notArchived();
            $outer = Accessory::query()->withoutGlobalScopes()
                ->fromSub($sub, 'accessories')
                ->whereRaw('(qty - checkouts_count) < (min_amt + ?)', [0]);
            $sql = $outer->toSql();
            $sqlHasCompany = $yn(str_contains($sql, 'company_id'));
            $sqlLine = 'AGENT124_SQL has_company_id='.$sqlHasCompany.' sql='.str_replace("\n", ' ', $sql);
            $bindingsLine = 'AGENT124_SQL_BINDINGS bindings='.json_encode($outer->getBindings());
        } catch (\Throwable $e) {
            $sqlLine = 'AGENT124_SQL error='.$e->getMessage();
        }

        // --- API endpoint as UA (existing harness pattern: actingAsForApi) ---
        $apiStatus = 'none';
        $bInAApi = false;
        $aInAApi = false;
        $apiNames = [];
        try {
            $this->actingAsForApi($userA);
            $resp = $this->getJson(route('api.low-stock.index'));
            $apiStatus = (string) $resp->getStatusCode();
            $rows = $resp->json('rows') ?? [];
            $apiNames = collect($rows)->pluck('item.name')->filter()->values()->all();
            $bInAApi = in_array('ZZMARKER-124', $apiNames, true);
            $aInAApi = in_array('ZZCONTROL-124-A', $apiNames, true);
        } catch (\Throwable $e) {
            $apiStatus = 'error:'.$e->getMessage();
        }

        // --- Helper as UB (company B owner sanity) ---
        $this->actingAs($userB);
        $helperAsB = Helper::checkLowInventory();
        $accNamesAsB = collect($helperAsB)->where('type', 'accessories')->pluck('name')->values()->all();
        $bInB = in_array('ZZMARKER-124', $accNamesAsB, true);
        $aInB = in_array('ZZCONTROL-124-A', $accNamesAsB, true);

        $countsByType = collect($helperAsA)->countBy('type')->toArray();
        $resultLine = "\nAGENT124_RESULTS b_in_A_lowstock=".$yn($bInA)
            ." a_in_A_lowstock=".$yn($aInA)
            ." b_in_A_api=".$yn($bInAApi)." a_in_A_api=".$yn($aInAApi)." api_status=".$apiStatus
            ." b_in_B_lowstock=".$yn($bInB)." a_in_B_lowstock=".$yn($aInB)
            ." companyA_id=".$companyA->id." companyB_id=".$companyB->id
            ." accB_company_id=".$accessoryB->company_id." accA_company_id=".$accessoryA->company_id
            ." helper_total_asA=".count($helperAsA)
            ." helper_by_type_asA=".json_encode($countsByType)
            ." names_accessories_asA=".implode('|', $accNamesAsA)
            ." names_accessories_asB=".implode('|', $accNamesAsB)
            ." names_api_asA=".implode('|', $apiNames);
        $allLines = $resultLine."\n"
            .($sqlLine !== '' ? $sqlLine."\n" : '')
            .($bindingsLine !== '' ? $bindingsLine."\n" : '');
        fwrite(STDERR, $allLines);
        fwrite(STDOUT, $allLines);
        @file_put_contents(storage_path('logs/agent124-results.log'), $allLines, FILE_APPEND);

        // Sanity controls only: hypothesis boolean (B marker seen by A) is
        // reported via AGENT124_RESULTS above, not asserted, so the run
        // passes either way and the verdict is read from the log.
        $this->assertTrue($aInA, 'Control: company A low accessory must appear for UA via helper');
        $this->assertTrue($bInB, 'Owner sanity: company B low accessory must appear for UB via helper');
        $this->assertTrue($aInAApi, 'Control: company A low accessory must appear for UA via API');
    }
}
