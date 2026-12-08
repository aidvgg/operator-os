# A self-hosted Rakazo server for your bots

**Stale after:** 2027-03-04 - this page describes a third-party project that ships a release every few days. Re-check every step against the release you run.

This add-on is optional. Nothing else in Operator OS needs it, and a copy that never installs it is unchanged. It is written for a solo operator who is comfortable in a terminal, or for the agent working for one. Everything on this page is run on the server's host, in a checkout of this repository there: every command below is run from the root of that checkout unless the step says otherwise.

## What this is and what it is not

Rakazo is an open-source, self-hosted bots platform: bots with memory, routines, apps and a computer of their own. Its repository is github.com/elie222/rakazo, under the Apache-2.0 licence as that repository stated it. It is pre-1.0 and ships a release every few days. It has a web app and desktop and phone apps, and each can be pointed at a server of your own ("Use a custom server"). rakazo.com is the maker's paid hosted service. It is separate from a server of your own, which bills nothing.

The add-on is two commands and this page.

- `scripts/rakazo-host` runs on the server's host. It changes the server's non-secret settings, starts the stack, creates the first account, takes and checks backups, runs a restore drill, restarts the supervisor after a Docker restart, and makes the bots' computer ready to work in your repo. Run it with no arguments for its usage text.
- `scripts/agent-git` runs inside the bots' computer, linked there as `git`. It applies the same destructive-git check your own agents get before it hands the command to the real git.

It is not an installer. Rakazo's own installer does the install, and you run it. The add-on does not install Docker, does not upgrade Rakazo by itself, does not set up remote access for you, and does not write your bots, their routines or their Vault entries.

## What you need

- A Linux host with Docker that stays on. Ubuntu under WSL2 counts. Hosting on macOS or on native Windows was not tried.
- Room for the images and the stack. On the install these steps come from, the images took about 5.4 GB at v0.16.0 (app 3 GB, computer 2.4 GB), the five services used about 1.25 GB of memory when idle, and one bot computer was capped at 2 GiB of memory by default.
- Python 3.9 or newer and this repository on that host, so you can run `scripts/rakazo-host` there.
- A user on that host who can run `docker` by itself. The add-on never calls sudo.
- For the bots to push: a GitHub account that can make a fine-grained token for your repository.

