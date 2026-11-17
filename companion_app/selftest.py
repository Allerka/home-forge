"""Checks that the tooling cannot quietly damage the corpus.

Every check is local and read-only against World Anvil. Nothing here touches the
network, so it is safe to run at any time and without credentials.

    companion_app/.venv/Scripts/python.exe companion_app/selftest.py

This file is the order they run in. The checks themselves are in `checks/`,
one module per subject, and `checks/report.py` holds the three things they all
share. Two of them bracket the rest: the corpus and the sidecars are read
before anything runs and compared against that afterwards, because several
checks here write to the corpus and put it back.
"""

from __future__ import annotations

import os
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from checks import (aftermath, boards, chronology, contract, converter,  # noqa: E402
                    corpus, layout, lineage, mentions, pictures, publishing,
                    records, sidebar, surface, sync, templates, todo, world)
from checks.report import FAILURES, WARNINGS  # noqa: E402

# How long the whole run may take before it says so. The suite was trimmed
# once and grew back as checks were added, unnoticed until deploys took six
# minutes again; a run over this names its slowest groups as a warning, so a
# check that makes it slower is seen when it lands. Never a failure: a slow
# run is no reason to refuse a deploy.
#
# The budget is the server's, where the suite holds up every deploy: about
# 95 seconds there on 26 October 2026, with room above it. A desktop ran the
# same suite in 230, slower at writing the corpus, so the budget applies only
# when a deploy runs the suite, which sets MERIDIA_DEPLOY; elsewhere the
# timing is printed and nothing is judged.
BUDGET = 150.0
SLOWEST = 8

_took: list[tuple[float, str]] = []


def timed(check, *args):  # noqa: ANN001, ANN201
    """Run one group of checks, keeping how long it took."""
    started = time.perf_counter()
    try:
        return check(*args)
    finally:
        _took.append((time.perf_counter() - started,
                      f"{check.__module__.rsplit('.', 1)[-1]}.{check.__name__}"))


def _timing() -> None:
    total = sum(t for t, _ in _took)
    slow = sorted(_took, reverse=True)[:SLOWEST]
    print(f"\ntook {total:.0f}s; slowest:")
    for took, name in slow:
        print(f"  {took:6.1f}s  {name}")
    if os.environ.get("MERIDIA_DEPLOY") and total > BUDGET:
        WARNINGS.append(f"the suite took {total:.0f}s, over its budget of {BUDGET:.0f}s; "
                        f"slowest {slow[0][1]} at {slow[0][0]:.0f}s")


