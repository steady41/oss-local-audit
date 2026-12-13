<?php

namespace KanboardTests\units\Helper;

use KanboardTests\units\Base;
use Kanboard\Core\Security\Role;
use Kanboard\Helper\ProjectRoleHelper;
use Kanboard\Model\ColumnMoveRestrictionModel;
use Kanboard\Model\ProjectModel;
use Kanboard\Model\ProjectRoleModel;
use Kanboard\Model\ProjectRoleRestrictionModel;
use Kanboard\Model\ProjectUserRoleModel;
use Kanboard\Model\TaskCreationModel;
use Kanboard\Model\TaskFinderModel;
use Kanboard\Model\UserModel;
use Kanboard\Validator\ProjectRoleValidator;

// Agent158 verify of agent123 C1: a custom project role named literally
// "project-manager" is accepted by ProjectRoleValidator::validateCreation
// (only Required/MaxLength) + ProjectRoleModel::create (exactly what
// ProjectRoleController::save does), and because Role::isCustomProjectRole
// is a raw-string identity check, assignees get the full manager ACL and
// custom-role restrictions are bypassed in ProjectRoleHelper.
// Prereq honesty: creation is project-manager-only in the real app
// (AuthenticationProvider maps ProjectRoleController to PROJECT_MANAGER);
// this test sets the session to a project manager for the creation phase,
// then switches to the assignee/attacker. Not self-service escalation.
class Agent158ProjectManagerCollisionTest extends Base
{
    private function emit($name, $value)
    {
        $line = 'AGENT158_'.$name.'='.($value ? 'true' : 'false');
        fwrite(STDOUT, $line."\n");
        $file = getenv('AGENT158_RESULTS');
        if ($file) {
            file_put_contents($file, $line."\n", FILE_APPEND);
        }
    }

    private function setSessionUser($id)
    {
        $_SESSION['user'] = array('id' => $id, 'role' => Role::APP_USER);
        if (isset($this->container['memoryCache'])) {
            $this->container['memoryCache']->flush();
        }
    }

    private function setupProjectWithManager()
    {
        $userModel = new UserModel($this->container);
        $projectModel = new ProjectModel($this->container);
        $projectUserRoleModel = new ProjectUserRoleModel($this->container);

        // admin (id=1) is seeded by schema; manager=2, attacker=3
        $this->assertEquals(2, $userModel->create(array('username' => 'manager')));
        $this->assertEquals(3, $userModel->create(array('username' => 'attacker')));
        $this->assertEquals(1, $projectModel->create(array('name' => 'Test')));
        $this->assertTrue($projectUserRoleModel->addUser(1, 2, Role::PROJECT_MANAGER));

        // creation phase as the project manager (controller gate)
        $this->setSessionUser(2);
    }

