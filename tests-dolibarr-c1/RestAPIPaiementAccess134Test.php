<?php
/* Agent134 DOLIBARR-C1-VERIFY harness (local OSS audit, CI only).
 * Adapted from upstream RestAPIInvoicePaymentTest / RestAPIInvoiceTest patterns.
 * Prints one RESULTS134 line with statuses/booleans only (no keys, no bodies).
 */

require_once __DIR__."/AbstractRestAPITest.php";

/**
 * @backupGlobals disabled
 * @backupStaticAttributes enabled
 */
class RestAPIPaiementAccess134Test extends AbstractRestAPITest
{
	public static function setUpBeforeClass(): void
	{
		self::assertTrue(isModEnabled('invoice'), 'module invoice must be enabled');
		parent::setUpBeforeClass();
	}

	/**
	 * Raw API call, no assertion on the expected error code.
	 * @return array{http_code:int,content:mixed,curl_error_no:int}
	 */
	private function getUrlRaw($endpoint, $method = "GET", $data = null, $api_key = null)
	{
		$params = '';
		$body = null;
		if ($method === 'POST' || $method === 'PUT') {
			$body = json_encode($data);
		} elseif (!empty($data)) {
			$params = '?'.http_build_query($data);
		}
		$addheaders = array('Content-Type: application/json', 'Accept: application/json', "DOLAPIKEY: ".($api_key ?? $this->api_key));
		$url = $this->api_url.'/'.$endpoint.$params;
		$httpmethod = ($method === 'PUT') ? 'PUTALREADYFORMATED' : $method;
		$result = getURLContent($url, $httpmethod, $body, 1, $addheaders, array('http', 'https'), 2);
		$this->assertEquals(0, $result['curl_error_no'], "Should not have a curl error for $method $endpoint");
		$object = json_decode((string) $result['content'], true);
		return array('http_code' => (int) $result['http_code'], 'content' => $object);
	}

	private function mustGetUrl($endpoint, $test_title, $method = "GET", $data = null, $api_key = null)
	{
		$r = $this->getUrlRaw($endpoint, $method, $data, $api_key);
		$err = (is_array($r['content']) && !empty($r['content']['error']['code'])) ? (int) $r['content']['error']['code'] : 0;
		$this->assertEquals(200, $r['http_code'], "$test_title http=".$r['http_code']." err=$err");
		$this->assertEquals(0, $err, "$test_title error code $err");
		$this->assertNotNull($r['content'], "$test_title content must not be null");
		return $r['content'];
	}

	/**
	 * Copy of the createRestrictedUser fixture from RestAPIInvoiceTest.
	 * @param array<array{0:string,1:string}> $rights
	 * @return array{0:int,1:string}
	 */
	private function createRestrictedUser($test, $rights)
	{
		global $db, $user;
		$password = 'Ab1-'.bin2hex(random_bytes(8));
		$tmpuser = new User($db);
		$tmpuser->login = 'test134pay'.mt_rand(0, 99999999);
		$tmpuser->lastname = $tmpuser->login;
		$tmpuser->entity = 1;
		$db->commit();
		$id = $tmpuser->create($user);
		$resultpassword = ($id > 0 ? $tmpuser->setPassword($user, $password) : '');
		$tmpuser->addrights(0, 'user', 'self');
		foreach ($rights as $right) {
			$tmpuser->addrights(0, $right[0], $right[1]);
		}
		$db->begin();
		$this->assertGreaterThan(0, $id, "$test Creation of user failed: ".$tmpuser->error);
		$this->assertNotEmpty($resultpassword, "$test Password of user not set: ".$tmpuser->error);
		$result = $this->mustGetUrl('login', $test, 'GET', array("login" => $tmpuser->login, "password" => $password));
		return array((int) $id, (string) $result['success']['token']);
	}

	private function createValidatedInvoice($test, $socid)
	{
		$id = (int) $this->mustGetUrl('invoices', "$test create invoice", 'POST', array("socid" => $socid, "type" => 0));
		$this->assertGreaterThan(0, $id, "$test invoice id");
		$this->mustGetUrl('invoices/'.$id.'/lines', "$test add line", 'POST', array(
			"desc" => "Agent134 line", "subprice" => 100, "qty" => 1,
			"tva_tx" => 0, "localtax1_tx" => 0, "localtax2_tx" => 0, "product_type" => 0,
		));
		$this->mustGetUrl('invoices/'.$id.'/validate', "$test validate", 'POST', array("idwarehouse" => 0, "notrigger" => 0));
		return $id;
	}

