<?php
/**
 * Agent125 GLPI C1 verification test (adapted from
 * tests/functional/CommonITILObjectEntityChangeTest.php and
 * tests/functional/Glpi/Api/APIRestGetItemTest.php reflection pattern).
 * Target: glpi-project/glpi@324505b 12.0.4-dev
 * Hypothesis: API updateItems checks can(UPDATE) on current entity only;
 * CommonDBTM::update persists supplied entities_id for Computer (non-ITIL)
 * without target-entity validation.
 */
namespace tests\units;

use Computer;
use Entity;
use Glpi\Api\APIRest;
use Glpi\Tests\DbTestCase;
use Profile;
use ProfileRight;
use Profile_User;
use ReflectionClass;
use RuntimeException;
use Session;
use Ticket;
use User;

class Agent125ApiStub extends APIRest
{
    public function returnResponse($response, $httpcode = 200, $additionalheaders = [])
    {
        throw new RuntimeException('API_HTTP_' . $httpcode . ':' . json_encode($response));
    }
}

class Agent125GlpiC1Test extends DbTestCase
{
    private function log125(string $s): void
    {
        fwrite(STDERR, "\nAG125 " . $s . "\n");
    }

    private function callApiUpdateItems(string $itemtype, array $inputs): array
    {
        $api = (new ReflectionClass(Agent125ApiStub::class))->newInstanceWithoutConstructor();
        $method = (new ReflectionClass(APIRest::class))->getMethod('updateItems');
        $objects = [];
        foreach ($inputs as $in) {
            $objects[] = (object) $in;
        }
        try {
            $result = $method->invoke($api, $itemtype, ['input' => $objects]);
            return ['ok' => true, 'result' => $result];
        } catch (RuntimeException $e) {
            return ['ok' => false, 'error' => $e->getMessage()];
        }
    }

    /** @return array{0:int,1:int,2:int,3:int} [entityA, entityB, techUserId, techProfileId] as superadmin session */
    private function arrangeTech(): array
    {
        $this->login();
        $entityA = $this->createItem(Entity::class, [
            'name' => 'agent125_A',
            'entities_id' => 0,
        ]);
        $entityB = $this->createItem(Entity::class, [
            'name' => 'agent125_B',
            'entities_id' => 0,
        ]);
        $techProfileId = getItemByTypeName(Profile::class, 'Technician', true);
        ProfileRight::updateProfileRights($techProfileId, [
            'computer' => READ | CREATE | UPDATE,
            'ticket' => READ | CREATE | UPDATE,
        ]);
        $user = $this->createItem(User::class, [
            'name' => 'agent125tech',
            'realname' => 'Agent125',
            'firstname' => 'Tech',
        ]);
        $this->createItem(Profile_User::class, [
            'users_id' => $user->getID(),
            'profiles_id' => $techProfileId,
            'entities_id' => $entityA->getID(),
            'is_recursive' => 0,
        ]);
        return [(int) $entityA->getID(), (int) $entityB->getID(), (int) $user->getID(), (int) $techProfileId];
    }

