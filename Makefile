# synthsite-kgxai — thin wrappers over the CLI, pinned to the harness venv.
# Override the interpreter with:  make build PY=/path/to/python
# NOTE: `synthesize`/`all` need artifacts/<id>/reports/window_*.json (the BLIND describer
# reads), written by Claude Code following the README runbook (the visual read is not a
# script). Everything downstream of the reads is deterministic and regenerates from them.
PY    ?= /mmfs1/scratch/jacks.local/hdubey/02-video-embeddings/rzenembed/rzen_venv/bin/python
KGXAI := $(PY) -m synthsite_kgxai.cli

.PHONY: doctor select prep transcode synthesize assemble validate build all clean test

doctor:     ; $(KGXAI) doctor
select:     ; $(KGXAI) select
prep:       ; $(KGXAI) prep          ## windows + frames  (no API)
transcode:  ; $(KGXAI) transcode     ## small web mp4s for the demo  (ffmpeg)
synthesize: ; $(KGXAI) synthesize    ## blind reports -> comprehensive decision.json  (deterministic)
assemble:   ; $(KGXAI) assemble      ## decision.json -> validated scene graph.json
validate:   ; $(KGXAI) validate
build:      ; $(KGXAI) build         ## render the self-contained MINT demo -> demo/dist/
all:        ; $(KGXAI) all           ## select -> prep -> transcode -> synthesize -> assemble -> validate -> build
test:       ; $(PY) tests/test_emergence.py && node demo/smoketest.mjs   ## predicate + build-contract tests

clean:                               ## drop generated graphs + demo bundle (keeps reports/decisions/frames)
	rm -rf artifacts/*/graph.json demo/dist demo/site/synthsite_kgxai.html
