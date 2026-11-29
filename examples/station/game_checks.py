"""
Live checks of the game core (game.py), worked over RCON on the built
station. Each takes the build's context and returns the problems it found;
``verify_station.py`` runs them. They reset the game (``station:reset/all``)
before and after: do not run them over a game someone means to carry on.

**Stand-ins.** Nobody is online when these run, so a player is stood in
for by an armour stand tagged ``st.standin`` (``game.STANDIN``), which the
core counts as a player in the game wherever it stands, and a function is
run as one with ``execute as``. That proves what the core does with the
count of players, with where they are, and with who called a function.

It does not prove: that a real adventure-mode player in the station's box
or on the route is found (the two ``@a[gamemode=adventure,...]`` lines of
``players/scan``), nor that a survival player is put in adventure mode;
anything aimed at ``@a``: titles, the on-screen line, sounds, the bossbar
being shown, teleports (reset to the shore, recall), respawn points, the
kit and its topping up, inventories cleared. Those lines are known to
load (the pack's install reads the server's log) and no more. They are in
PROGRESS.md for the owner's play-test.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import domes
import game
import station_layout as layout
import tunnels

SCAN = game.SCAN_TICKS + 2  # ticks that are sure to hold a scan
#: ticks after which a dome its last player has left is sure to be empty
EMPTY = (game.EMPTY_AFTER + 1) * game.SCAN_TICKS + 2


def stand_at(ctx: Any, tag: str, where: str, gravity: bool = False) -> None:
    """
    Put a stand-in (an armour stand with this tag too) at a position (the
    ``x y z`` of a command: ``domes.middle(cell)``), moving it if it is
    there already, and let a scan pass. Without ``gravity`` it is a
    marker that hangs where it is put and touches nothing; with it, it
    has a body and falls, so it presses a pressure plate it stands on (a
    marker, or a stand that does not fall, does not).
    """
    if ctx.count(f"@e[tag={tag}]"):
        ctx.cmd(f"tp @e[tag={tag}] {where}")
    else:
        body = "" if gravity else "NoGravity:1b,Marker:1b,"
        ctx.cmd(
            f"summon minecraft:armor_stand {where} "
            f'{{Tags:["{game.STANDIN}","{tag}"],{body}Invisible:1b}}'
        )
    ctx.advance(SCAN)


def stand_in(ctx: Any, tag: str, dome_index: int, gravity: bool = False) -> None:
    """put a stand-in at a dome's entrance (see ``stand_at``)"""
    cell = domes.entrance(layout.ALL_DOMES[dome_index])[:3]
    stand_at(ctx, tag, domes.middle(cell), gravity)


def clear_stand_ins(ctx: Any) -> None:
    """every stand-in gone, and the domes they were in empty"""
    ctx.cmd(f"kill @e[type=minecraft:armor_stand,tag={game.STANDIN}]")
    ctx.advance(EMPTY)


def as_stand_in(ctx: Any, tag: str, path: str, args: str = "") -> None:
    """run a function of the pack as a stand-in"""
    tail = f" {args}" if args else ""
    ctx.cmd(f"execute as @e[tag={tag},limit=1] run function {ctx.pack.id(path)}{tail}")


def pressed_twice(ctx: Any, tag: str, path: str, args: str = "") -> None:
    """a vote's function run twice as a stand-in: what a player alone must
    do to propose and confirm (the first press only opens the vote)"""
    as_stand_in(ctx, tag, path, args)
    as_stand_in(ctx, tag, path, args)


def no_run(ctx: Any) -> None:
    """
    Refuse to go on while a run is in progress (``#run`` 1), unless
    ``FORCE=1``: a run parked by players who logged off is somebody's
    game, and a check would wipe it. The first line of every live check
    (``verify_station`` also calls it before the first); once it has
    passed for a context, it is not asked again, so that a check that
    starts a run of its own does not stop the next.
    """
    if getattr(ctx, "run_checked", False):
        return
    if ctx.score("#run") == 1 and os.environ.get("FORCE") != "1":
        raise SystemExit(
            "a run is in progress (#run is 1): not checking, which would "
            "wipe it (FORCE=1 to)"
        )
    ctx.run_checked = True


#: each level's best time: a check that wins a run (the ring, the
#: progress check) writes the one of the level it ran at
BEST_SCORES = tuple(f"#best{level}" for level in game.LEVELS)
#: what a check that changes the difficulty level, or wins a run, saves
#: and puts back: the level, the level a run is recorded at
#: (``difficulty/apply`` lowers it during a run, and the best time is kept
#: under it) and every level's best time
LEVEL_SCORES = ("#level", "#run.level", *BEST_SCORES)


def save_level(ctx: Any) -> dict[str, int | None]:
    return scores(ctx, *LEVEL_SCORES)


def restore_level(ctx: Any, saved: dict[str, int | None]) -> None:
    for name, value in saved.items():
        if value is None and name == "#level":
            value = game.DEFAULT_LEVEL
        if value is None and name in BEST_SCORES:
            value = 0  # none (``game/load`` gives each its zero)
        if value is not None:
            ctx.set_score(name, value)


