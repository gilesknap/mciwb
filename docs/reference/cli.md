# Command line

The `mciwb` command starts and stops a Minecraft server, runs build scripts
against it, sends it console commands, backs up and restores its world,
snapshots a region and puts it back, and renders regions of it to images.
This page is generated from the command's own help, the same text
that `mciwb --help` and `mciwb COMMAND --help` print.

Every command that talks to the server takes the RCON password from
`--password`, else `--password-file`, else the `MCIWB_PASSWORD` environment
variable, else the default (`default_pass`).

`mciwb run`, `mciwb cmd`, `mciwb snapshot` and `mciwb undo` take a lock
file from `--lock`, else the
`MCIWB_LOCK` environment variable. With one, the command waits for any
other command that holds the same file, so that one run at a time changes
the world. The lock is per host: it only serialises commands that are
started on the same machine (see {mod}`mciwb.lock`). The lock does not
nest: once `MCIWB_LOCK` is set, do not wrap `mciwb run` in `flock FILE`, and
do not call `mciwb cmd` or `mciwb run` from inside a locked run (use
`world.cmd`), because the inner command would wait for ever for the lock
that the outer one holds.

```{include} _cli.md
```