def main() -> int:
    print("Home Forge selftest")
    untouched = aftermath.corpus_state()
    sidecars = aftermath.sidecar_state()
    timed(aftermath.forbid_commits)
    timed(aftermath.forbid_homepage)
    timed(templates.registry_is_complete)
    timed(templates.registry_is_consistent)
    timed(templates.link_shapes_match_the_site)
    timed(converter.converter_round_trips)
    timed(converter.converter_handles_the_corpus)
    timed(converter.line_endings_are_uniform)
    timed(corpus.every_entity_resolves)
    timed(corpus.saving_is_lossless)
    timed(corpus.entity_lifecycle_holds)
    timed(layout.a_new_article_is_laid_out_like_the_corpus)
    timed(corpus.a_template_can_be_changed_before_publishing)
    timed(corpus.a_frontmatter_save_regenerates_the_copy)
    timed(corpus.searching_and_listing_hold)
    timed(sidebar.sidebar_kinds_hold)
    timed(corpus.resolution_rules_hold)
    timed(sidebar.panel_and_plan_hold)
    timed(sidebar.open_blocks_are_editable)
    timed(sidebar.sidebar_choices_offered)
    timed(sidebar.several_articles_in_one_row)
    timed(sidebar.an_emptied_row_clears_its_field)
    timed(templates.the_editor_prompts_are_carried)
    timed(templates.a_label_in_the_wrong_case_is_put_right)
    timed(templates.a_switch_reads_and_sends_as_the_site_keeps_it)
    timed(templates.a_rank_carries_its_comparative_weight)
    timed(templates.fields_set_aside_name_fields)
    timed(pictures.article_images_resolve)
    timed(pictures.the_world_default_cover_is_not_an_articles_own)
    timed(pictures.covers_follow_the_mapping)
    timed(pictures.the_icon_sets_are_vendored)
    timed(corpus.every_row_names_something)
    timed(publishing.bootstrap_guards_hold)
    timed(publishing.manifest_round_trips)
    timed(mentions.autolink_rules_hold)
    timed(mentions.the_editor_proposes_links)
    timed(mentions.people_of_one_title_are_told_apart)
    timed(mentions.other_names_are_offered_as_links)
    timed(mentions.links_typed_by_hand_can_go_anywhere)
    timed(mentions.a_titles_the_stays_outside_its_link)
    timed(publishing.the_hash_covers_what_a_push_sends)
    timed(mentions.mention_handling_holds)
    timed(converter.converter_internals_hold)
    timed(corpus.creating_and_filing_hold)
    timed(chronology.every_chronology_holds)
    timed(chronology.every_entry_carries_its_type_and_links)
    timed(chronology.pushing_every_entry_holds)
    timed(chronology.a_check_finds_the_timeline_entries_to_send)
    timed(publishing.what_a_push_would_send)
    timed(publishing.publishing_commits_its_own_files)
    timed(records.the_sweep_commits_what_publishing_does_not)
    timed(publishing.a_stale_index_is_not_work)
    timed(sidebar.a_new_property_wires_itself)
    timed(sidebar.a_refused_property_speaks_up)
    timed(publishing.every_write_reads_itself_back)
    timed(surface.a_failed_call_is_said_in_words)
    timed(publishing.renaming_a_category_carries_its_articles)
    timed(publishing.a_category_opens_an_article)
    timed(publishing.a_category_can_be_made_public_or_private)
    timed(publishing.an_unpublished_empty_category_can_be_deleted)
    timed(publishing.a_full_check_follows_the_categories)
    timed(publishing.a_check_reads_only_what_moved)
    timed(publishing.a_renamed_title_goes_out)
    timed(publishing.a_rename_on_the_site_is_followed)
    timed(publishing.a_date_alone_is_taken_as_read)
    timed(publishing.creating_sends_the_rest)
    timed(publishing.how_a_new_article_goes_out_is_chosen)
    timed(publishing.an_article_can_be_made_public_or_private)
    timed(publishing.creating_makes_its_category)
    timed(publishing.reading_back_holds)
    timed(surface.the_http_surface_answers)
    timed(surface.the_log_says_when)
    timed(corpus.every_entity_not_one_of_them)
    timed(publishing.the_two_directions_agree)
    timed(publishing.a_pull_brings_links_back)
    timed(publishing.an_article_made_on_the_site_comes_in)
    timed(publishing.the_front_page_lists_recent_articles)
    timed(publishing.the_front_page_skips_small_edits)
    timed(publishing.saved_copies_of_deleted_articles_are_moved_aside)
    timed(publishing.map_pins_are_linked_to_their_articles)
    timed(publishing.a_bulk_pull_carries_on_past_a_failure)
    timed(publishing.a_job_outlives_its_page)
    timed(sync.a_sync_settles_what_was_picked)
    timed(sync.links_in_pairs_are_listed_once)
    timed(todo.notes_are_added_and_marked_done)
    timed(todo.the_world_todo_list_reads_as_shown)
    timed(todo.a_todo_item_is_written_and_read_back)
    timed(boards.posts_are_placed_in_their_threads)
    timed(boards.a_characters_post_is_read_as_far_as_it_can_be)
    timed(boards.a_post_is_sent_and_read_back)
    timed(converter.the_converter_on_invented_input)
    timed(surface.the_http_surface_answers_for_everything)
    timed(contract.the_contract_reader_holds)
    timed(lineage.the_parents_are_read_from_the_article)
    timed(lineage.the_lineage_is_derived_from_one_reading)
    timed(lineage.queued_parent_links_go_out_once)
    timed(lineage.a_marriage_is_kept_in_the_corpus)
    timed(chronology.every_chronology_can_be_written_back)
    timed(world.the_world_prose_is_in_the_corpus)
    timed(world.the_world_settings_refuse_to_overwrite)
    timed(pictures.the_picture_library_is_crossed_with_the_articles)
    timed(pictures.the_library_reading_skips_what_has_not_moved)
    timed(contract.the_local_writes_answer_as_declared)
    timed(contract.the_editor_and_the_backend_agree_on_shape)
    timed(converter.derived_copies_match)
    timed(aftermath.the_corpus_is_as_it_was, untouched)
    timed(aftermath.the_sidecars_are_as_they_were, sidecars)
    timed(aftermath.nothing_was_committed)
    _timing()
    for warning in WARNINGS:
        print("warning: %s" % warning)
    print("\n%s" % ("all checks pass" if not FAILURES
                    else "%d check(s) failed: %s" % (len(FAILURES), ", ".join(FAILURES))))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