    public function testCustomRoleNamedProjectManagerYieldsManagerAcl()
    {
        $this->setupProjectWithManager();

        $validator = new ProjectRoleValidator($this->container);
        $projectRoleModel = new ProjectRoleModel($this->container);
        $projectUserRoleModel = new ProjectUserRoleModel($this->container);
        $projectRoleRestrictionModel = new ProjectRoleRestrictionModel($this->container);
        $columnMoveRestrictionModel = new ColumnMoveRestrictionModel($this->container);
        $taskCreationModel = new TaskCreationModel($this->container);
        $taskFinderModel = new TaskFinderModel($this->container);
        $role = new Role();

        // Controller path: ProjectRoleController::save()
        //   list($valid,$errors) = validateCreation($values);
        //   if ($valid) $role_id = $this->projectRoleModel->create($project_id, $values['role']);
        list($valid, $errors) = $validator->validateCreation(array('role' => 'project-manager', 'project_id' => 1));
        $this->emit('COLLISION_VALIDATOR_ACCEPTED', (bool) $valid);
        $this->assertTrue($valid, 'validator should accept reserved name (C1 premise)');

        $roleId = $valid ? $projectRoleModel->create(1, 'project-manager') : false;
        $this->emit('COLLISION_ROLE_CREATED', $roleId !== false);
        $this->assertNotFalse($roleId);

        // Intended restrictions for this "custom" role: no task creation, move only 1->2
        $this->assertNotFalse($projectRoleRestrictionModel->create(1, $roleId, ProjectRoleRestrictionModel::RULE_TASK_CREATION));
        $this->assertEquals(1, $columnMoveRestrictionModel->create(1, $roleId, 1, 2));

        // Manager assigns attacker that role
        $this->assertTrue($projectUserRoleModel->addUser(1, 3, 'project-manager'));
        $this->assertEquals(1, $taskCreationModel->create(array('project_id' => 1, 'title' => 'victim', 'creator_id' => 2)));

        // Attacker phase
        $this->setSessionUser(3);
        $helper = new ProjectRoleHelper($this->container);
        $attackerRole = $projectUserRoleModel->getUserRole(1, 3);
        $task = $taskFinderModel->getById(1);

        $isCustom = $role->isCustomProjectRole($attackerRole);
        $this->emit('COLLISION_ROLE_IS_PROJECT_MANAGER', $attackerRole === Role::PROJECT_MANAGER);
        $this->emit('COLLISION_IS_CUSTOM', $isCustom);

        $checkCategory = $helper->checkProjectAccess('CategoryController', 'remove', 1);
        $this->emit('COLLISION_CHECK_CATEGORY_REMOVE', $checkCategory);

        $directAcl = $this->container['projectAuthorization']->isAllowed('CategoryController', 'remove', $attackerRole);
        $this->emit('COLLISION_DIRECT_MANAGER_ACL_CATEGORY_REMOVE', $directAcl);

        $canCreateRestricted = $helper->canCreateTaskInColumn(1, 2);
        $this->emit('COLLISION_CAN_CREATE_TASK_IN_RESTRICTED_COLUMN', $canCreateRestricted);

        $canMoveDisallowed = $helper->canMoveTask(1, 1, 3, 3);
        $this->emit('COLLISION_CAN_MOVE_TASK_1_TO_3', $canMoveDisallowed);

        $canRemoveOthers = $helper->canRemoveTask($task);
        $this->emit('COLLISION_CAN_REMOVE_TASK_BY_MANAGER', $canRemoveOthers);

        $this->assertFalse($isCustom);
        $this->assertTrue($checkCategory);
        $this->assertTrue($directAcl);
        $this->assertTrue($canCreateRestricted);
        $this->assertTrue($canMoveDisallowed);
        $this->assertTrue($canRemoveOthers);
    }

    public function testContractorControlRestrictionsHonored()
    {
        $this->setupProjectWithManager();

        $validator = new ProjectRoleValidator($this->container);
        $projectRoleModel = new ProjectRoleModel($this->container);
        $projectUserRoleModel = new ProjectUserRoleModel($this->container);
        $projectRoleRestrictionModel = new ProjectRoleRestrictionModel($this->container);
        $columnMoveRestrictionModel = new ColumnMoveRestrictionModel($this->container);
        $taskCreationModel = new TaskCreationModel($this->container);
        $taskFinderModel = new TaskFinderModel($this->container);
        $role = new Role();

        list($valid, $errors) = $validator->validateCreation(array('role' => 'contractor', 'project_id' => 1));
        $this->emit('CONTROL_VALIDATOR_ACCEPTED', (bool) $valid);
        $this->assertTrue($valid);

        $roleId = $projectRoleModel->create(1, 'contractor');
        $this->assertNotFalse($roleId);
        $this->assertNotFalse($projectRoleRestrictionModel->create(1, $roleId, ProjectRoleRestrictionModel::RULE_TASK_CREATION));
        $this->assertEquals(1, $columnMoveRestrictionModel->create(1, $roleId, 1, 2));

        $this->assertTrue($projectUserRoleModel->addUser(1, 3, 'contractor'));
        $this->assertEquals(1, $taskCreationModel->create(array('project_id' => 1, 'title' => 'victim', 'creator_id' => 2)));

        $this->setSessionUser(3);
        $helper = new ProjectRoleHelper($this->container);
        $attackerRole = $projectUserRoleModel->getUserRole(1, 3);
        $task = $taskFinderModel->getById(1);

        $isCustom = $role->isCustomProjectRole($attackerRole);
        $this->emit('CONTROL_IS_CUSTOM', $isCustom);
        $checkCategory = $helper->checkProjectAccess('CategoryController', 'remove', 1);
        $this->emit('CONTROL_CHECK_CATEGORY_REMOVE', $checkCategory);
        $directAcl = $this->container['projectAuthorization']->isAllowed('CategoryController', 'remove', $attackerRole);
        $this->emit('CONTROL_DIRECT_MANAGER_ACL_CATEGORY_REMOVE', $directAcl);
        $canCreate1 = $helper->canCreateTaskInColumn(1, 1);
        $this->emit('CONTROL_CAN_CREATE_TASK_IN_COLUMN_1', $canCreate1);
        $canCreate2 = $helper->canCreateTaskInColumn(1, 2);
        $this->emit('CONTROL_CAN_CREATE_TASK_IN_COLUMN_2', $canCreate2);
        $canMove = $helper->canMoveTask(1, 1, 3, 3);
        $this->emit('CONTROL_CAN_MOVE_TASK_1_TO_3', $canMove);
        $canRemove = $helper->canRemoveTask($task);
        $this->emit('CONTROL_CAN_REMOVE_TASK_BY_MANAGER', $canRemove);

        $this->assertTrue($isCustom);
        $this->assertFalse($checkCategory);
        $this->assertFalse($directAcl);
        $this->assertFalse($canCreate1);
        $this->assertFalse($canCreate2);
        $this->assertFalse($canMove);
        $this->assertFalse($canRemove);
    }

