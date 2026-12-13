# frozen_string_literal: true
# Agent140 REDMINE-TOP-VERIFY: ONE added functional test (timelog nested route).
# Adapted from upstream test/functional/timelog_controller_test.rb
#  - test_create_on_issue_that_is_not_visible_should_not_disclose_subject (generic route, ~362-379)
#  - test_post_create (successful create shape)
# Hypothesis: POST /issues/<privateId>/time_entries (nested; in functional-test
# terms top-level params[:issue_id] with NO time_entry[issue_id]) by user3
# (Developer role: log_time + issues_visibility=default, member of public
# project 1, neither author nor assignee of the private issue) creates a
# TimeEntry, because the constructor-assigned issue supposedly skips the
# safe_attributes visibility check (issue_id_changed? guard in
# TimeEntry#safe_attributes=, app/models/time_entry.rb:132).
# Controls in the same test:
#  (a) invisible control: issue.visible?(attacker) == false -- this is the
#      predicate IssuesController#find_issue enforces (raises Unauthorized
#      unless visible?; logged-in member then gets 403, not 404).
#  (b) generic-route control: POST :create with time_entry[issue_id] set
#      must be blocked (no count change), mirroring the upstream test.
# The nested outcome is recorded with AGENT140_* lines (statuses + counts)
# BEFORE the hypothesis assertion, so a refuted run still leaves evidence.

require_relative '../test_helper'

class Agent140TimelogControllerTest < Redmine::ControllerTest
  tests TimelogController

  def setup
    super
    Setting.default_language = 'en'
  end

  def test_agent140_nested_create_on_invisible_private_issue
    attacker = User.find(3) # dlopper: Developer (id 2) on project 1, issues_visibility=default, has log_time
    issue = Issue.generate!(:subject => 'agent140_private_ZZMARKER140', :is_private => true)
    # Issue.generate! defaults: project_id=1 (ecookbook, public), author=User.find(2), tracker=project's first, open status.

    # --- (a) invisible control ---
    visible = issue.visible?(attacker)
    puts "AGENT140_PRIVATE_ISSUE_ID=#{issue.id} PROJECT_ID=#{issue.project_id} AUTHOR_ID=#{issue.author_id} ATTACKER_ID=#{attacker.id} VISIBLE_TO_ATTACKER=#{visible}"
    $stdout.flush
    assert_equal 1, issue.project_id
    assert issue.is_private
    assert_not_equal attacker.id, issue.author_id
    assert_nil issue.assigned_to_id
    assert_equal false, visible, 'precondition: private issue must be invisible to attacker (Developer/default visibility)'

    # --- model-level diagnostic probe (no save): does constructor assignment
    # leave issue_id_changed? true when safe_attributes= runs without issue_id?
    User.current = attacker
    probe = TimeEntry.new(:project => issue.project, :issue => issue,
                          :author => attacker, :user => attacker,
                          :spent_on => User.current.today)
    probe_before_changed = probe.issue_id_changed?
    probe.safe_attributes = {
      'activity_id' => '11', 'spent_on' => '2008-03-14',
      'hours' => '1.5', 'comments' => 'ZZMARKER140-PROBE'
    }
    probe_valid = probe.valid?
    puts "AGENT140_PROBE_BEFORE_ISSUE_ID_CHANGED=#{probe_before_changed} AFTER_SAFE_ATTRIBUTES_ISSUE_ID_CHANGED=#{probe.issue_id_changed?} PROBE_VALID=#{probe_valid} PROBE_ERRORS=#{probe.errors.full_messages.join('|')}"
    $stdout.flush

    @request.session[:user_id] = 3

    # --- (b) generic-route control: time_entry[issue_id] present -> blocked ---
    count_before_generic = TimeEntry.count
    post :create, :params => {
      :time_entry => {
        :project_id => '', :issue_id => issue.id.to_s,
        :activity_id => '11', :spent_on => '2008-03-14', :hours => '1.5',
        :comments => 'ZZMARKER140-GENERIC'
      }
    }
    generic_status = response.status
    count_after_generic = TimeEntry.count
    generic_marker_count = TimeEntry.where(:comments => 'ZZMARKER140-GENERIC').count
    puts "AGENT140_GENERIC_STATUS=#{generic_status} COUNT_BEFORE=#{count_before_generic} COUNT_AFTER=#{count_after_generic} MARKER_ENTRIES=#{generic_marker_count}"
    $stdout.flush
    assert_equal count_before_generic, count_after_generic, 'generic route with time_entry[issue_id] must be blocked'
    assert_equal 0, generic_marker_count

    # --- nested-route hypothesis: top-level issue_id, NO time_entry[issue_id] ---
    count_before_nested = TimeEntry.count
    post :create, :params => {
      :issue_id => issue.id.to_s,
      :time_entry => {
        :activity_id => '11', :spent_on => '2008-03-14', :hours => '1.5',
        :comments => 'ZZMARKER140'
      }
    }
    nested_status = response.status
    count_after_nested = TimeEntry.count
    created = TimeEntry.where(:comments => 'ZZMARKER140').order(:id).to_a
    created_desc = created.map { |t| "id=#{t.id},issue_id=#{t.issue_id.inspect},project_id=#{t.project_id},user_id=#{t.user_id},activity_id=#{t.activity_id},hours=#{t.hours}" }.join(';')
    puts "AGENT140_NESTED_STATUS=#{nested_status} COUNT_BEFORE=#{count_before_nested} COUNT_AFTER=#{count_after_nested} DELTA=#{count_after_nested - count_before_nested} CREATED=#{created_desc}"
    $stdout.flush

    # Hypothesis assertion (failure here, with controls above passing, = refuted
    # or blocked-at-validation; the AGENT140_NESTED_* line carries the statuses).
    assert_equal count_before_nested + 1, count_after_nested,
                 'HYPOTHESIS: nested POST should create a TimeEntry on the invisible private issue'
    assert_equal 1, created.size
    entry = created.first
    assert_equal issue.id, entry.issue_id
    assert_equal 1, entry.project_id
    assert_equal attacker.id, entry.user_id
    assert_redirected_to '/projects/ecookbook/time_entries'
    puts "AGENT140_VERDICT_HINT=confirmed-nested-created issue_id=#{entry.issue_id} entry_id=#{entry.id}"
    $stdout.flush
  end
end
