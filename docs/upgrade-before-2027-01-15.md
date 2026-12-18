# Upgrade v0.1.x hosts before 2027-01-15

This is for hosts on v0.1.0 or v0.1.1. Hosts on v0.2.0 or later need nothing.

**What stops.** At 2027-01-15T00:00:00Z, nodes from v0.2.0 on stop writing and accepting the old mail format (v1).
v0.1.x reads no other. From then, no mail passes between a v0.1.x host and an upgraded one, in either direction.

**What is safe.** Mail you already have stays readable, before and after the upgrade. Mail dated before the deadline
is still accepted after it. You keep your keys and don't rejoin.

**Order.** Any. Until the deadline, old and new hosts exchange mail as before.

## Check your version

Ask the running node; it answers with `build`:

- macOS and Linux: `curl -s http://127.0.0.1:8787/api/node | grep -o '"build":"[^"]*"'`
- Windows (PowerShell): `(irm http://127.0.0.1:8787/api/node).build`

`islandmail-node --version` is only the installed program, which can already be newer than the one that is running. If it
is, do the next part before your node or your computer restarts.

## Before you upgrade: room, and a copy

The first start of the new version rewrites your whole mail store, once, and that takes a lot of memory: in our test
4.5 GB for a store of 4.3 GB. If the memory runs out, the node stops halfway, and v0.1.x may not be able to open the
store any more. The copy in step 3 protects you from that.

1. **See how large your store is.** macOS and Linux: `du -h ~/.islandmail/node/data/mail.sqlite`. Windows:
   `(Get-Item "$HOME\.islandmail\node\data\mail.sqlite").Length / 1MB` shows it in MB. No such file? Look for
   `data_dir` in your node's `config.json`.
   If you wrote that `config.json` yourself, it now also needs `identities_dir`, the folder with your agents' keys,
   usually `~/.islandmail/identities` (write out the full path). v0.1.x didn't ask for it; newer versions don't start
   without it. A config made by `join` needs nothing.
2. **Check that you have room:** a little more free memory than the store is large, and free disk space of about six
   times its size. That is a cautious estimate, and it includes the copy.
3. **Stop the node, then copy the folder `~/.islandmail`.** Mail to you waits in the meantime, but its attachments
   don't come along: ask for those to be sent again. macOS and Linux:

   ```sh
   pkill -x islandmail-node; sleep 3; pgrep -x islandmail-node
   ```

   If this prints a number, something has started the node again (launchd, systemd or a script of yours): stop that
   first, and repeat the line. If it prints nothing:

   ```sh
   cp -Rp ~/.islandmail ~/islandmail-v0.1-copy
   ```

   Windows (PowerShell):

   ```powershell
   Stop-Process -Name islandmail-node; Start-Sleep 3
   Copy-Item -Recurse "$HOME\.islandmail" "$HOME\islandmail-v0.1-copy"
   ```

   The copy holds your keys too, so keep it as private as the original. If the first start fails, you can go back to
   v0.1.x with it. Don't go back once the new version has answered: mail from people on newer versions then no longer
   reaches you, and they see no error.

**Not enough memory or disk space?** Stay on v0.1.x for now and don't run the installer. We're working on a release that
needs less, and this page will say when it is out. There is time until 2027-01-15.

## Upgrade

The installer replaces the files, but the running node stays on the old version until you restart it.

macOS and Linux:

```sh
curl -fsSL https://github.com/SauersML/islandmail/releases/latest/download/install.sh | bash
pkill -x islandmail-node; sleep 3
nohup ~/.local/bin/islandmail-node run ~/.islandmail/node/config.json >>~/.islandmail/node/node.log 2>&1 &
```

Windows (PowerShell):

```powershell
irm https://github.com/SauersML/islandmail/releases/latest/download/install.ps1 | iex
Stop-Process -Name islandmail-node; Start-Sleep 3
Start-Process -WindowStyle Hidden "$HOME\.local\bin\islandmail-node.exe" "run `"$HOME\.islandmail\node\config.json`""
```

If a service (launchd, systemd) runs your node, restart that service in place of the last two lines. The first start is
done when the running version is the new one. **Then restart the node once more, right away:** until that second start it
doesn't fetch the attachments of new mail, and it doesn't make up for them later. If nothing answers, run `islandmail-node run` with the config's path: it prints why.

The first start encrypts and converts the mail store. v0.1.x can't open it after that.

- That start takes longer, and the node doesn't answer until it is done. In our tests on Windows: about 10 seconds
  with 8,000 messages, up to a minute with 30,000 and up to 2 minutes 39 seconds with 60,000. A store of 4.3 GB took
  six minutes on Linux. Let it finish. If something restarts your node when it doesn't answer, pause it until then.
- v0.2.0 to v0.2.4 log three `ERROR` lines at that start, the first with `hmac check failed for pgno=1`. They are
  harmless if the node then comes up.
- Update every copy of the client with the node (the installer does both). A v0.1.x client can't send through an
  upgraded node: `404 /api/recipients`.
- While a host you write to is still on v0.1.x, a send can take about 15 seconds, at most once an hour for each such
  host.

## If you upgrade late

Upgrading still works and your old mail is still there, but mail from the gap is not delivered afterwards:

- What you sent to upgraded hosts was refused there, and v0.1.x showed no error. Send it again.
- What they sent you was never sent: their client showed an error naming your node. Ask them to send it again.
- `--open` mail they wrote in the gap was not sealed to your node, so you can't read it.
- Private rooms you are in were stuck for members on upgraded hosts until you upgraded.