	private function getBankAccountId($test)
	{
		if (!isModEnabled('bank')) {
			return 1;
		}
		$ref = "TI".mt_rand(0, 99999999);
		$id = (int) $this->mustGetUrl('bankaccounts', "$test create bank", 'POST', array(
			"ref" => $ref, "label" => "Agent134 ".$ref, "type" => 1,
			"currency_code" => getDolCurrency(), "country_id" => 1,
		));
		$this->assertGreaterThan(0, $id, "$test bank id");
		return $id;
	}

	private function getPaymentData($account_id)
	{
		global $db;
		return array(
			"datepaye" => dol_print_date(dol_now(), '%Y-%m-%d'),
			"paymentid" => (int) dol_getIdFromCode($db, 'VIR', 'c_paiement', 'code', 'id', 1),
			"closepaidinvoices" => "yes",
			"accountid" => $account_id,
		);
	}

	private function errCodeOf($decoded)
	{
		return (is_array($decoded) && !empty($decoded['error']['code'])) ? (int) $decoded['error']['code'] : 0;
	}

	public function testC1PaiementRestrictedInternal()
	{
		global $db;
		$test = "Agent134 C1";

		// Victim thirdparty (no salesrep link to attacker), validated + paid invoice, payment1 (full).
		$socid = (int) $this->mustGetUrl('thirdparties', "$test create thirdparty", 'POST', array("name" => "ZZVICTIM134-".mt_rand(0, 99999999)));
		$this->assertGreaterThan(0, $socid, "$test socid");
		$invoice1 = $this->createValidatedInvoice($test, $socid);
		$account_id = $this->getBankAccountId($test);
		$pdata1 = $this->getPaymentData($account_id);
		$pdata1["num_payment"] = "ZZMARKER134";
		$pay1 = (int) $this->mustGetUrl('invoices/'.$invoice1.'/payments', "$test pay1", 'POST', $pdata1);
		$this->assertGreaterThan(0, $pay1, "$test pay1 id");

		// Second validated invoice with a PARTIAL payment (invoice unpaid => payment deletable), payment2.
		$invoice2 = $this->createValidatedInvoice($test, $socid);
		$pdata2 = $this->getPaymentData($account_id);
		$pdata2["arrayofamounts"] = array((string) $invoice2 => array("amount" => "30", "multicurrency_amount" => ""));
		$pay2 = (int) $this->mustGetUrl('invoices/paymentsdistributed', "$test pay2", 'POST', $pdata2);
		$this->assertGreaterThan(0, $pay2, "$test pay2 id");

		// Attacker: internal, facture:lire+creer+paiement only, NO societe:client:voir, not salesrep of victim.
		list($att_id, $att_key) = $this->createRestrictedUser($test, array(
			array('facture', 'lire'), array('facture', 'creer'), array('facture', 'paiement'),
		));
		$chk = new User($db);
		$chk->fetch($att_id);
		$chk->loadRights();
		$has_soc_voir = $chk->hasRight('societe', 'client', 'voir') ? 1 : 0;
		$this->assertEquals(0, $has_soc_voir, "$test attacker must NOT have societe:client:voir");

		// CONTROL: invoice endpoint as attacker (expect 403).
		$r = $this->getUrlRaw('invoices/'.$invoice1, 'GET', null, $att_key);
		$invoice_get = $r['http_code'] !== 0 ? $r['http_code'] : $this->errCodeOf($r['content']);

		// GET payment as attacker.
		$r = $this->getUrlRaw('paiements/'.$pay1, 'GET', null, $att_key);
		$pay_get = $r['http_code'] !== 0 ? $r['http_code'] : $this->errCodeOf($r['content']);
		$c = is_array($r['content']) ? $r['content'] : array();
		$has_amount = array_key_exists('amount', $c) ? 1 : 0;
		$amount_val = $has_amount ? (string) $c['amount'] : '';
		$has_num = (!empty($c['num_payment']) || !empty($c['num_paiement'])) ? 1 : 0;
		$amounts_empty = (isset($c['amounts']) && is_array($c['amounts']) && count($c['amounts']) === 0) ? 1 : 0;

		// LIST payments as attacker.
		$r = $this->getUrlRaw('paiements', 'GET', array("limit" => 100), $att_key);
		$list_get = $r['http_code'] !== 0 ? $r['http_code'] : $this->errCodeOf($r['content']);
		$list_contains = 0;
		$list_count = 0;
		if (is_array($r['content'])) {
			$list_count = count($r['content']);
			foreach ($r['content'] as $item) {
				if (!is_array($item)) {
					continue;
				}
				foreach (array('id', 'rowid', 'ref') as $k) {
					if (isset($item[$k]) && (string) $item[$k] === (string) $pay1) {
						$list_contains = 1;
						break 2;
					}
				}
			}
		}

		// PUT payment as attacker, then as admin (control for a generally-broken endpoint), then admin GET amount.
		$r = $this->getUrlRaw('paiements/'.$pay1, 'PUT', array("amount" => "1", "num_payment" => "ZZMARKER134PUT"), $att_key);
		$att_put = $r['http_code'] !== 0 ? $r['http_code'] : $this->errCodeOf($r['content']);
		if ($att_put === 0 && is_array($r['content']) && !$this->errCodeOf($r['content'])) {
			$att_put = 200;
		}
		$r = $this->getUrlRaw('paiements/'.$pay1, 'PUT', array("amount" => "1", "num_payment" => "ZZMARKER134PUT"));
		$admin_put = $r['http_code'] !== 0 ? $r['http_code'] : $this->errCodeOf($r['content']);
		if ($admin_put === 0 && is_array($r['content']) && !$this->errCodeOf($r['content'])) {
			$admin_put = 200;
		}
		$r = $this->getUrlRaw('paiements/'.$pay1, 'GET');
		$admin_get_after_put = $r['http_code'];
		$admin_amount_after_put = (is_array($r['content']) && array_key_exists('amount', $r['content'])) ? (string) $r['content']['amount'] : '';

		// CONTROL2: legit salesrep of victim GET payment + invoice (expect 200).
		list($sales_id, $sales_key) = $this->createRestrictedUser($test, array(array('facture', 'lire')));
		$this->mustGetUrl('thirdparties/'.$socid.'/representative/'.$sales_id, "$test add salesrep", 'POST', array());
		$r = $this->getUrlRaw('paiements/'.$pay1, 'GET', null, $sales_key);
		$salesrep_get = $r['http_code'];
		$r = $this->getUrlRaw('invoices/'.$invoice1, 'GET', null, $sales_key);
		$salesrep_invoice_get = $r['http_code'];

		// DELETE payment2 (partial, unpaid invoice) as attacker; then admin GET (404 if deleted).
		$r = $this->getUrlRaw('paiements/'.$pay2, 'DELETE', null, $att_key);
		$att_delete = $r['http_code'] !== 0 ? $r['http_code'] : $this->errCodeOf($r['content']);
		$r = $this->getUrlRaw('paiements/'.$pay2, 'GET');
		$admin_get_after_delete = $r['http_code'];

		$line = "RESULTS134 SOC=$socid INV1=$invoice1 PAY1=$pay1 INV2=$invoice2 PAY2=$pay2 ATT_ID=$att_id HAS_SOCIETE_CLIENT_VOIR=$has_soc_voir"
			." INVOICE_GET=$invoice_get PAIEMENT_GET=$pay_get HAS_AMOUNT=$has_amount AMOUNT=$amount_val HAS_NUM_PAYMENT=$has_num AMOUNTS_EMPTY=$amounts_empty"
			." LIST_GET=$list_get LIST_COUNT=$list_count LIST_CONTAINS_PAY1=$list_contains"
			." ATT_PUT=$att_put ADMIN_PUT=$admin_put ADMIN_GET_AFTER_PUT=$admin_get_after_put ADMIN_AMOUNT_AFTER_PUT=$admin_amount_after_put"
			." SALESREP_GET=$salesrep_get SALESREP_INVOICE_GET=$salesrep_invoice_get"
			." ATT_DELETE_PAY2=$att_delete ADMIN_GET_AFTER_DELETE=$admin_get_after_delete";
		print "\n".$line."\n";
		$results_file = getenv('AGENT134_RESULTS');
		if (!empty($results_file)) {
			@file_put_contents($results_file, $line."\n");
		}
		// No assertion on attacker codes: verdict is read from RESULTS134.
		$this->assertTrue(true);
	}
}