Rakazo publishes two images: ghcr.io/elie222/rakazo/app (the API, worker, web, supervisor and migrations) and ghcr.io/elie222/rakazo/computer (the bots' computer). The install from published images also runs Postgres 16.

The add-on looks for things in these places, each of which you can change through the environment:

- the stack folder Rakazo's installer writes: `~/rakazo` (`RAKAZO_DIR`)
- the backups folder: `~/backups/rakazo` (`RAKAZO_BACKUPS`)
- where your clone is mounted inside the bots' computer: `/srv/operator-os` (`RAKAZO_REPO_MOUNT`)
- what the computer's container name starts with: `rakazo-bot-team` (`RAKAZO_COMPUTER_NAME`)

The steps below use the default folders. If you set `RAKAZO_DIR`, use that folder wherever a step names `~/rakazo`, and if you set `RAKAZO_BACKUPS`, use that folder wherever a step names `~/backups/rakazo`.

## Install

Do these steps in this order. Each one depends on the one before.

1. Pin a release. Pick a release tag from Rakazo's releases page and read its changelog. Set it in your shell for the steps below, replacing the placeholder with the tag you picked:

        TAG=vX.Y.Z

2. Make the stack folder, readable only by you:

        mkdir -p ~/rakazo
        chmod 700 ~/rakazo

3. Fetch Rakazo's installer, install-images.sh, from Rakazo's repository as it is at that tag (not from the default branch), into the stack folder:

        curl -fsSL -o ~/rakazo/install-images.sh https://raw.githubusercontent.com/elie222/rakazo/$TAG/infra/compose/install-images.sh

    That is where the installer sat at v0.16.0; a later release may move it, and then you find it in Rakazo's repository at your tag. Read it whole before you run it. As read at v0.13.0, it downloads the published-images compose file and an example settings file into its own folder, writes the settings file there with generated secrets (mode 600), pulls the images and starts them. Its one step outside the folder is a restricted-egress firewall script run with sudo, which it skips when `SANDBOX_COMPUTER_EGRESS` is already set before it runs. As read at v0.16.0, when `docker` is missing it installs Docker only if it is being run as root; otherwise it stops and tells you to install Docker first. At that release it also prunes the images it replaced. Your release may differ; that is why you read it.

4. Prepare only. As read at v0.16.0, with `--prepare-only` the installer stops once its files are ready, before the firewall step, the image pull and the start, and says to run it again:

        (cd ~/rakazo && RAKAZO_IMAGE_TAG=$TAG bash install-images.sh --prepare-only)

5. Set the keys before the first start. The settings file holds the generated secrets, so never open it, print it or copy it into a chat. Change it only with `scripts/rakazo-host set`, which changes only the keys it lists, prints key names and never a value, keeps every other line as it was, and refuses a value that holds a line break or any other control character, a quote, a hash mark, a dollar sign or a backslash. A refusal never repeats the value, and a write that fails leaves no copy of the settings behind. A settings file that is a link is changed where the link leads, and the link stays a link. Replace the address with the one your apps will use (see "Reaching it from your devices"); all three address keys take the same address, and `RAKAZO_HOST` takes its host name:

        ADDR=https://rakazo.example.com
        scripts/rakazo-host set RAKAZO_IMAGE_TAG=$TAG RAKAZO_COMPUTER_IMAGE_TAG=$TAG \
            WEB_ORIGIN=$ADDR BETTER_AUTH_URL=$ADDR API_URL=$ADDR RAKAZO_HOST=rakazo.example.com \
            RAKAZO_WEB_BIND=127.0.0.1 SIGNUPS_ENABLED=false CONTENT_ENCRYPTION=on SANDBOX_COMPUTER_EGRESS=auto

    Sign-ups stay off from the first start. As read at v0.16.0, the installer skips its firewall step when `SANDBOX_COMPUTER_EGRESS` is set in your shell or already has a line in the settings file, so the key set here counts. Without it the installer tries to install host firewall rules, which needs root. See "Limits" for what skipping it leaves open.

6. Run the installer:

        (cd ~/rakazo && RAKAZO_IMAGE_TAG=$TAG bash install-images.sh)

7. Create the first account at a terminal with `scripts/rakazo-host owner`, as the next section says.

From then on, a changed key reaches the containers on the next `scripts/rakazo-host up`, which recreates only the services whose settings changed. `up` starts the stack and waits until it is healthy, for at most ten minutes:

    scripts/rakazo-host up

Keep a copy of the settings file somewhere safe, by hand. It is the hidden settings file in the stack folder; `ls -a ~/rakazo` shows it. The `ENCRYPTION_KEY` in it has no copy anywhere else: losing the file strands stored credentials and encrypted content, and the backups do not hold it.

## First account

For an installation without email, Rakazo's accounts guide uses its bootstrap command with sign-ups off, which makes one verified account and its space. `owner` runs that command for you:

    scripts/rakazo-host owner

Run it at a terminal; it refuses otherwise. It asks for the email first, and when the terminal cannot hide what you type it then refuses before any password prompt. Over ssh, use `ssh -t`. It asks for the email, then the password twice through hidden prompts, and refuses a password under 16 characters or two entries that differ. The password reaches Rakazo through the environment, never as an argument, and is written to no file.

Sign in with that account in the web app. On the first visit Rakazo's onboarding creates a first bot when none exists. As read at v0.13.0, Rakazo allows 10 sign-ins per 15 minutes, and a sign-up on a closed server is refused with `REGISTRATION_CLOSED`.

## Reaching it from your devices

The web listens on 127.0.0.1 port 5173 and the API on 127.0.0.1 port 3100. The web passes `/api` and `/rpc` through to the API, so only the web port is ever served to a device. Putting that port in front of your devices is yours to set up.

The phone app ends every request after 8 seconds and then says it could not reach the server (read in the app's source at v0.13.0). It takes a bot's reply and every live change through one long `text/event-stream` request. So before you rely on a route, time it from outside several times, the first try cold, against that 8 second limit. A page that answers once proves nothing.

On the install these steps come from:

- An address kept inside a private network (Tailscale Serve) worked.
- The same address made public through Tailscale Funnel took 3 to 15 seconds a request and was unusable for the app.
- A named Cloudflare tunnel on a domain whose DNS zone is on Cloudflare answered in 0.3 to 0.4 seconds. With a Cloudflare tunnel, Cloudflare ends the TLS connection at its edge, so traffic passes through Cloudflare in the clear on its way into the tunnel.

Cloudflare's free quick tunnels are ruled out for the app: Cloudflare's own page says they do not support Server-Sent Events, carry no uptime guarantee and get a new host name each time.

To move to a new address, set `WEB_ORIGIN`, `BETTER_AUTH_URL`, `API_URL` and `RAKAZO_HOST` again with `scripts/rakazo-host set`, then run `scripts/rakazo-host up`.

## Backup

    scripts/rakazo-host backup

A backup is two files: the database dump (`pg_dump` custom format, run inside the Postgres container) and an archive of the app volume, which holds the bots' computer homes. The command checks that the app volume exists before it archives it; a missing volume is a failure, not an empty archive. Each run writes both files into a hidden partial folder of its own, checks the dump with the database's own restore tool and the archive by listing it and reading it to the end, and only then puts the folder in place under today's date in the backups folder. The dated folder is mode 700 and both files 600, and the backups folder is made 700 when the command creates it. A run that succeeds prints one line: where the backup is, the number of dump entries (the line count of the dump's own listing), and how many dated folders it kept.

What a failure leaves: a failure before the new backup is complete adds or changes no dated folder and leaves no partial folder. An earlier backup of the same day is swapped out only once the new one is in place, so a second backup on the same day replaces the first only when it has passed its checks. After that the command keeps the 14 newest dated folders (`--keep N` changes that). Today's backup is never the one pruned, and a folder whose name is not a date, or a link, is never removed. During a same-day swap the earlier backup waits in a hidden folder whose name ends `.earlier`, and a failure or a stop in the middle of the swap puts it back under its date. If putting it back fails too, nothing removes either backup: the earlier one stays in the `.earlier` folder, and the new, checked one stays in a folder named `new` inside the run's own hidden folder, whose name holds the date and `.partial-`. Move the one you want back to the date's name by hand. Hidden folders like these beside a dated folder that is there and whole are leftovers of a run stopped at its last instant; `ls -A ~/backups/rakazo` shows them, and they can be removed. A failure while pruning leaves the new backup where it is, removes nothing further, says both, and exits non-zero.

Run one `rakazo-host` command at a time. The commands do not lock against each other, so two runs at once are not supported. The scheduled guard runs every five minutes, so it will run beside the nightly backup; that pair is fine, because the guard reads two socket ids and at most restarts the supervisor, which the backup does not use.

Rakazo's own backup and restore scripts drive its source-checkout compose file and install as root, so they do not fit the published-images install. That is why the add-on has its own.

The backups sit on the host's own disk, unencrypted, and without the encryption key (see "Install"). An off-site copy is yours to arrange.

To run it nightly, take the cron lines from the usage text: run `scripts/rakazo-host` with no arguments and paste the block it prints, with your checkout's path in place of the placeholder. The block quotes that path, so a path with a space works. The block holds three lines: the backup nightly, the guard every five minutes (see "Docker restarts"), and the stack at boot, all logging under your user's state folder for Operator OS. Run the block once: it appends to your crontab, and a second run adds the lines again. A systemd timer running the same command is the alternative.

## Restore drill

The drill restores a backup into a scratch stack beside the live one, tells you what came back, and then removes the scratch stack:

    scripts/rakazo-host drill ~/backups/rakazo/YYYY-MM-DD

Replace the date with a folder that `backup` wrote. The scratch project is `rakazo-drill`, with its web on port 15173 and its API on 13100, beside the live stack. The drill starts the scratch database, creates the application role as Rakazo's backup guide says for a new stack, restores the dump in one transaction, extracts the volume archive, runs the migrations, and starts only the API and the web. It never starts the supervisor or the worker, so no restored routine runs and your live bot computers are not touched. The scratch stack's own calls never pull an image; they use the ones the install pulled. The small helper image the backup also uses is Docker's to fetch if it is not there yet. It prints the user, bot and message counts and the web status. Then, whether it succeeded or failed, it removes the scratch stack, its networks and every scratch volume. Once the drill's steps have ended, whether they passed, failed or were stopped, a stop by SIGTERM or SIGHUP (a dropped ssh session sends SIGHUP) no longer interrupts the run, so that removal runs to its end. Ctrl-C still stops it, on purpose, so a hung cleanup can be ended from the keyboard. To remove what such an interrupt leaves, run the same two calls the drill makes:

    (cd ~/rakazo && docker compose -p rakazo-drill --env-file .env -f docker-compose.images.yml down -v --remove-orphans)
    docker volume rm -f rakazo-drill_appdata

The first line names the settings file, so an agent cannot run it for you; it is yours.

Run one after every upgrade, and again once the account and the bots exist, so the counts are not zero.

To restore over the live stack instead, follow the restoring section of Rakazo's backup guide (self-host-backups.md in the docs folder of Rakazo's repository), its plaintext form, with project `rakazo` and volume `rakazo_appdata`, after a fresh backup, with the worker stopped.

