#!/usr/bin/env python3
"""Map a pull request's changed paths to the lane filters in pr.yml.

Reads the changed paths (one per line) on stdin and prints the `detected`
and `changes` lines for $GITHUB_OUTPUT (FILTERS holds the lane filters,
the same YAML map pr.yml's `changes` job used to hand to the tuna-os
reusable-pr-changes workflow). This lives in this repository because a
required gate for every media-writer pull request must not depend on
another organization's workflows (projectbluefin/media-writer#477 review).

The glob dialect is the one GitHub's `on.paths` uses and the filters were
written in: `*` and `?` match within one path segment, `**` crosses
segments, and a leading `**/` matches zero or more directories.

Fail-open: if this script cannot run, the `changes` job fails with no
outputs, `detected` stays unset, and every gated lane in pr.yml runs.
"""
import json
import os
import re
import sys

import yaml


def compile_pattern(pattern):
    """Translate one path filter to an anchored regex (GitHub on.paths dialect)."""
    out, i = '', 0
    while i < len(pattern):
        if pattern.startswith('**/', i):
            out += '(?:.*/)?'
            i += 3
        elif pattern.startswith('**', i):
            out += '.*'
            i += 2
        elif pattern[i] == '*':
            out += '[^/]*'
            i += 1
        elif pattern[i] == '?':
            out += '[^/]'
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r'\Z')


def main():
    filters = yaml.safe_load(os.environ['FILTERS'])
    changed = [line for line in sys.stdin.read().splitlines() if line]
    compiled = {name: [compile_pattern(p) for p in patterns]
                for name, patterns in filters.items()}
    matched = sorted(name for name, patterns in compiled.items()
                     if any(rx.fullmatch(path) for rx in patterns for path in changed))
    print('detected=true')
    print('changes=' + json.dumps(matched))


if __name__ == '__main__':
    main()