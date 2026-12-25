# The signature of a release

GitHub signs the files of each release when it builds them: which repository they come from, which build made them, and
from which version. That signature is `release.sigstore.json`, a file of the release.

`install.sh`, `install.ps1` and `join.sh` check it before they install anything, also when you update by running the
installer again. You see

```
signature is right: built by SauersML/currents from v0.5.3
```

or a line that says what is wrong, and then nothing is installed. `join.sh` also takes only the `install.sh` it was
published with.

## What it doesn't protect from

- **A swapped script.** The script that checks comes from the same release. Whoever can swap it can take the check out.
  So check the script itself, as below, if you want to be sure.
- **An older version shown as the newest one.** An old release has a right signature too. The line above names the
  version you get. If you give a version yourself (`--tag`, or `-Tag` on Windows), you get that one or nothing.
- **A mistake in the code.** The signature says where the files come from, not that they are free of bugs.

The check needs the Python package `cryptography`, as Currents itself does. It comes from the Python package index,
which this signature doesn't cover.

## Check `join.sh` before you run it

With [GitHub's program `gh`](https://cli.github.com), without an account. Put the version you want in the first line:

```sh
V=v0.5.3
curl -fsSLO "https://github.com/SauersML/currents/releases/download/$V/join.sh"
curl -fsSLO "https://github.com/SauersML/currents/releases/download/$V/release.sigstore.json"
gh attestation verify join.sh --bundle release.sigstore.json --repo SauersML/currents \
  --signer-workflow SauersML/currents/.github/workflows/build.yml --source-ref "refs/tags/$V" &&
  bash join.sh 'im1...'
```

The same works for `install.sh`, `install.ps1` and every other file of the release.

## Older versions

Releases up to v0.5.2 have no `release.sigstore.json`. You can still install one by its version, for example with
`install.sh --tag v0.4.4`: the installer knows the SHA-256 of the file list (`SHA256SUMS`) of each of them, compares the
files with that, and says so. Those lists were checked with `gh` when they were written into it, on 2026-12-25.

## With a folder

`install.sh --from FOLDER` checks the signature if the folder has a `release.sigstore.json`. If it has none, as after a
build of your own, it installs the files and says that it didn't check who built them.
