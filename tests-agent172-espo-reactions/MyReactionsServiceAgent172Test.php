<?php
/**
 * Agent172 ESPO-REACTIONS-VERIFY (agent156 C8).
 * Mock-only unit test. No DB/network. Real MyReactionsService,
 * EntityProvider, Post/DeleteMyReactions, GetNoteReactors and PutStar
 * (control); mocked EM/User(attacker)/Config/WebSocket/NotificationService/repositories.
 *
 * Layers recorded separately (agent165 narrowing pattern):
 *  - Service layer: MyReactionsService has NO Acl dependency (reflection);
 *    react()/unReact() only check allowed type + TYPE_POST, then save/remove
 *    a UserReaction for a Note object handed to it.
 *  - Api layer: Post/DeleteMyReactions + GetNoteReactors have no direct Acl
 *    either, but all call EntityProvider->getByClass() FIRST, and real
 *    EntityProvider::processGet throws Forbidden when acl->checkEntityRead=false.
 *    Note's custom checker (Classes/Acl/Note/AccessChecker:90-106) is
 *    parent-stream based, so an attacker with no stream/read on the parent
 *    gets checkEntityRead=false.
 */
namespace tests\unit\Espo\Tools\Stream;

use Espo\Core\Acl;
use Espo\Core\Api\Request;
use Espo\Core\Exceptions\Forbidden;
use Espo\Core\Record\EntityProvider;
use Espo\Core\Record\SearchParamsFetcher;
use Espo\Core\Select\SearchParams;
use Espo\Core\Select\SelectBuilder as CoreSelectBuilder;
use Espo\Core\Select\SelectBuilderFactory;
use Espo\Core\Utils\Config;
use Espo\Core\WebSocket\Submission as WebSocketSubmission;
use Espo\Entities\Team;
use Espo\Entities\Note;
use Espo\Entities\User;
use Espo\Entities\UserReaction;
use Espo\ORM\EntityCollection;
use Espo\ORM\EntityManager;
use Espo\ORM\Executor\QueryExecutor;
use Espo\ORM\Query\Select as OrmSelect;
use Espo\ORM\Query\SelectBuilder as OrmSelectBuilder;
use Espo\ORM\Repository\RDBRepository;
use Espo\ORM\Repository\RDBSelectBuilder;
use Espo\Tools\Stars\Api\PutStar;
use Espo\Tools\Stars\StarService;
use Espo\Tools\Stream\Api\DeleteMyReactions;
use Espo\Tools\Stream\Api\GetNoteReactors;
use Espo\Tools\Stream\Api\PostMyReactions;
use Espo\Tools\Stream\MyReactionsService;
use Espo\Tools\UserReaction\NotificationService;
use Closure;
use PDOStatement;
use PHPUnit\Framework\TestCase;
use ReflectionClass;
use stdClass;

class MyReactionsServiceAgent172Test extends TestCase
{
    private string $attackerId = 'attacker-user-id-002';
    private string $noteId = 'victim-note-id-001';
    private string $parentId = 'victim-parent-id-001';

    private function logResult(string $line): void
    {
        fwrite(STDOUT, "\nAGENT172_RESULTS $line\n");
    }

    private function attacker(): User
    {
        $user = $this->createMock(User::class);
        $user->method('isEffectiveAdmin')->willReturn(false);
        $user->method('getId')->willReturn($this->attackerId);
        $user->method('isRegular')->willReturn(true);
        return $user;
    }

    private function victimNote(): Note
    {
        $note = $this->createMock(Note::class);
        $note->method('getId')->willReturn($this->noteId);
        $note->method('getType')->willReturn(Note::TYPE_POST);
        $note->method('getParentType')->willReturn('Opportunity');
        $note->method('getParentId')->willReturn($this->parentId);
        // getEntityType() is final in Espo\ORM\BaseEntity (returns $this->entityType);
        // cannot stub it on a mock, so set the protected property directly.
        $prop = new \ReflectionProperty(\Espo\ORM\BaseEntity::class, 'entityType');
        $prop->setAccessible(true);
        $prop->setValue($note, Note::ENTITY_TYPE);
        return $note;
    }

    /** New UserReaction mock capturing setParent/setUser/setType. */
    private function newReaction(stdClass $state): UserReaction
    {
        $reaction = $this->createMock(UserReaction::class);
        $reaction->method('setParent')->willReturnCallback(
            function ($parent) use ($state, $reaction) {
                $state->reactionParent = $parent;
                return $reaction;
            }
        );
        $reaction->method('setUser')->willReturnCallback(
            function ($user) use ($state, $reaction) {
                $state->reactionUser = $user;
                return $reaction;
            }
        );
        $reaction->method('setType')->willReturnCallback(
            function ($type) use ($state, $reaction) {
                $state->reactionType = $type;
                return $reaction;
            }
        );
        return $reaction;
    }