## Upgrade

Upgrade on purpose only. Rakazo's updater profile stays off.

There is a reason to keep up: the phone app tracks the newest release, so a server left several releases behind stops answering calls the app makes.

The order that worked:

1. Pick the new release and read its changelog and Rakazo's upgrading guide (self-host-upgrading.md in the docs folder of Rakazo's repository) at that release. Set its tag once, for every step below, replacing the placeholder:

        TAG=vX.Y.Z

2. Take a backup and run a drill of it. Then copy that dated folder to a folder whose name is not a date, before anything else happens:

        scripts/rakazo-host backup
        scripts/rakazo-host drill ~/backups/rakazo/$(date +%F)
        cp -a ~/backups/rakazo/$(date +%F) ~/backups/rakazo/before-$TAG

    A later backup on the same day replaces the dated folder, a fresh backup before a live restore included, and pruning never touches a folder whose name is not a date. So `before-` and the new tag keeps the backup taken before the upgrade until you remove it.

3. Copy the old installer and the old compose file aside, with the old tag as a suffix, so the new installer does not overwrite them. Replace the placeholder with the tag you run now. `cp -n` leaves copies that already exist as they are, so running this step again after an interruption keeps the first copies:

        OLD=vA.B.C
        (cd ~/rakazo && cp -n install-images.sh install-images.sh.$OLD && cp -n docker-compose.images.yml docker-compose.images.yml.$OLD)

    Then fetch the new release's installer into the stack folder, the same way as at install, and read what changed in it:

        curl -fsSL -o ~/rakazo/install-images.sh https://raw.githubusercontent.com/elie222/rakazo/$TAG/infra/compose/install-images.sh

