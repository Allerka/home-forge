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

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from checks import (aftermath, chronology, contract, converter,  # noqa: E402
                    corpus, layout, lineage, mentions, pictures, publishing,
                    records, sidebar, surface, sync, templates, todo, world)
from checks.report import FAILURES, WARNINGS  # noqa: E402


def main() -> int:
    print("Home Forge selftest")
    untouched = aftermath.corpus_state()
    sidecars = aftermath.sidecar_state()
    aftermath.forbid_commits()
    aftermath.forbid_homepage()
    templates.registry_is_complete()
    templates.registry_is_consistent()
    templates.link_shapes_match_the_site()
    converter.converter_round_trips()
    converter.converter_handles_the_corpus()
    converter.line_endings_are_uniform()
    corpus.every_entity_resolves()
    corpus.saving_is_lossless()
    corpus.entity_lifecycle_holds()
    layout.a_new_article_is_laid_out_like_the_corpus()
    corpus.a_template_can_be_changed_before_publishing()
    corpus.a_frontmatter_save_regenerates_the_copy()
    corpus.searching_and_listing_hold()
    sidebar.sidebar_kinds_hold()
    corpus.resolution_rules_hold()
    sidebar.panel_and_plan_hold()
    sidebar.open_blocks_are_editable()
    sidebar.sidebar_choices_offered()
    sidebar.several_articles_in_one_row()
    sidebar.an_emptied_row_clears_its_field()
    templates.the_editor_prompts_are_carried()
    templates.fields_set_aside_name_fields()
    pictures.article_images_resolve()
    pictures.the_world_default_cover_is_not_an_articles_own()
    pictures.covers_follow_the_mapping()
    pictures.the_icon_sets_are_vendored()
    corpus.every_row_names_something()
    publishing.bootstrap_guards_hold()
    publishing.manifest_round_trips()
    mentions.autolink_rules_hold()
    mentions.the_editor_proposes_links()
    publishing.the_hash_covers_what_a_push_sends()
    mentions.mention_handling_holds()
    converter.converter_internals_hold()
    corpus.creating_and_filing_hold()
    chronology.chronology_holds()
    chronology.the_legacy_chronology_holds()
    chronology.an_entry_carries_its_type_and_links()
    chronology.pushing_every_entry_holds()
    chronology.a_check_finds_the_timeline_entries_to_send()
    chronology.an_ad_entry_carries_its_links()
    publishing.what_a_push_would_send()
    publishing.publishing_commits_its_own_files()
    records.the_sweep_commits_what_publishing_does_not()
    publishing.a_stale_index_is_not_work()
    sidebar.a_new_property_wires_itself()
    sidebar.a_refused_property_speaks_up()
    publishing.every_write_reads_itself_back()
    surface.a_failed_call_is_said_in_words()
    publishing.renaming_a_category_carries_its_articles()
    publishing.a_category_opens_an_article()
    publishing.a_category_can_be_made_public_or_private()
    publishing.an_unpublished_empty_category_can_be_deleted()
    publishing.a_full_check_follows_the_categories()
    publishing.a_check_reads_only_what_moved()
    publishing.a_renamed_title_goes_out()
    publishing.a_rename_on_the_site_is_followed()
    publishing.a_date_alone_is_taken_as_read()
    publishing.creating_sends_the_rest()
    publishing.how_a_new_article_goes_out_is_chosen()
    publishing.an_article_can_be_made_public_or_private()
    publishing.creating_makes_its_category()
    publishing.reading_back_holds()
    surface.the_http_surface_answers()
    surface.the_log_says_when()
    corpus.every_entity_not_one_of_them()
    publishing.the_two_directions_agree()
    publishing.a_pull_brings_links_back()
    publishing.an_article_made_on_the_site_comes_in()
    publishing.the_front_page_lists_recent_articles()
    publishing.the_front_page_skips_small_edits()
    publishing.saved_copies_of_deleted_articles_are_moved_aside()
    publishing.map_pins_are_linked_to_their_articles()
    publishing.a_bulk_pull_carries_on_past_a_failure()
    publishing.a_job_outlives_its_page()
    sync.a_sync_settles_what_was_picked()
    sync.links_in_pairs_are_listed_once()
    todo.notes_are_added_and_marked_done()
    todo.the_world_todo_list_reads_as_shown()
    todo.a_todo_item_is_written_and_read_back()
    converter.the_converter_on_invented_input()
    surface.the_http_surface_answers_for_everything()
    contract.the_contract_reader_holds()
    lineage.the_parents_are_read_from_the_article()
    lineage.the_lineage_is_derived_from_one_reading()
    lineage.queued_parent_links_go_out_once()
    lineage.a_marriage_is_kept_in_the_corpus()
    chronology.the_chronology_can_be_written_back()
    world.the_world_prose_is_in_the_corpus()
    world.the_world_settings_refuse_to_overwrite()
    pictures.the_picture_library_is_crossed_with_the_articles()
    pictures.the_library_reading_skips_what_has_not_moved()
    contract.the_local_writes_answer_as_declared()
    contract.the_editor_and_the_backend_agree_on_shape()
    converter.derived_copies_match()
    aftermath.the_corpus_is_as_it_was(untouched)
    aftermath.the_sidecars_are_as_they_were(sidecars)
    aftermath.nothing_was_committed()
    for warning in WARNINGS:
        print("warning: %s" % warning)
    print("\n%s" % ("all checks pass" if not FAILURES
                    else "%d check(s) failed: %s" % (len(FAILURES), ", ".join(FAILURES))))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
