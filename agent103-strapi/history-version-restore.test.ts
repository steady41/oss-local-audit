/**
 * Agent103 Strapi C1 (HIST-RESTORE) — controller unit characterization test.
 *
 * Target: strapi/strapi @ de396317f65d847a50a6e7770184b67595b582c4 (5.66.0)
 * File under test (real, unmodified):
 *   packages/core/content-manager/server/src/history/controllers/history-version.ts
 *   restoreVersion() builds the permission checker from
 *   request.body.contentType (:98-105) and then calls
 *   history.restoreVersion(versionId) (:113) with no comparison against the
 *   version's DB contentType (real service:
 *   history/services/history.ts:209-216 loads version by id and uses
 *   version.contentType). The mock history service below mimics ONLY that
 *   documented DB lookup: versionId -> stored contentType/documentId.
 *
 * These tests assert the PRE-FIX (vulnerable) behaviour, so they pass on
 * de396317 if C1 is real, and would FAIL on a fixed controller:
 *  - exploit: body contentType A (granted) + versionId of a B version
 *    (not granted) => no ForbiddenError, restore invoked for the B version.
 *  - control: body contentType B (not granted) => ForbiddenError, no restore.
 *  - legit control: body A + A version => restore invoked.
 * Adapted from packages/core/content-manager/server/src/custom-order/
 * controllers/__tests__/custom-order.test.ts (mock '../../../utils' +
 * real controller factory with a minimal strapi mock).
 */
import { errors } from '@strapi/utils';

import { getService as getContentManagerService } from '../../../utils';
import { createHistoryVersionController } from '../history-version';

jest.mock('../../../utils', () => ({
  getService: jest.fn(),
}));

const ALLOWED_A = 'api::article.article'; // attacker's granted update type
const RESTRICTED_B = 'api::secret.secret'; // victim type, no grant

// DB-like version store the mocked history service restores from
// (mirrors history service: findOne by id, use version.contentType).
const VERSION_DB: Record<number, { contentType: string; documentId: string }> = {
  1: { contentType: ALLOWED_A, documentId: 'article-doc' },
  999: { contentType: RESTRICTED_B, documentId: 'secret-doc' },
};

const setup = () => {
  const checkerCreate = jest.fn(({ model }: { model: string }) => ({
    cannot: {
      // Grants update ONLY for the allowed (body-supplied) type A.
      update: jest.fn(() => model !== ALLOWED_A),
    },
  }));

  jest.mocked(getContentManagerService).mockImplementation(((name: string) => {
    if (name === 'permission-checker') {
      return { create: checkerCreate };
    }
    throw new Error(`Unexpected service ${name}`);
  }) as any);

  const restoredContentTypes: string[] = [];
  const historyService = {
    restoreVersion: jest.fn(async (versionId: number) => {
      const version = VERSION_DB[versionId];
      if (!version) {
        throw new errors.NotFoundError('History version not found');
      }
      restoredContentTypes.push(version.contentType);
      return { documentId: version.documentId };
    }),
  };

  const strapi = {
    service: jest.fn(() => historyService),
    getModel: jest.fn(() => null),
  } as any;

  const controller = createHistoryVersionController({ strapi });
  return { controller, checkerCreate, historyService, restoredContentTypes };
};

const createCtx = (bodyContentType: string, versionId: string) =>
  ({
    params: { versionId },
    request: {
      body: { contentType: bodyContentType },
      // restoreVersion reads Number(request.params.versionId)
      params: { versionId },
    },
    state: { userAbility: { can: () => true } },
    forbidden: jest.fn(() => 'forbidden'),
    notFound: jest.fn(() => 'notFound'),
  }) as any;

describe('history-version restoreVersion (C1 HIST-RESTORE)', () => {
  afterEach(() => {
    jest.clearAllMocks();
  });

  test('EXPLOIT: body contentType=A (granted) restores a B-type version (999), no 403', async () => {
    const { controller, checkerCreate, historyService, restoredContentTypes } = setup();
    const ctx = createCtx(ALLOWED_A, '999');

    // Pre-fix expectation: resolves (no ForbiddenError thrown)
    const result: any = await controller.restoreVersion(ctx);

    console.log(
      'C1-EXPLOIT checkerModels=' +
        JSON.stringify(checkerCreate.mock.calls.map((c: any) => c[0].model)) +
        ' restoreCalls=' +
        JSON.stringify(historyService.restoreVersion.mock.calls) +
        ' restoredContentTypes=' +
        JSON.stringify(restoredContentTypes) +
        ' result=' +
        JSON.stringify(result)
    );

    // Checker was built ONLY from the attacker-supplied body contentType, never B
    expect(checkerCreate).toHaveBeenCalledWith(
      expect.objectContaining({ model: ALLOWED_A })
    );
    expect(
      checkerCreate.mock.calls.some((c: any) => c[0].model === RESTRICTED_B)
    ).toBe(false);
    // Service restore invoked with the B version id, restoring the B document
    expect(historyService.restoreVersion).toHaveBeenCalledWith(999);
    expect(restoredContentTypes).toEqual([RESTRICTED_B]);
    expect(result).toEqual({ data: { documentId: 'secret-doc' } });
  });

  test('CONTROL: body contentType=B (no grant) throws ForbiddenError, restore not invoked', async () => {
    const { controller, historyService } = setup();
    const ctx = createCtx(RESTRICTED_B, '999');

    await expect(controller.restoreVersion(ctx)).rejects.toThrow(errors.ForbiddenError);
    expect(historyService.restoreVersion).not.toHaveBeenCalled();
  });

  test('LEGIT CONTROL: body contentType=A restores an A-type version (1)', async () => {
    const { controller, historyService, restoredContentTypes } = setup();
    const ctx = createCtx(ALLOWED_A, '1');

    const result: any = await controller.restoreVersion(ctx);

    expect(historyService.restoreVersion).toHaveBeenCalledWith(1);
    expect(restoredContentTypes).toEqual([ALLOWED_A]);
    expect(result).toEqual({ data: { documentId: 'article-doc' } });
  });
});