    public function testBuiltInManagerLegitControl()
    {
        $this->setupProjectWithManager();

        $projectUserRoleModel = new ProjectUserRoleModel($this->container);
        $taskCreationModel = new TaskCreationModel($this->container);
        $taskFinderModel = new TaskFinderModel($this->container);
        $role = new Role();

        $this->assertTrue($projectUserRoleModel->addUser(1, 3, Role::PROJECT_MANAGER));
        $this->assertEquals(1, $taskCreationModel->create(array('project_id' => 1, 'title' => 'victim', 'creator_id' => 2)));

        $this->setSessionUser(3);
        $helper = new ProjectRoleHelper($this->container);
        $userRole = $projectUserRoleModel->getUserRole(1, 3);
        $task = $taskFinderModel->getById(1);

        $isCustom = $role->isCustomProjectRole($userRole);
        $this->emit('LEGIT_IS_CUSTOM', $isCustom);
        $checkCategory = $helper->checkProjectAccess('CategoryController', 'remove', 1);
        $this->emit('LEGIT_CHECK_CATEGORY_REMOVE', $checkCategory);
        $canCreate = $helper->canCreateTaskInColumn(1, 2);
        $this->emit('LEGIT_CAN_CREATE_TASK_IN_COLUMN_2', $canCreate);
        $canRemove = $helper->canRemoveTask($task);
        $this->emit('LEGIT_CAN_REMOVE_TASK_BY_MANAGER', $canRemove);

        $this->assertFalse($isCustom);
        $this->assertTrue($checkCategory);
        $this->assertTrue($canCreate);
        $this->assertTrue($canRemove);
    }

    public function testRenameContractorToProjectManagerPromotesAssignee()
    {
        $this->setupProjectWithManager();

        $validator = new ProjectRoleValidator($this->container);
        $projectRoleModel = new ProjectRoleModel($this->container);
        $projectUserRoleModel = new ProjectUserRoleModel($this->container);
        $projectRoleRestrictionModel = new ProjectRoleRestrictionModel($this->container);
        $role = new Role();

        $roleId = $projectRoleModel->create(1, 'contractor');
        $this->assertNotFalse($roleId);
        $this->assertNotFalse($projectRoleRestrictionModel->create(1, $roleId, ProjectRoleRestrictionModel::RULE_TASK_CREATION));
        $this->assertTrue($projectUserRoleModel->addUser(1, 3, 'contractor'));

        // Controller path: ProjectRoleController::update()
        //   validateModification + ProjectRoleModel::update($role_id,$project_id,$values['role'])
        list($valid, $errors) = $validator->validateModification(array('role_id' => $roleId, 'role' => 'project-manager', 'project_id' => 1));
        $this->emit('RENAME_VALIDATOR_ACCEPTED', (bool) $valid);
        $this->assertTrue($valid);

        $updated = $valid ? $projectRoleModel->update($roleId, 1, 'project-manager') : false;
        $this->emit('RENAME_MODEL_UPDATED', (bool) $updated);
        $this->assertTrue($updated);

        $this->setSessionUser(3);
        $helper = new ProjectRoleHelper($this->container);
        $attackerRole = $projectUserRoleModel->getUserRole(1, 3);

        $isCustom = $role->isCustomProjectRole($attackerRole);
        $this->emit('RENAME_ASSIGNEE_ROLE_IS_PROJECT_MANAGER', $attackerRole === Role::PROJECT_MANAGER);
        $this->emit('RENAME_IS_CUSTOM', $isCustom);
        $checkCategory = $helper->checkProjectAccess('CategoryController', 'remove', 1);
        $this->emit('RENAME_CHECK_CATEGORY_REMOVE', $checkCategory);
        $canCreate = $helper->canCreateTaskInColumn(1, 2);
        $this->emit('RENAME_CAN_CREATE_TASK_IN_RESTRICTED_COLUMN', $canCreate);

        $this->assertEquals(Role::PROJECT_MANAGER, $attackerRole);
        $this->assertFalse($isCustom);
        $this->assertTrue($checkCategory);
        $this->assertTrue($canCreate);
    }
}