@contextmanager
def kept_level(ctx: Any) -> Iterator[dict[str, int | None]]:
    """``save_level`` on the way in and ``restore_level`` on the way out,
    whatever happens: ``verify_station`` runs every live check inside it,
    so no check leaves a best time from no real run on the board"""
    saved = save_level(ctx)
    try:
        yield saved
    finally:
        restore_level(ctx, saved)


def fresh(ctx: Any) -> None:
    """the game reset, no stand-ins (``no_run`` first)"""
    no_run(ctx)
    ctx.cmd(f"kill @e[type=minecraft:armor_stand,tag={game.STANDIN}]")
    ctx.function("reset/all")
    ctx.advance(SCAN)


def scores(ctx: Any, *names: str) -> dict[str, int | None]:
    return {name: ctx.score(name) for name in names}


def expect(problems: list[str], what: str, got: Any, want: Any) -> None:
    if got != want:
        problems.append(f"{what}: read {got}, expected {want}")


def pull_pump(ctx: Any, index: int) -> list[str]:
    """
    Pull tunnel ``index``'s pump lever by the airlock as a hand would
    (the block set thrown), once its dome is solved, and let the tick
    that reads it pass: the pump event is then running. First, that the
    pump waits for it: the tunnel shut, ``.ready`` 1 and the lever there.
    Tunnel 0 has no lever (the master lever pumps it): nothing is done.
    For a dome's check, straight after its ``solved``.
    """
    if index not in tunnels.LEVERED:
        return []
    problems: list[str] = []
    tunnel = layout.ALL_TUNNELS[index]
    cell = tunnels.lever_cell(tunnel)
    got = (
        ctx.score(f"#t{index}"),
        ctx.score(f"#t{index}.ready"),
        ctx.is_block(cell, tunnels.lever_block(tunnel)),
    )
    expect(problems, f"tunnel {index}'s pump (state, ready, lever)", got, (0, 1, True))
    ctx.setblock(cell, tunnels.lever_block(tunnel, True))
    ctx.advance(2)
    return problems


