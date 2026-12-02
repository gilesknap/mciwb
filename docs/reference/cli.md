# Command line

The `mciwb` command starts and stops a Minecraft server, runs build scripts
against it, backs up and restores its world, snapshots a region and puts it
back, and renders regions of it to images. This page is generated from the command's own help, the same text
that `mciwb --help` and `mciwb COMMAND --help` print.

Every command that talks to the server takes the RCON password from
`--password`, else `--password-file`, else the `MCIWB_PASSWORD` environment
variable, else the default (`default_pass`).

```{include} _cli.md
```