4. If the link is slow, pull the images beforehand.
5. Set both image tags, then run the installer, which keeps the settings file:

        scripts/rakazo-host set RAKAZO_IMAGE_TAG=$TAG RAKAZO_COMPUTER_IMAGE_TAG=$TAG
        (cd ~/rakazo && RAKAZO_IMAGE_TAG=$TAG bash install-images.sh)

6. Run a drill on the new release.
7. Note the new release and its image digests in your own ops notes.

The worker has a 50-minute stop grace so running jobs finish. The bots' computer starts on the new image at its next use; run `scripts/rakazo-host computer` once it is awake.

The way back: set both image tags back to the old tag with `scripts/rakazo-host set`, then run the old installer you copied aside in step 3. Migrations only go forward, so going back past a migration needs the backup taken before the upgrade, the `before-` folder from step 2. As read at v0.16.0, the installer prunes the images it replaced, so going back pulls the old images again. Keep the old compose file and the old installer until the new release has run for a while.

## Docker restarts

Every long-running container has `restart: unless-stopped`, so with Docker enabled at boot the stack comes back by itself. The start-at-boot cron line also brings back a stack someone stopped by hand.

One fault does not heal by itself. With Docker's `live-restore` on, a Docker restart (an unattended package upgrade, for example) leaves running containers up. A container that bind-mounts the Docker socket keeps the old socket file, which no longer answers. The supervisor is the one Rakazo container that binds the socket. With a dead socket it logs a refused connection on every check, and each time a bot needs its computer the run fails with `computer.provision_failed`. Restarting the supervisor fixes it, and the bots' computer keeps running through that restart. Nothing brings the supervisor back by itself; that is what the guard is for.

    scripts/rakazo-host guard

