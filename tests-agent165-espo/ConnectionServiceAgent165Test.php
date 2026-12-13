<?php
/**
 * Agent165 ESPO-OAUTH-VERIFY (agent156 C9).
 * Local mock-only unit test. No DB, no network, no real tokens:
 * GenericProvider (token exchanger) and Crypt are mocked; TokenSetter,
 * ConnectionService, EntityProvider and the Api action classes are real.
 *
 * Victim OAuthAccount is a mock entity whose setters capture state.
 * Attacker is a mock User: isEffectiveAdmin()=false, id != victim user id.
 * ConnectionService / Api classes take NO user/acl dependency at all
 * (asserted via reflection) -- that absence is the point under test.
 * EntityProvider (real) DOES acl->checkEntityRead, tested separately:
 *  - with read grant (acl=true): Api mutates victim tokens (read != edit/admin)
 *  - without read grant (acl=false, default for scopes not in role table):
 *    Forbidden before any mutation.
 */
namespace tests\unit\Espo\Tools\OAuth;

use Espo\Core\Acl;
use Espo\Core\Api\Request;
use Espo\Core\Exceptions\Forbidden;
use Espo\Core\Record\EntityProvider;
use Espo\Core\Session\Session;
use Espo\Core\Utils\Crypt;
use Espo\Entities\OAuthAccount;
use Espo\Entities\OAuthProvider;
use Espo\Entities\User;
use Espo\ORM\EntityManager;
use Espo\ORM\Repository\RDBRepository;
use Espo\Tools\OAuth\Api\DeleteConnection;
use Espo\Tools\OAuth\Api\PostConnection;
use Espo\Tools\OAuth\ConfigDataProvider;
use Espo\Tools\OAuth\ConnectionService;
use Espo\Tools\OAuth\GenericProviderFactory;
use Espo\Tools\OAuth\TokenSetter;
use League\OAuth2\Client\Provider\GenericProvider;
use League\OAuth2\Client\Token\AccessToken;
use PHPUnit\Framework\TestCase;
use ReflectionClass;
use stdClass;

class ConnectionServiceAgent165Test extends TestCase
{
    private string $victimUserId = 'victim-user-id-001';
    private string $attackerUserId = 'attacker-user-id-002';
    private string $accountId = 'victim-oauth-account-id';

    private function logResult(string $line): void
    {
        fwrite(STDOUT, "\nAGENT165_RESULTS $line\n");
    }

    private function attacker(): User
    {
        $user = $this->createMock(User::class);
        $user->method('isEffectiveAdmin')->willReturn(false);
        $user->method('getId')->willReturn($this->attackerUserId);
        return $user;
    }

    /** @return array{account: OAuthAccount, state: stdClass} */
    private function victimAccount(): array
    {
        $state = (object) [
            'accessToken' => 'victim-access-token',
            'refreshToken' => 'victim-refresh-token',
            'expiresAt' => 'sentinel-expiry',
            'saved' => 0,
        ];

        $provider = $this->createMock(OAuthProvider::class);
        $provider->method('isActive')->willReturn(true);
        $provider->method('useAuthorizationPkce')->willReturn(false);
        $provider->method('getClientId')->willReturn('fake-provider-client-id');
        $provider->method('getAuthorizationEndpoint')->willReturn('https://provider.example/authorize');
        $provider->method('getScopes')->willReturn(['scope.read', 'scope.write']);
        $provider->method('getScopeSeparator')->willReturn(' ');
        $provider->method('getAuthorizationPrompt')->willReturn('');
        $provider->method('getAuthorizationParams')->willReturn(null);

        $account = $this->createMock(OAuthAccount::class);
        $account->method('getProvider')->willReturn($provider);
        $account->method('getAccessToken')->willReturnCallback(fn () => $state->accessToken);
        $account->method('getRefreshToken')->willReturnCallback(fn () => $state->refreshToken);
        $account->method('setAccessToken')->willReturnCallback(function ($v) use ($state, $account) {
            $state->accessToken = $v;
            return $account;
        });
        $account->method('setRefreshToken')->willReturnCallback(function ($v) use ($state, $account) {
            $state->refreshToken = $v;
            return $account;
        });
        $account->method('setExpiresAt')->willReturnCallback(function ($v) use ($state, $account) {
            $state->expiresAt = $v;
            return $account;
        });

        return ['account' => $account, 'state' => $state];
    }

    private function service(EntityManager $em, ?stdClass $exchange = null): ConnectionService
    {
        $tokens = new AccessToken([
            'access_token' => 'attacker-access-token',
            'refresh_token' => 'attacker-refresh-token',
            'expires' => 1893456000,
        ]);

        $generic = $this->createMock(GenericProvider::class);
        $generic->method('getAccessToken')->willReturnCallback(
            function ($grant, array $options = []) use ($tokens, $exchange) {
                if ($exchange !== null) {
                    $exchange->grant = $grant;
                    $exchange->code = $options['code'] ?? null;
                }
                return $tokens;
            }
        );

        $factory = $this->createMock(GenericProviderFactory::class);
        $factory->method('create')->willReturn($generic);

        $crypt = $this->createMock(Crypt::class);
        $crypt->method('encrypt')->willReturnCallback(fn (string $s) => 'enc:' . $s);
        $crypt->method('decrypt')->willReturnCallback(fn (string $s) => $s);

        $config = $this->createMock(ConfigDataProvider::class);
        $config->method('getRedirectUri')->willReturn('https://espo.example/oauth/callback');

        return new ConnectionService(
            $em,
            $factory,
            new TokenSetter($crypt),
            $this->createMock(Session::class),
            $config,
        );
    }

    private function entityManager(stdClass $state): EntityManager
    {
        $em = $this->createMock(EntityManager::class);
        $em->method('saveEntity')->willReturnCallback(function () use ($state) {
            $state->saved++;
        });
        return $em;
    }