    /**
     * Build fresh env per test. $existingReaction != null makes unReact find one.
     * @return array{em: EntityManager, service: MyReactionsService, state: stdClass, note: Note, attacker: User, txNoteRepo: RDBRepository}
     */
    private function env(?object $existingReaction = null): array
    {
        $state = (object) [
            'savedReactions' => [],
            'removedReactions' => [],
            'notified' => 0,
            'unreadRemoved' => 0,
            'wsTopics' => [],
            'deleteExecuted' => 0,
            'reactionParent' => null,
            'reactionUser' => null,
            'reactionType' => null,
            'reactorQueryExecuted' => false,
            'reactorList' => [],
        ];

        $attacker = $this->attacker();
        $note = $this->victimNote();
        $newReaction = $this->newReaction($state);

        // --- TransactionManager: run closure inline ---
        $tx = $this->createMock(\Espo\ORM\TransactionManager::class);
        $tx->method('run')->willReturnCallback(fn (Closure $fn) => $fn());

        // --- UserReaction repository (react: forUpdate->where->findOne=null; unReact: where->findOne=existing) ---
        $builder = $this->createMock(RDBSelectBuilder::class);
        $builder->method('where')->willReturn($builder);
        $builder->method('findOne')->willReturn($existingReaction);

        $reactionRepo = $this->createMock(RDBRepository::class);
        $reactionRepo->method('forUpdate')->willReturn($builder);
        $reactionRepo->method('where')->willReturn($builder);
        $reactionRepo->method('getNew')->willReturn($newReaction);

        // --- Note repository (EntityProvider path) ---
        $noteRepo = $this->createMock(RDBRepository::class);
        $noteRepo->method('getById')->willReturn($note);

        // --- User repository (reactors path) ---
        $collection = $this->createMock(EntityCollection::class);
        $reactorList = [['id' => 'reactor-user-id', 'name' => 'Reactor One', 'userName' => 'reactor1']];
        $collection->method('getValueMapList')->willReturn($reactorList);
        $state->reactorList = $reactorList;

        $reactorBuilder = $this->createMock(RDBSelectBuilder::class);
        $reactorBuilder->method('find')->willReturnCallback(function () use ($state, $collection) {
            $state->reactorQueryExecuted = true;
            return $collection;
        });
        $reactorBuilder->method('count')->willReturnCallback(function () use ($state) {
            $state->reactorQueryExecuted = true;
            return 1;
        });

        $userRepo = $this->createMock(RDBRepository::class);
        $userRepo->method('clone')->willReturnCallback(function () use ($state, $reactorBuilder) {
            $state->reactorQueryExecuted = true;
            return $reactorBuilder;
        });

        // --- QueryExecutor (deleteAll inside react) ---
        $executor = $this->createMock(QueryExecutor::class);
        $executor->method('execute')->willReturnCallback(function () use ($state) {
            $state->deleteExecuted++;
            return $this->createMock(PDOStatement::class);
        });

        $em = $this->createMock(EntityManager::class);
        $em->method('getTransactionManager')->willReturn($tx);
        $em->method('getQueryExecutor')->willReturn($executor);
        $em->method('getRDBRepositoryByClass')->willReturnCallback(
            function (string $cls) use ($reactionRepo, $noteRepo, $userRepo) {
                return match ($cls) {
                    UserReaction::class => $reactionRepo,
                    Note::class => $noteRepo,
                    User::class => $userRepo,
                    default => $reactionRepo,
                };
            }
        );
        $em->method('saveEntity')->willReturnCallback(function ($entity) use ($state) {
            $state->savedReactions[] = $entity;
        });
        $em->method('removeEntity')->willReturnCallback(function ($entity) use ($state) {
            $state->removedReactions[] = $entity;
        });

        $config = $this->createMock(Config::class);
        $config->method('get')->willReturn(['Like', 'Love']);

        $ws = $this->createMock(WebSocketSubmission::class);
        $ws->method('submit')->willReturnCallback(function (string $topic) use ($state) {
            $state->wsTopics[] = $topic;
        });

        $notify = $this->createMock(NotificationService::class);
        $notify->method('notifyNote')->willReturnCallback(function () use ($state) {
            $state->notified++;
        });
        $notify->method('removeNoteUnread')->willReturnCallback(function () use ($state) {
            $state->unreadRemoved++;
        });

        $service = new MyReactionsService($config, $em, $attacker, $ws, $notify);

        return [
            'em' => $em,
            'service' => $service,
            'state' => $state,
            'note' => $note,
            'attacker' => $attacker,
            'noteRepo' => $noteRepo,
            'userRepo' => $userRepo,
        ];
    }

