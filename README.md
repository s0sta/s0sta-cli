# s0sta — study pages in your terminal, offline

`s0sta` puts the study pages of [s0sta.com](https://s0sta.com) into **one file** that runs in a server terminal with
**no internet**: summaries of courses and books, how-to guides, install guides, command pages, labs and notes.
The search works exactly like the search on the website (same rules, same results).

```
$ s0sta search nginx rate limit
  1 [cmd] nginx
     A fast web server, reverse proxy, load balancer and TLS terminator — the…
  2 [lab] Put Nginx in front of an app: reverse proxy, TLS, security headers an…
     Almost every service you run sits behind a reverse proxy. Run a small app…
  3 [service-usage] Serve web traffic safely (web, proxy and TLS) › nginx — the…
     nginx serves static files and passes requests to apps (PHP-FPM, Python,…
  4 [note] 9 nginx settings worth knowing
     nginx works out of the box. These nine settings are what make it work…
  5 [how-to] How to rate-limit requests in Nginx › The quick answer
… 19 more. Use --limit 24 to see more.
Open which number? (Enter = done) 5
```

## Install

Needs **Python 3.8 or newer** (Ubuntu, Debian, RHEL 9 and RHEL 10 have it). Nothing else.

**Server with internet**

```sh
curl -fsSL https://s0sta.com/cli/install.sh | sudo sh
```

If curl says `TLS connect error` (some networks drop the big TLS hello of OpenSSL 3.5 and newer), add `--curves X25519`:

```sh
curl --curves X25519 -fsSL https://s0sta.com/cli/install.sh | sudo sh
```

The install script and `s0sta update` try again this way by themselves.

**Server without internet** — download the file on a computer with internet, then copy it:

```sh
curl -fsSL https://s0sta.com/cli/s0sta -o s0sta
scp s0sta admin@server:/tmp/
ssh admin@server 'sudo install -m 755 /tmp/s0sta /usr/local/bin/s0sta'
```

Check the download: `https://s0sta.com/cli/version.json` shows the version and the SHA-256.

## Use

| Command | What it shows |
|---|---|
| `s0sta search WORDS` | search everything, then open a result by its number |
| `s0sta howto [NAME\|NUMBER]` | how-to guides (list, or one guide) |
| `s0sta install [NAME]` | install guides |
| `s0sta cmd [NAME\|CATEGORY]` | command pages: options and examples |
| `s0sta lab [ID] [--no-solution]` | labs |
| `s0sta book [ID [CHAPTER]]` | summaries of courses and books |
| `s0sta note [NUMBER\|WORDS]` | notes |
| `s0sta info` | version and counts |
| `s0sta update` | get the newest version (needs internet) |
| `s0sta` | a menu |

Options: `--no-color`, `--no-pager`, `--limit N`. Long pages open in `less`.

### Search rules (the same as on the website)

| Write | Meaning |
|---|---|
| `nginx limit` | all words |
| `"rate limit"` | the exact phrase |
| `!podman` | not this word |
| `ss OR netstat` | one of them |
| `#systemctl` | in code examples |
| `@nmcli` | pages about this tool |
| `--permanent`, `-rf` | this option |
| `in:cmd` `in:lessons` `in:labs` `in:notes` | only this kind |
| `book:howto` `book:rhcsa` `cat:network` `level:rhcsa` `ch:12` | filters |

## How it works

`s0sta.com/cli/s0sta` is a Python zip app: this program (`s0sta.py`) plus the public study content of the live site.
The website builds the file again when its content changes, so a download is always up to date.
`s0sta update` checks `version.json`, downloads the new file, checks the SHA-256 and replaces itself.

This repository holds the program code ([MIT licence](LICENSE)). The study content inside the downloaded file belongs to s0sta.com and is not covered by this licence.

Made by Hosam Hani — [s0sta.com](https://s0sta.com) · [LinkedIn](https://www.linkedin.com/in/hosam-hani-abdelati/)
