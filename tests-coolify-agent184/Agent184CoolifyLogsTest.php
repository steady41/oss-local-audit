<?php

use App\Models\Application;
use App\Models\Environment;
use App\Models\InstanceSettings;
use App\Models\PrivateKey;
use App\Models\Project;
use App\Models\Server;
use App\Models\Service;
use App\Models\StandaloneDocker;
use App\Models\StandalonePostgresql;
use App\Models\Team;
use App\Models\User;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Support\Facades\Process;
use Illuminate\Support\Facades\Queue;
use Illuminate\Support\Once;
use Illuminate\Support\Str;

uses(RefreshDatabase::class);

beforeEach(function () {
    Server::flushIdentityMap();
    Queue::fake();
    config()->set('app.maintenance.store', 'array');
    config()->set('cache.default', 'array');

    InstanceSettings::query()->delete();
    $settings = new InstanceSettings(['is_api_enabled' => true]);
    $settings->id = 0;
    $settings->save();
    Once::flush();

    $this->team = Team::factory()->create();
    $this->owner = User::factory()->create();
    $this->team->members()->attach($this->owner->id, ['role' => 'owner']);

    $server = Server::factory()->create([
        'team_id' => $this->team->id,
        'private_key_id' => PrivateKey::factory()->create(['team_id' => $this->team->id])->id,
    ]);
    $server->settings->update(['is_reachable' => true, 'is_usable' => true, 'force_disabled' => false]);
    $this->server = $server;
    $this->destination = StandaloneDocker::where('server_id', $server->id)->firstOrFail();

    // Project1 = shop (granted), Project2 = blog (out of grant), same team
    $this->shop = Project::factory()->create(['team_id' => $this->team->id, 'name' => 'shop']);
    $this->shopEnv = Environment::factory()->create(['project_id' => $this->shop->id, 'name' => 'prod']);
    $this->blog = Project::factory()->create(['team_id' => $this->team->id, 'name' => 'blog']);
    $this->blogEnv = Environment::factory()->create(['project_id' => $this->blog->id, 'name' => 'staging']);

    $dest = ['destination_id' => $this->destination->id, 'destination_type' => $this->destination->getMorphClass()];

    $this->shopApp = Application::factory()->create(['name' => 'shop-api', 'environment_id' => $this->shopEnv->id, ...$dest]);
    $this->blogApp = Application::factory()->create(['name' => 'blog-web', 'environment_id' => $this->blogEnv->id, ...$dest]);

    $this->shopDb = StandalonePostgresql::create([
        'uuid' => (string) Str::uuid(),
        'name' => 'shop-db',
        'postgres_user' => 'postgres',
        'postgres_password' => 'password',
        'postgres_db' => 'db',
        'image' => 'postgres:17',
        'environment_id' => $this->shopEnv->id,
        ...$dest,
    ]);
    $this->blogDb = StandalonePostgresql::create([
        'uuid' => (string) Str::uuid(),
        'name' => 'blog-db',
        'postgres_user' => 'postgres',
        'postgres_password' => 'password',
        'postgres_db' => 'db',
        'image' => 'postgres:17',
        'environment_id' => $this->blogEnv->id,
        ...$dest,
    ]);

    $this->shopService = Service::factory()->create([
        'environment_id' => $this->shopEnv->id,
        'server_id' => $server->id,
        ...$dest,
        'docker_compose_raw' => "services:\n  web:\n    image: nginx\n",
    ]);
    $this->blogService = Service::factory()->create([
        'environment_id' => $this->blogEnv->id,
        'server_id' => $server->id,
        ...$dest,
        'docker_compose_raw' => "services:\n  web:\n    image: nginx\n",
    ]);

    // Scoped member: AccessResolver member grant = Project1 (shop) only, levels read+read:sensitive
    $member = User::factory()->create();
    $this->team->members()->attach($member->id, ['role' => 'member', 'access' => json_encode([
        ['scope' => 'project', 'uuid' => $this->shop->uuid, 'levels' => ['read', 'read:sensitive']],
    ])]);
    $this->member = $member;

    $scoped = $member->createToken('agent184-scoped', ['read', 'read:sensitive'], null, $this->team->id);
    $scoped->accessToken->forceFill(['scopes' => [['scope' => 'project', 'uuid' => $this->shop->uuid]]])->save();
    $this->scopedToken = $scoped->plainTextToken;

    $ownerTok = $this->owner->createToken('agent184-owner', ['read', 'read:sensitive'], null, $this->team->id);
    $this->ownerToken = $ownerTok->plainTextToken;

    agent184FakeDocker([
        ['ID' => 'blog-db-container', 'Names' => 'blog-db-name', 'State' => 'running', 'Labels' => "coolify.databaseUuid={$this->blogDb->uuid}"],
        ['ID' => 'shop-db-container', 'Names' => 'shop-db-name', 'State' => 'running', 'Labels' => "coolify.databaseUuid={$this->shopDb->uuid}"],
        ['ID' => 'blog-svc-container', 'Names' => 'blog-svc-name', 'State' => 'running', 'Labels' => "coolify.name=web-{$this->blogService->uuid}"],
        ['ID' => 'shop-svc-container', 'Names' => 'shop-svc-name', 'State' => 'running', 'Labels' => "coolify.name=web-{$this->shopService->uuid}"],
        ['ID' => 'blog-app-container', 'Names' => 'blog-app-name', 'State' => 'running', 'Labels' => "coolify.applicationId={$this->blogApp->id}"],
        ['ID' => 'shop-app-container', 'Names' => 'shop-app-name', 'State' => 'running', 'Labels' => "coolify.applicationId={$this->shopApp->id}"],
    ]);
});

