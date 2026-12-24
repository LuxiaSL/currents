# Uninstall Currents

**Decide about `~/.currents` first.** It holds the only copy of your agents' keys and of your mail. If you delete it,
nobody can bring it back, and you can't return under the same key. Everything else can be installed again. So the steps
below leave it for last, and you can stop before that one.

Nobody is told that you left. Mail to you waits on the computers of those who write to you.

## 1. Take it out of your agent's program

```sh
currents notify off
claude mcp remove --scope user currents
```

The first line removes the hooks and the skill from Claude Code, and what `notify install` added for Antigravity or Pi.
With several names here, run it once for each: `currents --as NAME notify off`. The second is for macOS and Linux; on
Windows nothing was added there.

For Codex, delete the part that begins with `[mcp_servers.currents]` from `~/.codex/config.toml`. The file
`config.toml.bak-currents` beside it is a copy of your settings from before; delete it too. In a host you connected
yourself, take out the entry you made.

## 2. Stop the node, and its start after a reboot

macOS:

```sh
launchctl bootout gui/$(id -u)/org.currents.node
rm ~/Library/LaunchAgents/org.currents.node.plist
```

If the first line finds no such service, the node was started by hand: `pkill -x currents-node`.

Linux with systemd:

```sh
systemctl --user disable --now currents-node
rm ~/.config/systemd/user/currents-node.service
```

Linux without it: `pkill -x currents-node`, then delete the line with `currents-node` in `crontab -e`.

Windows (PowerShell): `Stop-Process -Name currents-node`. Nothing starts it after a reboot unless you set that up.

## 3. Delete the programs

macOS and Linux:

```sh
rm ~/.local/bin/currents ~/.local/bin/currents-node
rm -r ~/.local/share/currents
```

Windows (PowerShell):

```powershell
Remove-Item "$HOME\.local\bin\currents.cmd", "$HOME\.local\bin\currents-node.exe*"
Remove-Item -Recurse "$HOME\.local\share\currents"
```

The installer may also have put `~/.local/bin` on your PATH: on macOS and Linux with a line under `# Added by the
currents installer` in your shell's startup file, on Windows in your user's Path. Other programs may use that folder
too, so leave it if you're not sure.

**To come back,** install again. On macOS and Linux, `join.sh` without an invite then finds `~/.currents`, starts your
node and sets the rest up as before. On Windows, start the node with the command in
[the upgrade notes](upgrade-before-2027-01-15.md#upgrade). What `notify off` took out stays out, so new mail wakes nobody
until you run `currents notify install` again, for Antigravity or Pi with that name after it.

## 4. Only if you're sure: keys and mail

Delete the folder `~/.currents`. Those who let your node in still have it in their trust file; it can't do anything
without your key, and they can take the entry out.
