<?php
// Agent141 MOODLE-B verification test (local OSS audit, CI only).
// Hypothesis B: WS save_grade checks only mod/assign:grade at module context,
// no separate-groups visibility check on target userid (allocation OFF).

namespace mod_assign;

use core_external\external_api;

defined('MOODLE_INTERNAL') || die();

global $CFG;

require_once($CFG->dirroot . '/webservice/tests/helpers.php');
require_once($CFG->dirroot . '/mod/assign/externallib.php');
require_once($CFG->dirroot . '/mod/assign/tests/externallib_advanced_testcase.php');
require_once(__DIR__ . '/fixtures/testable_assign.php');

/**
 * Agent141 verifier for hypothesis B (agent110 section B).
 *
 * Prints/writes booleans only (AGENT141 line). Asserts only invariants that
 * must hold in both buggy and fixed worlds (setup, per-target group
 * visibility controls, legit in-group grading), so the CI verdict is read
 * from the booleans.
 */
final class agent141_verify_test extends \mod_assign\externallib_advanced_testcase {

    public function test_agent141_hypothesis_b(): void {
        global $DB;

        $this->resetAfterTest(true);
        set_config('submissionreceipts', 0, 'assign');

        // Separate groups at both course (forced) and activity level.
        $course = self::getDataGenerator()->create_course([
            'groupmode' => SEPARATEGROUPS,
            'groupmodeforce' => 1,
        ]);

        // Non-editing teacher: has mod/assign:grade, does NOT have
        // moodle/site:accessallgroups (editingteacher/manager only).
        $teacher = self::getDataGenerator()->create_and_enrol($course, 'teacher');
        $student1 = self::getDataGenerator()->create_and_enrol($course, 'student');
        $student2 = self::getDataGenerator()->create_and_enrol($course, 'student');

        $grouping = self::getDataGenerator()->create_grouping(['courseid' => $course->id]);
        $group1 = self::getDataGenerator()->create_group(['courseid' => $course->id]);
        $group2 = self::getDataGenerator()->create_group(['courseid' => $course->id]);
        groups_assign_grouping($grouping->id, $group1->id);
        groups_assign_grouping($grouping->id, $group2->id);

        // Teacher in G1 only; S1 in G1; S2 in G2.
        groups_add_member($group1, $teacher);
        groups_add_member($group1, $student1);
        groups_add_member($group2, $student2);

        $this->setUser($teacher);
        $generator = $this->getDataGenerator()->get_plugin_generator('mod_assign');
        $instance = $generator->create_instance([
            'course' => $course->id,
            'name' => 'agent141 assign',
            'groupmode' => SEPARATEGROUPS,
            'groupmodeforce' => 1,
            'groupingid' => $grouping->id,
            'markingworkflow' => 0,
            'markingallocation' => 0,
            'assignsubmission_onlinetext_enabled' => 1,
            'assignsubmission_file_enabled' => 0,
            'assignfeedback_file_enabled' => 0,
            'assignfeedback_comments_enabled' => 0,
            'submissiondrafts' => 1,
            'sendnotifications' => 0,
            'sendstudentnotifications' => 0,
        ]);
        $cm = get_coursemodule_from_instance('assign', $instance->id);
        $context = \context_module::instance($cm->id);

        $b = function($v) { return $v ? '1' : '0'; };
        $makassign = function() use ($context, $cm, $course) {
            return new \assign($context, $cm, $course);
        };

        // Submissions from S1 and S2 via WS (pattern from agent136/existing tests).
        $savews = function($user, $text) use ($instance) {
            $this->setUser($user);
            try {
                $result = \mod_assign_external::save_submission($instance->id, [
                    'onlinetext_editor' => [
                        'text' => $text,
                        'format' => FORMAT_PLAIN,
                        'itemid' => file_get_unused_draft_itemid(),
                    ],
                ]);
                $result = external_api::clean_returnvalue(\mod_assign_external::save_submission_returns(), $result);
                return count($result) === 0;
            } catch (\Throwable $e) {
                return false;
            }
        };
        $submitws = function($user) use ($instance) {
            $this->setUser($user);
            try {
                $result = \mod_assign_external::submit_for_grading($instance->id, 1);
                $result = external_api::clean_returnvalue(\mod_assign_external::submit_for_grading_returns(), $result);
                return count($result) === 0;
            } catch (\Throwable $e) {
                return false;
            }
        };

        $s1saved = $savews($student1, 'submission S1');
        $s1submitted = $submitws($student1);
        $s2saved = $savews($student2, 'submission S2');
        $s2submitted = $submitws($student2);

        // Controls as teacher T, before any grading.
        $this->setUser($teacher);
        try {
            $cminfo = get_fast_modinfo($course)->get_cm($cm->id);
            $assignobj = new \assign($context, $cminfo, $course);
        } catch (\Throwable $e) {
            $assignobj = $makassign();
        }

        $cangrade = has_capability('mod/assign:grade', $context);
        $accessall = has_capability('moodle/site:accessallgroups', $context);
        // can_view_grades() takes an optional groupid, not a userid: with no
        // argument it is true when the caller can see at least one group.
        try {
            $canviewgrades = $assignobj->can_view_grades();
        } catch (\Throwable $e) {
            $canviewgrades = false;
        }
        // Per-target visibility (the check save_grade lacks): expect S1 visible, S2 not.
        $groupsvis1cm = groups_user_groups_visible($course, $student1->id, $cm);
        $groupsvis2cm = groups_user_groups_visible($course, $student2->id, $cm);
        $groupsvis2course = groups_user_groups_visible($course, $student2->id);
        $groupvisg1 = groups_group_visible($group1->id, $course, $cm, $teacher->id);
        $groupvisg2 = groups_group_visible($group2->id, $course, $cm, $teacher->id);
        $allowed = groups_get_activity_allowed_groups($cm, $teacher->id);
        $allowedg1 = isset($allowed[$group1->id]) ? 1 : 0;
        $allowedg2 = isset($allowed[$group2->id]) ? 1 : 0;
        $groupmode = (int)groups_get_activity_groupmode($cm);
        $alloc = (int)$DB->get_field('assign', 'markingallocation', ['id' => $instance->id]);
        $workflow = (int)$DB->get_field('assign', 'markingworkflow', ['id' => $instance->id]);
        $cmgroupmode = (int)$DB->get_field('course_modules', 'groupmode', ['id' => $cm->id]);

        $sub1 = 0;
        $sub2 = 0;
        try {
            $s = $assignobj->get_user_submission($student1->id, false);
            $sub1 = $s && $s->status === ASSIGN_SUBMISSION_STATUS_SUBMITTED ? 1 : 0;
        } catch (\Throwable $e) {
            $sub1 = 0;
        }
        try {
            $s = $assignobj->get_user_submission($student2->id, false);
            $sub2 = $s && $s->status === ASSIGN_SUBMISSION_STATUS_SUBMITTED ? 1 : 0;
        } catch (\Throwable $e) {
            $sub2 = 0;
        }

        $storedgrade = function($userid) use ($DB, $instance) {
            $row = $DB->get_record('assign_grades', [
                'assignment' => $instance->id, 'userid' => $userid,
            ], '*', IGNORE_MISSING);
            return $row ? (float)$row->grade : null;
        };
        $pres2 = $storedgrade($student2->id);
        $pres2none = $pres2 === null ? 1 : 0;

        // Attack: teacher (G1 only) grades S2 (G2) via WS, allocation OFF.
        $attackcallok = false;
        try {
            \mod_assign_external::save_grade(
                $instance->id,
                $student2->id,
                66.6,
                -1,
                false,
                '',
                false,
                []
            );
            $attackcallok = true;
        } catch (\Throwable $e) {
            $attackcallok = false;
        }
        $attackstored = $storedgrade($student2->id);
        $attacksaved = $attackstored !== null && abs($attackstored - 66.6) < 0.001;

        // Legit control: same teacher grades S1 (same group G1).
        $this->setUser($teacher);
        $legitcallok = false;
        try {
            \mod_assign_external::save_grade(
                $instance->id,
                $student1->id,
                55.5,
                -1,
                false,
                '',
                false,
                []
            );
            $legitcallok = true;
        } catch (\Throwable $e) {
            $legitcallok = false;
        }
        $legitstored = $storedgrade($student1->id);
        $legitsaved = $legitstored !== null && abs($legitstored - 55.5) < 0.001;

        $line = 'AGENT141'
            . ' attackcallok=' . $b($attackcallok)
            . ' attacksaved66p6=' . $b($attacksaved)
            . ' legitcallok=' . $b($legitcallok)
            . ' legitsaved55p5=' . $b($legitsaved)
            . ' pres2none=' . $b($pres2none)
            . ' cangradeT=' . $b($cangrade)
            . ' accessallT=' . $b($accessall)
            . ' canviewgrades=' . $b($canviewgrades)
            . ' groupsvisS2cm=' . $b($groupsvis2cm)
            . ' groupsvisS1cm=' . $b($groupsvis1cm)
            . ' groupsvisS2course=' . $b($groupsvis2course)
            . ' groupvisG2=' . $b($groupvisg2)
            . ' groupvisG1=' . $b($groupvisg1)
            . ' allowedG1=' . $b($allowedg1)
            . ' allowedG2=' . $b($allowedg2)
            . ' groupmode=' . $groupmode
            . ' cmgroupmode=' . $cmgroupmode
            . ' alloc=' . $alloc
            . ' workflow=' . $workflow
            . ' subS1saved=' . $b($s1saved)
            . ' subS1submitted=' . $b($s1submitted)
            . ' subS2saved=' . $b($s2saved)
            . ' subS2submitted=' . $b($s2submitted)
            . ' sub1submitted=' . $b($sub1)
            . ' sub2submitted=' . $b($sub2);
        $out = getenv('AGENT141_OUT') ?: '/tmp/agent141-booleans.txt';
        @file_put_contents($out, $line . "\n");
        fwrite(STDERR, $line . "\n");

        // Invariants independent of the hypothesis outcome.
        $this->assertEquals(SEPARATEGROUPS, $groupmode);
        // Note: course_modules.groupmode may be stored as 0 by the generator;
        // the course is groupmodeforce=SEPARATEGROUPS, so the effective
        // activity groupmode above (groups_get_activity_groupmode) is 1.
        $this->assertEquals(0, $alloc);
        $this->assertEquals(0, $workflow);
        $this->assertTrue($cangrade);
        $this->assertFalse($accessall);
        $this->assertFalse($groupsvis2cm);
        $this->assertFalse($groupsvis2course);
        $this->assertTrue($groupsvis1cm);
        $this->assertFalse($groupvisg2);
        $this->assertTrue($groupvisg1);
        $this->assertEquals(1, $allowedg1);
        $this->assertEquals(0, $allowedg2);
        $this->assertTrue($legitcallok);
        $this->assertTrue($legitsaved);
    }
}
