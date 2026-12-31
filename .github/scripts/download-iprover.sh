#!/usr/bin/env bash
set -euo pipefail

cd "$RUNNER_TEMP"
wget --no-verbose 'https://gitlab.com/korovin/iprover/-/jobs/artifacts/master/download?job=build' -O iprover.zip
unzip -q iprover.zip
cd iprover-build

# The GitLab artifact can lose the relative symlink created by iProver's Makefile.
chmod u+x iproveropt util/vclausify_rel_linux
mkdir -p VClausifier
ln -sfn ../util/vclausify_rel_linux VClausifier/vclausify_rel
test -x VClausifier/vclausify_rel