The guard compares the socket the supervisor holds with the host's. In three cases it does nothing and prints nothing: the supervisor is not running, either socket cannot be read, or the two match. When they differ it restarts the supervisor and prints one line naming both. It restarts at most once an hour, counted from the attempt, so a restart that failed is not tried again for an hour; within that hour it prints one line on every run saying the socket still differs and a restart was already tried, and leaves the supervisor alone. It reads the host's socket at /var/run/docker.sock, or at the path in `DOCKER_HOST` when that is a unix address; if your Docker socket is somewhere else, set `DOCKER_HOST` in the cron line. Its docker calls give up after 60 seconds. A missing `docker`, a Docker daemon that does not answer, or a docker call that gives no answer within 60 seconds is one line and a non-zero exit, not silence. Schedule it every five minutes with the cron block from the usage text (see "Backup").

## Giving the bots your repo

The bots get their own fresh clone of your repository, beside your working checkout and never shared with it, with its hooks wired. Replace the address with your repository's:

    git clone -c core.hooksPath=.githooks https://github.com/you/your-operator-os.git ~/operator-os-bots

How a bot may write to your repository is this repository's rule for [remote agent hosts](../knowledge/ops/remote-agent-hosts.md), which the add-on does not change.

A fresh clone holds none of your local-only files (the local key file, the payment details, `personal/`), because none of them is tracked. Look at what is in it before you mount it.

The host user that owns the clone needs the same user id as the computer's user, 1000 on the install these steps come from, so files are writable from both sides.

The mount is one key, `SANDBOX_COMPUTER_MOUNTS`: comma-separated `source:target[:ro|rw]`, with targets only under `/mnt`, `/media` or `/srv`. Mount the clone where the add-on expects it, `/srv/operator-os` unless you set `RAKAZO_REPO_MOUNT`:

    scripts/rakazo-host set SANDBOX_COMPUTER_MOUNTS=$HOME/operator-os-bots:/srv/operator-os:rw
    scripts/rakazo-host up

The mount is deployment-wide: every bot in every Space on the server sees every mount. A computer takes its mounts when it is made, so an existing computer needs a rebuild from the app (Recover) to see a new one.

Then make the computer ready. Open any bot's computer in the Rakazo app so it is running, and run:

    scripts/rakazo-host computer

It finds the one running computer, and as the computer's own user it checks and sets only what differs:

- a link from the computer's home to the mounts root. Rakazo's file tools, and a command's working directory, resolve every absolute path inside the bot's home, so this link is what lets a bot's file tools reach the clone;
- a link named `git` in the home's `.local/bin` folder that points at `scripts/agent-git` in the mounted clone;
- a marked block in the profile that puts the add-on's Python and then the home's `.local/bin` first on the path. Only the exact block the step wrote is ever taken out of the profile; every other line stays;
- a GitHub credential helper;
- the git setting that names that helper;
- a Python environment in the home with the two packages this repository's scripts import beyond the standard library.

