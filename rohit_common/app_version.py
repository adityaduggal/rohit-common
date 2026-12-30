"""The app version comes from the latest release tag (rohit-common#76).

rohit_common/__init__.py imports this module before Frappe is ready, so it uses
the standard library only.
"""

import os
import re
import subprocess

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASE_TAG = re.compile(r"^v(\d+\.\d+\.\d+)$")


def read_version(default, root=APP_ROOT):
	# Without this check, git would read the tags of a repo above the app folder
	if not os.path.exists(os.path.join(root, ".git")):
		return default
	try:
		tag = _git(root, ["describe", "--tags", "--abbrev=0", "--match", "v[0-9]*"], timeout=5)
	except (OSError, subprocess.SubprocessError):
		return default
	match = RELEASE_TAG.match(tag)
	return match.group(1) if match else default


def fetch_tags(root=APP_ROOT):
	"""`bench update` pulls the branch only, so the new release tag needs its own fetch."""
	try:
		remotes = _git(root, ["remote"]).split()
		if not remotes:
			return
		remote = "upstream" if "upstream" in remotes else remotes[0]
		_git(root, ["fetch", "--tags", "--quiet", remote])
	except (OSError, subprocess.SubprocessError) as error:
		# The version is for information, so it must never fail a migrate
		print(f"rohit_common: could not fetch the release tags: {error}")


def _git(root, args, timeout=30):
	# No prompt: a migrate must not wait for a password or a passphrase
	env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
	env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
	result = subprocess.run(
		["git", *args],
		cwd=root,
		env=env,
		check=True,
		stdout=subprocess.PIPE,
		stderr=subprocess.DEVNULL,
		text=True,
		timeout=timeout,
	)
	return result.stdout.strip()
