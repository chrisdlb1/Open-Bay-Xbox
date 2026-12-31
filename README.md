# Open Bay for Xbox 360

Homebrew of our own, in the Aurora Homebrew Store's format.

- **In the Dashboard:** the store tab, Open Bay.
- **In Aurora:** open the Homebrew Store script, choose "enter URL" and type
  `https://chrisdlb1.github.io/ob360.ini`

This repo holds the lists and their pictures. Each download comes from that app's own releases, except the
packages in `packages/`, which Aurora downloads straight from here (its HTTP does not follow the redirect a
release link makes). PowerFox's package is too big to commit, so it stays on its release.

`apps/` describes each app; `python tools/publish.py` writes the lists from it. The `.ini` files at the top are written
by the script.