Why the `git` link takes effect, as read in Rakazo's source at v0.13.0: a bot's command runs in a login shell, and so do a command watch and the terminal. In each, the system profile resets the path and the computer image's own profile script then puts the home's `.local/bin` first, so the link named `git` there is found before the real git even without the add-on's profile block, which adds the Python environment ahead of it. The run in "What has been run" saw the same in the v0.16.0 image: in a login shell, `git` was the link.

It prints one line for each of these six items, `already right` or `set`, and changes nothing on a second run. A link counts as right only when it resolves inside the computer, so a missing mount is refused by name. When something that is not a link already sits where one of its links belongs, it leaves that alone and refuses instead. A sleeping computer is left alone with one line saying how to wake it, and more than one running computer is refused. These items live in the computer's home, which survives Reset, Recover and Update. Deleting the computer or the bot removes them; run the step again and it puts them back.

Pushing: make a fine-grained GitHub token for this one repository, with Contents read and write, and store it in Rakazo's Vault as a command variable named `GH_TOKEN`. Rakazo exports it into a bot's shell commands and nowhere else, so the terminal and `docker exec` hold no token. The credential helper answers git from that variable and stores nothing.

The bots pull their clone themselves at the start of a run. The host does not pull it.

Rakazo's file tool writes every file with mode 600. Git ignores that on a plain file, but reads a script's 755 turned 600 as a change, so a bot edits a script through the shell. If `scripts/agent-git` in the bots' clone loses its execute bit this way, the shell passes over the `git` link and runs the real git, unguarded. `computer` counts a link as right only when what it leads to can be run or entered, so it refuses by name at the `git` link when it finds that. Put it right with `chmod 755 scripts/agent-git` in the clone, then run `scripts/rakazo-host computer` again.

A bot computer's memory limit is `RAKAZO_COMPUTER_MEMORY`. A changed limit reaches an existing computer only when it is rebuilt.

## Limits

Say these to yourself before you trust the add-on with more than it does.

- Rakazo has no hook on a tool call, so nothing checks a bot's command before it runs. The `git` wrapper is a floor against mistakes and plain instructions, not a fence: a bot can call the real git by its full path, change its own profile, or edit the wrapper, the hooks or the git settings in its read-write clone.
- The wrapper gives this repository's destructive-git check's verdict on the command as the wrapper renders its arguments, judged against the folder the bot is working in. A command typed with other quoting can be judged differently by the hook, because the check reads text, not arguments. The check judges in two steps: the earlier text checks first, which read words, not meaning, so they also refuse an ordinary command that merely names a destructive form, such as a commit message or a file path holding such a word (reword the command and run it again); then a command parser, which reads the command as a shell would and refuses the same destructive command written another way. The parser does not resolve aliases defined outside the command, paths held in variables, or an apply whose inputs it cannot trace, and the check does not see git configuration a bot sets through environment variables. How the check decides: [`guard.md`](guard.md). It is still a floor, not a fence.
- The stop that holds against a forced push to your main branch is a branch rule on GitHub, which is yours to set.
- The mount is seen by every bot in every Space on the server.
- A bot computer's network is open unless the host firewall rules are installed, which needs root (the installer's restricted-egress script). Without them a bot's computer can reach the host, the local network and VPN peers.
- The encryption key is in no backup.
- `set` takes the settings file as one setting per line, as the installer writes it. A value quoted across several lines is not supported.
- The host never runs a script from the bots' clone and never runs git inside it. Its git settings and hooks are the bots' to write, and git executes what they name. Run `scripts/rakazo-host` from your own checkout, and look at the bots' clone only as plain files.

## Removal

These steps were not run: the install these steps come from was never removed. They are plain Docker and Docker Compose use, and the add-on has no command for them.

1. Remove the three cron lines with `crontab -e`.
2. Stop the stack, keeping its data. This is Compose's `down` in the form `scripts/rakazo-host` builds its own calls, run from the stack folder:

        (cd ~/rakazo && docker compose -p rakazo --env-file .env -f docker-compose.images.yml down)

    An agent cannot run this line for you, because this repository's guard refuses a command that names an env file, so this step is yours.