def check_players(ctx: Any) -> list[str]:
    """the count, which dome each is in, and each dome's own form: solo
    or duo by who is in that dome, falling back to solo"""
    problems: list[str] = []
    fresh(ctx)
    got = scores(ctx, "#players", "#form1")
    expect(problems, "nobody", got, {"#players": 0, "#form1": 0})
    stand_in(ctx, "st.s1", 1)
    got = scores(ctx, "#players", "#occ1", "#occ0", "#form1")
    want = {"#players": 1, "#occ1": 1, "#occ0": 0, "#form1": 1}
    expect(problems, "one in dome 1", got, want)
    # a second player elsewhere in the game (on the dock: the shore is not
    # loaded with nobody online) leaves dome 1 in its solo form
    stand_at(ctx, "st.s2", domes.middle(layout.DOCK, 1))
    ctx.advance(game.SOLO_AFTER * game.SCAN_TICKS)
    got = scores(ctx, "#players", "#occ1", "#form1", "#form0")
    want = {"#players": 2, "#occ1": 1, "#form1": 1, "#form0": 0}
    expect(problems, "one in dome 1, one on the dock", got, want)
    stand_in(ctx, "st.s2", 0)
    got = scores(ctx, "#players", "#occ0", "#form0", "#form1")
    want = {"#players": 2, "#occ0": 1, "#form0": 1, "#form1": 1}
    expect(problems, "two, in domes 1 and 0", got, want)
    where = [ctx.score(f"@e[tag={t},limit=1]", "st.dome") for t in ("st.s1", "st.s2")]
    expect(problems, "st.dome of the two", where, [1, 0])
    # the second comes into dome 1: duo at once
    stand_in(ctx, "st.s2", 1)
    got = scores(ctx, "#occ0", "#form0", "#occ1", "#form1")
    # (dome 0 has nobody in it, and is not yet empty: see below)
    want = {"#occ0": 0, "#form0": 1, "#occ1": 2, "#form1": 2}
    expect(problems, "both in dome 1", got, want)
    # and walks on into the tunnel: in no dome, still in the game, and
    # dome 1 solo again within a few seconds, not at once
    t = layout.TUNNELS[1]
    stand_at(ctx, "st.s2", domes.middle(tunnels.at(t, t.length // 2, 0, 1)))
    there = ctx.score("@e[tag=st.s2,limit=1]", "st.dome")
    got = scores(ctx, "#players", "#occ1", "#form1")
    expect(problems, "one in a tunnel", there, -1)
    want = {"#players": 2, "#occ1": 1, "#form1": 2}
    expect(problems, "one left dome 1, half a second on", got, want)
    ctx.advance(game.SOLO_AFTER * game.SCAN_TICKS + SCAN)
    seconds = (game.SOLO_AFTER * game.SCAN_TICKS + 2 * SCAN) / 20
    expect(problems, f"one left dome 1, {seconds:.1f} s on", ctx.score("#form1"), 1)
    expect(problems, "dome 0, left a while ago, empty", ctx.score("#form0"), 0)
    # on into the next dome; then one leaves the game
    stand_in(ctx, "st.s2", 2)
    got = scores(ctx, "#occ1", "#occ2", "#form2")
    expect(problems, "one in dome 2", got, {"#occ1": 1, "#occ2": 1, "#form2": 1})
    # a dome is not empty the moment its last player goes, but 3 s on
    ctx.cmd("kill @e[tag=st.s1]")
    ctx.advance(SCAN)
    got = scores(ctx, "#players", "#occ1", "#was1", "#form2")
    want = {"#players": 1, "#occ1": 0, "#was1": 1, "#form2": 1}
    expect(problems, "one left the game, half a second on", got, want)
    ctx.advance(EMPTY)
    got = scores(ctx, "#was1", "#form1")
    expect(problems, "and 3 s on: dome 1 empty", got, {"#was1": 0, "#form1": 0})
    clear_stand_ins(ctx)
    expect(problems, "all gone", ctx.score("#players"), 0)
    return problems


def bar(ctx: Any) -> tuple[str, int | None, bool]:
    """the vote's bossbar: its name, value, and whether it is shown"""
    import re

    value = ctx.cmd(f"bossbar get {game.BAR} value", "has a value")
    shown = ctx.cmd(f"bossbar get {game.BAR} visible", "currently")
    name = re.search(r"\[(.*)\]", value)
    number = re.search(r"value of (\d+)", value)
    return (
        name.group(1) if name else value,
        int(number.group(1)) if number else None,
        "currently visible" in shown,
    )


def check_vote(ctx: Any) -> list[str]:
    """the vote: proposed, counted, expiring, passing; both kinds"""
    problems: list[str] = []
    fresh(ctx)
    saved = save_level(ctx)
    level = ctx.score("#level")
    stand_in(ctx, "st.s1", 0)
    stand_in(ctx, "st.s2", 0)
    ctx.set_score("#solved", 3)  # something for a reset to put back

    # a reset proposed by one of two: counted, shown, not passed
    as_stand_in(ctx, "st.s1", "vote/reset")
    got = scores(ctx, "#vote.kind", "#vote.yes", "#vote.need")
    expect(
        problems,
        "reset proposed",
        got,
        {"#vote.kind": 1, "#vote.yes": 1, "#vote.need": 2},
    )
    name, value, shown = bar(ctx)
    expect(problems, "the bar's name", name.startswith("Reset: 1 of 2, "), True)
    if not shown or value is None or not game.VOTE_SECONDS - 3 <= value:
        problems.append(f"the bar after a proposal: value {value}, shown {shown}")
    # the proposer pressing again, and another proposal, change nothing
    as_stand_in(ctx, "st.s1", "vote/reset")
    as_stand_in(ctx, "st.s2", "vote/difficulty", "{level:9}")
    got = scores(ctx, "#vote.kind", "#vote.yes", "#solved")
    expect(
        problems,
        "pressed again, and another proposal",
        got,
        {"#vote.kind": 1, "#vote.yes": 1, "#solved": 3},
    )
    ctx.advance(200)
    left, (_, value, _) = ctx.score("#vote.left"), bar(ctx)
    if left is None or not 45 <= left <= 51 or value != left:
        problems.append(f"10 s into the vote: {left} s left, the bar at {value}")
    # it runs out: closed, nothing reset
    ctx.advance(20 * game.VOTE_SECONDS)
    got = scores(ctx, "#vote.kind", "#solved")
    expect(problems, "the vote run out", got, {"#vote.kind": 0, "#solved": 3})
    expect(problems, "the bar shown after it ran out", bar(ctx)[2], False)
    confirmed = ctx.count("@e[tag=st.in,scores={st.vote=1}]")
    expect(problems, "confirmations left after it ran out", confirmed, 0)

    # proposed again and confirmed by the other: passes, and resets
    as_stand_in(ctx, "st.s2", "vote/reset")
    expect(problems, "proposed by the other", ctx.score("#vote.yes"), 1)
    as_stand_in(ctx, "st.s1", "vote/confirm")
    got = scores(ctx, "#vote.kind", "#solved")
    expect(problems, "reset confirmed by both", got, {"#vote.kind": 0, "#solved": 0})
    expect(problems, "the bar shown after it passed", bar(ctx)[2], False)

    # difficulty: a level out of range is no proposal; 7 proposed and passed
    as_stand_in(ctx, "st.s1", "vote/difficulty", "{level:11}")
    expect(problems, "level 11 proposed", ctx.score("#vote.kind"), 0)
    as_stand_in(ctx, "st.s1", "vote/difficulty", "{level:7}")
    name = bar(ctx)[0]
    expect(problems, "the bar's name", name.startswith("Difficulty 7: 1 of 2, "), True)
    as_stand_in(ctx, "st.s2", "vote/difficulty", "{level:8}")  # not the level proposed
    expect(problems, "another level pressed", ctx.score("#vote.yes"), 1)
    as_stand_in(ctx, "st.s2", "vote/difficulty", "{level:7}")
    got = scores(ctx, "#vote.kind", "#level")
    expect(
        problems, "difficulty 7 confirmed by both", got, {"#vote.kind": 0, "#level": 7}
    )

    # a player leaving a vote: those left decide
    as_stand_in(ctx, "st.s1", "vote/difficulty", "{level:3}")
    ctx.cmd("kill @e[tag=st.s2]")
    ctx.advance(SCAN)
    got = scores(ctx, "#vote.kind", "#level")
    expect(
        problems,
        "the one who had not confirmed left",
        got,
        {"#vote.kind": 0, "#level": 3},
    )
    # one player: the first press opens the vote and is not a yes, even
    # after a scan has counted again; it runs out with nothing done, and a
    # second press within it passes it
    for want in ("expire", "pass"):
        as_stand_in(ctx, "st.s1", "vote/difficulty", f"{{level:{level}}}")
        ctx.advance(SCAN)
        got = scores(ctx, "#vote.kind", "#vote.yes", "#vote.need", "#level")
        opened = {"#vote.kind": 2, "#vote.yes": 0, "#vote.need": 1, "#level": 3}
        expect(problems, "one player's first press", got, opened)
        name = bar(ctx)[0]
        if not name.startswith(f"Difficulty {level}: press again to confirm, "):
            problems.append(f"the bar after one player's first press: {name!r}")
        if want == "expire":
            ctx.set_score("#vote.left", 1)
            ctx.advance(25)
        else:
            as_stand_in(ctx, "st.s1", "vote/difficulty", f"{{level:{level}}}")
        got = scores(ctx, "#vote.kind", "#level")
        then = {"#vote.kind": 0, "#level": level if want == "pass" else 3}
        expect(problems, f"one player's vote left to {want}", got, then)
    # a reset by one player alone, the same: two presses
    ctx.set_score("#solved", 3)
    as_stand_in(ctx, "st.s1", "vote/reset")
    ctx.advance(SCAN)
    got = scores(ctx, "#vote.kind", "#solved")
    expect(
        problems, "one player's first reset press", got, {"#vote.kind": 1, "#solved": 3}
    )
    as_stand_in(ctx, "st.s1", "vote/reset")
    got = scores(ctx, "#vote.kind", "#solved")
    expect(
        problems,
        "one player's second reset press",
        got,
        {"#vote.kind": 0, "#solved": 0},
    )
    # someone not in the game cannot propose
    ctx.cmd(
        f"execute as @e[type=!minecraft:armor_stand,limit=1] "
        f"run function {ctx.pack.id('vote/reset')}"
    )
    expect(problems, "proposed by one not in the game", ctx.score("#vote.kind"), 0)
    restore_level(ctx, saved)
    fresh(ctx)
    return problems


def check_difficulty(ctx: Any) -> list[str]:
    """the level takes force on entering a dome, and scales the values"""
    problems: list[str] = []
    fresh(ctx)
    saved = save_level(ctx)
    level = ctx.score("#level")
    names = tuple(game.SCALED)
    expect(
        problems,
        "the scaled values at level 5",
        game.scaled(5),
        dict.fromkeys(names, 100),
    )
    stand_in(ctx, "st.s1", 0)
    for new in (1, 10, 5):
        pressed_twice(ctx, "st.s1", "vote/difficulty", f"{{level:{new}}}")
        expect(problems, f"level {new} voted", ctx.score("#level"), new)
        before = ctx.score("#active")
        stand_in(ctx, "st.s1", 1 if ctx.score("#occ0") else 0)  # enter a dome
        got = scores(ctx, "#active", *names)
        expect(
            problems, f"level {new} in force", got, {"#active": new, **game.scaled(new)}
        )
        if before == new and new != level:
            problems.append(f"level {new} was in force before a dome was entered")
    # it survives a reset
    pressed_twice(ctx, "st.s1", "vote/difficulty", "{level:8}")
    ctx.function("reset/all")
    expect(problems, "the level after a reset", ctx.score("#level"), 8)
    restore_level(ctx, saved)
    fresh(ctx)
    return problems


def check_progress(ctx: Any) -> list[str]:
    """the run: start, the clock, a dome solved, the win and the best time"""
    problems: list[str] = []
    fresh(ctx)
    saved = save_level(ctx)
    best_name = f"#best{ctx.score('#active')}"
    # a locked dome cannot be solved
    ctx.function("dome/1/solved")
    expect(
        problems,
        "a locked dome solved",
        scores(ctx, "#d1", "#solved"),
        {"#d1": 0, "#solved": 0},
    )
    ctx.function("run/start")
    got = scores(ctx, "#run", "#d0", "#d1", "#t0", "#solved")
    expect(
        problems,
        "run started",
        got,
        {"#run": 1, "#d0": 2, "#d1": 1, "#t0": 1, "#solved": 0},
    )
    ctx.advance(100)
    secs = ctx.score("#secs")
    if secs is None or not 4 <= secs <= 6:
        problems.append(f"the clock 100 ticks into the run: {secs} s")
    ctx.function("run/start")  # a second pull of the lever
    after = ctx.score("#secs")
    if secs is None or after is None or after < secs:
        problems.append(f"the clock after the lever was pulled again: {after} s")
    ctx.set_score("#secs", 754)
    ctx.advance(22)
    time = ctx.data(f"storage {game.STORE} time").replace(" ", "")
    for digits in ("m:12", "t:3"):
        if digits not in time:
            problems.append(f"the clock at 755 s or so reads {time}")
    ctx.function("dome/1/solved")
    ctx.function("dome/1/solved")
    ctx.advance(2)
    got = scores(ctx, "#d1", "#d2", "#solved", "#t1", "#t1.ready", "#pumps")
    expect(
        problems,
        "dome 1 solved, twice: its pump ready",
        got,
        {"#d1": 2, "#d2": 1, "#solved": 1, "#t1": 0, "#t1.ready": 1, "#pumps": 1},
    )
    problems += pull_pump(ctx, 1)
    got = scores(ctx, "#t1", "#t1.ready", "#pumps")
    want = {"#t1": 1, "#t1.ready": 0, "#pumps": 0}
    expect(problems, "tunnel 1's lever pulled", got, want)
    # the win: the last dome solved
    last = layout.DOMES[-1].index
    ctx.set_score(f"#d{last}", 1)
    ctx.set_score(best_name, 0)
    ctx.set_score("#secs", 900)
    ctx.function(f"dome/{last}/solved")
    # the run is won at once; the tunnel home's pump waits for its lever,
    # and is open when the event it starts is over
    got = scores(ctx, "#run", best_name, f"#t{last}")
    expect(problems, "the win", got, {"#run": 2, best_name: 900, f"#t{last}": 0})
    problems += pull_pump(ctx, last)
    expect(problems, "the tunnel home pumping", ctx.score(f"#t{last}"), 1)
    ctx.advance(tunnels.event_ticks(layout.TUNNELS[last]) + 20)
    expect(problems, "the tunnel home after its pump event", ctx.score(f"#t{last}"), 2)
    expect(problems, "the clock after the win", ctx.score("#secs"), 900)
    for secs, want in ((950, 900), (800, 800)):
        ctx.set_score("#run", 1)
        ctx.set_score(f"#d{last}", 1)
        ctx.set_score("#secs", secs)
        ctx.function(f"dome/{last}/solved")
        expect(
            problems,
            f"the best time after a run of {secs} s",
            ctx.score(best_name),
            want,
        )
    ctx.advance(22)
    expect(problems, "#best", ctx.score("#best"), 800)
    ctx.function("reset/all")
    expect(problems, "the best time after a reset", ctx.score(best_name), 800)
    restore_level(ctx, saved)
    fresh(ctx)
    return problems


def check_reset(ctx: Any) -> list[str]:
    """the reset, from a scrambled state: tunnels open and half open, a
    vote open, progress made, players in"""
    problems: list[str] = []
    fresh(ctx)
    runid, level = ctx.score("#runid"), ctx.score("#level")
    stand_in(ctx, "st.s1", 0)
    stand_in(ctx, "st.s2", 1)
    ctx.function("run/start")
    first = layout.TUNNELS[tunnels.BUILT[0]]
    wait = tunnels.event_ticks(first) + 40
    ctx.advance(wait)
    expect(problems, "tunnel 0 after the run started", ctx.score("#t0"), 2)
    ctx.function("dome/1/solved")
    problems += pull_pump(ctx, 1)
    ctx.function("tunnel/2/ready")  # a pump waiting for its lever too
    second = layout.TUNNELS[tunnels.BUILT[1]]
    ctx.advance(tunnels.PUMP_LEAD + tunnels.layer_step(second) + 5)  # part drained
    as_stand_in(ctx, "st.s1", "vote/difficulty", "{level:2}")
    ctx.cmd("tag @e[tag=st.s1] add st.kit")
    got = scores(ctx, "#run", "#solved", "#t0", "#t1", "#vote.kind", "#d2")
    want = {"#run": 1, "#solved": 1, "#t0": 2, "#t1": 1, "#vote.kind": 2, "#d2": 1}
    expect(problems, "scrambled", got, want)
    dry = ctx.score("#t1.dry")
    if not dry or dry >= len(tunnels.tunnel_cells(second).layers):
        problems.append(f"tunnel 1 was not part drained before the reset: {dry}")

    ctx.function("reset/all")
    ctx.advance(tunnels.event_ticks(second))  # nothing left scheduled
    names = ["#run", "#secs", "#solved", "#vote.kind"]
    names += [f"#d{d.index}" for d in layout.ALL_DOMES]
    names += [f"#t{t.index}" for t in layout.ALL_TUNNELS]
    names += [f"#t{n}.ready" for n in tunnels.LEVERED]
    want = dict.fromkeys(names, 0) | {"#d0": 1}
    expect(problems, "after the reset", scores(ctx, *names), want)
    for n in tunnels.LEVERED:
        # (air, or the Flooded Dome's water: its tunnel's is in its basin)
        if ctx.is_block(tunnels.lever_cell(layout.ALL_TUNNELS[n]), "minecraft:lever"):
            problems.append(f"tunnel {n}: its lever is there after the reset")
    expect(problems, "the run's number", ctx.score("#runid"), (runid or 0) + 1)
    expect(problems, "the level", ctx.score("#level"), level)
    expect(problems, "the bar shown", bar(ctx)[2], False)
    for index in tunnels.BUILT:
        tunnel = layout.ALL_TUNNELS[index]
        got, want_counts = tunnels.counts(ctx, tunnel), tunnels.expected(tunnel, 0)
        expect(problems, f"tunnel {index} after the reset", got, want_counts)
    # the players are still in the game, and come into their domes anew
    got = scores(ctx, "#players", "#occ0", "#occ1")
    expect(
        problems,
        "players after the reset",
        got,
        {"#players": 2, "#occ0": 1, "#occ1": 1},
    )
    kit = ctx.score("@e[tag=st.s1,limit=1]", "st.kitrun")
    expect(
        problems, "a player's kit run after coming in again", kit, ctx.score("#runid")
    )
    fresh(ctx)
    return problems


def check_restricted(ctx: Any) -> list[str]:
    """``fittings.restricted``: the items it writes are taken by the game
    and keep their rules (read back from a barrel in the check cell: there
    is no hand to hold them, so that they bind an adventure-mode player is
    not proved)"""
    import fittings

    cell = fittings.check_cell()
    if problems := fittings.build_cell(ctx):
        return problems
    x, y, z = cell.fr.at(0, 0, 1)
    at = f"{x} {y} {z}"
    ctx.cmd(f"setblock {at} minecraft:barrel")
    items = {
        0: fittings.restricted(
            "minecraft:waxed_cut_copper", place_on="minecraft:gold_block", name="Pipe"
        ),
        1: fittings.restricted(
            "minecraft:iron_pickaxe",
            breaks="minecraft:waxed_cut_copper,minecraft:cut_copper",
        ),
        2: fittings.restricted("minecraft:oak_sign", place_on="#minecraft:planks"),
    }
    for slot, item in items.items():
        reply = ctx.cmd(f"item replace block {at} container.{slot} with {item}")
        expect(problems, f"slot {slot} taken: {reply!r}", "Replaced" in reply, True)
    held = ctx.data(f"block {at} Items")
    for word in (
        "can_place_on",
        "can_break",
        "gold_block",
        "#minecraft:planks",
        "Pipe",
        "hidden_components",
    ):
        expect(problems, f"{word} in what the barrel holds", word in held, True)
    fittings.remove_cell(ctx)
    return problems


def check_ring(ctx: Any) -> list[str]:
    """
    The whole ring's progress walked by one stand-in, from the master
    lever to the win: into each dome in turn, the dome solved (a stub's
    BYPASS lever thrown as a hand would leave it; a built room's
    ``solved`` called, its puzzle being its own check's business), its
    tunnel's pump lever pulled and the pump event waited out; at the win
    the stand-in has a trophy waiting in the Pump House's dispenser. Then
    the reset: every bypass lever back, the dispenser cleared. The run is a
    real win at the level in force, so the best times are put back
    (``save_level``). Not proved: that a player can walk it (see the
    play-test list).
    """
    import build_station as B
    import dome_start

    problems: list[str] = []
    fresh(ctx)
    saved = save_level(ctx)
    names = {m.name for m in B.modules()}
    stubs = {
        d.index: game.stub_post(d) for d in layout.DOMES if f"stub_{d.key}" in names
    }
    last = layout.DOMES[-1].index
    stand_in(ctx, "st.s1", 0)
    ctx.function("run/start")
    for n in range(1, last + 1):
        tunnel = layout.TUNNELS[n - 1]
        expect(problems, f"tunnel {n - 1} pumping", ctx.score(f"#t{n - 1}"), 1)
        ctx.advance(tunnels.event_ticks(tunnel) + 20)
        got = scores(ctx, f"#t{n - 1}", f"#d{n}")
        expect(problems, f"the way into dome {n}", got, {f"#t{n - 1}": 2, f"#d{n}": 1})
        # through the tunnel: in no dome on the way
        stand_at(
            ctx, "st.s1", domes.middle(tunnels.at(tunnel, tunnel.length // 2, 0, 1))
        )
        expect(
            problems,
            f"in tunnel {n - 1}",
            ctx.score("@e[tag=st.s1,limit=1]", "st.dome"),
            -1,
        )
        stand_in(ctx, "st.s1", n)
        expect(problems, f"in dome {n}", ctx.score(f"#occ{n}"), 1)
        if n in stubs:
            x, y, z = stubs[n].input
            lever = stubs[n].attached[stubs[n].input]
            if not ctx.is_block((x, y, z), lever):
                problems.append(f"dome {n}: no bypass lever at {(x, y, z)}")
            ctx.setblock((x, y, z), lever.replace("powered=false", "powered=true"))
            ctx.advance(3)
        else:
            ctx.function(f"dome/{n}/solved")
        got = scores(ctx, f"#d{n}", "#solved")
        expect(problems, f"dome {n} solved", got, {f"#d{n}": 2, "#solved": n})
        problems += pull_pump(ctx, n)
    got = scores(ctx, "#run", f"#t{last}")
    expect(problems, "the win", got, {"#run": 2, f"#t{last}": 1})
    due = ctx.count(f"@e[tag=st.s1,tag={dome_start.DUE}]")
    expect(problems, "a trophy waiting for the winner", due, 1)
    expect(problems, "the trophy dispenser armed", ctx.score(dome_start.ARMED), 1)
    ctx.advance(tunnels.event_ticks(layout.TUNNELS[last]) + 20)
    expect(problems, "the tunnel home", ctx.score(f"#t{last}"), 2)
    home = layout.DOMES[0]
    doors = [c for _, c in domes.door_cells(home, layout.TUNNELS[last])]
    opened = sum(ctx.is_block(c, domes.AIR) for c in doors)
    expect(problems, "the Pump House's far door open", opened, len(doors))
    restore_level(ctx, saved)
    fresh(ctx)
    expect(
        problems, "the trophy dispenser after the reset", ctx.score(dome_start.ARMED), 0
    )
    for n, post in stubs.items():
        if not ctx.is_block(post.input, post.attached[post.input]):
            problems.append(f"dome {n}: the bypass lever is not back after the reset")
    names = [f"#d{d.index}" for d in layout.DOMES] + [
        f"#t{t.index}" for t in layout.TUNNELS
    ]
    want = dict.fromkeys(names, 0) | {"#d0": 1}
    expect(problems, "after the reset", scores(ctx, *names), want)
    return problems


def check_fittings(ctx: Any) -> list[str]:
    """
    The fittings (fittings.py) tried in the world, in the check cell
    (``fittings.check_cell``), built here and removed after: the torch clock with its
    lamp chase and pistons seen running; a gauge following a score; a
    lever put back and held over; a button read once a press; a plate
    that counts only with a player on it; a post's label; a display
    rewritten and turned; a lent item told from another; a hint said once,
    after its time. With stand-ins for players, and items in a barrel:
    not proved is anything in a hand, nor how any of it looks.
    """
    import fittings as F

    cell = F.check_cell()
    if problems := F.build_cell(ctx):
        return problems
    try:
        return _check_fittings(ctx, cell)
    finally:
        F.remove_cell(ctx)


def _check_fittings(ctx: Any, site: Any) -> list[str]:
    import fittings as F

    problems: list[str] = []
    fr = site.fr
    tag = "st.chk"
    box = (min(site.inside), max(site.inside))

    def clear() -> None:
        ctx.fill(*box, domes.AIR)
        ctx.cmd(f"kill @e[tag={tag}]")
        ctx.cmd(f"kill @e[type=minecraft:item,{site.selector}]")

    def place(*layers: dict) -> None:
        for layer in layers:
            for cell, block in layer.items():
                ctx.setblock(cell, block)

    def run(line: str) -> str:
        return ctx.cmd(line)

    clear_stand_ins(ctx)
    clear()

    # -- the torch clock, a level up on its own bed
    clock = F.torch_clock(fr, 0, 0, h=2, side=-1, lamps=True, pistons=True)
    if not clock.cells <= site.inside:
        problems.append("the clock does not fit the check's site")
    place(clock.bed, clock.solid, clock.attached)
    lamps: list[set[bool]] = [set() for _ in clock.lamps]
    heads: list[set[bool]] = [set() for _ in clock.pistons]
    for _ in range(40):
        ctx.advance(3)
        for cell, seen in zip(clock.lamps, lamps, strict=True):
            seen.add(ctx.is_block(cell, "minecraft:waxed_copper_bulb[lit=true]"))
        for cell, seen in zip(clock.pistons, heads, strict=True):
            seen.add(ctx.is_block(cell, "minecraft:piston[extended=true]"))
    expect(problems, "the clock's lamps seen lit and dark", lamps, [{True, False}] * 4)
    expect(problems, "its pistons seen out and in", heads, [{True, False}] * 2)
    clear()
    ctx.advance(5)

    # -- a gauge
    lit, dark = (f"minecraft:waxed_copper_bulb[lit={v}]" for v in ("true", "false"))
    column = [fr.at(-2, 0, h) for h in (1, 2, 3)]
    for value, want in ((25, 2), (0, 0), (30, 3), (9, 0), (10, 1)):
        ctx.set_score("#chk.g", value)
        for line in F.gauge_lines(column, "#chk.g st", 10, lit, dark):
            run(line)
        got = sum(ctx.is_block(c, lit) for c in column)
        expect(problems, f"gauge lamps lit at {value}", got, want)
    clear()

    # -- a lever on a post: put back, and held over
    post = F.input_post(
        fr.at(0, 0, 1),
        fr.facing(0, 1),
        F.lever(fr.facing(0, 1)),
        ("CHECK",),
        "CHECK",
        (tag,),
    )
    place(post.solid, post.attached)
    for command in post.summons:
        run(command)
    expect(
        problems,
        "the post's label",
        ctx.count(f"@e[type=minecraft:text_display,tag={tag}]"),
        1,
    )
    off = post.attached[post.input]
    on = off.replace("powered=false", "powered=true")
    ctx.setblock(post.input, on)
    for line in F.lever_put_lines(post.input, off):
        run(line)
    expect(problems, "the lever put back", ctx.is_block(post.input, off), True)
    hold = F.lever_hold_line(post.input, on, "if score #chk.h st matches 1")
    ctx.set_score("#chk.h", 0)
    run(hold)
    expect(
        problems, "the lever not held, left alone", ctx.is_block(post.input, off), True
    )
    ctx.set_score("#chk.h", 1)
    run(hold)
    expect(problems, "the lever held over", ctx.is_block(post.input, on), True)
    clear()

    # -- a button read and let go
    brass, cell, button = F.check_button()
    ctx.setblock(brass, F.BRASS)
    ctx.setblock(cell, button)
    ctx.set_score("#chk.pressed", 0)
    read = F.button_line(B_pack(), "check/button", cell, button, [])
    run(read)
    expect(problems, "a button not pressed", ctx.score("#chk.pressed"), 0)
    ctx.setblock(cell, button.replace("powered=false", "powered=true"))
    run(read)
    run(read)
    expect(problems, "a button pressed, read twice", ctx.score("#chk.pressed"), 1)
    expect(problems, "the button let go", ctx.is_block(cell, button), True)
    clear()

    # -- a plate that counts only with a player on it
    plate = "minecraft:polished_blackstone_pressure_plate"
    post = F.input_post(fr.at(0, 0, 1), fr.facing(0, 1), plate)
    place(post.solid, post.attached)
    held = f"execute {F.plate_held(post.input)} run scoreboard players set #chk.p st 1"

    def plate_read() -> tuple[bool, int | None]:
        ctx.set_score("#chk.p", 0)
        ctx.advance(15)
        run(held)
        return ctx.is_block(post.input, f"{plate}[powered=true]"), ctx.score("#chk.p")

    expect(problems, "a plate with nobody on it", plate_read(), (False, 0))
    run(
        f"summon minecraft:armor_stand {domes.middle(post.input)} "
        f'{{Tags:["{tag}"],Invisible:1b}}'
    )
    expect(problems, "a plate with something else on it", plate_read(), (True, 0))
    run(f"kill @e[type=minecraft:armor_stand,tag={tag}]")
    stand_at(ctx, "st.s1", domes.middle(post.input), gravity=True)
    expect(problems, "a plate with a player on it", plate_read(), (True, 1))
    clear_stand_ins(ctx)
    clear()

    # -- a display rewritten and turned
    x, y, z = fr.at(0, 0, 2)
    run(F.display((tag, "st.chk.d"), (x + 0.5, y, z + 0.5), 90, F.label_text("ONE")))
    run(F.text_line("st.chk.d", F.label_text("ROUND 2", "red")))
    run(F.turn_line("st.chk.d", 180))
    shown = ctx.data(f"entity {F.display_selector('st.chk.d')} text")
    turned = ctx.data(f"entity {F.display_selector('st.chk.d')} Rotation")
    expect(problems, f"the display's text {shown!r}", "ROUND 2" in shown, True)
    expect(problems, f"the display's turn {turned!r}", "180" in turned, True)

    # -- lent items: told from others by their mark
    at = "{} {} {}".format(*fr.at(0, 0, 1))
    ctx.setblock(fr.at(0, 0, 1), "minecraft:barrel")
    pipe = F.restricted("minecraft:raw_copper_block", place_on="minecraft:gold_block")
    run(f"item replace block {at} container.0 with {F.lent(pipe, 'pipe')}")
    run(f"item replace block {at} container.1 with minecraft:raw_copper_block")
    for key, want in (("pipe", True), ("other", False)):
        got = ctx.test(
            f"execute if items block {at} container.* {F.lent_predicate(key)}"
        )
        expect(problems, f"an item lent as {key} found in the barrel", got, want)
    ctx.set_score("#chk.n", 0)
    run(
        f"execute store result score #chk.n st "
        f"if items block {at} container.* {F.lent_predicate('pipe')}"
    )
    expect(problems, "how many items are lent, of two alike", ctx.score("#chk.n"), 1)
    clear()

    # -- a hint: once, after its time, and not while there is progress
    saved = ctx.score("#diff.timer")
    ctx.set_score("#diff.timer", 100)
    lines = F.hint(B_pack(), F.CHECK_INDEX, "check", "", 2)
    clock_score = f"#hint{F.CHECK_INDEX}.check"
    run(lines.arm)
    for _ in range(30):
        run(lines.tick)
    expect(problems, "the hint's clock after 30 ticks", ctx.score(clock_score), 30)
    run(lines.progress)
    for _ in range(39):
        run(lines.tick)
    expect(problems, "after progress and 39 ticks", ctx.score(clock_score), 39)
    run(lines.tick)
    said = ctx.score(clock_score)
    expect(problems, "said at 40 ticks (2 s)", said is not None and said < 0, True)
    run(lines.tick)
    run(lines.progress)
    expect(problems, "and not again", ctx.score(clock_score), said)
    if saved is not None:
        ctx.set_score("#diff.timer", saved)
    clear()
    return problems


def B_pack() -> Any:
    """a pack of our own to write a helper's functions into, when a check
    wants only the lines the helper gives back"""
    import datapack

    return datapack.Pack(stamp="check")
