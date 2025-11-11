"""
Git Manager Service
Manages git operations for the monorepo
"""
import subprocess
import os
import json
from datetime import datetime


class GitManager:
    """Manages git operations for repository updates"""

    def __init__(self):
        # Define repo paths - separate git repositories
        self.repos = {
            'frontend': '/home/luva/luvadryer/frontend',
            'backend': '/home/luva/luvadryer/backend'
        }

    def _run_git_command(self, repo_type, command):
        """Execute a git command in the specified repo directory"""
        repo_path = self.repos.get(repo_type)
        if not repo_path or not os.path.exists(repo_path):
            return {
                "success": False,
                "message": f"Repository path not found: {repo_path}"
            }

        try:
            result = subprocess.run(
                command,
                cwd=repo_path,
                shell=True,
                capture_output=True,
                text=True,
                timeout=30
            )

            return {
                "success": result.returncode == 0,
                "stdout": result.stdout.strip(),
                "stderr": result.stderr.strip(),
                "returncode": result.returncode
            }
        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "message": "Git command timed out"
            }
        except Exception as e:
            return {
                "success": False,
                "message": str(e)
            }

    def get_current_commit(self, repo_type):
        """Get the current commit SHA for a repo"""
        result = self._run_git_command(repo_type, "git rev-parse HEAD")

        if result["success"]:
            full_sha = result["stdout"]
            short_sha = full_sha[:7] if len(full_sha) >= 7 else full_sha

            # Get commit details
            details_cmd = 'git log -1 --pretty=format:"%s|%an|%ai"'
            details = self._run_git_command(repo_type, details_cmd)

            if details["success"]:
                parts = details["stdout"].split('|')
                return {
                    "success": True,
                    "sha": short_sha,
                    "fullSha": full_sha,
                    "message": parts[0] if len(parts) > 0 else "",
                    "author": parts[1] if len(parts) > 1 else "",
                    "date": parts[2] if len(parts) > 2 else ""
                }

        return {
            "success": False,
            "message": result.get("message", result.get("stderr", "Failed to get current commit")),
            "sha": "unknown",
            "fullSha": "unknown"
        }

    def fetch_updates(self, repo_type):
        """Fetch latest changes from remote without merging"""
        # Fetch from remote
        result = self._run_git_command(repo_type, "git fetch origin")

        if not result["success"]:
            return {
                "success": False,
                "message": f"Failed to fetch updates: {result.get('stderr', 'Unknown error')}"
            }

        return {
            "success": True,
            "message": "Updates fetched successfully"
        }

    def get_latest_remote_commit(self, repo_type, branch='main'):
        """Get the latest commit SHA from remote branch"""
        result = self._run_git_command(repo_type, f"git rev-parse origin/{branch}")

        if result["success"]:
            full_sha = result["stdout"]
            short_sha = full_sha[:7] if len(full_sha) >= 7 else full_sha

            # Get commit details
            details_cmd = f'git log origin/{branch} -1 --pretty=format:"%s|%an|%ai"'
            details = self._run_git_command(repo_type, details_cmd)

            if details["success"]:
                parts = details["stdout"].split('|')
                return {
                    "success": True,
                    "sha": short_sha,
                    "fullSha": full_sha,
                    "message": parts[0] if len(parts) > 0 else "",
                    "author": parts[1] if len(parts) > 1 else "",
                    "date": parts[2] if len(parts) > 2 else ""
                }

        return {
            "success": False,
            "message": result.get("message", result.get("stderr", "Failed to get remote commit")),
            "sha": "unknown",
            "fullSha": "unknown"
        }

    def check_for_updates(self, repo_type, branch='main'):
        """Check if updates are available"""
        # First fetch to get latest remote info
        fetch_result = self.fetch_updates(repo_type)
        if not fetch_result["success"]:
            # Even if fetch fails, still return current version
            current = self.get_current_commit(repo_type)
            return {
                "success": True,
                "current": current,
                "latest": {"sha": "unknown", "fullSha": "unknown", "message": "Failed to fetch"},
                "hasUpdate": False
            }

        # Get current and latest commits
        current = self.get_current_commit(repo_type)
        latest = self.get_latest_remote_commit(repo_type, branch)

        if not current["success"]:
            current = {"sha": "unknown", "fullSha": "unknown", "message": ""}
        if not latest["success"]:
            latest = {"sha": "unknown", "fullSha": "unknown", "message": ""}

        has_update = current.get("fullSha") != latest.get("fullSha") and latest.get("fullSha") != "unknown"

        return {
            "success": True,
            "current": current,
            "latest": latest,
            "hasUpdate": has_update
        }

    def get_commit_history(self, repo_type, branch='main', limit=20):
        """Get commit history from remote branch"""
        # Format: SHA|short_SHA|message|author|date
        cmd = f'git log origin/{branch} -n {limit} --pretty=format:"%H|%h|%s|%an|%ai"'
        result = self._run_git_command(repo_type, cmd)

        if not result["success"]:
            return {
                "success": False,
                "message": result.get("stderr", "Failed to get commit history"),
                "commits": []
            }

        commits = []
        for line in result["stdout"].split('\n'):
            if line.strip():
                parts = line.split('|')
                if len(parts) >= 5:
                    commits.append({
                        "fullSha": parts[0],
                        "sha": parts[1],
                        "message": parts[2],
                        "author": parts[3],
                        "date": parts[4]
                    })

        return {
            "success": True,
            "commits": commits
        }

    def pull_updates(self, repo_type, branch='main', force=True):
        """Pull and apply updates from remote (force pull by default)"""
        # Fetch latest changes first
        fetch_result = self._run_git_command(repo_type, "git fetch origin")
        if not fetch_result["success"]:
            return {
                "success": False,
                "message": f"Failed to fetch updates: {fetch_result.get('stderr', 'Unknown error')}"
            }

        if force:
            # Force pull: discard local changes and reset to remote
            result = self._run_git_command(repo_type, f"git reset --hard origin/{branch}")
        else:
            # Check if there are local changes
            status_result = self._run_git_command(repo_type, "git status --porcelain")
            if status_result["success"] and status_result["stdout"]:
                return {
                    "success": False,
                    "message": "Repository has local changes. Cannot pull updates."
                }

            # Pull updates
            result = self._run_git_command(repo_type, f"git pull origin {branch}")

        if result["success"]:
            # Get the new current commit
            current = self.get_current_commit(repo_type)
            return {
                "success": True,
                "message": "Updates applied successfully",
                "newVersion": current.get("sha", "unknown")
            }

        return {
            "success": False,
            "message": f"Failed to pull updates: {result.get('stderr', 'Unknown error')}"
        }

    def checkout_commit(self, repo_type, commit_sha):
        """Checkout a specific commit (for version rollback)"""
        # Check if there are local changes
        status_result = self._run_git_command(repo_type, "git status --porcelain")
        if status_result["success"] and status_result["stdout"]:
            return {
                "success": False,
                "message": "Repository has local changes. Cannot checkout."
            }

        # Checkout the commit
        result = self._run_git_command(repo_type, f"git checkout {commit_sha}")

        if result["success"]:
            return {
                "success": True,
                "message": f"Checked out commit {commit_sha}"
            }

        return {
            "success": False,
            "message": f"Failed to checkout commit: {result.get('stderr', 'Unknown error')}"
        }

    def get_repo_status(self, repo_type):
        """Get the current status of the repository"""
        status_result = self._run_git_command(repo_type, "git status --porcelain")
        branch_result = self._run_git_command(repo_type, "git branch --show-current")

        return {
            "success": True,
            "hasChanges": bool(status_result["success"] and status_result["stdout"]),
            "branch": branch_result["stdout"] if branch_result["success"] else "unknown",
            "changes": status_result["stdout"] if status_result["success"] else ""
        }