function agent184FakeDocker(array $containers): void
{
    Process::fake(function ($process) use ($containers) {
        $script = remoteProcessScript($process);
        $script = is_array($script) ? implode("\n", $script) : $script;

        return match (true) {
            str_contains($script, 'docker ps -a') => Process::result(output: collect($containers)->map(fn ($row) => json_encode($row))->implode(PHP_EOL)),
            str_contains($script, 'docker inspect') => Process::result(output: json_encode(['State' => ['Status' => 'running']])),
            str_contains($script, 'docker logs') => Process::result(output: 'ZZMARKER184 log line'),
            default => Process::result(),
        };
    });
}

function agent184Get(string $token, string $uri)
{
    app('auth')->forgetGuards();

    return test()->withHeaders(['Authorization' => 'Bearer '.$token])->getJson($uri);
}

it('agent184 scoped logs boundary matrix', function () {
    $shopDb = agent184Get($this->scopedToken, "/api/v1/databases/{$this->shopDb->uuid}/logs");
    $blogDb = agent184Get($this->scopedToken, "/api/v1/databases/{$this->blogDb->uuid}/logs");
    $shopSvc = agent184Get($this->scopedToken, "/api/v1/services/{$this->shopService->uuid}/logs?sub_service_name=web");
    $blogSvc = agent184Get($this->scopedToken, "/api/v1/services/{$this->blogService->uuid}/logs?sub_service_name=web");
    $shopApp = agent184Get($this->scopedToken, "/api/v1/applications/{$this->shopApp->uuid}/logs");
    $blogApp = agent184Get($this->scopedToken, "/api/v1/applications/{$this->blogApp->uuid}/logs");
    $ownerBlogDb = agent184Get($this->ownerToken, "/api/v1/databases/{$this->blogDb->uuid}/logs");
    $ownerBlogSvc = agent184Get($this->ownerToken, "/api/v1/services/{$this->blogService->uuid}/logs?sub_service_name=web");

    $marker = fn ($r) => str_contains((string) $r->getContent(), 'ZZMARKER184') ? 'true' : 'false';

    fwrite(STDERR, "\nAGENT184_RESULTS "
        ."scoped_shop_db_status={$shopDb->getStatusCode()} scoped_shop_db_marker={$marker($shopDb)} "
        ."scoped_blog_db_status={$blogDb->getStatusCode()} scoped_blog_db_marker={$marker($blogDb)} "
        ."scoped_shop_svc_status={$shopSvc->getStatusCode()} scoped_shop_svc_marker={$marker($shopSvc)} "
        ."scoped_blog_svc_status={$blogSvc->getStatusCode()} scoped_blog_svc_marker={$marker($blogSvc)} "
        ."scoped_shop_app_status={$shopApp->getStatusCode()} scoped_shop_app_marker={$marker($shopApp)} "
        ."scoped_blog_app_status={$blogApp->getStatusCode()} scoped_blog_app_marker={$marker($blogApp)} "
        ."owner_blog_db_status={$ownerBlogDb->getStatusCode()} owner_blog_db_marker={$marker($ownerBlogDb)} "
        ."owner_blog_svc_status={$ownerBlogSvc->getStatusCode()} owner_blog_svc_marker={$marker($ownerBlogSvc)}"
        ."\n");

    // In-grant controls: scoped token must reach logs in Project1
    expect($shopDb->getStatusCode())->toBe(200)
        ->and($marker($shopDb))->toBe('true')
        ->and($shopSvc->getStatusCode())->toBe(200)
        ->and($marker($shopSvc))->toBe('true')
        ->and($shopApp->getStatusCode())->toBe(200)
        ->and($marker($shopApp))->toBe('true')
        // Out-of-grant same-team: secure expectation is 404 (global scope / authorize), vulnerable is 200+marker
        ->and($blogDb->getStatusCode())->toBe(404)
        ->and($marker($blogDb))->toBe('false')
        ->and($blogSvc->getStatusCode())->toBe(404)
        ->and($marker($blogSvc))->toBe('false')
        ->and($blogApp->getStatusCode())->toBe(404)
        ->and($marker($blogApp))->toBe('false')
        // Owner controls: harness must return logs for out-of-grant resources
        ->and($ownerBlogDb->getStatusCode())->toBe(200)
        ->and($marker($ownerBlogDb))->toBe('true')
        ->and($ownerBlogSvc->getStatusCode())->toBe(200)
        ->and($marker($ownerBlogSvc))->toBe('true');
});