    private function realEntityProvider(bool $grant, EntityManager $em): EntityProvider
    {
        $acl = $this->createMock(Acl::class);
        $acl->method('checkEntityRead')->willReturn($grant);
        return new EntityProvider($em, $acl);
    }

    private function request(string $id, string $type = 'Like'): Request
    {
        $request = $this->createMock(Request::class);
        $request->method('getRouteParam')->willReturnCallback(
            fn (string $name) => match ($name) {
                'id' => $id,
                'type' => $type,
                'entityType' => 'Team',
                default => null,
            }
        );
        return $request;
    }

    // ---------- Service layer ----------

    public function testServiceReactCreatesReactionWithoutAnyAclCheck(): void
    {
        $this->assertFalse($this->attacker()->isEffectiveAdmin());
        $e = $this->env();
        // Service never receives an Acl; attacker read access is never consulted.
        $e['service']->react($e['note'], 'Like');

        $this->assertCount(1, $e['state']->savedReactions);
        $this->assertSame('Like', $e['state']->reactionType);
        $this->assertSame($e['note'], $e['state']->reactionParent);
        $this->assertSame($this->attackerId, $e['state']->reactionUser->getId());
        $this->assertSame(1, $e['state']->notified);
        $this->logResult('service_react_created_reaction=true');
        $this->logResult('service_react_saved_entity=true');
        $this->logResult('service_react_notified_author=true');
        $this->logResult('attacker_is_admin=false');
    }

    public function testServiceUnReactRemovesReactionWithoutAnyAclCheck(): void
    {
        $existing = $this->createMock(UserReaction::class);
        $e = $this->env($existing);
        $e['service']->unReact($e['note'], 'Like');

        $this->assertCount(1, $e['state']->removedReactions);
        $this->assertSame($existing, $e['state']->removedReactions[0]);
        $this->logResult('service_unreact_removed_reaction=true');
    }

    public function testNoAclDependencyInServiceOrApiReflection(): void
    {
        foreach ([MyReactionsService::class, PostMyReactions::class, DeleteMyReactions::class, GetNoteReactors::class] as $cls) {
            $types = [];
            foreach ((new ReflectionClass($cls))->getConstructor()->getParameters() as $p) {
                $t = $p->getType();
                $types[] = $t ? (string) $t : '?';
            }
            foreach ($types as $type) {
                $this->assertStringNotContainsString(Acl::class, $type, "$cls depends on Acl directly");
            }
            $this->logResult('no_direct_acl_dep_' . (new ReflectionClass($cls))->getShortName() . '=true');
        }
        $this->assertFalse(method_exists(MyReactionsService::class, 'getReactors'));
        $this->logResult('service_has_no_getReactors_method=true');
        $this->logResult('service_consults_acl=false');
    }

    // ---------- Api layer (real EntityProvider) ----------

    public function testApiPostWithoutReadGrantForbiddenAndNoReaction(): void
    {
        $e = $this->env();
        $provider = $this->realEntityProvider(false, $e['em']);
        try {
            (new PostMyReactions($provider, $e['service']))->process($this->request($this->noteId));
            $this->fail('Expected Forbidden from EntityProvider::processGet');
        } catch (Forbidden) {
            $this->logResult('api_no_read_grant_post_forbidden=true');
        }
        $this->assertCount(0, $e['state']->savedReactions);
        $this->assertSame(0, $e['state']->notified);
        $this->logResult('api_no_read_grant_post_reaction_saved=false');
    }

    public function testApiPostWithReadGrantCreatesReaction(): void
    {
        $e = $this->env();
        $provider = $this->realEntityProvider(true, $e['em']);
        (new PostMyReactions($provider, $e['service']))->process($this->request($this->noteId));
        $this->assertCount(1, $e['state']->savedReactions);
        $this->logResult('api_with_read_grant_post_reaction_created=true');
    }

    public function testApiDeleteWithoutReadGrantForbiddenAndNothingRemoved(): void
    {
        $existing = $this->createMock(UserReaction::class);
        $e = $this->env($existing);
        $provider = $this->realEntityProvider(false, $e['em']);
        try {
            (new DeleteMyReactions($provider, $e['service']))->process($this->request($this->noteId));
            $this->fail('Expected Forbidden');
        } catch (Forbidden) {
            $this->logResult('api_no_read_grant_delete_forbidden=true');
        }
        $this->assertCount(0, $e['state']->removedReactions);
        $this->logResult('api_no_read_grant_delete_removed=false');
    }

