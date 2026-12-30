import os
import shutil
import subprocess
import tempfile
import unittest

from rohit_common.app_version import fetch_tags, read_version


def git(folder, *args):
	identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
	subprocess.run(["git", *identity, *args], cwd=folder, check=True, stdout=subprocess.DEVNULL)


def commit(folder):
	git(folder, "commit", "--quiet", "--allow-empty", "--no-verify", "-m", "test")


class TestAppVersion(unittest.TestCase):
	def setUp(self):
		self.root = tempfile.mkdtemp()
		self.addCleanup(shutil.rmtree, self.root)
		self.repo = os.path.join(self.root, "repo")
		os.mkdir(self.repo)
		git(self.repo, "init", "--quiet")
		commit(self.repo)

	def test_reads_latest_tag(self):
		git(self.repo, "tag", "v13.0.0")
		commit(self.repo)
		git(self.repo, "tag", "v13.1.0")
		commit(self.repo)
		self.assertEqual(read_version("13.0.0", self.repo), "13.1.0")

	def test_default_without_tag(self):
		self.assertEqual(read_version("13.0.0", self.repo), "13.0.0")

	def test_default_for_a_tag_that_is_not_a_version(self):
		git(self.repo, "tag", "v13-old")
		self.assertEqual(read_version("13.0.0", self.repo), "13.0.0")

	def test_default_outside_a_git_repo(self):
		self.assertEqual(read_version("13.0.0", self.root), "13.0.0")

	def test_fetch_tags_gets_a_new_tag(self):
		clone = os.path.join(self.root, "clone")
		git(self.root, "clone", "--quiet", "--origin", "upstream", self.repo, clone)
		git(self.repo, "tag", "v13.2.0")
		fetch_tags(clone)
		self.assertEqual(read_version("13.0.0", clone), "13.2.0")

	def test_fetch_tags_does_not_raise_when_the_remote_is_missing(self):
		git(self.repo, "remote", "add", "upstream", os.path.join(self.root, "missing"))
		fetch_tags(self.repo)

	def test_fetch_tags_does_not_raise_without_a_remote(self):
		fetch_tags(self.repo)
