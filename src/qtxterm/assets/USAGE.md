# qtxterm - Usage

A tabbed terminal with one-click command buttons and reusable command presets.

## Terminals and tabs

Shortcuts below are the Windows and Linux ones. macOS uses Command in
place of Ctrl and drops the Shift - `Cmd+T`, `Cmd+W`, `Cmd+F`. The full
side-by-side list is under [Keyboard shortcuts](#keyboard-shortcuts).

| Action | How |
|---|---|
| New tab (default shell) | `Ctrl+Shift+T`, or the `+` button at the right of the tab bar |
| New tab (specific shell) | **File → New Terminal →** PowerShell / Command Prompt / Git Bash / WSL: *distro* |
| New browser tab | `Ctrl+Shift+B`, or **File → New Browser** |
| Close tab | `Ctrl+Shift+W`, or the `x` on the tab |
| Next / previous tab | `Ctrl+Tab` / `Ctrl+Shift+Tab` |
| Go to tab 0-8, or the last | `Ctrl+Shift+0` ... `Ctrl+Shift+9` |
| Rename a tab | Double-click the tab |
| Find in the scrollback | `Ctrl+Shift+F` |
| Copy / paste | `Ctrl+Shift+C` / `Ctrl+Shift+V` |
| Bigger / smaller / default text | `Ctrl+=` / `Ctrl+-` / `Ctrl+0` |
| Split the pane | Right-click → **Pane → Split**, or see [Split panes](#split-panes) |
| Close a pane | `Alt+Shift+W`, or right-click → **Pane → Close** |
| Move the keyboard between panes | `Alt+←` `Alt+→` `Alt+↑` `Alt+↓` |
| Move a pane | Right-click → **Pane → Move Left/Right** (or Up/Down) |
| Move a pane to another tab | `Alt+Shift+0` ... `Alt+Shift+9`, `Alt+Shift+PgDown` / `Alt+Shift+PgUp`, or right-click → **Pane → Move to Tab** |
| Pull a pane into its own tab | `Alt+Shift+T`, or right-click → **Pane → Move to New Tab** |
| Maximize a pane, or put it back | `Alt+Shift+M`, or the □ on its name |
| Give a pane the whole screen | `F11` or `Alt+Shift+F`, and again to leave |
| Minimize a pane | `Alt+Shift+N`, or the – on its name |
| Restore a minimized pane | Click it under the tab, `Alt+↓` to it and press `Enter`, or `Alt+Shift+R` for the last one |
| New pane, where the layout puts it | `Alt+Shift+Enter` |
| Keep the panes in a layout | The button beside `+`, or `Alt+Shift+L` for the next one |
| Name a pane | Double-click its name, or right-click → **Pane → Rename...** |

Only shells actually installed on your machine appear under **New Terminal**,
and every installed WSL distro gets its own entry (`WSL: Ubuntu-22.04`).
Docker Desktop's `docker-desktop` and `docker-desktop-data` are left out -
they're data-only and give no usable shell.

Tabs are labelled tmux-style as `index:shell` - `0:powershell`, `1:bash`,
`2:cmd`. Hover a tab to see what the shell is reporting (usually the current
directory or running command); that goes in the tooltip rather than the
label, since some shells report a full path and would stretch the tab bar.

Double-click a tab to rename it - useful once several tabs run the same
shell and `0:powershell` / `1:powershell` stop telling them apart. The index
prefix stays, and renumbering keeps your name attached to the right tab.
Leave the box blank to go back to the automatic name. A rename sticks: a
browser tab that keeps renaming itself from the page host won't overwrite
it.

`Ctrl+Shift+T` and `Ctrl+Shift+W` are used instead of plain `Ctrl+T`/`Ctrl+W`
on purpose: bash and readline bind `Ctrl+W` to "delete previous word", so
reusing it for "close tab" would break normal shell line-editing.

qtxterm opens with no terminal - you choose what to start, and closing the
last tab leaves the window open rather than quitting. An empty window tells
you how to open one: `Ctrl+Shift+T` or **File → New Terminal**. The `+`
button isn't available there - Qt only draws it alongside existing tabs.

## Split panes

A tab can hold several panes side by side. Pick **Split Right** or **Split
Down** from the **Pane** menu - in the menu bar, or on right-clicking a
terminal or any pane's name - or use the keyboard, where the character is the
divider you get (on macOS, `Cmd+D` and `Cmd+Shift+D`):

- `Alt+Shift+|` splits **right** - a vertical bar for a vertical divider
- `Alt+Shift+-` splits **down** - a dash for a horizontal one

Everything that rearranges panes lives in that one menu.
Splits nest, so you can build columns of rows. Drag the divider to resize, or use
the keyboard as described in [Resizing panes](#resizing-panes).

A split pane starts **in the directory the pane it came from is in**, so
splitting to run something beside your build lands you where you already
were. That works for PowerShell, cmd and Git Bash, which qtxterm asks to
report their directory as it launches them - a shell it did not launch that
way (a WSL distro, or anything you started yourself inside a pane) has
nothing to report, and a split off it opens where a new tab would.

Browser panes split too, and a plain split gives you **another pane of the
same kind** - splitting a browser gives a browser, splitting a terminal gives
a terminal.

**To mix the two in one tab** - a dev server beside the page it serves - use
**Pane → Browser Right** or **Browser Down**. From a browser the same two
entries read **Terminal Right** and **Terminal Down**. Right-clicking a web
page shows the usual menu for links and images, with **Pane** at the end of
it. A few sites replace that menu with their own; right-click the pane's name
or use the menu bar there.

`Alt+←` `Alt+→` `Alt+↑` `Alt+↓` move the keyboard between panes. They go by
where panes actually sit on screen, not by the order they were created, so
`Alt+→` lands on the pane genuinely to the right even in a nested split. There
is no wraparound - from the rightmost pane, `Alt+→` stays put. From the lowest
pane, `Alt+↓` goes on to the [minimized panes](#maximizing-and-minimizing), if
there are any.

A new pane takes the keyboard as soon as it opens, whether it came from a
split or a new tab, so you can type into it straight away without clicking
first.

The pane you last clicked or typed in is the **active** one, outlined in the
highlight colour whenever a tab has more than one. That outline matters:
sidebar buttons, the Command menu and Selection Actions all go to the active
pane, so it answers "where will this land?".

Every pane shows a name along its top edge: a letter,
counted left to right and top to bottom, then its shell or, for a browser,
its site (`a:pwsh`, `b:example.com`). The active pane's name is bold and in the highlight colour.
Double-click a name, or use **Pane → Rename...**, to call a pane something
more useful, like `b:server`. Leave the name blank to go back to the shell
name. A pane keeps its name when you move it, even into a new tab, while its
letter always follows where it sits now. To put the names along the
bottom instead, change **Pane names** in Preferences; to number panes from 0 like
the tabs (`0:pwsh`, `1:bash`) rather than lettering them, change **Pane
prefix**.

### Moving panes

**Drag a pane by its name.** A highlight shows where it will land:

| Drop it on | What happens |
|---|---|
| The edge of another pane | It moves to that side of it: left, right, above or below |
| The middle of another pane | The two swap places |
| Another tab | It joins that tab, beside the pane you last used there |
| The empty part of the tab bar | It gets a tab of its own |

`Esc` calls it off, as does letting go anywhere else.

From the keyboard, `Alt+Shift+←` `→` `↑` `↓` swap the active pane with its
neighbour in that direction, the same way `Alt` and an arrow moves between
them. **Pane → Move Left**, **Right**, **Up** and **Down** do the same.

**Pane → Move to Tab** sends the pane to another open tab, and **Move to New
Tab** pulls it out into its own. Moving the only pane of a tab into another
joins the two tabs into one: a browser tab and the terminal it belongs with,
say.

`Alt+Shift+PgDown` and `Alt+Shift+PgUp` move the active pane to the next or
previous tab, and you go with it. Like `Ctrl+Tab`, they wrap around at either
end. `Alt+Shift` and a number moves it straight to the tab with that number,
or to the last one with 9, just as `Ctrl+Shift` and the number goes there.
`Alt+Shift+T` pulls the active pane out into a new tab.

However you move it, a pane keeps its shell, scrollback, page and running
processes; only where it sits changes.

### Resizing panes

`Ctrl+Shift+←` `→` `↑` `↓` move the divider beside the active pane the way the
arrow points. Hold the keys to keep going. It is the divider to the right of the
pane or below it, so `→` and `↓` make the pane bigger. The last pane in a row or
column has only the one before it, so there `←` and `↑` make it bigger.

While you type in a text field on a web page, `Ctrl+Shift+←` and `→` select
words as usual.

### Maximizing and minimizing

The **□** at the end of a pane's name gives it the whole tab, and pressing it
again puts everything back as it was. The **–** puts the pane away: the others
take its space, and its name goes in a bar under the tab. Click it there to
bring it back to where it was. Whatever is running in a pane keeps running
while it is out of sight.

From the keyboard, `Alt+↓` in the lowest pane selects the first name in the
bar. `Alt+←` and `Alt+→` move along it, `Enter` brings the selected pane back,
and `Alt+↑` or `Esc` returns to the pane you came from. `Alt+Shift+W` closes
the selected one.

Splitting, moving or arranging panes puts a maximized one back first. Every
pane of a tab can be minimized, and the tab then says how to get them back. If
the last pane in view closes instead, a minimized one takes its place.

### Full screen

`F11` or `Alt+Shift+F` gives the active pane the whole screen: no menus, tabs,
sidebar or status bar, only its name along the edge. The same key again, or the
button on its name, puts everything back. Shortcuts keep working meanwhile, so you can split the pane,
or go to another tab with `Ctrl+Tab`. Right-click for the menus.

If a program in the terminal needs `F11` itself, remove it from full screen in
**File -> Keyboard Shortcuts...** and use `Alt+Shift+F`.

**Known limitation:** on Linux with Wayland and an NVIDIA card, a monitor plugged
into a different graphics card, such as the motherboard's, can leave the window
stale and without its title bar buttons after full screen. Plug that monitor into
the NVIDIA card, or use full screen on a monitor that already is.

### Layouts

A tab starts with **No Layout**: you divide it up yourself. The button beside
`+` shows the layout of the tab you are in, and picks another:

| Layout | What you get |
|---|---|
| No Layout | Whatever you make of it |
| Equal Columns | Side by side, all the same width |
| Equal Rows | Stacked, all the same height |
| Grid | Rows of columns, as near square as it goes |
| Main and Stack | The active pane on the left half, the rest stacked on the right |
| Spiral | Each pane takes half of the space left, winding inwards |

A layout is kept until you pick another. Panes are laid out again whenever one
is opened, closed, moved, minimized or restored, so splitting right or down
only decides that the new pane comes after the current one. You can still drag
a divider, until the next such change.

Going back to **No Layout** undoes it: the panes return to where they were
before you picked a layout, with their sizes. Panes opened since then share the
space of the last one.

`Alt+Shift+L` steps through the layouts, and `Alt+Shift+Enter` opens a new
terminal at the end of the current one. With no layout, it divides the active
pane instead, to the right if it is wide and downwards if it is tall.

The **×** at the end of a pane's name closes that pane, as does **Pane →
Close** (`Alt+Shift+W`) for the active one; closing the last
pane closes the tab. `Ctrl+Shift+W` still closes the whole tab, panes and
all. `Alt+Shift+W` rather than a `Ctrl` chord, because closing a pane
sits next to the `Alt+Shift` splits above it.

## Keyboard shortcuts

Every shortcut, on each platform. The two columns differ more than a
find-and-replace would suggest, and the reason is worth a sentence:

- **On Windows and Linux the shell owns `Ctrl`+letter.** `Ctrl+C` interrupts,
  `Ctrl+W` deletes a word, `Ctrl+F` moves forward a character. So qtxterm's
  own actions take `Ctrl+Shift`, exactly as Windows Terminal, GNOME Terminal
  and VS Code's terminal do.
- **On macOS the opposite holds.** The shell uses Control and Command is
  free, so the binding is plain `Cmd`+letter, like every other Mac app. In
  particular `Cmd+C` is copy while Control+C still interrupts, because they
  are different keys.

| Action | Windows / Linux | macOS |
|---|---|---|
| New tab | `Ctrl+Shift+T` | `Cmd+T` |
| New browser tab | `Ctrl+Shift+B` | `Cmd+B` |
| Close tab | `Ctrl+Shift+W` | `Cmd+W` |
| Next tab | `Ctrl+Tab` | `Ctrl+Tab` or `Cmd+Shift+]` |
| Previous tab | `Ctrl+Shift+Tab` | `Ctrl+Shift+Tab` or `Cmd+Shift+[` |
| Go to tab 0-8, or the last with 9 | `Ctrl+Shift+0`..`Ctrl+Shift+9` | `Cmd+Opt+0`, `Cmd+1`..`Cmd+9` |
| Find | `Ctrl+Shift+F` | `Cmd+F` |
| Copy | `Ctrl+Shift+C` or `Ctrl+Insert` | `Cmd+C` |
| Paste | `Ctrl+Shift+V` or `Shift+Insert` | `Cmd+V` |
| Bigger text | `Ctrl+=` or `Ctrl+Shift+=` | `Cmd+=` or `Cmd+Shift+=` |
| Smaller text | `Ctrl+-` | `Cmd+-` |
| Default text size | `Ctrl+0` | `Cmd+0` |
| Split right | `Alt+Shift` and the vertical bar key | `Cmd+D` |
| Split down | `Alt+Shift+-` | `Cmd+Shift+D` |
| Close pane | `Alt+Shift+W` | `Cmd+Shift+W` |
| Move between panes | `Alt+←` `Alt+→` `Alt+↑` `Alt+↓` | `Cmd+Opt+←` and friends |
| Move the pane itself | `Alt+Shift+←` `→` `↑` `↓` | `Cmd+Opt+Shift+←` and friends |
| Resize the pane | `Ctrl+Shift+←` `→` `↑` `↓` | `Ctrl+Cmd+←` and friends |
| Move the pane to the next / previous tab | `Alt+Shift+PgDown` / `Alt+Shift+PgUp` | `Cmd+Opt+Shift+PgDown` / `Cmd+Opt+Shift+PgUp` |
| Move the pane to tab 0-8, or the last with 9 | `Alt+Shift+0`..`Alt+Shift+9` | `Cmd+Opt+Shift+0`..`9` |
| Move the pane to a new tab | `Alt+Shift+T` | `Cmd+Opt+Shift+T` |
| Maximize the pane, or put it back | `Alt+Shift+M` | `Cmd+Opt+Shift+M` |
| Full screen, or leave it | `F11` or `Alt+Shift+F` | `Ctrl+Cmd+F` |
| Minimize the pane | `Alt+Shift+N` | `Cmd+Opt+Shift+N` |
| Restore the last minimized pane | `Alt+Shift+R` | `Cmd+Opt+Shift+R` |
| New pane, where the layout puts it | `Alt+Shift+Enter` | `Cmd+Opt+Shift+Enter` |
| Next pane layout | `Alt+Shift+L` | `Cmd+Opt+Shift+L` |
| Follow a link | `Ctrl+click` | `Cmd+click` |

On Windows and Linux, **`Ctrl` is for tabs and `Alt` is for panes**:

- `Ctrl` or `Ctrl+Shift` acts on tabs and the app: new, close, go to, find,
  copy, paste.
- `Alt` and an arrow goes to a pane, and `Alt+Shift` changes one: move, split,
  close.
- Swap `Ctrl+Shift` for `Alt+Shift` and the same key acts on the pane. `W`
  closes the tab or the pane, `T` opens a new tab or moves the pane to one,
  and `2` goes to tab 2 or moves the pane there.
- The one exception is `Ctrl+Shift` and an arrow, which resizes a pane. GNOME
  uses `Ctrl+Alt` and an arrow to switch workspaces.

The **Pane** menu shows the keys beside each entry.

Two macOS choices are worth calling out. Next tab is a physical `Ctrl+Tab`
there, not `Cmd+Tab`, which belongs to the OS application switcher. And
`Cmd+D` / `Cmd+Shift+D` for splitting come from iTerm2 rather than from the
Windows chords, since that is what Mac terminal users already have in their
fingers.

### Changing a shortcut

**File -> Keyboard Shortcuts...** rebinds any of them. Pick an action, press
the keys you want, and press **Add**. **Remove** drops a chord, **Reset** puts
one action back to its default, and **Reset All** puts back the lot. Actions
you have changed are shown in bold.

An action can hold more than one chord - that is why several of them ship with
two - and it can hold none at all, if you would rather have the key back for
the shell.

Two things the editor will not let you do, both for the same reason. A chord
already used by another action is refused, naming the action holding it; and a
chord you type replaces nothing silently. Qt fires **neither** of two shortcuts
that share a chord, so quietly accepting a duplicate would break both actions
with nothing to show for it.

Changes apply immediately - there is no restart, and open tabs pick the new
chord up at once.

Only the shortcuts you actually change are saved, so anything you leave alone
keeps following the defaults, including in later versions that improve them.
The file is JSON and hand-editable, beside your presets:

- Windows - `%LOCALAPPDATA%\qtxterm\keybindings.json`
- macOS - `~/Library/Application Support/qtxterm/keybindings.json`
- Linux - `~/.config/qtxterm/keybindings.json`

If a chord in that file cannot be read it is ignored rather than stopping the
app, and the action falls back to its default.

This is also the answer to a shortcut that never arrives. A tiling window
manager that owns `Alt+Arrow`, or a desktop that has claimed a chord for
itself, takes the key before qtxterm ever sees it - no default table can
predict that, so rebind it to something free.

## Browser tabs

**File → New Browser** opens a web page in a tab beside your terminals. Type
in the address bar and press Enter: a full URL loads as-is, a bare host like
`example.com` gets `https://`, this machine (`localhost:8080`, `127.0.0.1`)
gets `http://` since that is what development servers speak, and anything
else - words with spaces, say - becomes a search rather than a broken URL. The `←` `→` `⟳`
buttons are back, forward, and reload.

Browser tabs are labelled by host (`1:example.com`), with the page title in
the tooltip. Commands and Selection Actions do nothing while a browser is the
active pane - there's no shell to send them to. They don't quietly pick some
other terminal in the tab either, which would run your command somewhere you
weren't looking; click the terminal pane you meant first.

## Commands vs. Macros

Both are the same underlying thing - a named list of shell lines - but they
serve different jobs, and each preset is one or the other:

- **Command** - runs in the terminal tab you're *already working in*, and you
  stay in it. For quick, short interactions: `git status`, `clear`.
- **Macro** - always opens a *fresh tab* and runs there. For anything
  long-running or disruptive that shouldn't hijack your current session:
  a dev server, a build, a deploy.

## Running them

- **Sidebar buttons** - one click sends that Command to the active terminal.
  The sidebar is the curated view: only Commands you've pinned with *Show in
  sidebar* appear there.
- **Right-click in a terminal → Command** - every Command, grouped the
  same way as the sidebar, without leaving the terminal you're typing in.
  Unlike the sidebar this lists *all* of them, pinned or not. Picking one
  sends it to that terminal. The same menu has **Copy** and **Paste** (see
  below).
- **Macros menu** - every Macro. Picking one opens a new tab and runs it.

The Commands menu in the menu bar is management-only (New Command...,
Manage Commands..., Show Sidebar) - it doesn't list individual Commands.

Show or hide the sidebar with **Commands → Show Sidebar**. Closing it from
its own title-bar button works too - either way it just hides, and the menu
item flips back to unchecked so you can bring it back.

## Macros that open several panes

A line starting with `---` splits a Macro into steps, each opening its own
terminal or browser. This one starts a server, opens its page beside it, and
runs the tests underneath the page:

    npm run dev
    --- browser right
    localhost:3000
    --- down
    npm test

| Line | Opens |
|---|---|
| `---` | A terminal in a new tab |
| `--- right`, `--- down` | A terminal beside or under the previous step |
| `--- browser` | A browser in a new tab |
| `--- browser right`, `--- browser down` | A browser beside or under the previous step |

The editor has a button for each. Under a browser step, put the address to
open; several addresses open several browsers. If nothing answers yet, the
page is tried again every second for a minute, which gives the server time to
start. Typing another address stops that.

## Copy and paste

`Ctrl+Shift+C` and `Ctrl+Shift+V`, or right-click for **Copy** and **Paste**.
`Ctrl+Insert` and `Shift+Insert` work too. On macOS it is plain `Cmd+C` and
`Cmd+V`.

`Ctrl+C` is deliberately left alone on Windows and Linux: it is the
interrupt, and a terminal that stole it to mean copy would be unable to stop
a running command. macOS has no such clash, because copy is `Cmd+C` there
while the interrupt is Control+C - two different keys.

Copying with nothing selected does nothing at all rather than emptying the
clipboard, which matters most on macOS where the binding is a bare `Cmd+C`.

- **Copy** takes the text you've selected with the mouse. It's greyed out
  when nothing is selected.
- **Paste** inserts the clipboard at the cursor without pressing Enter for
  you, so you can check a pasted command before running it. Multi-line
  clipboard text is handed to the terminal as a paste, not as typing, so
  shells and editors that use bracketed paste treat it correctly.

Programs that use the mouse themselves - Claude Code, `htop`, `vim` with its
mouse support on - receive a plain drag instead of qtxterm, so **Copy** and
**Selection** stay greyed out. Hold `Shift` while dragging (`Option` on macOS)
to select anyway, then right-click as usual.

## Find in the scrollback

`Ctrl+Shift+F` opens a find bar in the top-right corner of the active
terminal. It searches the whole scrollback, not just the lines on screen, so
it will find something that scrolled past a thousand lines ago - as far back
as your scrollback setting keeps.

| Key | What |
|---|---|
| `Ctrl+Shift+F` | Open the find bar (again to re-focus it) |
| `Enter` | Next match |
| `Shift+Enter` | Previous match |
| `Esc` | Close, clear the highlights, and put the cursor back in the terminal |

`Aa` makes the search case-sensitive, `.*` treats what you typed as a regular
expression. The counter reads `3 of 17`, or `No results` with the box outlined
in red.

Every match is tinted, and the one you are on is brighter with an outline
around it. Both are drawn in the theme's own colors, so the bar and the
highlights follow whatever theme you have set - including a theme change while
the bar is open.

Typing extends the current match rather than jumping ahead on every keystroke,
so searching for `error` doesn't walk you through three matches on the way to
finishing the word.

`Ctrl+Shift+F` rather than `Ctrl+F` because `Ctrl+F` is forward-char in
bash and readline, and is bound to something in most full-screen apps. Find
does nothing in a browser pane - there is no scrollback to search, and it
won't quietly search a terminal you aren't looking at.

## Clickable links

A URL in the output is a link. Hover it and it underlines, with a tip showing
where it goes; **Ctrl+click** (Cmd+click on macOS) opens it in your normal
browser.

Ctrl rather than a plain click, matching VS Code's terminal, Windows Terminal
and iTerm2: an ordinary click already places the cursor and starts a
selection, and terminal output is full of URLs you did not mean to visit.

Only `http://` and `https://` are linkified, and only those are ever opened.
A bare `example.com` stays plain text. That is deliberate rather than
fussiness - what the terminal prints is not necessarily yours: over SSH it is
whatever the remote host chose to print. Restricting the schemes keeps a
printed line from launching a local handler.

The tip shows the whole target, which is worth reading before you click: a
link can wrap across two rows or run off the edge of the terminal, so the
text under your cursor is not always the whole URL.

Links open in your system browser rather than a qtxterm browser tab. That is
where your extensions, blocklists and logged-in sessions already live, and
it is the safer home for a URL that arrived as untrusted output.

## Selection Actions

Select text in a terminal, right-click, and pick **Selection** to run
something against it. The submenu shows what you selected at the top, so you
can see the payload before sending it. Two built-in examples ship:

- **Search Google** - opens your browser on a search for the selected text.
- **Explain with Claude** - opens a new tab running `claude -p`, with the
  selection as its input.

Each action is one of two kinds, chosen in **Manage Selection Actions...**:

| Kind | What it does | Where the selection goes |
|---|---|---|
| Open a URL | Substitutes into a URL template and opens the browser | Percent-encoded into `{selection}` |
| Send to a command's input | Runs a shell command in a tab | Standard input, via a temp file |

The selection is never pasted into a command line. That keeps text
containing quotes, `;`, `&&` or backticks from being executed as part of the
command, and means multi-line and very long selections work - both of which
break if text is spliced into a command. URL actions cap the selection at
1500 characters, since browsers and search engines reject longer URLs.

If the right-click **Selection** submenu is empty - an install created before
this feature existed keeps its own presets - open **Manage Selection
Actions...** and press **Add Examples**.

## Cron: running something on a schedule

The **Cron** menu runs a Macro you already have, on a schedule, for as long
as qtxterm is open.

Macros only, not Commands: a Command means "send this to the terminal I'm
working in", and a job firing at 2am has no terminal to mean. A Macro is
already defined as something that runs somewhere of its own.

A job is a name, a schedule, and the Macro to run. **New Cron Job...**
creates one; the schedule uses ordinary cron syntax:

    minute  hour  day-of-month  month  day-of-week

    */15 * * * *     every quarter of an hour
    0 9 * * 1-5      09:00 on weekdays
    0 2 1 * *        02:00 on the 1st of the month
    30 6 * * 0       06:30 on Sundays (0 and 7 both mean Sunday)

Each field takes `*`, a number, a range (`9-17`), a list (`0,30`), or a step
(`*/15`, `0-30/10`). The dialog previews the next run as you type, and
refuses to save a schedule it cannot read.

**Each job gets one tab, reused on every run**, named after the job. A job
firing every five minutes doesn't bury the tab bar, and the tab's scrollback
becomes that job's history. Close the tab and the next run opens a fresh one.

Jobs are listed in the Cron menu with a checkbox each, so you can turn one
off without opening a dialog. Give jobs a **Group** and they nest under it in
that menu, the same way Macros do - useful once you have a job per feed per
session. Ungrouped jobs stay at the top level. **Run Now** in the editor runs a job
immediately, which beats waiting until 2am to find out whether it works.

Three things to know:

- **Jobs only run while qtxterm is open**, and nothing missed while it was
  closed is caught up on. Launching after a weekend does not fire a burst of
  overdue jobs. For work that must happen whether or not you're at the
  machine, use the system's own scheduler.
- **A job names its Macro.** Rename or delete that Macro and the job says so
  in the status bar rather than running something else.
- **Two qtxterm windows share one set of jobs.** Add or edit a job in one and
  the other picks it up within a minute, no restart needed.

### Which window runs a job

Each job runs in one window only, chosen by name. Start a named window from
a terminal or a shortcut:

    qtxterm --name trading

A window started without `--name` is called `default`, and that is where a
job runs unless you set its **In window** field. A new job starts out set to
the window you created it in. Names are letters, digits, `.`, `-` and `_`,
and case doesn't matter (`Trading` and `trading` are the same window).

- **Only one window can hold a name at a time.** Start a second `trading`
  (or a second plain `qtxterm`) and it opens normally but runs no jobs. Its
  title and the top of its Cron menu say so. That is what keeps a job
  from firing twice.
- **Cron → Rename This Window...** changes the name of an open window. It
  takes the new name first and only then lets go of the old one, so if the
  new name is in use nothing changes. That is also how a window that
  opened without cron (its name was taken) can start running jobs: rename it
  to a free name. Jobs that named the old name stay with it and wait. The
  rename lasts until the window closes; use `--name` for a name at launch.
- **When a window closes, its jobs wait.** They don't move to another open
  window. They start again when a window with that name is opened.
- **The status bar** shows, on the right, this window's name, how many
  enabled jobs run here, and which one fires next, for example
  `Cron (mats): 3 jobs, next Stream futures tomorrow at 00:15`. Hover over
  it for every job with its schedule and next run. A window that runs no
  jobs says `Cron: off` and why.
- The **Cron** menu starts with the name this window runs jobs for, and
  marks every job that belongs to another window with `- in <name>`. You can
  still turn those on and off from here.
- **Run Now** runs the job in the window you press it in, whichever window
  the job belongs to.

## Ordering

Each Manage dialog has **Move Up** and **Move Down** under its list. The
order there is the order they appear in - the Macros menu, the right-click
Command submenu, and the sidebar buttons.

One thing to know: entries with a **Group** are shown nested under that group
in the menu, so moving one only reorders it *within* its group. Moving a
grouped entry past an ungrouped one changes the stored order without visibly
changing the menu.

## Creating and editing

Each menu manages its own category: **Manage Commands...** under Commands,
**Manage Macros...** under Macros, **Manage Selection Actions...** under
Selection. Each dialog opens scoped to that category, so there's no way to
create a Command from the Macros dialog or vice versa.

| Field | What it does |
|---|---|
| Name | Label shown in menus and on sidebar buttons |
| Group | Optional. Groups presets into sidebar sections and menu submenus |
| Commands | One shell line per row |
| Show in sidebar | Commands only - pins it as a sidebar button. Macros never appear there |

Changes save immediately, and the sidebar and both menus refresh straight away.

Presets are stored as JSON, so you can hand-edit or back them up:

- Windows - `%LOCALAPPDATA%\qtxterm\presets.json`
- macOS - `~/Library/Application Support/qtxterm/presets.json`
- Linux - `~/.config/qtxterm/presets.json`

## Background image

**File -> Preferences... -> Background image** puts a picture behind the
terminal. **Image strength** controls how much of it shows through.

The theme colour is laid over the image as a veil rather than replaced by it,
so lowering the strength dims the picture toward your theme's normal
background. The default is 30%, because a photograph at full strength behind
text is unreadable - start there and raise it until it stops being
comfortable.

**The image spans the tab, not each pane.** Split a tab three ways and you
get one continuous picture with the dividers cutting across it, rather than
the same image repeated in every pane. Each tab shows the whole image again.

The path is stored, not a copy of the file, so replacing the image on disk
changes the background without touching the setting. Point it at a file that
no longer exists and you simply get a normal terminal rather than a broken
one. **Clear** removes it.

## Preferences

**File → Preferences...** sets the default shell, what happens when a shell
exits, the color theme, font, font size, scrollback, and the order of the
right-click menu.

### Default shell

Which shell new tabs open with - the startup tab, the `+` button,
`Ctrl+Shift+T`, and Macros. **System default** follows the OS
(`powershell.exe` on Windows, `$SHELL` elsewhere); otherwise pick any
detected shell, including a specific WSL distro. Existing tabs keep the
shell they started with, and **File → New Terminal** still opens whichever
shell you pick there regardless of this setting.

If the chosen shell later disappears - a WSL distro you removed - new tabs
quietly fall back to the system default rather than failing to open.

### When a shell exits

What happens to a pane once its shell finishes:

| Setting | What it does |
|---|---|
| Close it, unless the shell failed | The default. A shell you exited on purpose takes its pane with it; one that failed leaves the pane open |
| Always close it | Even when the shell failed |
| Leave it open | What qtxterm did before this setting existed |

The default is the middle ground on purpose. Exiting a shell yourself means
you are finished with that pane, so keeping it costs a second keystroke. But
a shell that *failed* has usually printed why, and closing its pane throws that
away exactly when you wanted to read it.

Once you have typed in a shell, leaving it with `Ctrl+D` or `exit` closes the
pane even if your last command failed. It stays open if the shell was killed, or
failed before you typed anything, as with a mistake in a startup file. A program
that is not a shell, such as `ssh`, stays open whenever it ends with an error.

Only the pane closes, not the tab around it - unless it was the last pane, in
which case the tab goes too. The window still outlives its terminals either
way.

### Appearance

| Theme | Look |
|---|---|
| Qt Default | The original terminal colors, with your platform's native window chrome left untouched |
| VS Code Dark High Contrast | Pure black ground, saturated ANSI colors - VS Code's `hc-black` |
| VS Code Light+ | VS Code's default light theme |
| Solarized Dark | Solarized's dark ground and hues, brightened for contrast |
| Solarized Light | Solarized on its cream ground |

Everything except **Qt Default** themes the whole window - menus, tabs,
sidebar, and dialogs - not only the terminal grid. **Qt Default** deliberately
leaves the native look alone.

Changes apply immediately to every open tab, and are remembered for next time.

`Ctrl+=` and `Ctrl+-` resize the text without opening this dialog, and
`Ctrl+0` puts it back to the default. `Ctrl+Shift+=` zooms in too - it is
the same key with Shift held, which is how most people press "plus", and
every browser accepts both. There is only one stored size, so
zooming *is* editing the preference - which is why `Ctrl+0` returns to the
default rather than to whatever the dialog last held, since otherwise it
would have nothing to mean.

Ctrl+scrolling the mouse wheel does *not* resize the text. A stray scroll
over the buffer would otherwise scale the page's pixels without resizing the
grid the shell is drawing into, leaving the two disagreeing.

## What else is remembered

The window's size and position, and whether the Commands sidebar is showing,
are restored the next time you open qtxterm - alongside the appearance
settings above. They live next to your presets:

- Windows - `%LOCALAPPDATA%\qtxterm\window_state.ini`
- macOS - `~/Library/Application Support/qtxterm/window_state.ini`
- Linux - `~/.config/qtxterm/window_state.ini`

## How multiline presets run

Each line is typed into the terminal followed by Enter. Lines run strictly in
order, each finishing before the next begins - a preset starting with a
3-second sleep won't run its second line until that sleep is done.

Two differences from a real `.sh` or `.bat` script are worth knowing:

- **A failing line does not stop the rest.** There's no `set -e` equivalent;
  every line runs regardless of what came before.
- **Interactive prompts swallow the queued lines.** If a line triggers a
  password prompt, a `y/n` confirmation, or opens a full-screen app like
  `vim`, the lines waiting behind it get read as *answers to that prompt*
  rather than as commands. Keep prompting commands out of multiline presets,
  or run them by hand.