    public function testApiDeleteWithReadGrantRemovesReaction(): void
    {
        $existing = $this->createMock(UserReaction::class);
        $e = $this->env($existing);
        $provider = $this->realEntityProvider(true, $e['em']);
        (new DeleteMyReactions($provider, $e['service']))->process($this->request($this->noteId));
        $this->assertCount(1, $e['state']->removedReactions);
        $this->logResult('api_with_read_grant_delete_reaction_removed=true');
    }

    // ---------- Reactors ----------

    public function testReactorsWithoutReadGrantForbiddenAndQueryNotExecuted(): void
    {
        $e = $this->env();
        $provider = $this->realEntityProvider(false, $e['em']);
        $api = new GetNoteReactors(
            $provider,
            $this->createMock(SearchParamsFetcher::class),
            $this->createMock(SelectBuilderFactory::class),
            $e['em'],
        );
        try {
            $api->process($this->request($this->noteId));
            $this->fail('Expected Forbidden');
        } catch (Forbidden) {
            $this->logResult('reactors_no_read_grant_forbidden=true');
        }
        $this->assertFalse($e['state']->reactorQueryExecuted);
        $this->logResult('reactors_no_read_grant_query_executed=false');
        $this->logResult('reactors_no_read_grant_list_disclosed=false');
    }

    public function testReactorsWithReadGrantReturnsList(): void
    {
        $e = $this->env();
        $provider = $this->realEntityProvider(true, $e['em']);

        $ormBuilder = $this->createMock(OrmSelectBuilder::class);
        $ormBuilder->method('select')->willReturn($ormBuilder);
        $ormBuilder->method('where')->willReturn($ormBuilder);
        $ormBuilder->method('build')->willReturn($this->createMock(OrmSelect::class));

        $coreBuilder = $this->createMock(CoreSelectBuilder::class);
        $coreBuilder->method('from')->willReturn($coreBuilder);
        $coreBuilder->method('withSearchParams')->willReturn($coreBuilder);
        $coreBuilder->method('withStrictAccessControl')->willReturn($coreBuilder);
        $coreBuilder->method('withDefaultOrder')->willReturn($coreBuilder);
        $coreBuilder->method('buildQueryBuilder')->willReturn($ormBuilder);

        $factory = $this->createMock(SelectBuilderFactory::class);
        $factory->method('create')->willReturn($coreBuilder);

        $fetcher = $this->createMock(SearchParamsFetcher::class);
        $fetcher->method('fetch')->willReturn($this->createMock(SearchParams::class));

        $api = new GetNoteReactors($provider, $fetcher, $factory, $e['em']);
        $response = $api->process($this->request($this->noteId));

        $this->assertTrue($e['state']->reactorQueryExecuted);
        $body = (string) $response->getBody();
        $this->assertStringContainsString('reactor1', $body);
        $this->logResult('reactors_with_read_grant_list_returned=true');
        $this->logResult('reactors_with_read_grant_total=1');
    }

    // ---------- Control: PutStar ----------

    public function testPutStarControlDeniedWithoutReadGrant(): void
    {
        $state = (object) ['starCalls' => 0];
        $target = $this->createMock(Team::class);
        $repo = $this->createMock(RDBRepository::class);
        $repo->method('getById')->willReturn($target);

        $em = $this->createMock(EntityManager::class);
        $em->method('getRDBRepository')->willReturn($repo);

        $acl = $this->createMock(Acl::class);
        $acl->method('checkEntityRead')->willReturn(false);

        $star = $this->createMock(StarService::class);
        $star->method('star')->willReturnCallback(function () use ($state) {
            $state->starCalls++;
        });

        try {
            (new PutStar($em, $acl, $this->attacker(), $star))->process($this->request($this->noteId));
            $this->fail('Expected Forbidden');
        } catch (Forbidden) {
            $this->logResult('putstar_no_read_grant_forbidden=true');
        }
        $this->assertSame(0, $state->starCalls);
        $this->logResult('putstar_no_read_grant_star_called=false');
    }

    public function testPutStarControlWithReadGrantStars(): void
    {
        $state = (object) ['starCalls' => 0];
        $target = $this->createMock(Team::class);
        $repo = $this->createMock(RDBRepository::class);
        $repo->method('getById')->willReturn($target);

        $em = $this->createMock(EntityManager::class);
        $em->method('getRDBRepository')->willReturn($repo);

        $acl = $this->createMock(Acl::class);
        $acl->method('checkEntityRead')->willReturn(true);

        $star = $this->createMock(StarService::class);
        $star->method('star')->willReturnCallback(function () use ($state) {
            $state->starCalls++;
        });

        (new PutStar($em, $acl, $this->attacker(), $star))->process($this->request($this->noteId));
        $this->assertSame(1, $state->starCalls);
        $this->logResult('putstar_with_read_grant_star_called=true');
    }
}
