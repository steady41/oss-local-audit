// Agent135 Ghost C2 verify: schedules.publish frame via authors widening.
// Adapted from ghost/test/unit/server/auth/permissions/can-this.test.ts stub patterns:
//  - staff() principal helper (kind:'user', roles by name)
//  - sinon.stub(models.Post, 'findOne') returning a forged Post with related('authors').set(...)
// Entry under test is exactly the schedules endpoint custom permissions(frame):
//   permissions.canThis(frame.options.context).publish.post(frame.options.id)
// Hypothesised mechanism (agent97 §4): Contributor/Author have no post:publish grant,
// authors.js fallthrough `else if (postModel) hasUserPermission ||= isPrimaryAuthor()`,
// then Post.permissible publish branch allows (!isChanging('visibility') with unsafeAttrs {}).
import assert from 'node:assert/strict';
import sinon from 'sinon';
// @ts-expect-error This module lacks type definitions.
import testUtils from '../../../../utils';
// @ts-expect-error This module lacks type definitions.
import models = require('../../../../../core/server/models');
import type permissionsType from '../../../../../core/server/auth/permissions';

const permissions: typeof permissionsType = require('../../../../../core/server/auth/permissions');
const canThis = permissions.canThis as (
  context?: unknown,
) => Record<string, Record<string, (...args: unknown[]) => Promise<any>>>;

const userView = (roles: string[], id = '1') => ({
  id,
  email: 'staff@example.com',
  name: 'Staff',
  status: 'active',
  roles: roles.map((name) => ({ id: `role-${name}`, name })),
});
const staff = (roles: string[], id = '1') => ({
  user: id,
  principal: { kind: 'user', method: 'session', user: userView(roles, id) },
});
const keyView = (role: string | null) => ({
  id: 'key',
  type: role ? 'admin' : 'content',
  user_id: null,
  integration_id: 'integration',
  role: role ? { id: `role-${role}`, name: role } : null,
});
const integrationKey = (role: string | null) => ({
  api_key: { id: 'key', type: role ? 'admin' : 'content' },
  principal: {
    kind: 'integration',
    method: role ? 'admin_api_key' : 'content_api_key',
    apiKey: keyView(role),
    integration: null,
  },
});

describe('Agent135 Ghost C2: schedules.publish frame', function () {
  let findPostSpy: sinon.SinonStub;
  let nextAuthors: any[] = [];

  const primary = testUtils.DataGenerator.Content.users[0]; // joe-bloggs 5951f5fc...
  const other = testUtils.DataGenerator.Content.users[3]; // author    6193c685...

  beforeEach(function () {
    nextAuthors = [primary];
    findPostSpy = sinon.stub(models.Post, 'findOne').callsFake(function () {
      const post = models.Post.forge({
        id: 'agent135-post-1',
        title: 'Agent135 scheduled post',
        slug: 'agent135-post',
        status: 'scheduled',
      });
      post.related('authors').set(nextAuthors);
      return Promise.resolve(post);
    });
  });

  afterEach(function () {
    sinon.restore();
  });

  async function publishAllowed(context: unknown): Promise<boolean> {
    try {
      await canThis(context).publish.post('agent135-post-1');
      return true;
    } catch (err: any) {
      console.log(`AGENT135-CASE denied errorType=${err && err.errorType} message=${err && err.message}`);
      return false;
    }
  }

  it('A MAIN: Contributor primary author (no post:publish grant) -> ALLOW (hypothesis)', async function () {
    nextAuthors = [primary];
    const allowed = await publishAllowed(staff(['Contributor'], primary.id));
    console.log(`AGENT135-CASE A contributor-primary allowed=${allowed}`);
    assert.equal(allowed, true, 'Contributor primary author should PASS schedules.publish frame');
    sinon.assert.calledOnce(findPostSpy);
  });

  it('B CONTROL: Contributor on OTHER primary author scheduled post -> DENY', async function () {
    nextAuthors = [other];
    const allowed = await publishAllowed(staff(['Contributor'], primary.id));
    console.log(`AGENT135-CASE B contributor-other allowed=${allowed}`);
    assert.equal(allowed, false);
  });

  it('B2 CONTROL: Contributor co-author but NOT primary -> DENY', async function () {
    nextAuthors = [other, primary];
    const allowed = await publishAllowed(staff(['Contributor'], primary.id));
    console.log(`AGENT135-CASE B2 contributor-coauthor-not-primary allowed=${allowed}`);
    assert.equal(allowed, false);
  });

  it('C CONTROL grant: Editor (post:all incl post:publish) non-author -> ALLOW', async function () {
    nextAuthors = [primary];
    const allowed = await publishAllowed(staff(['Editor'], other.id));
    console.log(`AGENT135-CASE C editor-grant-nonprimary allowed=${allowed}`);
    assert.equal(allowed, true);
  });

  it('C2 CONTROL grant: Scheduler Integration (post:[publish] only) non-author -> ALLOW', async function () {
    nextAuthors = [primary];
    const allowed = await publishAllowed(integrationKey('Scheduler Integration'));
    console.log(`AGENT135-CASE C2 scheduler-integration-grant-nonprimary allowed=${allowed}`);
    assert.equal(allowed, true);
  });

  it('D SANITY: Author primary author -> ALLOW (same widening, no privilege gain)', async function () {
    nextAuthors = [other];
    const allowed = await publishAllowed(staff(['Author'], other.id));
    console.log(`AGENT135-CASE D author-primary allowed=${allowed}`);
    assert.equal(allowed, true);
  });
});