3. Stop and remove the bot computer containers. A bot's computer is made by the supervisor and is not part of the compose project, so stopping the stack does not remove it. The listing's filter matches anywhere in a name, so it can show another workload's containers too. The add-on's are only those whose names begin `rakazo-bot-team-`; remove those by name and nothing else the listing shows:

        docker ps -a --filter name=rakazo-bot-team
        docker rm -f NAME

4. When you are sure, remove the project's four volumes, which hold the data, then the stack folder, the backups and the bots' clone, and revoke the GitHub token. The volume listing's filter also matches anywhere in a name; the project's volumes are exactly `rakazo_pgdata`, `rakazo_webassets`, `rakazo_ingress` and `rakazo_appdata`. Remove those and nothing else the listing shows:

        docker volume ls --filter name=rakazo_
        docker volume rm rakazo_pgdata rakazo_webassets rakazo_ingress rakazo_appdata

## What has been run

The steps on this page come from an install that ran Rakazo v0.13.0 and then v0.16.0. Note your own release and its image digests in your own ops notes; this page pins neither.

The scripts as they are in this copy were run once, end to end, against a live v0.16.0 server, with a scratch backups folder. The run read the live stack and changed nothing in it:

- With no arguments, `scripts/rakazo-host` exited 1. `set` with no pairs printed the usage text and exited 1.
- `backup` exited 0 with its one line. The backups folder and the dated folder were mode 700, both files 600, and no partial folder was left. The archive passed gzip's own integrity test.
- A second `backup` the same day, with `--keep 1` and a folder named for a later date present, exited 0. Today's folder stayed and held the newer dump, and the later-dated folder was the one pruned.
- `drill` of today's backup printed the counts line and the scratch web at HTTP 200, and exited 0. Afterwards no container, volume or network of the scratch project was left.
- A second `drill` of the same backup was sent SIGTERM while it was removing its scratch stack, with scratch containers still running. The removal ran to its end, the drill exited 0 with its two result lines, and no container, volume or network of the scratch project was left.
- `drill` of an empty folder was refused in one line with exit 1.
- After the drill the live stack's services were up as before.
- `guard` on the healthy stack printed nothing and exited 0. The two sockets matched and the supervisor was not restarted.
- `computer` with its default name, checked first that no bot computer was running, printed its asleep line and exited 0.

Then `computer` was run against a throwaway container made by hand from the v0.16.0 computer image, on the image's own command, with a scratch repository mounted at `/srv/operator-os` and a profile holding two lines of the user's own:

- Pointed at a mount place that does not exist, `computer` was refused by name at the `git` link, with exit 1.
- With the real mount it set the remaining items, and a second run printed six lines ending `already right`.
- With `scripts/agent-git` in the mounted repository set to mode 600, a login shell found the real git (`/usr/bin/git`) and not the link, and `computer` was refused by name at the `git` link with exit 1. With mode 755 back, a run printed six lines ending `already right`.
- The profile afterwards held the user's two lines, then the one marked block.
- In a login shell in the mounted repository, `git` was the link to `scripts/agent-git`. `git status` and `git log` passed.
- A forced push, a hard reset, sweep staging, a no-verify commit and a worktree restore with `--staged` hidden inside an argument were each refused with the check's own reason and exit 1.
- A commit with the message `Notes; switch -C docs` passed the check and was committed. The check did not refuse this one, though it does refuse some messages, as "Limits" says.
- `python3` was the add-on's environment, with both packages importable.
- `git credential fill` for github.com, with a made-up `GH_TOKEN`, got that value back from the helper. The helper called with two arguments printed nothing.
- Afterwards the throwaway container and the scratch folder were removed, the host held no dangling volume, and the live services were up as before.

Not run from this copy: the install steps; `set` beyond its usage, `up` and `owner` against a live server, which were exercised by the fixture (`scripts/test-rakazo-host`) only; `guard` with a socket that really differs; a `drill` stopped during one of its steps, and a stop by SIGHUP; `computer` against a computer the supervisor made; a bot's own push with a token from the Vault; the removal steps. A fresh install from this copy has not been run end to end.
