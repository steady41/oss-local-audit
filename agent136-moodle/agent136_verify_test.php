<?php
// Agent136 MOODLE-A verification test (local OSS audit, CI only).
// Hypothesis A: WS save_submission own-branch skips can_edit_submission's
// preventsubmissionnotingroup guard; groupless student lands in shared groupid=0.

namespace mod_assign;

use core_external\external_api;

defined('MOODLE_INTERNAL') || die();

global $CFG;

require_once($CFG->dirroot . '/webservice/tests/helpers.php');
require_once($CFG->dirroot . '/mod/assign/externallib.php');
require_once($CFG->dirroot . '/mod/assign/tests/externallib_advanced_testcase.php');
require_once(__DIR__ . '/fixtures/testable_assign.php');

/**
 * Agent136 verifier for hypothesis A (agent110 §A).
 *
 * Prints/writes booleans only (AGENT136 line). Asserts only invariants that
 * must hold in both buggy and fixed worlds (setup + grouped control +
 * can_edit_submission guard itself), so CI verdict is read from booleans.
 */
final class agent136_verify_test extends \mod_assign\externallib_advanced_testcase {

    public function test_agent136_hypothesis_a(): void {
        global $DB;

        $this->resetAfterTest(true);
        set_config('submissionreceipts', 0, 'assign');

        $course = self::getDataGenerator()->create_course();
        $teacher = self::getDataGenerator()->create_and_enrol($course, 'editingteacher');
        $studenta = self::getDataGenerator()->create_and_enrol($course, 'student');
        $studentb = self::getDataGenerator()->create_and_enrol($course, 'student');
        $studentc = self::getDataGenerator()->create_and_enrol($course, 'student');

        $grouping = self::getDataGenerator()->create_grouping(['courseid' => $course->id]);
        $group1 = self::getDataGenerator()->create_group(['courseid' => $course->id]);
        self::getDataGenerator()->create_grouping_group(['groupid' => $group1->id, 'groupingid' => $grouping->id]);
        groups_add_member($group1, $studentc);

        $this->setUser($teacher);
        $generator = $this->getDataGenerator()->get_plugin_generator('mod_assign');
        $instance = $generator->create_instance([
            'course' => $course->id,
            'name' => 'agent136 assign',
            'teamsubmission' => 1,
            'teamsubmissiongroupingid' => $grouping->id,
            'preventsubmissionnotingroup' => 1,
            'assignsubmission_onlinetext_enabled' => 1,
            'assignsubmission_file_enabled' => 0,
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

        // Guard that exists on the web path.
        $this->setUser($studenta);
        $canedita = $makassign()->can_edit_submission($studenta->id);
        $this->setUser($studentc);
        $caneditc = $makassign()->can_edit_submission($studentc->id);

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

        // Own team-submission text as seen through the assign API.
        $owntext = function($user) use ($makassign, $DB) {
            $this->setUser($user);
            try {
                $sub = $makassign()->get_group_submission($user->id, 0, false);
                if (!$sub) {
                    return '';
                }
                $ot = $DB->get_record('assignsubmission_onlinetext', ['submission' => $sub->id], '*', IGNORE_MISSING);
                return $ot ? (string)$ot->onlinetext : '';
            } catch (\Throwable $e) {
                return '';
            }
        };

        // Own status via WS get_submission_status (json search for marker).
        $wssees = function($user, $marker) use ($instance) {
            $this->setUser($user);
            try {
                $res = \mod_assign_external::get_submission_status($instance->id);
                $json = json_encode($res);
                return is_string($json) && strpos($json, $marker) !== false;
            } catch (\Throwable $e) {
                return false;
            }
        };

        // Attack: groupless S-A saves via WS.
        $saved_a = $savews($studenta, 'ZZMARKER-136A');
        $row0 = $DB->get_record('assign_submission', [
            'assignment' => $instance->id, 'userid' => 0, 'groupid' => 0,
        ], '*', IGNORE_MISSING);
        $groupid0 = $row0 ? (int)$row0->groupid : -1;
        $groupid_row_exists = $row0 ? 1 : 0;

        // Cross-read: groupless S-B reads own (shared groupid=0) submission.
        $bsees_a_api = strpos($owntext($studentb), 'ZZMARKER-136A') !== false;
        $bsees_a_ws = $wssees($studentb, 'ZZMARKER-136A');

        // Cross-overwrite + submit-for-grading via WS as S-B.
        $boverwrite_saved = $savews($studentb, 'ZZMARKER-136B');
        $bsubmit = $submitws($studentb);

        // S-A now reads the same shared slot.
        $asees_b_api = strpos($owntext($studenta), 'ZZMARKER-136B') !== false;
        $asees_b_ws = $wssees($studenta, 'ZZMARKER-136B');

        // Control: grouped S-C normal WS save lands in group1 submission.
        $csaved = $savews($studentc, 'ZZMARKER-136C');
        $this->setUser($studentc);
        $cgroup = $makassign()->get_group_submission($studentc->id, 0, false);
        $cgroupok = $cgroup && (int)$cgroup->groupid === (int)$group1->id
            && strpos($owntext($studentc), 'ZZMARKER-136C') !== false;

        $prevent = (int)$DB->get_field('assign', 'preventsubmissionnotingroup', ['id' => $instance->id]);
        $team = (int)$DB->get_field('assign', 'teamsubmission', ['id' => $instance->id]);

        $line = 'AGENT136'
            . ' savedA=' . $b($saved_a)
            . ' groupid0=' . $groupid0
            . ' groupid0row=' . $groupid_row_exists
            . ' bseesAapi=' . $b($bsees_a_api)
            . ' bseesAws=' . $b($bsees_a_ws)
            . ' boverwriteSaved=' . $b($boverwrite_saved)
            . ' bsubmit=' . $b($bsubmit)
            . ' aseesBapi=' . $b($asees_b_api)
            . ' aseesBws=' . $b($asees_b_ws)
            . ' csaved=' . $b($csaved)
            . ' cgroupok=' . $b($cgroupok)
            . ' caneditA=' . $b($canedita)
            . ' caneditC=' . $b($caneditc)
            . ' prevent=' . $prevent
            . ' teamsubmission=' . $team;
        $out = getenv('AGENT136_OUT') ?: '/tmp/agent136-booleans.txt';
        @file_put_contents($out, $line . "\n");
        fwrite(STDERR, $line . "\n");

        // Invariants independent of the hypothesis outcome.
        $this->assertEquals(1, $prevent);
        $this->assertEquals(1, $team);
        $this->assertFalse($canedita);
        $this->assertTrue($caneditc);
        $this->assertTrue($csaved);
        $this->assertTrue($cgroupok);
    }
}