// --- Timing/force guard inputs (post-scheduling), adapted from
// ghost/test/unit/server/services/post-scheduling/post-scheduling.test.js
// pattern: sinon.stub(api, 'posts').get(() => ({read, edit})) then
// postScheduling.publish('posts', id, force, {id, context:{internal:true}}).
// This checks only the guard inputs (published_at vs tolerance/force in
// post-scheduling.js publishNow), not an HTTP publish.
const moment = require('moment');
const api = require('../../../../../core/server/api').endpoints;
const postScheduling = require('../../../../../core/server/services/posts/post-scheduling');

describe('Agent135 Ghost C2 timing guard inputs', function () {
  afterEach(function () {
    sinon.restore();
  });

  function stubReadEdit(publishedAtIso: string) {
    const post: any = {
      id: 'agent135-post-1',
      status: 'scheduled',
      published_at: publishedAtIso,
      updated_at: moment().toISOString(true),
    };
    const read = sinon.stub().resolves({ posts: [post] });
    const edit = sinon.stub().resolves({ posts: [{ ...post, status: 'published' }] });
    (sinon.stub as any)(api, 'posts').get(() => ({ read, edit }));
    return { post, read, edit };
  }

  it('T+60min force=true -> NO_OP, edit not called (future beyond 5min tolerance)', async function () {
    const { edit } = stubReadEdit(moment().add(60, 'minutes').toISOString(true));
    const result: any = await postScheduling.publish('posts', 'agent135-post-1', true, {
      id: 'agent135-post-1',
      context: { internal: true },
    });
    console.log(`AGENT135-TIMING future60-force scheduledResource=${result.scheduledResource}`);
    assert.equal(result.scheduledResource, null);
    sinon.assert.notCalled(edit);
  });

  it('T-30min force=false -> NotFound (past beyond tolerance, no force)', async function () {
    const { edit } = stubReadEdit(moment().subtract(30, 'minutes').toISOString(true));
    let errType = '';
    try {
      await postScheduling.publish('posts', 'agent135-post-1', false, {
        id: 'agent135-post-1',
        context: { internal: true },
      });
    } catch (err: any) {
      errType = err.errorType;
    }
    console.log(`AGENT135-TIMING past30-noforce errorType=${errType}`);
    assert.equal(errType, 'NotFoundError');
    sinon.assert.notCalled(edit);
  });

  it('T-30min force=true -> publishes (past-schedule with force, after frame allows)', async function () {
    const { edit } = stubReadEdit(moment().subtract(30, 'minutes').toISOString(true));
    const result: any = await postScheduling.publish('posts', 'agent135-post-1', true, {
      id: 'agent135-post-1',
      context: { internal: true },
    });
    console.log(`AGENT135-TIMING past30-force status=${result.scheduledResource && result.scheduledResource.status}`);
    assert.equal(result.scheduledResource.status, 'published');
    sinon.assert.calledOnce(edit);
  });

  it('T+3min force=false -> publishes early within 5min tolerance', async function () {
    const { edit } = stubReadEdit(moment().add(3, 'minutes').toISOString(true));
    const result: any = await postScheduling.publish('posts', 'agent135-post-1', false, {
      id: 'agent135-post-1',
      context: { internal: true },
    });
    console.log(`AGENT135-TIMING future3-noforce status=${result.scheduledResource && result.scheduledResource.status}`);
    assert.equal(result.scheduledResource.status, 'published');
    sinon.assert.calledOnce(edit);
  });
});