    public function testServiceDisconnectClearsVictimTokens(): void
    {
        $attacker = $this->attacker();
        $this->assertFalse($attacker->isEffectiveAdmin());
        $this->assertNotSame($this->victimUserId, $attacker->getId());

        ['account' => $account, 'state' => $state] = $this->victimAccount();
        $this->service($this->entityManager($state))->disconnect($account);

        $this->assertNull($state->accessToken);
        $this->assertNull($state->refreshToken);
        $this->assertNull($state->expiresAt);
        $this->assertGreaterThanOrEqual(1, $state->saved);
        $this->logResult('delete_cleared_victim_tokens=true');
        $this->logResult('attacker_is_admin=false');
    }

    public function testServiceConnectStoresAttackerTokens(): void
    {
        $attacker = $this->attacker();
        $this->assertFalse($attacker->isEffectiveAdmin());

        ['account' => $account, 'state' => $state] = $this->victimAccount();
        $exchange = (object) ['grant' => null, 'code' => null];

        $this->service($this->entityManager($state), $exchange)
            ->connect($account, 'attacker-code');

        $this->assertSame('authorization_code', $exchange->grant);
        $this->assertSame('attacker-code', $exchange->code);
        $this->assertSame('enc:attacker-access-token', $state->accessToken);
        $this->assertSame('enc:attacker-refresh-token', $state->refreshToken);
        $this->assertGreaterThanOrEqual(1, $state->saved);
        $this->logResult('connect_stored_attacker_tokens=true');
        $this->logResult('attacker_is_admin=false');
    }

    public function testAuthorizationDataDisclosesProviderClientId(): void
    {
        ['account' => $account, 'state' => $state] = $this->victimAccount();
        $data = $this->service($this->entityManager($state))->getAuthorizationData($account);
        $this->assertSame('fake-provider-client-id', $data->clientId);
        $this->assertSame('https://provider.example/authorize', $data->endpoint);
        $this->logResult('authorization_data_disclosed_client_id=true');
    }

    public function testNoUserOrAclDependencyInServiceOrApi(): void
    {
        foreach ([ConnectionService::class, PostConnection::class, DeleteConnection::class] as $cls) {
            $types = [];
            foreach ((new ReflectionClass($cls))->getConstructor()->getParameters() as $p) {
                $t = $p->getType();
                $types[] = $t ? (string) $t : '?';
            }
            foreach ($types as $type) {
                $this->assertStringNotContainsString(User::class, $type, "$cls depends on User");
                $this->assertStringNotContainsString(Acl::class, $type, "$cls depends on Acl");
            }
            $this->logResult('no_user_acl_dep_' . (new ReflectionClass($cls))->getShortName() . '=true');
        }
    }

    /** Real EntityProvider with acl checkEntityRead => $grant. */
    private function realEntityProvider(bool $grant, OAuthAccount $account, EntityManager $em): EntityProvider
    {
        $repo = $this->createMock(RDBRepository::class);
        $repo->method('getById')->willReturn($account);
        $em->method('getRDBRepositoryByClass')->willReturn($repo);

        $acl = $this->createMock(Acl::class);
        $acl->method('checkEntityRead')->willReturn($grant);

        return new EntityProvider($em, $acl);
    }

    public function testApiDeleteWithReadGrantClearsVictimTokens(): void
    {
        $this->assertFalse($this->attacker()->isEffectiveAdmin());
        ['account' => $account, 'state' => $state] = $this->victimAccount();
        $em = $this->entityManager($state);
        $provider = $this->realEntityProvider(true, $account, $em);

        $request = $this->createMock(Request::class);
        $request->method('getRouteParam')->willReturn($this->accountId);

        (new DeleteConnection($this->service($em), $provider))->process($request);

        $this->assertNull($state->accessToken);
        $this->assertNull($state->refreshToken);
        $this->assertGreaterThanOrEqual(1, $state->saved);
        $this->logResult('api_with_read_grant_delete_cleared_victim_tokens=true');
    }

    public function testApiConnectWithReadGrantStoresAttackerTokens(): void
    {
        ['account' => $account, 'state' => $state] = $this->victimAccount();
        $em = $this->entityManager($state);
        $provider = $this->realEntityProvider(true, $account, $em);
        $exchange = (object) ['grant' => null, 'code' => null];

        $request = $this->createMock(Request::class);
        $request->method('getRouteParam')->willReturn($this->accountId);
        $request->method('getParsedBody')->willReturn((object) ['code' => 'attacker-code']);

        (new PostConnection($this->service($em, $exchange), $provider))->process($request);

        $this->assertSame('enc:attacker-access-token', $state->accessToken);
        $this->assertGreaterThanOrEqual(1, $state->saved);
        $this->logResult('api_with_read_grant_connect_stored_attacker_tokens=true');
    }

    public function testApiWithoutReadGrantIsForbiddenAndTokensIntact(): void
    {
        ['account' => $account, 'state' => $state] = $this->victimAccount();
        $em = $this->entityManager($state);
        $provider = $this->realEntityProvider(false, $account, $em);

        $request = $this->createMock(Request::class);
        $request->method('getRouteParam')->willReturn($this->accountId);

        try {
            (new DeleteConnection($this->service($em), $provider))->process($request);
            $this->fail('Expected Forbidden from EntityProvider::processGet');
        } catch (Forbidden) {
            $this->logResult('api_no_read_grant_forbidden=true');
        }
        $this->assertSame('victim-access-token', $state->accessToken);
        $this->assertSame('victim-refresh-token', $state->refreshToken);
        $this->assertSame(0, $state->saved);
        $this->logResult('api_no_read_grant_tokens_intact=true');
    }
}
