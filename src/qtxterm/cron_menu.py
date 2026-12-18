"""The Cron menu: the jobs themselves, plus where to manage them."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QMenu, QWidget

from qtxterm.cron import CronJob, CronStore
from qtxterm.cron_editor import TITLE, CronEditorDialog
from qtxterm.instance import DEFAULT_INSTANCE

# add_submenu/clear_menu are generic menu helpers that happen to live beside
# the preset menus: the first keeps a submenu owned by Qt, the second
# disposes of them instead of leaving one dead QMenu child per rebuild.
from qtxterm.preset_menu import add_submenu, clear_menu
from qtxterm.presets import PresetStore


class CronMenu(QMenu):
    """Lists the jobs, each a checkbox that turns it on or off.

    Unlike Commands and Selection Actions, the entries are worth listing:
    "is that job on, and what does it run?" is the question you open this
    menu to answer, and toggling one should not require a dialog.
    """

    # The window owns the name and its lock, so the menu only asks.
    rename_requested = Signal()

    def __init__(
        self,
        store: CronStore,
        preset_store: PresetStore,
        parent: QWidget | None = None,
        scheduler=None,
    ) -> None:
        super().__init__("C&ron", parent)
        self._store = store
        self._preset_store = preset_store
        self._scheduler = scheduler
        self._store.changed.connect(self.reload)
        self.reload()

    def reload(self) -> None:
        clear_menu(self)

        if self._scheduler is not None:
            self._add_instance_header()
            rename_action = self.addAction("Rename This Window...")
            rename_action.triggered.connect(self.rename_requested)
            self.addSeparator()
        for group_name, jobs in self._grouped_jobs():
            target = self if group_name is None else add_submenu(self, group_name)
            for index, job in jobs:
                self._add_job_action(target, index, job)
        if self._store.jobs:
            self.addSeparator()

        new_action = self.addAction("New Cron Job...")
        new_action.triggered.connect(lambda: self._open_editor(create_new=True))
        manage_action = self.addAction(f"{TITLE}...")
        manage_action.triggered.connect(lambda: self._open_editor())

    def _grouped_jobs(self) -> list[tuple[str | None, list[tuple[int, CronJob]]]]:
        """Jobs by group: ungrouped at the top level, groups in name order.

        The index travels with the job because enabling one writes back by
        position, and grouping reorders what the menu shows.
        """
        groups: dict[str | None, list[tuple[int, CronJob]]] = {}
        for index, job in enumerate(self._store.jobs):
            groups.setdefault(job.group or None, []).append((index, job))

        ordered = [name for name in groups if name is None] + sorted(
            name for name in groups if name is not None
        )
        return [(name, groups[name]) for name in ordered]

    def _add_instance_header(self) -> None:
        """Which jobs this window runs - not obvious with several open."""
        instance = self._scheduler.instance
        if instance is None:
            text = "No jobs run in this window: its name is open elsewhere"
        else:
            text = f"Runs jobs for: {instance}"
        self.addAction(text).setEnabled(False)

    def _add_job_action(self, menu, index: int, job: CronJob) -> None:
        label = f"{job.name}  ({job.expression})"
        if self._scheduler is not None and not self._scheduler.owns(job):
            # Still listed and still toggleable - the file is shared - but
            # marked, so a checked job that never fires here is explained.
            label += f"  - in {job.instance or DEFAULT_INSTANCE}"
        action = menu.addAction(label)
        action.setCheckable(True)
        action.setChecked(job.enabled)
        action.toggled.connect(lambda checked, i=index: self._set_enabled(i, checked))

    def _set_enabled(self, index: int, enabled: bool) -> None:
        if 0 <= index < len(self._store.jobs):
            job = self._store.jobs[index]
            if job.enabled != enabled:
                job.enabled = enabled
                self._store.save()

    def _open_editor(self, create_new: bool = False) -> None:
        dialog = CronEditorDialog(
            self._store,
            self._preset_store,
            self.parentWidget(),
            scheduler=self._scheduler,
            create_new=create_new,
        )
        dialog.exec()
