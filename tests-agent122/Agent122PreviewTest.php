<?php
// Agent122 C6 verification (local OSS audit only, ephemeral CI DB).
// Adapted from upstream tests/Feature/PreviewTest.php + tests/MockAccountData.php
// and the minimal preview design in tests/Feature/OpenApiContractTest.php @40a67c4.
// Upstream PreviewTest self-skips in CI (config('ninja.testvars.travis') is null
// !== false), so that guard is deliberately NOT copied here.
// Flow: owner-control preview (?html=true) -> downgrade the same company user's
// cu to permissions=["view_task"], is_admin=is_owner=false -> same-token preview
// (?html=true) -> live_preview control (gated by PreviewInvoiceRequest).
// Markers: invoice number and client name set to unique strings, referenced in
// the custom design body as $invoice.number / $client.name (PdfBuilder replaces
// html_variables). Prints only statuses + marker-presence booleans + lengths.

namespace Tests\Feature;

use App\Models\CompanyUser;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Routing\Middleware\ThrottleRequests;
use Tests\MockAccountData;
use Tests\TestCase;

class Agent122PreviewTest extends TestCase
{
    use DatabaseTransactions;
    use MockAccountData;

    protected function setUp(): void
    {
        parent::setUp();
        $this->makeTestData();
        $this->withoutMiddleware(ThrottleRequests::class);
    }

    private function bodyOf($response): string
    {
        $c = $response->getContent();
        if ($c === false) {
            try { $c = $response->streamedContent(); } catch (\Throwable $e) { $c = ''; }
        }
        return (string) $c;
    }

    public function testPreviewRendersRealInvoiceWithoutViewInvoicePermission()
    {
        $invMarker = 'ZZ122INV9';
        $clientMarker = 'ZZ122CLIENT9';

        $this->invoice->number = $invMarker;
        $this->invoice->save();
        $this->client->name = $clientMarker;
        $this->client->save();

        $data = [
            'entity' => 'invoice',
            'entity_id' => $this->invoice->hashed_id,
            'design' => [
                'design' => [
                    'includes' => '',
                    'header' => '',
                    'body' => '<div>$invoice.number $client.name</div>',
                    'product' => '',
                    'task' => '',
                    'footer' => '',
                ],
            ],
        ];

        $headers = [
            'X-API-SECRET' => config('ninja.api_secret'),
            'X-API-TOKEN' => $this->token,
        ];

        // Owner/admin control (makeTestData user is owner+admin): marker method sanity.
        $ownerResp = $this->withHeaders($headers)->post('/api/v1/preview?html=true', $data);
        $ownerStatus = $ownerResp->getStatusCode();
        $ownerBody = $this->bodyOf($ownerResp);
        $ownerInv = str_contains($ownerBody, $invMarker) ? 1 : 0;
        $ownerClient = str_contains($ownerBody, $clientMarker) ? 1 : 0;

        // Downgrade same company user: no view_invoice (or any invoice-family) permission.
        $cu = CompanyUser::where(['company_id' => $this->company->id, 'user_id' => $this->user->id])->first();
        $cu->permissions = '["view_task"]';
        $cu->is_owner = false;
        $cu->is_admin = false;
        $cu->is_locked = false;
        $cu->save();
        $dbHasViewInvoice = stripos((string) $cu->permissions, 'view_invoice') !== false ? 1 : 0;

        // Low-privilege preview of the same real (own-company) invoice.
        $lowResp = $this->withHeaders($headers)->post('/api/v1/preview?html=true', $data);
        $lowStatus = $lowResp->getStatusCode();
        $lowBody = $this->bodyOf($lowResp);
        $lowInv = str_contains($lowBody, $invMarker) ? 1 : 0;
        $lowClient = str_contains($lowBody, $clientMarker) ? 1 : 0;

        // Control: live_preview is permission-gated (PreviewInvoiceRequest) -> expect 403.
        $liveResp = $this->withHeaders($headers)->post('/api/v1/live_preview', [
            'entity' => 'invoice',
            'entity_id' => $this->invoice->hashed_id,
            'client_id' => $this->client->hashed_id,
        ]);
        $liveStatus = $liveResp->getStatusCode();

        $line = sprintf(
            'AGENT122_C6_RESULTS db_has_view_invoice=%d owner_status=%d owner_inv_marker=%d owner_client_marker=%d owner_len=%d low_status=%d low_inv_marker=%d low_client_marker=%d low_len=%d live_status=%d',
            $dbHasViewInvoice, $ownerStatus, $ownerInv, $ownerClient, strlen($ownerBody),
            $lowStatus, $lowInv, $lowClient, strlen($lowBody), $liveStatus
        );
        echo "\n{$line}\n";
        if ($f = getenv('AGENT122_RESULTS_FILE')) {
            file_put_contents($f, $line . "\n", FILE_APPEND);
        }

        // Harness sanity.
        $this->assertSame(200, $ownerStatus, 'owner preview control should be 200');
        $this->assertTrue($ownerInv === 1 || $ownerClient === 1, 'instrumentation: owner preview should contain invoice/client marker');
        $this->assertSame(0, $dbHasViewInvoice, 'downgraded cu must not contain view_invoice');

        // Gated sibling control.
        $this->assertSame(403, $liveStatus, 'live_preview control should deny view_task-only user (403)');

        // C6 prediction: ungated preview renders the real own-company invoice.
        $this->assertSame(200, $lowStatus, 'C6: preview without view_invoice should still be 200 (bug predicted)');
        $this->assertTrue($lowInv === 1 || $lowClient === 1, 'C6: low-priv preview should contain invoice/client marker (bug predicted)');
    }
}
