"""Remove local Python environments from unpushed commits without deleting files.

Preview: python deploy/repair_large_file_push.py
Repair and push: python deploy/repair_large_file_push.py --apply --push
"""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import tempfile

ENVIRONMENTS = ('.demo-venv', '312venv')
REPAIR_FILES = ('.gitignore', 'deploy/commit_refinements.ps1',
                'deploy/repair_large_file_push.py', 'docs/CRM_Refinements_Release.md')


def git(repo, *args, data=None, env=None):
    result = subprocess.run(['git', *args], cwd=repo, input=data, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace').strip() or 'Git command failed')
    return result.stdout


def environment_path(path):
    return any(path == name or path.startswith(name + '/') for name in ENVIRONMENTS)


def check_large_objects(repo, base, head):
    rows = git(repo, 'rev-list', '--objects', f'{base}..{head}').splitlines()
    if not rows:
        return
    names = dict(row.split(b' ', 1) for row in rows if b' ' in row)
    info = git(repo, 'cat-file', '--batch-check=%(objectname) %(objecttype) %(objectsize)',
               data=b'\n'.join(row.split(b' ', 1)[0] for row in rows) + b'\n')
    for row in info.splitlines():
        oid, kind, size = row.split()
        if kind == b'blob' and int(size) > 100 * 1024 * 1024:
            raise RuntimeError('Another oversized file remains: ' + names.get(oid, oid).decode(errors='replace'))


def repair(repo, *, apply=False, push=False, fetch=True):
    repo = Path(repo).resolve()
    if git(repo, 'branch', '--show-current').strip() != b'main':
        raise RuntimeError('Run this repair on main.')
    if git(repo, 'diff', '--cached', '--name-only').strip():
        raise RuntimeError('The staging area must be empty. Unstage your changes first.')
    dirty = git(repo, 'diff', '--name-only').decode().splitlines()
    if set(dirty) - set(REPAIR_FILES):
        raise RuntimeError('Commit or preserve unrelated tracked edits before repair: ' + ', '.join(set(dirty)-set(REPAIR_FILES)))
    if apply and fetch:
        git(repo, 'fetch', 'origin', 'main')
    base = git(repo, 'rev-parse', 'origin/main').decode().strip()
    old_head = git(repo, 'rev-parse', 'HEAD').decode().strip()
    if git(repo, 'merge-base', base, old_head).decode().strip() != base:
        raise RuntimeError('Remote main is not an ancestor. Stop and review branch divergence.')
    commits = git(repo, 'rev-list', '--reverse', f'{base}..{old_head}').decode().splitlines()
    for commit in commits:
        if len(git(repo, 'show', '-s', '--format=%P', commit).split()) != 1:
            raise RuntimeError('This repair expects linear, unpushed commits; found a merge.')
    if git(repo, 'ls-tree', '-r', '--name-only', base, '--', *ENVIRONMENTS).strip():
        raise RuntimeError('Environment files are already published. This limited repair cannot remove published history.')
    print(f'{len(commits)} unpushed commits; environments: {", ".join(ENVIRONMENTS)}')
    if not apply:
        print('Preview only. Use --apply --push to repair local history and push main without force.')
        return

    with tempfile.TemporaryDirectory(prefix='crm-git-index-') as temporary:
        index_env = dict(os.environ, GIT_INDEX_FILE=str(Path(temporary) / 'index'))
        parent = base
        for commit in commits:
            git(repo, 'read-tree', commit, env=index_env)
            git(repo, 'rm', '-r', '--cached', '--quiet', '--ignore-unmatch', '--', *ENVIRONMENTS, env=index_env)
            tree = git(repo, 'write-tree', env=index_env).decode().strip()
            metadata = git(repo, 'show', '-s', '--format=%an%x00%ae%x00%aI%x00%cn%x00%ce%x00%cI', commit).decode().rstrip('\n').split('\0')
            names = ('GIT_AUTHOR_NAME','GIT_AUTHOR_EMAIL','GIT_AUTHOR_DATE',
                     'GIT_COMMITTER_NAME','GIT_COMMITTER_EMAIL','GIT_COMMITTER_DATE')
            commit_env = dict(index_env, **dict(zip(names, metadata)))
            message = git(repo, 'cat-file', 'commit', commit).split(b'\n\n', 1)[1]
            rewritten = git(repo, 'commit-tree', tree, '-p', parent, data=message, env=commit_env).decode().strip()
            changes = git(repo, 'diff', '--name-only', commit, rewritten).decode().splitlines()
            if any(not environment_path(path) for path in changes):
                raise RuntimeError('Application tree changed unexpectedly; no branch was moved.')
            print(f'{commit[:8]} -> {rewritten[:8]} (message and author preserved)')
            parent = rewritten

        git(repo, 'read-tree', parent, env=index_env)
        present = [path for path in REPAIR_FILES if (repo/path).is_file()]
        git(repo, 'add', '--', *present, env=index_env)
        tree = git(repo, 'write-tree', env=index_env).decode().strip()
        identity = dict(index_env, GIT_AUTHOR_NAME='Blessing-Mbalaka', GIT_AUTHOR_EMAIL='bjmbalaka@gmail.com',
                        GIT_COMMITTER_NAME='Blessing-Mbalaka', GIT_COMMITTER_EMAIL='bjmbalaka@gmail.com')
        message = (b'Exclude local Python environments and repair the rejected release push\n\n'
                   b'Ignore .demo-venv and 312venv and stop the release helper when they are tracked.\n'
                   b'Remove only these environment paths from unpublished commits while preserving\n'
                   b'application trees, commit messages, author identity and installed local files.\n'
                   b'Keep a local backup branch, reject published/diverged histories and oversized\n'
                   b'blobs, and push only main without force. Document the recovery command.\n')
        new_head = git(repo, 'commit-tree', tree, '-p', parent, data=message, env=identity).decode().strip()
        check_large_objects(repo, base, new_head)
        backup = 'backup/before-environment-cleanup-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        git(repo, 'branch', backup, old_head)
        git(repo, 'update-ref', 'refs/heads/main', new_head, old_head)
        try:
            # No -u: refresh only the index; installed environments remain on disk.
            git(repo, 'read-tree', '--reset', new_head)
        except RuntimeError:
            git(repo, 'update-ref', 'refs/heads/main', old_head, new_head)
            raise
        print(f'Repaired main. Original commits remain in local branch {backup}.')
        print('Application files and installed environments were not deleted.')
    if push:
        git(repo, 'push', 'origin', 'main')
        print('Push succeeded. Only main was pushed; the backup branch stays local.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--push', action='store_true')
    args = parser.parse_args()
    if args.push and not args.apply:
        parser.error('--push requires --apply')
    try:
        repair(Path(__file__).resolve().parents[1], apply=args.apply, push=args.push)
    except (RuntimeError, OSError) as error:
        parser.exit(1, f'{error}\nStopped. No force push or filesystem deletion was attempted.\n')