    public function testComputerMoveToInaccessibleEntityViaApiUpdateItems(): void
    {
        [$aId, $bId, $techUserId, $techProfileId] = $this->arrangeTech();
        $computer = $this->createItem(Computer::class, [
            'name' => 'agent125-pc-A',
            'entities_id' => $aId,
        ]);
        $cid = (int) $computer->getID();
        $this->log125("PRE entities_id=$aId cid=$cid targetB=$bId");

        $this->login('agent125tech');
        Session::changeProfile($techProfileId);
        $this->log125('PROFILE active=' . ($_SESSION['glpiactiveprofile']['id'] ?? -1) . ' entities=' . json_encode($_SESSION['glpiactiveprofile']['entities'] ?? null));
        $this->setEntity($aId, false);
        $canUpdate = (new Computer())->can($cid, UPDATE);
        $haveA = Session::haveAccessToEntity($aId);
        $haveB = Session::haveAccessToEntity($bId);
        $this->log125('PRE_TECH canUpdate=' . var_export($canUpdate, true)
            . ' haveA=' . var_export($haveA, true) . ' haveB=' . var_export($haveB, true));
        $this->assertTrue($canUpdate, 'Technician must have Computer UPDATE in A');
        $this->assertTrue($haveA);
        $this->assertFalse($haveB, 'Technician must NOT have access to sibling B');

        // Control: update without entities_id succeeds in A (via same API path)
        $control = $this->callApiUpdateItems(Computer::class, [[
            'id' => $cid,
            'name' => 'ZZMARKER-125-control',
        ]]);
        $this->log125('CONTROL_NO_ENTITY ' . json_encode($control));
        $techView1 = new Computer();
        $techView1->getFromDB($cid);
        $this->log125("CONTROL_AFTER entities_id={$techView1->fields['entities_id']} name={$techView1->fields['name']}");
        $this->assertSame($aId, (int) $techView1->fields['entities_id'], 'Control update must stay in A');
        $this->assertSame('ZZMARKER-125-control', $techView1->fields['name']);

        // Attack: move to inaccessible sibling B via API updateItems path
        $res = $this->callApiUpdateItems(Computer::class, [[
            'id' => $cid,
            'entities_id' => $bId,
            'name' => 'ZZMARKER-125',
        ]]);
        $this->log125('MOVE_RESULT ' . json_encode($res));
        $canReadTech = (new Computer())->can($cid, READ);
        $this->log125('AFTER_TECH canRead=' . var_export($canReadTech, true));

        // Superuser DB read
        $this->login();
        $after = $this->reloadItem($computer);
        $afterEntity = (int) $after->fields['entities_id'];
        $this->log125("AFTER_SUPER entities_id=$afterEntity name={$after->fields['name']} isB=" . var_export($afterEntity === $bId, true) . " isA=" . var_export($afterEntity === $aId, true));
        $this->assertSame('ZZMARKER-125', $after->fields['name'], 'API update should have applied name change');
        // Hypothesis assertion: passes iff C1 vulnerable (entity moved to B)
        $this->assertSame($bId, $afterEntity, 'C1: Computer entities_id must have moved to inaccessible sibling B via API updateItems');
        $this->assertFalse($canReadTech, 'Technician should lose READ after move to B');
    }

    public function testItilTicketMoveToInaccessibleEntityIsBlocked(): void
    {
        [$aId, $bId, $techUserId, $techProfileId] = $this->arrangeTech();
        $ticket = $this->createItem(Ticket::class, [
            'name' => 'agent125-ticket-A',
            'entities_id' => $aId,
        ] + $this->getMinimalCreationInput(Ticket::class));
        $tid = (int) $ticket->getID();

        $this->login('agent125tech');
        Session::changeProfile($techProfileId);
        $this->setEntity($aId, false);
        $canUpdate = (new Ticket())->can($tid, UPDATE);
        $haveB = Session::haveAccessToEntity($bId);
        $this->log125('ITIL_PRE canUpdate=' . var_export($canUpdate, true) . ' haveB=' . var_export($haveB, true));
        $this->assertTrue($canUpdate, 'Technician must have Ticket UPDATE in A');
        $this->assertFalse($haveB);

        $ticket->update(['id' => $tid, 'entities_id' => $bId]);

        $this->login();
        $after = $this->reloadItem($ticket);
        $afterEntity = (int) $after->fields['entities_id'];
        $this->log125("ITIL_AFTER entities_id=$afterEntity isA=" . var_export($afterEntity === $aId, true) . " isB=" . var_export($afterEntity === $bId, true));
        $this->assertSame($aId, $afterEntity, 'Control: ITIL ticket entity must be unchanged (canMoveToEntity guard)');
    }
}
