"""The status bar's cron line: which jobs this window runs, and what is next.

With several named windows open, "will this one fire my job?" is otherwise
answered only by opening the Cron menu. This keeps the answer on screen.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtWidgets import QLabel, QWidget

from qtxterm.cron import CronError, CronJob, CronStore
from qtxterm.instance import DEFAULT_INSTANCE, same_instance


def _when(moment: datetime, now: datetime) -> str:
    """Short for the common cases: a job later today, or tomorrow morning."""
    if moment.date() == now.date():
        return f"at {moment:%H:%M}"
    if moment.date() == (now + timedelta(days=1)).date():
        return f"tomorrow at {moment:%H:%M}"
    return f"{moment:%a %d %b} at {moment:%H:%M}"


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def cron_summary(
    jobs: list[CronJob],
    instance: str | None,
    wanted: str | None,
    now: datetime,
) -> tuple[str, str]:
    """(status bar text, tooltip) for the jobs `instance` runs.

    The text is one short line - it shares the bar with transient messages.
    The tooltip has every job, so the line can afford to name only the next.
    """
    if instance is None:
        text = "Cron: off"
        if wanted is not None:
            text += f" - {wanted!r} is open in another window"
        return text, (
            "No cron jobs run in this window. To run them here, use "
            "Cron > Rename This Window... and pick a name no other window has."
        )

    mine = [
        job for job in jobs if same_instance(job.instance or DEFAULT_INSTANCE, instance)
    ]
    enabled = [job for job in mine if job.enabled]
    prefix = f"Cron ({instance})"
    if not enabled:
        text = f"{prefix}: no jobs"
        tooltip = f"No enabled cron jobs are set to run in {instance!r}."
        if mine:
            tooltip += f" {_plural(len(mine), 'disabled job')}."
        return text, tooltip

    upcoming: list[tuple[datetime, CronJob]] = []
    lines = [f"Cron jobs that run in this window ({instance}):"]
    for job in enabled:
        try:
            moment = job.schedule().next_run(now)
        except CronError as exc:
            lines.append(f"{job.name} - unreadable schedule: {exc}")
            continue
        if moment is None:
            lines.append(f"{job.name} ({job.expression}) - never occurs")
            continue
        upcoming.append((moment, job))
        lines.append(f"{job.name} ({job.expression}) - next {_when(moment, now)}")
    if len(mine) > len(enabled):
        lines.append(f"Plus {_plural(len(mine) - len(enabled), 'disabled job')}.")

    text = f"{prefix}: {_plural(len(enabled), 'job')}"
    if upcoming:
        moment, job = min(upcoming, key=lambda pair: pair[0])
        text += f", next {job.name} {_when(moment, now)}"
    else:
        text += ", none due"
    return text, "\n".join(lines)


class CronStatusLabel(QLabel):
    """A permanent status bar widget showing `cron_summary`.

    Refreshed on the scheduler's minute (the "next" goes stale on that beat),
    when the jobs change - here or in another window - and on a rename.
    """

    def __init__(
        self,
        store: CronStore,
        scheduler,
        wanted: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._store = store
        self._scheduler = scheduler
        self.wanted = wanted
        store.changed.connect(self.refresh)
        scheduler.minute_passed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        text, tooltip = cron_summary(
            self._store.jobs,
            self._scheduler.instance,
            self.wanted,
            self._scheduler.now(),
        )
        self.setText(text)
        self.setToolTip(tooltip)
