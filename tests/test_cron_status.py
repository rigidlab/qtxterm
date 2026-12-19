"""The status bar's cron line: what it says for each kind of window."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from qtxterm.cron import CronJob, CronStore
from qtxterm.cron_scheduler import CronScheduler
from qtxterm.cron_status import CronStatusLabel, cron_summary
from qtxterm.presets import PresetStore

# A Friday, so "tomorrow" and "next week" land on different days.
NOW = datetime(2026, 12, 18, 9, 0)


def job(name: str, expression: str, instance: str = "mats", **kw) -> CronJob:
    return CronJob(
        name=name, expression=expression, preset_name="x", instance=instance, **kw
    )


def test_names_the_next_job_for_this_window() -> None:
    jobs = [
        job("Save Data", "15 0 * * 0"),
        job("Stream futures", "15 0 * * 0-4"),
        job("Stream equities", "29 6 * * 1-5"),
        job("Elsewhere", "* * * * *", instance="default"),
    ]

    text, tooltip = cron_summary(jobs, "mats", "mats", NOW)

    # Friday 09:00: futures run Sun-Thu at 00:15, so Sunday's is the first.
    assert text == "Cron (mats): 3 jobs, next Save Data Sun 20 Dec at 00:15"
    assert "Elsewhere" not in tooltip
    assert "Stream futures (15 0 * * 0-4) - next Sun 20 Dec at 00:15" in tooltip


def test_short_times_for_today_and_tomorrow() -> None:
    later = cron_summary([job("Close", "30 16 * * *")], "mats", "mats", NOW)[0]
    early = cron_summary([job("Open", "30 6 * * *")], "mats", "mats", NOW)[0]

    assert later == "Cron (mats): 1 job, next Close at 16:30"
    assert early == "Cron (mats): 1 job, next Open tomorrow at 06:30"


def test_disabled_jobs_are_not_counted_but_are_mentioned() -> None:
    jobs = [job("On", "30 16 * * *"), job("Off", "0 1 * * *", enabled=False)]

    text, tooltip = cron_summary(jobs, "mats", "mats", NOW)

    assert text == "Cron (mats): 1 job, next On at 16:30"
    assert "Plus 1 disabled job." in tooltip


def test_a_window_with_no_jobs_says_so() -> None:
    text, tooltip = cron_summary(
        [job("Off", "* * * * *", enabled=False)], "mats", "mats", NOW
    )

    assert text == "Cron (mats): no jobs"
    assert "1 disabled job" in tooltip


def test_a_window_without_its_name_says_why_and_what_to_do() -> None:
    text, tooltip = cron_summary([job("A", "* * * * *")], None, "mats", NOW)

    assert text == "Cron: off - 'mats' is open in another window"
    assert "Rename This Window" in tooltip


def test_jobs_that_cannot_fire_are_listed_not_hidden() -> None:
    jobs = [job("Feb 31", "0 0 31 2 *"), job("Broken", "nope")]

    text, tooltip = cron_summary(jobs, "mats", "mats", NOW)

    assert text == "Cron (mats): 2 jobs, none due"
    assert "Feb 31 (0 0 31 2 *) - never occurs" in tooltip
    assert "Broken - unreadable schedule" in tooltip


def test_the_label_follows_edits_and_the_clock(qtbot, tmp_path: Path) -> None:
    store = CronStore(path=tmp_path / "cron.json")
    clock = [NOW]
    scheduler = CronScheduler(
        store,
        PresetStore(path=tmp_path / "presets.json"),
        None,
        clock=lambda: clock[0],
        instance="mats",
    )
    label = CronStatusLabel(store, scheduler, wanted="mats")
    qtbot.addWidget(label)
    assert label.text() == "Cron (mats): no jobs"

    store.add(job("Close", "30 16 * * *"))
    assert label.text() == "Cron (mats): 1 job, next Close at 16:30"

    clock[0] = datetime(2026, 12, 18, 17, 0)
    scheduler.minute_passed.emit()
    assert label.text() == "Cron (mats): 1 job, next Close tomorrow at 16:30"
